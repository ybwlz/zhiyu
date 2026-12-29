# -*- coding: utf-8 -*-
"""后端盲区第六组（2026-12-29）：custom_pet + exam_paper 路由核真，
附 MCP scopes 非数组 500、collect 自收副本。

跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest
tests/test_be_blind6_pet_exam_1229.py -v（本地 MariaDB，自建自清）。
"""
import io
import json
import os
import secrets
import shutil
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
import custom_pets  # noqa: E402
from routes import exam_paper_routes  # noqa: E402
from tests.test_custom_pet import make_package  # noqa: E402


class Blind6Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(3)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for tag, role in (('author', 'user'), ('other', 'user'),
                                  ('admin', 'admin')):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " email, email_verified, public_id, role, points)"
                        " VALUES (%s,%s,%s,%s,1,%s,%s,0)",
                        (f'b6-{tag}-{cls.suffix}',
                         generate_password_hash('x'), f'盲六{tag}',
                         f'b6-{tag}-{cls.suffix}@example.com',
                         secrets.token_hex(8), role))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at)"
                        " VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[tag] = {
                        'id': uid,
                        'headers': {'Authorization': 'Bearer ' + tok}}
            conn.commit()
        finally:
            conn.close()
        cls.seq = 0

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ids = [u['id'] for u in cls.users.values()]
                ph = ','.join(['%s'] * len(ids))
                cur.execute(
                    f"SELECT pet_id FROM custom_pets WHERE author_id IN ({ph})",
                    ids)
                for r in cur.fetchall():
                    shutil.rmtree(os.path.join(
                        custom_pets.UPLOAD_ROOT, r['pet_id']),
                        ignore_errors=True)
                for uid in ids:
                    cur.execute(
                        "DELETE FROM exam_paper_items WHERE paper_id IN "
                        "(SELECT id FROM exam_papers WHERE owner_id=%s)",
                        (uid,))
                    for t, col in (('exam_papers', 'owner_id'),
                                   ('question_attempts', 'user_id'),
                                   ('exam_sessions', 'user_id'),
                                   ('question_mastery', 'user_id'),
                                   ('questions', 'owner_id'),
                                   ('reading_list', 'user_id'),
                                   ('custom_pets', 'author_id'),
                                   ('mcp_tokens', 'user_id'),
                                   ('tokens', 'user_id')):
                        cur.execute(f"DELETE FROM {t} WHERE {col}=%s", (uid,))
                    cur.execute(
                        "DELETE FROM docs WHERE user_id=%s", (uid,))
                    try:
                        cur.execute(
                            "DELETE FROM resources WHERE user_id=%s", (uid,))
                    except Exception:
                        conn.rollback()
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def h(self, who):
        return self.users[who]['headers']

    def new_pet(self, price=900):
        type(self).seq += 1
        pid = f"custom_b6{self.suffix}_{self.seq}"
        manifest, sprites = make_package(pid, suggested_price=price)
        r = self.client.post('/api/custom-pets', headers=self.h('author'),
                             json={'manifest': manifest, 'sprites': sprites})
        self.assertEqual(r.status_code, 201, r.data[:300])
        return pid, manifest, sprites

    # ── custom_pet：未登录/越权/不存在 ──
    def test_pet_auth_and_ownership(self):
        pid, _, _ = self.new_pet()
        for method, url in (('get', '/api/custom-pets'),
                            ('post', '/api/custom-pets'),
                            ('get', '/api/custom-pets/listed'),
                            ('get', f'/api/custom-pets/{pid}'),
                            ('post', f'/api/custom-pets/{pid}/withdraw'),
                            ('post', f'/api/custom-pets/{pid}/resubmit'),
                            ('get', '/api/admin/custom-pets'),
                            ('get', f'/api/admin/custom-pets/{pid}'),
                            ('post', f'/api/admin/custom-pets/{pid}/approve'),
                            ('post', f'/api/admin/custom-pets/{pid}/reject'),
                            ('post', f'/api/admin/custom-pets/{pid}/takedown'),
                            ('post', f'/api/admin/custom-pets/{pid}/list')):
            r = getattr(self.client, method)(url, json={})
            self.assertEqual(r.status_code, 401, (url, r.data[:200]))
        # 他人看/撤回作者的待审宠物：404 不泄露存在性
        r = self.client.get(f'/api/custom-pets/{pid}', headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.post(f'/api/custom-pets/{pid}/withdraw',
                             headers=self.h('other'), json={})
        self.assertEqual(r.status_code, 404)
        # 普通用户进管理员队列：403
        r = self.client.get('/api/admin/custom-pets', headers=self.h('other'))
        self.assertIn(r.status_code, (401, 403))
        # 不存在 id
        r = self.client.get('/api/custom-pets/custom_nope_x',
                            headers=self.h('author'))
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/admin/custom-pets/custom_nope_x',
                            headers=self.h('admin'))
        self.assertEqual(r.status_code, 404)
        custom_pets.withdraw(self.users['author']['id'], pid)

    # ── custom_pet：非字符串参数不 500 ──
    def test_pet_bad_params_not_500(self):
        pid, manifest, sprites = self.new_pet()
        for bad in ('x', ['x'], 123, True):
            r = self.client.post(f'/api/custom-pets/{pid}/resubmit',
                                 headers=self.h('author'),
                                 json={'manifest': bad, 'sprites': sprites})
            self.assertEqual(r.status_code, 400, (bad, r.data[:200]))
        for bad in (123, ['理由'], {'a': 1}, True):
            r = self.client.post(f'/api/admin/custom-pets/{pid}/reject',
                                 headers=self.h('admin'),
                                 json={'reason': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data[:200]))
            r = self.client.post(f'/api/admin/custom-pets/{pid}/takedown',
                                 headers=self.h('admin'),
                                 json={'reason': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data[:200]))
        # list_immediately 传字符串 "false" 不能被当成立即上架
        r = self.client.post(f'/api/admin/custom-pets/{pid}/approve',
                             headers=self.h('admin'),
                             json={'list_immediately': 'false'})
        self.assertEqual(r.status_code, 400, r.data[:200])
        r = self.client.get(f'/api/custom-pets/{pid}', headers=self.h('author'))
        self.assertEqual(r.get_json()['status'], 'pending_review')
        # 管理员列表非法 status 明说 400，不静默回全部
        r = self.client.get('/api/admin/custom-pets?status=bogus',
                            headers=self.h('admin'))
        self.assertEqual(r.status_code, 400, r.data[:200])
        r = self.client.get('/api/admin/custom-pets?page=abc',
                            headers=self.h('admin'))
        self.assertEqual(r.status_code, 400)
        # 定档价非法档位
        r = self.client.post(f'/api/admin/custom-pets/{pid}/approve',
                             headers=self.h('admin'),
                             json={'final_price': 650})
        self.assertEqual(r.status_code, 400)
        custom_pets.withdraw(self.users['author']['id'], pid)

    # ── custom_pet：新版本定档价按新版建议价；下架后待审新版不能直通上架 ──
    def test_pet_pending_version_price_and_takedown(self):
        pid, _, _ = self.new_pet(price=600)
        r = self.client.post(f'/api/admin/custom-pets/{pid}/approve',
                             headers=self.h('admin'), json={})
        self.assertEqual(r.get_json()['final_price'], 600, r.data[:200])
        self.assertEqual(r.get_json()['status'], 'listed')
        manifest, sprites = make_package(pid, version='2.0.0',
                                         suggested_price=1500)
        r = self.client.post('/api/custom-pets', headers=self.h('author'),
                             json={'manifest': manifest, 'sprites': sprites})
        self.assertEqual(r.status_code, 201, r.data[:300])
        # 下架后，待审新版 approve 不能绕过下架直接回 listed
        r = self.client.post(f'/api/admin/custom-pets/{pid}/takedown',
                             headers=self.h('admin'), json={'reason': '投诉'})
        self.assertEqual(r.get_json()['status'], 'taken_down', r.data[:200])
        r = self.client.post(f'/api/admin/custom-pets/{pid}/approve',
                             headers=self.h('admin'), json={})
        self.assertEqual(r.status_code, 400, r.data[:200])
        # 驳回待审新版可清掉 pending，旧版保持下架
        r = self.client.post(f'/api/admin/custom-pets/{pid}/reject',
                             headers=self.h('admin'),
                             json={'reason': '新版不行'})
        self.assertEqual(r.status_code, 200, r.data[:200])
        self.assertEqual(r.get_json()['status'], 'taken_down')
        self.assertFalse(r.get_json().get('pending_version'))

    def test_pet_pending_version_approve_uses_new_price(self):
        pid, _, _ = self.new_pet(price=600)
        self.client.post(f'/api/admin/custom-pets/{pid}/approve',
                         headers=self.h('admin'), json={})
        manifest, sprites = make_package(pid, version='2.0.0',
                                         suggested_price=1500)
        self.client.post('/api/custom-pets', headers=self.h('author'),
                         json={'manifest': manifest, 'sprites': sprites})
        r = self.client.post(f'/api/admin/custom-pets/{pid}/approve',
                             headers=self.h('admin'), json={})
        self.assertEqual(r.status_code, 200, r.data[:200])
        self.assertEqual(r.get_json()['final_price'], 1500, r.get_json())
        self.assertEqual(r.get_json()['status'], 'listed')

    # ── exam_paper：建卷辅助 ──
    def make_paper(self):
        text = ('数学试卷\n考试时间：60分钟 满分：4分\n'
                '一、单项选择题（每小题2分）\n'
                '1. 哪个是质数？\nA. 4 B. 6 C. 7 D. 9\n'
                '2. 1+1=?\nA. 1 B. 2 C. 3 D. 4\n'
                '参考答案\n1. C 2. B\n')
        r = self.client.post(
            '/api/exam-papers/import', headers=self.h('author'),
            data={'file': (io.BytesIO(text.encode()), 'paper.txt')},
            content_type='multipart/form-data')
        self.assertEqual(r.status_code, 201, r.data[:400])
        return r.get_json()['data']

    def test_exam_auth_and_ownership(self):
        paper = self.make_paper()
        pid = paper['id']
        item_id = paper['items'][0]['id']
        for method, url in (('post', '/api/exam-papers/import'),
                            ('get', '/api/exam-papers'),
                            ('get', f'/api/exam-papers/{pid}'),
                            ('put', f'/api/exam-papers/{pid}'),
                            ('delete', f'/api/exam-papers/{pid}'),
                            ('put', f'/api/exam-papers/{pid}/items/{item_id}'),
                            ('delete',
                             f'/api/exam-papers/{pid}/items/{item_id}'),
                            ('post', f'/api/exam-papers/{pid}/items'),
                            ('post',
                             f'/api/exam-papers/{pid}/items/{item_id}/confirm'),
                            ('post', f'/api/exam-papers/{pid}/confirm'),
                            ('post', f'/api/exam-papers/{pid}/start'),
                            ('post', f'/api/exam-papers/{pid}/attempts'),
                            ('get', f'/api/exam-papers/{pid}/attempts')):
            r = getattr(self.client, method)(url, json={})
            self.assertEqual(r.status_code, 401, (url, r.data[:200]))
        # 他人试卷一律 404 不泄露
        for method, url in (('get', f'/api/exam-papers/{pid}'),
                            ('get', f'/api/exam-papers/{pid}/attempts'),
                            ('post', f'/api/exam-papers/{pid}/start')):
            r = getattr(self.client, method)(url, headers=self.h('other'),
                                             json={})
            self.assertEqual(r.status_code, 404, (url, r.data[:200]))
        r = self.client.get('/api/exam-papers/999999999',
                            headers=self.h('author'))
        self.assertEqual(r.status_code, 404)

    def test_exam_item_bad_types_not_500(self):
        paper = self.make_paper()
        pid = paper['id']
        item_id = paper['items'][0]['id']
        base = {'stem': '新题？', 'qtype': 'single',
                'options': [{'key': 'A', 'text': '甲'},
                            {'key': 'B', 'text': '乙'}], 'answer': 'A'}
        for over in ({'stem': 123}, {'options': 'AB'},
                     {'options': [{'key': {'x': 1}, 'text': '甲'}]},
                     {'explanation': 123}, {'score': 'x'},
                     {'section_title': {'x': 1}}, {'item_no': 'x'},
                     {'item_no': True}, {'item_no': 10 ** 12}):
            r = self.client.post(f'/api/exam-papers/{pid}/items',
                                 headers=self.h('author'),
                                 json={**base, **over})
            self.assertEqual(r.status_code, 400, (over, r.data[:200]))
        for over in ({'options': 'AB'}, {'explanation': 123},
                     {'stem': 123}, {'score': 'x'},
                     {'options': [{'key': {'x': 1}, 'text': '甲'}]}):
            r = self.client.put(f'/api/exam-papers/{pid}/items/{item_id}',
                                headers=self.h('author'), json=over)
            self.assertEqual(r.status_code, 400, (over, r.data[:200]))
        # 草稿没被坏数据污染：仍可整卷确认
        r = self.client.post(f'/api/exam-papers/{pid}/confirm',
                             headers=self.h('author'), json={})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['data']['status'], 'confirmed')

    def test_exam_add_delete_refresh_status(self):
        paper = self.make_paper()
        pid = paper['id']
        self.client.post(f'/api/exam-papers/{pid}/confirm',
                         headers=self.h('author'), json={})
        r = self.client.post(f'/api/exam-papers/{pid}/items',
                             headers=self.h('author'),
                             json={'stem': '补一题？', 'qtype': 'judge',
                                   'answer': True})
        self.assertEqual(r.status_code, 201, r.data[:200])
        new_item = r.get_json()['data']['id']
        r = self.client.get(f'/api/exam-papers/{pid}', headers=self.h('author'))
        self.assertEqual(r.get_json()['data']['status'], 'draft',
                         '加了未确认题不能还报已确认')
        r = self.client.delete(f'/api/exam-papers/{pid}/items/{new_item}',
                               headers=self.h('author'))
        self.assertEqual(r.status_code, 200, r.data[:200])
        r = self.client.get(f'/api/exam-papers/{pid}', headers=self.h('author'))
        self.assertEqual(r.get_json()['data']['status'], 'confirmed',
                         '删掉未确认题后应回已确认')

    def test_exam_dangling_question_not_500(self):
        paper = self.make_paper()
        pid = paper['id']
        self.client.post(f'/api/exam-papers/{pid}/confirm',
                         headers=self.h('author'), json={})
        r = self.client.get(f'/api/exam-papers/{pid}', headers=self.h('author'))
        items = r.get_json()['data']['items']
        qids = [i['question_id'] for i in items]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for qid in qids:
                    cur.execute("DELETE FROM questions WHERE id=%s", (qid,))
            conn.commit()
        finally:
            conn.close()
        # 题库题被删后交卷不能 500
        r = self.client.post(
            f'/api/exam-papers/{pid}/attempts', headers=self.h('author'),
            json={'duration_sec': 10,
                  'answers': [{'item_id': items[0]['id'],
                               'given_answer': 'C'}]})
        self.assertEqual(r.status_code, 400, r.data[:300])
        # 重新确认应重建题，不假成功挂着已删 question_id
        r = self.client.post(
            f"/api/exam-papers/{pid}/items/{items[0]['id']}/confirm",
            headers=self.h('author'), json={})
        self.assertEqual(r.status_code, 200, r.data[:300])
        new_qid = r.get_json()['data']['question_id']
        self.assertNotIn(new_qid, qids)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM questions WHERE id=%s", (new_qid,))
                self.assertIsNotNone(cur.fetchone())
        finally:
            conn.close()

    def test_exam_attempt_bad_params(self):
        paper = self.make_paper()
        pid = paper['id']
        self.client.post(f'/api/exam-papers/{pid}/confirm',
                         headers=self.h('author'), json={})
        item_id = paper['items'][0]['id']
        for body in ({'duration_sec': 10 ** 12, 'answers': []},
                     {'duration_sec': 1,
                      'answers': [{'item_id': True, 'given_answer': 'C'}]},
                     {'duration_sec': 1,
                      'answers': [{'item_id': item_id, 'given_answer': 'C'},
                                  {'item_id': item_id,
                                   'given_answer': 'A'}]}):
            r = self.client.post(f'/api/exam-papers/{pid}/attempts',
                                 headers=self.h('author'), json=body)
            self.assertEqual(r.status_code, 400, (body, r.data[:200]))

    def test_exam_ai_parse_sanitizes_types(self):
        payload = json.dumps({
            'title': 123, 'duration_min': '90', 'total_score': '100',
            'items': [{'section_title': {'x': 1}, 'item_no': 'x',
                       'stem': '题干？', 'qtype': 'single',
                       'options': [{'key': 'A', 'text': '甲'}],
                       'answer': 'A', 'score': 'x'}]})
        with mock.patch.object(
                exam_paper_routes._ai_routes, '_call_deepseek_text',
                return_value=(payload, None)):
            parsed = exam_paper_routes._ai_parse_paper('文本', 1)
        self.assertIsNotNone(parsed)
        self.assertTrue(parsed['title'] is None
                        or isinstance(parsed['title'], str))
        self.assertTrue(parsed['duration_min'] is None
                        or isinstance(parsed['duration_min'], int))
        self.assertTrue(parsed['total_score'] is None
                        or isinstance(parsed['total_score'], (int, float)))
        it = parsed['items'][0]
        self.assertTrue(it['section_title'] is None
                        or isinstance(it['section_title'], str))
        self.assertIsInstance(it['item_no'], int)

    def test_question_correction_bad_options_and_ask_overlong(self):
        r = self.client.post('/api/questions', headers=self.h('author'),
                             json={'stem': '题？', 'qtype': 'single',
                                   'options': [{'key': 'A', 'text': '甲'},
                                               {'key': 'B', 'text': '乙'}],
                                   'answer': 'A'})
        self.assertEqual(r.status_code, 201, r.data[:200])
        qid = r.get_json()['data']['id']
        r = self.client.post(f'/api/questions/{qid}/apply-correction',
                             headers=self.h('author'),
                             json={'options': [{'key': {'x': 1},
                                                'text': '甲'}]})
        self.assertEqual(r.status_code, 400, r.data[:200])
        r = self.client.post(f'/api/questions/{qid}/ask',
                             headers=self.h('author'),
                             json={'mode': 'followup',
                                   'message': '问' * 5000})
        self.assertEqual(r.status_code, 400, r.data[:200])
        # 他人问/标记/修正：404
        for url, body in ((f'/api/questions/{qid}/ask',
                           {'mode': 'followup', 'message': 'x'}),
                          (f'/api/questions/{qid}/flag', {}),
                          (f'/api/questions/{qid}/apply-correction',
                           {'stem': '改'})):
            r = self.client.post(url, headers=self.h('other'), json=body)
            self.assertEqual(r.status_code, 404, (url, r.data[:200]))

    # ── MCP scopes 非数组 ──
    def test_mcp_scopes_non_array_400(self):
        for bad in (123, True, 'notes:read', [123], [['notes:read']],
                    {'notes:read': True}):
            r = self.client.post('/api/mcp/clients', headers=self.h('author'),
                                 json={'name': 'x', 'scopes': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data[:200]))
        r = self.client.post('/api/mcp/clients', headers=self.h('author'),
                             json={'name': 'ok', 'scopes': ['notes:read']})
        self.assertEqual(r.status_code, 201, r.data[:200])
        r = self.client.post('/api/mcp/clients', headers=self.h('author'),
                             json={'name': 'bad', 'scopes': ['nope:read']})
        self.assertEqual(r.status_code, 400)

    # ── collect 自己笔记不复制 ──
    def test_collect_own_note_no_copy(self):
        r = self.client.post('/api/docs', headers=self.h('author'),
                             json={'type': 'note', 'title': '盲六自收',
                                   'content': '正文', 'visibility': 'public'})
        self.assertIn(r.status_code, (200, 201), r.data[:300])
        doc_id = r.get_json()['id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s",
                            (self.users['author']['id'],))
                before = cur.fetchone()['c']
        finally:
            conn.close()
        r = self.client.post(f'/api/docs/{doc_id}/collect',
                             headers=self.h('author'), json={})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['id'], doc_id)
        self.assertFalse(r.get_json()['copied'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s",
                            (self.users['author']['id'],))
                self.assertEqual(cur.fetchone()['c'], before,
                                 '自收不能复制出一份副本')
                cur.execute(
                    "SELECT doc_id FROM reading_list WHERE user_id=%s "
                    "AND doc_id=%s", (self.users['author']['id'], doc_id))
                self.assertIsNotNone(cur.fetchone(), '自收应加入阅览室')
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
