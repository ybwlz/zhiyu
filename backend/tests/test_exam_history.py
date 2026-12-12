# -*- coding: utf-8 -*-
"""考试历史：交卷建场次、历史列表计数、场次详情回看（含手写/已删题）。

跑法（backend 目录下，.env 软链主仓）：
    DB_HOST=127.0.0.1 python -m pytest tests/test_exam_history.py -v
连本地 MariaDB 开发库，用完清理自己建的测试数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

INK = {"width": 360, "height": 240,
       "strokes": [{"points": [[10, 20, 0.5], [60, 80, 0.6]],
                    "color": "#000000", "width": 2.0, "tool": "pen"}]}
OPTS = [{'key': 'A', 'text': '甲'}, {'key': 'B', 'text': '乙'}]


class ExamHistoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        cls.uids = []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for name in ('a', 'b'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)",
                        ('eh-' + name + '-' + suffix, '考试历史' + name))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.uids.append(uid)
                    setattr(cls, 'uid_' + name, uid)
                    setattr(cls, 'tok_' + name, tok)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM exam_sessions WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def mkq(self, tok, stem='1+1=?', qtype='single', answer='A'):
        body = {'stem': stem, 'qtype': qtype, 'answer': answer,
                'options': OPTS if qtype in ('single', 'multiple') else None,
                'explanation': '因为甲对'}
        r = self.client.post('/api/questions', json=body, headers=self.h(tok))
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        return r.get_json()['data']['id']

    def attempt(self, tok, qid, given='A', **extra):
        body = {'given_answer': given}
        body.update(extra)
        r = self.client.post('/api/questions/%d/attempts' % qid,
                             json=body, headers=self.h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['data']['attempt_id']

    def create_session(self, tok, attempt_ids, total=None, duration=600):
        return self.client.post(
            '/api/questions/exam-sessions',
            json={'attempt_ids': attempt_ids,
                  'total_count': len(attempt_ids) if total is None else total,
                  'duration_sec': duration},
            headers=self.h(tok))

    def session_count(self, uid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM exam_sessions WHERE user_id=%s",
                            (uid,))
                return cur.fetchone()['c']
        finally:
            conn.close()

    def test_create_list_detail_counts_and_ink(self):
        # 三道题：答对、答错、简答纯手写未判分；总题数 5（2 道没答）
        q1 = self.mkq(self.tok_a, stem='第一题')
        q2 = self.mkq(self.tok_a, stem='第二题')
        q3 = self.mkq(self.tok_a, stem='第三题简答', qtype='essay', answer='参考答案')
        a1 = self.attempt(self.tok_a, q1, 'A')
        a2 = self.attempt(self.tok_a, q2, 'B')
        a3 = self.attempt(self.tok_a, q3, '', ink_answer=INK)

        r = self.create_session(self.tok_a, [a1, a2, a3], total=5, duration=754)
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        sid = r.get_json()['data']['session_id']
        self.assertIsInstance(sid, int)

        lst = self.client.get('/api/questions/exam-sessions',
                              headers=self.h(self.tok_a))
        self.assertEqual(lst.status_code, 200, lst.get_data(as_text=True))
        items = lst.get_json()['data']['items']
        mine = [i for i in items if i['session_id'] == sid]
        self.assertEqual(len(mine), 1)
        row = mine[0]
        self.assertEqual(row['total_count'], 5)
        self.assertEqual(row['answered_count'], 3)
        self.assertEqual(row['correct_count'], 1)
        self.assertEqual(row['graded_count'], 2)
        self.assertEqual(row['duration_sec'], 754)
        self.assertIsInstance(row['created_at'], int)

        det = self.client.get('/api/questions/exam-sessions/%d' % sid,
                              headers=self.h(self.tok_a))
        self.assertEqual(det.status_code, 200, det.get_data(as_text=True))
        d = det.get_json()['data']
        self.assertEqual(d['session_id'], sid)
        self.assertEqual(d['total_count'], 5)
        self.assertEqual(d['duration_sec'], 754)
        self.assertIsInstance(d['created_at'], int)
        self.assertEqual([i['attempt_id'] for i in d['items']], [a1, a2, a3])
        first, second, third = d['items']
        self.assertEqual(first['question_id'], q1)
        self.assertEqual(first['stem'], '第一题')
        self.assertEqual(first['qtype'], 'single')
        self.assertEqual(first['options'][0]['key'], 'A')
        self.assertEqual(first['answer'], 'A')
        self.assertEqual(first['explanation'], '因为甲对')
        self.assertEqual(first['given_answer'], 'A')
        self.assertIs(first['correct'], True)
        self.assertFalse(first['has_ink'])
        self.assertIsNone(first['ink_answer'])
        self.assertIsInstance(first['attempt_created_at'], int)
        self.assertIs(second['correct'], False)
        self.assertEqual(second['given_answer'], 'B')
        self.assertIsNone(third['correct'])
        self.assertTrue(third['has_ink'])
        self.assertEqual(third['ink_answer']['strokes'][0]['points'][1][0], 60)
        self.assertIn('ai_score', third)
        self.assertIn('ai_comment', third)

    def test_other_or_missing_attempt_400_and_not_created(self):
        qa = self.mkq(self.tok_a, stem='甲的题')
        aa = self.attempt(self.tok_a, qa, 'A')
        qb = self.mkq(self.tok_b, stem='乙的题')
        ab = self.attempt(self.tok_b, qb, 'A')
        before = self.session_count(self.uid_a)
        # 混入他人作答
        r = self.create_session(self.tok_a, [aa, ab], total=2)
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        # 不存在的作答
        r = self.create_session(self.tok_a, [aa, 999999999], total=2)
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertEqual(self.session_count(self.uid_a), before)
        # 作答没被挂到任何场次
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT exam_session_id FROM question_attempts WHERE id=%s",
                            (aa,))
                self.assertIsNone(cur.fetchone()['exam_session_id'])
        finally:
            conn.close()

    def test_validation_and_unauthorized(self):
        q = self.mkq(self.tok_a, stem='校验题')
        a = self.attempt(self.tok_a, q, 'A')
        before = self.session_count(self.uid_a)
        # total_count 小于作答数 / 为 0 / 负时长
        for body in ({'attempt_ids': [a], 'total_count': 0, 'duration_sec': 10},
                     {'attempt_ids': [a, a], 'total_count': 1, 'duration_sec': 10},
                     {'attempt_ids': [a], 'total_count': 1, 'duration_sec': -1},
                     {'attempt_ids': 'x', 'total_count': 1, 'duration_sec': 10},
                     {'total_count': 1, 'duration_sec': 10}):
            r = self.client.post('/api/questions/exam-sessions', json=body,
                                 headers=self.h(self.tok_a))
            self.assertEqual(r.status_code, 400, (body, r.get_data(as_text=True)))
        self.assertEqual(self.session_count(self.uid_a), before)
        # 未登录：建、列表、详情都 401
        r = self.client.post('/api/questions/exam-sessions',
                             json={'attempt_ids': [a], 'total_count': 1,
                                   'duration_sec': 10})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(
            self.client.get('/api/questions/exam-sessions').status_code, 401)
        self.assertEqual(
            self.client.get('/api/questions/exam-sessions/1').status_code, 401)

    def test_list_only_own_desc_and_detail_other_404(self):
        qa = self.mkq(self.tok_a, stem='甲列表题')
        aa1 = self.attempt(self.tok_a, qa, 'A')
        aa2 = self.attempt(self.tok_a, qa, 'B')
        s1 = self.create_session(self.tok_a, [aa1]).get_json()['data']['session_id']
        s2 = self.create_session(self.tok_a, [aa2]).get_json()['data']['session_id']
        qb = self.mkq(self.tok_b, stem='乙列表题')
        ab = self.attempt(self.tok_b, qb, 'A')
        sb = self.create_session(self.tok_b, [ab]).get_json()['data']['session_id']

        items = self.client.get('/api/questions/exam-sessions',
                                headers=self.h(self.tok_a)).get_json()['data']['items']
        ids = [i['session_id'] for i in items]
        self.assertNotIn(sb, ids)
        # 时间倒序：后建的 s2 排在 s1 前面
        self.assertLess(ids.index(s2), ids.index(s1))
        created = [i['created_at'] for i in items]
        self.assertEqual(created, sorted(created, reverse=True))

        # 他人详情 404、不存在 404
        r = self.client.get('/api/questions/exam-sessions/%d' % s1,
                            headers=self.h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/questions/exam-sessions/999999999',
                            headers=self.h(self.tok_a))
        self.assertEqual(r.status_code, 404)

    def test_detail_deleted_question_keeps_attempt_row(self):
        q = self.mkq(self.tok_a, stem='会被删的题')
        a = self.attempt(self.tok_a, q, 'A')
        sid = self.create_session(self.tok_a, [a]).get_json()['data']['session_id']
        # 直接删题目行（绕过删题接口连作答一起删的口径），作答行保留
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM questions WHERE id=%s", (q,))
            conn.commit()
        finally:
            conn.close()
        det = self.client.get('/api/questions/exam-sessions/%d' % sid,
                              headers=self.h(self.tok_a))
        self.assertEqual(det.status_code, 200, det.get_data(as_text=True))
        items = det.get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['attempt_id'], a)
        self.assertEqual(items[0]['question_id'], q)
        self.assertIsNone(items[0]['stem'])
        self.assertIs(items[0]['correct'], True)
        self.assertEqual(items[0]['given_answer'], 'A')


if __name__ == '__main__':
    unittest.main()
