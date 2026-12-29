# -*- coding: utf-8 -*-
"""ai/tasks 判题 result 带 grading（2026-12-29 build89 后端残留）。

判题任务与同步打分同一两步口径：没已确认评分标准不黑箱给分，
任务 done 且 result.grading.status='rubric_required' 附草稿标准
对象（形状与 rubric_routes._rubric_data 一致）；确认后重新建
判题任务逐点打分，result.grading 带逐点明细 points
[{text,full_score,earned_score,evidence,missing}] 与总分点评，
顶层 points/earned_score/full_score 镜像供前端解析。旧字段
score/comment/correct/mastery/due_at 保留兼容。AI 一律 mock。
"""
import contextlib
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


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', '任务判题')", ('tg-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


class AiTasksGradingResultTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM ai_tasks WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM grading_rubrics WHERE owner_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM question_attempts WHERE user_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM question_mastery WHERE user_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM questions WHERE owner_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _mk_attempt(self):
        r = self.client.post('/api/questions', json={
            'stem': '简述勾股定理并举例', 'qtype': 'essay', 'options': None,
            'answer': '直角三角形两直角边平方和等于斜边平方，如 3-4-5。',
            'score': 10, 'grading_points': ['定理内容', '举例']},
            headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_json())
        q = r.get_json()['data']
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': '两直角边平方和等于斜边平方'},
                             headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_json())
        return q, r.get_json()['data']['attempt_id']

    @contextlib.contextmanager
    def _mock_ai(self, payload_text):
        # 判题执行器与 question_grading 的模型入口都 mock 住，
        # 绝不打真接口（两处名字绑定不同，一并 patch）。
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(payload_text, '')), \
                mock.patch.object(ai_task_routes, '_call_deepseek_text',
                                  return_value=(payload_text, '')):
            yield

    def _grade_task(self, attempt_id):
        r = self.client.post('/api/ai/tasks',
                             json={'kind': 'grade', 'attempt_id': attempt_id},
                             headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()['data']['task_id']

    def _wait_task(self, task_id, timeout=15):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            r = self.client.get('/api/ai/tasks/%s' % task_id,
                                headers=self._h())
            last = r.get_json()['data']
            if last['status'] in ('done', 'failed'):
                return last
            time.sleep(0.2)
        self.fail('任务 %s 未结束，最后状态 %s' % (task_id, last))

    def test_rubric_required_draft_then_graded_points(self):
        q, attempt_id = self._mk_attempt()
        rubric_fake = json.dumps({'points': [
            {'text': '定理内容', 'score': 6, 'criteria': '说清平方和关系'},
            {'text': '举例', 'score': 4, 'criteria': '给出具体边长例子'}]},
            ensure_ascii=False)
        # 第一步：没已确认标准，任务轮询回 rubric_required + 草稿，不给分
        with self._mock_ai(rubric_fake):
            done = self._wait_task(self._grade_task(attempt_id))
        self.assertEqual(done['status'], 'done', done)
        result = done['result']
        # 旧字段兼容保留，未给分时为 null
        self.assertIsNone(result['score'])
        self.assertIsNone(result['comment'])
        self.assertIsNone(result['correct'])
        self.assertEqual(result['mastery'], 0.0)
        grading = result['grading']
        self.assertEqual(grading['status'], 'rubric_required')
        self.assertIn('仅供参考', grading['disclaimer'])
        draft = grading['rubric']
        self.assertEqual(draft['status'], 'draft')
        self.assertEqual(draft['source'], 'ai')
        self.assertEqual(draft['question_id'], q['id'])
        self.assertEqual(draft['total_score'], 10)
        self.assertEqual(
            [(p['text'], p['score']) for p in draft['points']],
            [('定理内容', 6), ('举例', 4)])
        self.assertEqual(draft['points'][0]['criteria'], '说清平方和关系')
        # 作答仍未判分，确认标准后能补打分
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT correct, ai_score FROM question_attempts "
                            "WHERE id=%s", (attempt_id,))
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertIsNone(row['correct'])
        self.assertIsNone(row['ai_score'])

        r = self.client.post('/api/rubrics/%d/confirm' % draft['id'],
                             json={}, headers=self._h())
        self.assertEqual(r.get_json()['data']['status'], 'confirmed')

        # 第二步：确认后重新建判题任务，逐点明细进 result
        grade_fake = json.dumps({
            'points': [
                {'text': '定理内容', 'earned_score': 5,
                 'evidence': '两直角边平方和等于斜边平方', 'missing': '表述略简'},
                {'text': '举例', 'earned_score': 0,
                 'evidence': '', 'missing': '没有给出具体边长例子'}],
            'comment': '定理答对，缺例子。'}, ensure_ascii=False)
        with self._mock_ai(grade_fake):
            task_id = self._grade_task(attempt_id)
            done = self._wait_task(task_id)
        self.assertEqual(done['status'], 'done', done)
        result = done['result']
        self.assertEqual(result['score'], 50)
        self.assertEqual(result['comment'], '定理答对，缺例子。')
        self.assertFalse(result['correct'])
        self.assertIsInstance(result['due_at'], int)
        grading = result['grading']
        self.assertEqual(grading['status'], 'graded')
        self.assertEqual(grading['earned_score'], 5)
        self.assertEqual(grading['full_score'], 10)
        self.assertEqual(grading['comment'], '定理答对，缺例子。')
        self.assertEqual(grading['rubric_id'], draft['id'])
        self.assertIn('仅供参考', grading['disclaimer'])
        pts = grading['points']
        self.assertEqual(pts[0], {
            'text': '定理内容', 'full_score': 6, 'earned_score': 5,
            'evidence': '两直角边平方和等于斜边平方', 'missing': '表述略简'})
        self.assertEqual(pts[1]['full_score'], 4)
        self.assertEqual(pts[1]['earned_score'], 0)
        self.assertIn('例子', pts[1]['missing'])
        # 顶层镜像（前端 zyParseGradeResult 读 result.points）
        self.assertEqual(result['points'], pts)
        self.assertEqual(result['earned_score'], 5)
        self.assertEqual(result['full_score'], 10)
        # 再轮询一次仍带明细（落盘了，不是只回一次）
        r = self.client.get('/api/ai/tasks/%s' % task_id, headers=self._h())
        again = r.get_json()['data']['result']
        self.assertEqual(again['grading']['points'], pts)
        self.assertEqual(again['score'], 50)

    def test_confirmed_rubric_grades_directly_with_points(self):
        q, attempt_id = self._mk_attempt()
        r = self.client.post('/api/questions/%d/rubric' % q['id'], json={
            'points': [{'text': '定理内容', 'score': 6},
                       {'text': '举例', 'score': 4}]}, headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_json())
        grade_fake = json.dumps({
            'points': [
                {'text': '定理内容', 'earned_score': 6,
                 'evidence': '两直角边平方和等于斜边平方', 'missing': ''},
                {'text': '举例', 'earned_score': 2,
                 'evidence': '', 'missing': '例子不完整'}],
            'comment': '基本答对。'}, ensure_ascii=False)
        with self._mock_ai(grade_fake):
            done = self._wait_task(self._grade_task(attempt_id))
        self.assertEqual(done['status'], 'done', done)
        result = done['result']
        self.assertEqual(result['score'], 80)
        self.assertTrue(result['correct'])
        self.assertEqual(result['mastery'], 0.34)
        self.assertEqual(result['grading']['status'], 'graded')
        self.assertEqual(result['grading']['earned_score'], 8)
        self.assertEqual(len(result['points']), 2)

    def test_legacy_graded_attempt_result_still_parses(self):
        # 改版前黑箱判完的作答没有逐点明细：result 旧字段照回，
        # grading 标 graded 且 points 为空，不编明细。
        _q, attempt_id = self._mk_attempt()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE question_attempts SET correct=1, "
                            "ai_score=85, ai_comment='要点齐全。' WHERE id=%s",
                            (attempt_id,))
                cur.execute("INSERT INTO ai_tasks (user_id, kind, input_ref, "
                            "status, result_ref, created_at, finished_at) "
                            "VALUES (%s, 'grade', %s, 'done', %s, NOW(), NOW())",
                            (self.uid,
                             json.dumps({'attempt_id': attempt_id,
                                         'question_id': _q['id']}),
                             'attempt:%d' % attempt_id))
                task_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/ai/tasks/t_%d' % task_id, headers=self._h())
        result = r.get_json()['data']['result']
        self.assertEqual(result['score'], 85)
        self.assertEqual(result['comment'], '要点齐全。')
        self.assertTrue(result['correct'])
        self.assertEqual(result['grading']['status'], 'graded')
        self.assertEqual(result['points'], [])


class GradeWithRubricCommentTest(unittest.TestCase):
    def test_empty_comment_gets_fallback(self):
        from routes.question_grading import grade_with_rubric
        fake = json.dumps({'points': [
            {'text': '要点', 'earned_score': 3, 'evidence': '答了',
             'missing': ''}], 'comment': ''}, ensure_ascii=False)
        result, err = grade_with_rubric(
            {'qtype': 'essay', 'stem': '题', 'answer': '参考'},
            '答了', [{'text': '要点', 'score': 5}],
            call_fn=lambda *a, **k: (fake, ''))
        self.assertEqual(err, '')
        self.assertTrue(result['comment'].strip())


if __name__ == '__main__':
    unittest.main()
