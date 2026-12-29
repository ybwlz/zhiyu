# -*- coding: utf-8 -*-
"""题库第九片 AI 判题（2026-12-10；2026-12-29 对齐评分标准两步
口径）：考试简答题送 ai/tasks kind='grade'，有已确认评分标准才逐点
打分（result 带 grading 明细，旧字段 score/comment/correct 保留），
没标准回 rubric_required 草稿不黑箱给分（见
test_ai_tasks_grading_result_1229）；>=60% 算答对并按既有口径回写
掌握度（步长 0.34）与错题本（attempt.correct）。

跑法（在 backend 目录下，主仓 venv）：
    ~/workspace/zhiyu-work/zhiyu/backend/venv/bin/python -m pytest tests/test_question_grade.py -v
连本地 MariaDB（backend/.env 里的开发库 document），AI 调用一律 mock
模型入口（ai_routes/ai_task_routes 两处绑定一并 patch），不打真接口；
用完清理自建数据。
"""
import json
import os
import secrets
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes import ai_routes, ai_task_routes  # noqa: E402
import contextlib  # noqa: E402


def _seed_users():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)", ('qg-' + name + '-' + suffix, '判题' + name))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                ids[name] = (uid, tok)
        conn.commit()
    finally:
        conn.close()
    return ids


def _cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM ai_tasks WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM grading_rubrics WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class QuestionGradeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users = _seed_users()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.uid_a, cls.uid_b])

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _create(self, tok, **over):
        body = {'stem': '请简述 TCP 三次握手的过程。', 'qtype': 'essay',
                'answer': '客户端发 SYN，服务端回 SYN+ACK，客户端再发 ACK。',
                'explanation': '略', 'difficulty': 3}
        body.update(over)
        r = self.client.post('/api/questions', json=body, headers=self._h(tok))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']

    def _attempt(self, tok, qid, given):
        r = self.client.post('/api/questions/%d/attempts' % qid,
                             json={'given_answer': given}, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['data']

    def _grade(self, tok, body):
        return self.client.post('/api/ai/tasks', json=body,
                                headers=self._h(tok) if tok else {})

    @contextlib.contextmanager
    def _mock_ai(self, payload_text, err=''):
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(payload_text, err)), \
                mock.patch.object(ai_task_routes, '_call_deepseek_text',
                                  return_value=(payload_text, err)):
            yield

    def _confirm_rubric(self, tok, qid):
        """手动标准直接确认生效（满分 100：要点 60 + 40）。"""
        r = self.client.post('/api/questions/%d/rubric' % qid, json={
            'points': [{'text': '三次握手步骤', 'score': 60},
                       {'text': '表述完整', 'score': 40}]},
            headers=self._h(tok))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def _grade_payload(self, earned, comment):
        return json.dumps({'points': [
            {'text': '三次握手步骤', 'earned_score': earned[0],
             'evidence': 'SYN', 'missing': ''},
            {'text': '表述完整', 'earned_score': earned[1],
             'evidence': '', 'missing': ''}],
            'comment': comment}, ensure_ascii=False)

    def _wait_task(self, tok, task_id, timeout=10):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            r = self.client.get('/api/ai/tasks/%s' % task_id, headers=self._h(tok))
            last = r.get_json()['data']
            if last['status'] in ('done', 'failed'):
                return last
            time.sleep(0.2)
        self.fail('任务 %s 未在 %ss 内结束，最后状态 %s' % (task_id, timeout, last))

    # ── 建任务校验 ────────────────────────────────────────────
    def test_grade_requires_login(self):
        r = self._grade(None, {'kind': 'grade', 'attempt_id': 1})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()['error']['code'], 'unauthorized')

    def test_grade_validation(self):
        q = self._create(self.tok_a)
        a = self._attempt(self.tok_a, q['id'], '客户端发 SYN，服务端回 SYN+ACK，客户端发 ACK。')
        # 缺 attempt_id
        r = self._grade(self.tok_a, {'kind': 'grade'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'validation_error')
        # 不存在的作答
        r = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': 999999999})
        self.assertEqual(r.status_code, 404)
        # 别人的作答按不存在处理
        r = self._grade(self.tok_b, {'kind': 'grade', 'attempt_id': a['attempt_id']})
        self.assertEqual(r.status_code, 404)
        # 客观题作答不送判
        qo = self._create(self.tok_a, stem='1+1=?', qtype='single',
                          options=[{'key': 'A', 'text': '1'},
                                   {'key': 'B', 'text': '2'}],
                          answer='B')
        ao = self._attempt(self.tok_a, qo['id'], 'B')
        r = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': ao['attempt_id']})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'not_essay')
        # 空答案不送判
        ae = self._attempt(self.tok_a, q['id'], '')
        r = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': ae['attempt_id']})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'empty_answer')

    # ── 正常判题：高分算对，回写掌握度 ───────────────────────
    def test_grade_happy_path_high_score(self):
        q = self._create(self.tok_a)
        self._confirm_rubric(self.tok_a, q['id'])
        a = self._attempt(self.tok_a, q['id'], '客户端先发 SYN，服务端回 SYN+ACK，最后客户端发 ACK 确认。')
        payload = self._grade_payload((55, 30), '要点齐全，表述清晰。')
        with self._mock_ai(payload):
            r = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': a['attempt_id']})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            task_id = r.get_json()['data']['task_id']
            self.assertEqual(r.get_json()['data']['status'], 'pending')
            done = self._wait_task(self.tok_a, task_id)
        self.assertEqual(done['status'], 'done')
        self.assertEqual(done['result']['score'], 85)
        self.assertEqual(done['result']['comment'], '要点齐全，表述清晰。')
        self.assertTrue(done['result']['correct'])
        self.assertEqual(done['result']['grading']['status'], 'graded')
        self.assertEqual(done['result']['earned_score'], 85)
        self.assertEqual(done['result']['full_score'], 100)
        self.assertEqual(len(done['result']['points']), 2)
        self.assertEqual(done['result']['mastery'], 0.34)
        self.assertIsInstance(done['result']['due_at'], int)
        # 作答行已回写：correct=1、分数与评语落盘，错题本不再收它
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT correct, ai_score, ai_comment FROM question_attempts WHERE id=%s",
                            (a['attempt_id'],))
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertEqual(row['correct'], 1)
        self.assertEqual(row['ai_score'], 85)
        self.assertEqual(row['ai_comment'], '要点齐全，表述清晰。')

    # ── 低分算错，掌握度不动、10 分钟后重练 ──────────────────
    def test_grade_low_score_marks_wrong(self):
        q = self._create(self.tok_a)
        self._confirm_rubric(self.tok_a, q['id'])
        a = self._attempt(self.tok_a, q['id'], '不知道。')
        payload = self._grade_payload((25, 15), '只答了不知道，关键步骤都没提到。')
        with self._mock_ai(payload):
            r = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': a['attempt_id']})
            task_id = r.get_json()['data']['task_id']
            done = self._wait_task(self.tok_a, task_id)
        self.assertEqual(done['status'], 'done')
        self.assertEqual(done['result']['score'], 40)
        self.assertFalse(done['result']['correct'])
        self.assertEqual(done['result']['mastery'], 0.0)
        # 错题本应收这道题
        r = self.client.get('/api/questions/wrong-book', headers=self._h(self.tok_a))
        ids = [it['id'] for it in r.get_json()['data']['items']]
        self.assertIn(q['id'], ids)

    # ── 模型输出不是 JSON：任务失败，作答保持未判 ───────────
    def test_grade_bad_ai_json_fails_task(self):
        q = self._create(self.tok_a)
        self._confirm_rubric(self.tok_a, q['id'])
        a = self._attempt(self.tok_a, q['id'], '客户端发 SYN，服务端回 SYN+ACK，客户端发 ACK。')
        with self._mock_ai('这不是 JSON，就是一段闲聊。'):
            r = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': a['attempt_id']})
            task_id = r.get_json()['data']['task_id']
            done = self._wait_task(self.tok_a, task_id)
        self.assertEqual(done['status'], 'failed')
        self.assertIn('对不上评分标准', done['error'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT correct FROM question_attempts WHERE id=%s",
                            (a['attempt_id'],))
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertIsNone(row['correct'])

    # ── 幂等：未判完重复建返回同一任务；判完再建 409 ────────
    def test_grade_idempotent_and_already_graded(self):
        q = self._create(self.tok_a)
        self._confirm_rubric(self.tok_a, q['id'])
        a = self._attempt(self.tok_a, q['id'], '客户端发 SYN，服务端回 SYN+ACK，客户端发 ACK。')
        payload = self._grade_payload((60, 30), '很好。')
        with self._mock_ai(payload):
            r1 = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': a['attempt_id']})
            r2 = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': a['attempt_id']})
            self.assertEqual(r1.get_json()['data']['task_id'],
                             r2.get_json()['data']['task_id'])
            done = self._wait_task(self.tok_a, r1.get_json()['data']['task_id'])
        self.assertEqual(done['status'], 'done')
        r3 = self._grade(self.tok_a, {'kind': 'grade', 'attempt_id': a['attempt_id']})
        self.assertEqual(r3.status_code, 409)
        self.assertEqual(r3.get_json()['error']['code'], 'already_graded')


if __name__ == '__main__':
    unittest.main()
