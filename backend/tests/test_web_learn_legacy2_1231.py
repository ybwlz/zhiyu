# -*- coding: utf-8 -*-
"""网页学习遗留第二刀（2026-12-31）：
①复习队列超 20 条/含不可见笔记误报今日复习完成：due 真总数、
  不可见先过滤再限量、stats.due 同口径、连续天数不被单字段覆盖。
②问 AI 返回丢练习/草稿：前端暂存（node 测试守），后端无改动。
③按笔记出题 source_quote 核验真在原文；题目入库同抽题质量口径。
跑法：backend 目录 venv/bin/python -m pytest tests/test_web_learn_legacy2_1231.py -v
连本地 MariaDB，AI mock；用完清理自建数据。
"""
import json
import os
import secrets
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes import ai_routes  # noqa: E402

NOTE = '光合作用在叶绿体中进行，把光能转成化学能，并释放氧气。'
GOOD_SINGLE = {
    'stem': '光合作用的主要场所是？', 'qtype': 'single',
    'options': [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '线粒体'},
                {'key': 'C', 'text': '细胞核'}, {'key': 'D', 'text': '核糖体'}],
    'answer': 'A', 'explanation': '光合作用在叶绿体中进行。', 'difficulty': 2,
}


def _seed_user(tag):
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)", ('wl2-' + tag + '-' + suffix, '遗留二'))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


class Legacy2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed_user('a')
        cls.uid_b, cls.tok_b = _seed_user('b')
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for tbl, col in (('review_schedule', 'user_id'),
                                 ('questions', 'owner_id'),
                                 ('tokens', 'user_id')):
                    for uid in (cls.uid, cls.uid_b):
                        cur.execute(
                            f"DELETE FROM {tbl} WHERE {col}=%s", (uid,))
                try:
                    for uid in (cls.uid, cls.uid_b):
                        cur.execute(
                            "DELETE FROM review_log WHERE user_id=%s", (uid,))
                except Exception:
                    pass
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for uid in (cls.uid, cls.uid_b):
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok=None):
        return {'Authorization': 'Bearer ' + (tok or self.tok)}

    def _mk_note(self, title, content=NOTE, tok=None, visibility='private'):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': title, 'content': content,
            'visibility': visibility}, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.__class__.doc_ids.append(did)
        return did

    def _schedule(self, uid, doc_id, days_ago=0):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO review_schedule "
                    "(user_id, doc_id, next_review_at, interval_days, ease, "
                    "reps, lapses, origin) VALUES (%s,%s,"
                    "NOW() - INTERVAL %s DAY,1,2.5,0,0,'manual') "
                    "ON DUPLICATE KEY UPDATE "
                    "next_review_at=NOW() - INTERVAL %s DAY",
                    (uid, doc_id, days_ago, days_ago))
            conn.commit()
        finally:
            conn.close()

    def _clear_schedule(self, uid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM review_schedule WHERE user_id=%s", (uid,))
                try:
                    cur.execute(
                        "DELETE FROM review_log WHERE user_id=%s", (uid,))
                except Exception:
                    pass
            conn.commit()
        finally:
            conn.close()

    # ── ① 复习队列 ──────────────────────────────────────────
    def test_due_total_true_and_invisible_filtered_before_limit(self):
        self._clear_schedule(self.uid)
        # 25 篇自己的到期 + 5 篇别人私密（不可见）到期且排最前：
        # 旧实现先 LIMIT 20 再过滤，list 被不可见占位、total≤20，
        # 做完这一批就误报今日复习完成。
        for i in range(5):
            other = self._mk_note('别人私密%d' % i, tok=self.tok_b)
            self._schedule(self.uid, other, days_ago=10)
        mine = []
        for i in range(25):
            did = self._mk_note('我的复习%d' % i)
            mine.append(did)
            self._schedule(self.uid, did, days_ago=1)
        r = self.client.get('/api/review/due', headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(d['total'], 25, 'total 须是可见到期真总数')
        self.assertEqual(len(d['list']), 20, '单批仍限 20')
        self.assertTrue(all(x['doc_id'] in mine for x in d['list']))
        r = self.client.get('/api/review/stats', headers=self._h())
        self.assertEqual(r.get_json()['due'], 25,
                         'stats.due 与 due 列表同口径（不可见不算）')
        # 做完第一批 20 条，下一批还剩 5 条，不许报完成
        for x in d['list']:
            g = self.client.post('/api/review/%d/grade' % x['doc_id'],
                                 json={'grade': 'good'}, headers=self._h())
            self.assertEqual(g.status_code, 200, g.get_data(as_text=True))
        r = self.client.get('/api/review/due', headers=self._h())
        d2 = r.get_json()
        self.assertEqual(d2['total'], 5)
        self.assertEqual(len(d2['list']), 5)

    def test_streak_not_overwritten_by_single_field(self):
        self._clear_schedule(self.uid)
        did = self._mk_note('连续天数')
        self._schedule(self.uid, did)
        # 同一篇连着三天复习：旧实现只有 last_reviewed_at 单字段，
        # 昨天/前天的记录被今天覆盖，连续天数永远算成 1。
        # 直接按真实路径打分，再把日志日期挪到昨天/前天模拟跨天。
        for back in (2, 1, 0):
            self._schedule(self.uid, did)
            g = self.client.post('/api/review/%d/grade' % did,
                                 json={'grade': 'good'}, headers=self._h())
            self.assertEqual(g.status_code, 200, g.get_data(as_text=True))
            if back:
                conn = get_conn()
                try:
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE review_log SET reviewed_at="
                            "NOW() - INTERVAL %s DAY WHERE user_id=%s "
                            "AND doc_id=%s ORDER BY id DESC LIMIT 1",
                            (back, self.uid, did))
                        cur.execute(
                            "UPDATE review_schedule SET last_reviewed_at="
                            "NOW() - INTERVAL %s DAY WHERE user_id=%s "
                            "AND doc_id=%s", (back, self.uid, did))
                    conn.commit()
                finally:
                    conn.close()
        r = self.client.get('/api/review/stats', headers=self._h())
        d = r.get_json()
        self.assertEqual(d['streak'], 3, d)
        self.assertEqual(d['done_today'], 1, d)

    # ── ③ source_quote 核验 ─────────────────────────────────
    def test_generate_fabricated_quote_stripped_real_kept(self):
        note_id = self._mk_note('出题依据')
        fake = dict(GOOD_SINGLE, source_quote='线粒体是光合作用的唯一场所。',
                    source_note_id=note_id)
        real = dict(GOOD_SINGLE, stem='光合作用释放什么气体？',
                    options=[{'key': 'A', 'text': '氧气'},
                             {'key': 'B', 'text': '氮气'}],
                    answer='A', explanation='释放氧气。',
                    source_quote='释放氧气', source_note_id=note_id)
        payload = json.dumps([fake, real], ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(payload, None)):
            r = self.client.post(
                '/api/questions/generate',
                json={'note_ids': [note_id], 'count': 5,
                      'qtypes': ['single']}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        by_stem = {i['stem']: i for i in items}
        self.assertIsNone(by_stem[fake['stem']]['source_quote'],
                          '编造的原文句不许当原文依据展示')
        self.assertEqual(by_stem[real['stem']]['source_quote'], '释放氧气')

    def test_create_with_fabricated_quote_for_note_stripped(self):
        note_id = self._mk_note('入库依据')
        body = dict(GOOD_SINGLE, source_type='note', source_id=note_id,
                    source_kind='user_note',
                    source_quote='这句根本不在笔记里，是编的。')
        r = self.client.post('/api/questions', json=body, headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertIsNone(r.get_json()['data']['source_quote'])
        body['source_quote'] = '把光能转成化学能'
        r = self.client.post('/api/questions', json=body, headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data']['source_quote'],
                         '把光能转成化学能')

    # ── ③ 入库同抽题质量口径 ────────────────────────────────
    def test_create_rejects_never_answerable(self):
        bads = [
            # 填空没挖空、答案留在题干（抽题会跳过，入库却能建）
            {'stem': '光合作用在叶绿体中进行。', 'qtype': 'blank',
             'options': None, 'answer': '叶绿体', 'explanation': '略'},
            # 单选只有一个选项
            {'stem': '场所是？', 'qtype': 'single',
             'options': [{'key': 'A', 'text': '叶绿体'}], 'answer': 'A',
             'explanation': '略'},
            # 选项文字重复
            {'stem': '场所是？', 'qtype': 'single',
             'options': [{'key': 'A', 'text': '叶绿体'},
                         {'key': 'B', 'text': '叶绿体'}], 'answer': 'A',
             'explanation': '略'},
            # 多选只给一个答案
            {'stem': '哪些对？', 'qtype': 'multiple',
             'options': [{'key': 'A', 'text': '甲'},
                         {'key': 'B', 'text': '乙'}], 'answer': ['A'],
             'explanation': '略'},
        ]
        for body in bads:
            r = self.client.post('/api/questions', json=body,
                                 headers=self._h())
            self.assertEqual(r.status_code, 400,
                             (body, r.get_data(as_text=True)))

    def test_update_rejects_turning_into_bad_question(self):
        r = self.client.post('/api/questions', json=dict(GOOD_SINGLE),
                             headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        qid = r.get_json()['data']['id']
        r = self.client.put('/api/questions/%d' % qid, json={
            'options': [{'key': 'A', 'text': '叶绿体'},
                        {'key': 'B', 'text': '叶绿体'}]},
            headers=self._h())
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
