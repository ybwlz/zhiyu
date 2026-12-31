# -*- coding: utf-8 -*-
"""网页学习/AI 五走第二批（2027-01-01 三路审计）：
①笔记图片不许读服务器任意文件/打内网（SSRF）。
②回收站笔记不进 AI 检索与开场建议。
③破坏性工具确认并发只执行一次。
④专注 finish 幂等（响应丢失重试不卡死、不重复推进计划）。
⑤专注分类删空不复活预置五类。
⑥已归档计划不被专注推进。
"""
import json
import os
import secrets
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes import ai_routes  # noqa: E402


class LearnAi5bTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        s = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x','五走二')", ('l5b-' + s,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                            (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for t, col in (("ai_tool_confirmations", "user_id"),
                               ("focus_sessions", "user_id"),
                               ("focus_categories", "user_id"),
                               ("plans", "user_id"),
                               ("docs", "user_id"),
                               ("tokens", "user_id"), ("users", "id")):
                    cur.execute(f"DELETE FROM {t} WHERE {col}=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def test_image_src_no_arbitrary_file_or_ssrf(self):
        self.assertIsNone(ai_routes._image_to_data_url('config.py'))
        self.assertIsNone(ai_routes._image_to_data_url('../backend/.env'))
        self.assertIsNone(ai_routes._image_to_data_url('/etc/passwd'))
        self.assertIsNone(
            ai_routes._image_to_data_url('http://127.0.0.1:5000/x.png'))
        self.assertIsNone(
            ai_routes._image_to_data_url('http://169.254.169.254/latest/'))
        self.assertIsNone(
            ai_routes._image_to_data_url('http://[::1]/x.png'))

    def test_trashed_note_not_in_ai_search_or_suggestions(self):
        r = self.client.post('/api/docs', headers=self.h(), json={
            'title': '五走回收站秘密笔记', 'content': '回收站秘密内容xyz',
            'type': '数学'})
        self.assertEqual(r.status_code, 200, r.get_json())
        doc_id = r.get_json()['id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE docs SET trashed_at=NOW(), "
                            "visibility='public' WHERE id=%s", (doc_id,))
                rows = ai_routes._like_search_rows(cur, self.uid,
                                                   ['回收站秘密'], 8)
            conn.commit()
        finally:
            conn.close()
        self.assertNotIn(doc_id, [x['id'] for x in rows],
                         '回收站笔记不许进 AI 检索')
        r = self.client.get('/api/ai/suggestions', headers=self.h())
        titles = [c.get('title') for c in r.get_json()['cards']]
        self.assertNotIn('五走回收站秘密笔记', titles,
                         '回收站笔记不许进开场建议')

    def test_tool_confirm_concurrent_once(self):
        tcid = 'tc-' + secrets.token_hex(6)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO ai_tool_confirmations "
                            "(tool_call_id,user_id,tool,args_json) "
                            "VALUES (%s,%s,'send_message',%s)",
                            (tcid, self.uid, json.dumps({'x': 1})))
            conn.commit()
        finally:
            conn.close()
        calls = []

        def fake_run(tool, args, user):
            calls.append(tool)
            time.sleep(0.3)
            return '已执行', True

        results = []

        def hit():
            c = app.test_client()
            r = c.post('/api/ai/tool-confirm', headers=self.h(),
                       json={'tool_call_id': tcid, 'confirm': True})
            results.append(r.status_code)

        with mock.patch.object(ai_routes, 'run_ai_tool', fake_run), \
                mock.patch.object(ai_routes, '_pending_tool_summary',
                                  return_value=('', '')), \
                mock.patch.object(ai_routes, '_generate_tool_follow_up',
                                  return_value=''):
            ts = [threading.Thread(target=hit) for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual(len(calls), 1, f'确认并发执行了 {len(calls)} 次')
        self.assertEqual(sorted(results), [200, 404])

    def _mk_plan(self, title='五走计划'):
        r = self.client.post('/api/plans', headers=self.h(), json={
            'title': title, 'target_type': 'minutes', 'target_value': 300})
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()['plan']['id']

    def _plan(self, pid):
        r = self.client.get('/api/plans', headers=self.h())
        for p in r.get_json()['plans']:
            if p['id'] == pid:
                return p
        # 归档计划可能不在默认列表，直查库
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM plans WHERE id=%s", (pid,))
                return cur.fetchone()
        finally:
            conn.close()

    def test_focus_finish_idempotent(self):
        pid = self._mk_plan()
        r = self.client.post('/api/focus/start', headers=self.h(),
                             json={'minutes': 25, 'plan_id': pid})
        self.assertEqual(r.status_code, 200, r.get_json())
        sid = r.get_json()['session']['id']
        # 把开始时间拨回 10 分钟前，actual_min=10
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE focus_sessions SET started_at="
                            "NOW()-INTERVAL 10 MINUTE WHERE id=%s", (sid,))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/focus/finish', headers=self.h(),
                             json={'session_id': sid, 'status': 'done'})
        self.assertEqual(r.status_code, 200, r.get_json())
        first_min = r.get_json()['actual_min']
        r = self.client.post('/api/focus/finish', headers=self.h(),
                             json={'session_id': sid, 'status': 'done'})
        self.assertEqual(r.status_code, 200,
                         '响应丢失后重试应幂等成功，不卡死: ' + r.get_data(as_text=True))
        self.assertEqual(r.get_json()['actual_min'], first_min)
        self.assertEqual(self._plan(pid)['current_value'], first_min,
                         '计划只推进一次')

    def test_focus_categories_delete_all_stays_empty(self):
        r = self.client.get('/api/focus/categories', headers=self.h())
        cats = r.get_json()['categories']
        self.assertTrue(cats)
        for c in cats:
            r = self.client.delete(f"/api/focus/categories/{c['id']}",
                                   headers=self.h())
            self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.get('/api/focus/categories', headers=self.h())
        self.assertEqual(r.get_json()['categories'], [],
                         '删空后不许复活预置分类')

    def test_archived_plan_not_advanced_by_focus(self):
        pid = self._mk_plan('五走归档计划')
        r = self.client.post('/api/focus/start', headers=self.h(),
                             json={'minutes': 25, 'plan_id': pid})
        self.assertEqual(r.status_code, 200, r.get_json())
        sid = r.get_json()['session']['id']
        r = self.client.post(f'/api/plans/{pid}/archive', headers=self.h(),
                             json={})
        self.assertEqual(r.status_code, 200, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE focus_sessions SET started_at="
                            "NOW()-INTERVAL 10 MINUTE WHERE id=%s", (sid,))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/focus/finish', headers=self.h(),
                             json={'session_id': sid, 'status': 'done'})
        self.assertEqual(r.status_code, 200, r.get_json())
        p = self._plan(pid)
        self.assertEqual(p['status'], 'archived')
        self.assertEqual(p['current_value'], 0, '归档计划不许被推进')


if __name__ == '__main__':
    unittest.main()
