# -*- coding: utf-8 -*-
"""网页学习六走 B（后端）：重复记账/竞态/越权/参数校验真 bug。
并发用例每线程独立 test_client；数据自建自清，只连本地开发库。"""
import json
import os
import secrets
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes.question_grading import (  # noqa: E402
    _norm_points, grade_subjective, grade_with_rubric)
from routes import exam_paper_routes, flashcard_routes, plans_routes  # noqa: E402
from unittest import mock  # noqa: E402


def _concurrent(fn, n=4):
    barrier = threading.Barrier(n)
    out = [None] * n

    def run(i):
        barrier.wait(timeout=10)
        try:
            out[i] = fn(i, app.test_client())
        except Exception as e:  # noqa: BLE001
            out[i] = ('EXC', repr(e))
    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return out


class LearnAi6bTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for name in ('a', 'b'):
                    cur.execute(
                        "INSERT INTO users (username,password_hash,nickname) "
                        "VALUES (%s,'x',%s)",
                        ('l6b-%s-%s' % (name, cls.suffix), '六走' + name))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token,user_id,expires_at) "
                        "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
            conn.commit()
        finally:
            conn.close()
        cls.uid, cls.tok = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']

    @classmethod
    def tearDownClass(cls):
        uids = [u for u, _ in cls.users.values()]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in uids:
                    cur.execute("DELETE a FROM question_attempts a "
                                "WHERE a.user_id=%s", (uid,))
                    cur.execute("DELETE FROM exam_sessions WHERE user_id=%s",
                                (uid,))
                    cur.execute("DELETE i FROM exam_paper_items i JOIN "
                                "exam_papers p ON p.id=i.paper_id "
                                "WHERE p.owner_id=%s", (uid,))
                    for sql in (
                            "DELETE FROM exam_papers WHERE owner_id=%s",
                            "DELETE FROM question_mastery WHERE user_id=%s",
                            "DELETE FROM flashcards WHERE user_id=%s",
                            "DELETE FROM questions WHERE owner_id=%s",
                            "DELETE FROM focus_sessions WHERE user_id=%s",
                            "DELETE FROM focus_categories WHERE user_id=%s",
                            "DELETE pd FROM plan_docs pd JOIN plans p "
                            "ON p.id=pd.plan_id WHERE p.user_id=%s",
                            "DELETE FROM plans WHERE user_id=%s",
                            "DELETE FROM reading_progress WHERE user_id=%s",
                            "DELETE FROM point_logs WHERE user_id=%s",
                            "DELETE FROM achievement_rewards WHERE user_id=%s",
                            "DELETE FROM pet_feed_log WHERE user_id=%s",
                            "DELETE FROM pet_state WHERE user_id=%s",
                            "DELETE FROM resources WHERE user_id=%s",
                            "DELETE FROM docs WHERE user_id=%s",
                            "DELETE FROM tokens WHERE user_id=%s",
                            "DELETE FROM users WHERE id=%s"):
                        try:
                            cur.execute(sql, (uid,))
                        except Exception:
                            conn.rollback()
            conn.commit()
        finally:
            conn.close()

    def h(self, tok=None):
        return {'Authorization': 'Bearer ' + (tok or self.tok)}

    def _q(self, stem='六走题干？'):
        r = self.client.post('/api/questions', headers=self.h(), json={
            'stem': stem, 'qtype': 'single',
            'options': [{'key': 'A', 'text': '甲'}, {'key': 'B', 'text': '乙'}],
            'answer': 'A'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']['id']

    def _sql(self, sql, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                rows = cur.fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    # ① 作答重试/连点不双记：同 client_request_id 只落一次、掌握度只涨一档
    def test_attempt_idempotent_and_concurrent_mastery(self):
        qid = self._q()
        body = {'given_answer': 'A', 'client_request_id': 'l6b-att-1'}
        rs = _concurrent(lambda i, c: c.post(
            '/api/questions/%d/attempts' % qid, headers=self.h(), json=body))
        self.assertEqual([r.status_code for r in rs], [200] * 4,
                         [r.get_data(as_text=True) for r in rs])
        ids = {r.get_json()['data']['attempt_id'] for r in rs}
        self.assertEqual(len(ids), 1, ids)
        rows = self._sql("SELECT mastery FROM question_mastery "
                         "WHERE user_id=%s AND question_id=%s",
                         (self.uid, qid))
        self.assertAlmostEqual(float(rows[0]['mastery']), 0.34, places=4)
        # 同键用在另一道题上明说冲突，不串题
        qid2 = self._q('六走另一题？')
        r = self.client.post('/api/questions/%d/attempts' % qid2,
                             headers=self.h(), json=body)
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        # 不同键并发两答：两次都算，掌握度涨两档不丢更新
        qid3 = self._q('六走并发题？')
        rs = _concurrent(lambda i, c: c.post(
            '/api/questions/%d/attempts' % qid3, headers=self.h(),
            json={'given_answer': 'A',
                  'client_request_id': 'l6b-att-x%d' % i}), n=2)
        self.assertEqual([r.status_code for r in rs], [200, 200])
        rows = self._sql("SELECT mastery FROM question_mastery "
                         "WHERE user_id=%s AND question_id=%s",
                         (self.uid, qid3))
        self.assertAlmostEqual(float(rows[0]['mastery']), 0.68, places=4)

    # ② 交卷建场次并发同键：回同一场，不 500、不建第二场
    def test_exam_session_create_concurrent_same_key(self):
        qid = self._q('六走建场题？')
        r = self.client.post('/api/questions/%d/attempts' % qid,
                             headers=self.h(), json={'given_answer': 'B'})
        aid = r.get_json()['data']['attempt_id']
        body = {'attempt_ids': [aid], 'total_count': 1, 'duration_sec': 60,
                'client_request_id': 'l6b-sess-1'}
        rs = _concurrent(lambda i, c: c.post(
            '/api/questions/exam-sessions', headers=self.h(), json=body))
        self.assertTrue(all(r.status_code in (200, 201) for r in rs),
                        [r.get_data(as_text=True) for r in rs])
        sids = {r.get_json()['data']['session_id'] for r in rs}
        self.assertEqual(len(sids), 1, sids)
        # 并发提交撞唯一键：另一事务先占键未提交，本请求插入被挡，
        # 对方提交后应回那一场而不是 500
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO exam_sessions (user_id,total_count,"
                            "duration_sec,client_request_id,created_at) "
                            "VALUES (%s,1,10,'l6b-sess-race',NOW())",
                            (self.uid,))
                held_id = cur.lastrowid
            result = {}

            def submit():
                result['r'] = app.test_client().post(
                    '/api/questions/exam-sessions', headers=self.h(),
                    json={'attempt_ids': [], 'total_count': 1,
                          'duration_sec': 10,
                          'client_request_id': 'l6b-sess-race'})
            t = threading.Thread(target=submit)
            t.start()
            t.join(timeout=2)
            conn.commit()
            t.join(timeout=30)
        finally:
            conn.close()
        r = result['r']
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data']['session_id'], held_id)

    # ③ 闪卡打分并发同键只推进一次
    def test_flashcard_grade_concurrent_same_key(self):
        r = self.client.post('/api/flashcards', headers=self.h(),
                             json={'front': '六走卡面', 'back': '答案'})
        cid = r.get_json()['data']['id']
        body = {'grade': 'good', 'client_request_id': 'l6b-fc-1'}
        rs = _concurrent(lambda i, c: c.post(
            '/api/flashcards/%d/grade' % cid, headers=self.h(), json=body))
        self.assertEqual([r.status_code for r in rs], [200] * 4,
                         [r.get_data(as_text=True) for r in rs])
        rows = self._sql("SELECT reps FROM flashcards WHERE id=%s", (cid,))
        self.assertEqual(rows[0]['reps'], 1)
        # 不同键并发两打：两次都算，reps 涨 2 不丢更新
        orig = flashcard_routes.get_conn
        barrier = threading.Barrier(2)

        def slow_conn():
            conn = orig()
            barrier.wait(timeout=10)
            return conn
        with mock.patch.object(flashcard_routes, 'get_conn', slow_conn):
            rs = _concurrent(lambda i, c: c.post(
                '/api/flashcards/%d/grade' % cid, headers=self.h(),
                json={'grade': 'good',
                      'client_request_id': 'l6b-fc-y%d' % i}), n=2)
        self.assertEqual([r.status_code for r in rs], [200, 200],
                         [r.get_data(as_text=True) for r in rs])
        rows = self._sql("SELECT reps FROM flashcards WHERE id=%s", (cid,))
        self.assertEqual(rows[0]['reps'], 3, rows)

    # ④ 错题转卡并发：都回同一张卡不 500；建卡带同一题也不 500
    def test_from_question_concurrent_and_create_dup(self):
        qid = self._q('六走转卡题？')
        rs = _concurrent(lambda i, c: c.post(
            '/api/flashcards/from-question', headers=self.h(),
            json={'question_id': qid}))
        self.assertEqual([r.status_code for r in rs], [200] * 4,
                         [r.get_data(as_text=True) for r in rs])
        cids = {r.get_json()['data']['card']['id'] for r in rs}
        self.assertEqual(len(cids), 1, cids)
        r = self.client.post('/api/flashcards', headers=self.h(), json={
            'front': '重复建卡', 'back': 'x', 'source': 'wrong',
            'source_question_id': qid})
        self.assertNotEqual(r.status_code, 500, r.get_data(as_text=True))
        rows = self._sql("SELECT COUNT(*) AS c FROM flashcards "
                         "WHERE user_id=%s AND source_question_id=%s",
                         (self.uid, qid))
        self.assertEqual(rows[0]['c'], 1)

    # ⑤ 整卷确认并发（连点）：题只进库一份，不留孤儿重复题
    def test_exam_confirm_concurrent_no_duplicate_questions(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO exam_papers (owner_id,title,status) "
                            "VALUES (%s,'六走卷','draft')", (self.uid,))
                paper_id = cur.lastrowid
                for no in (1, 2):
                    draft = {'stem': '六走卷题%d？' % no, 'qtype': 'single',
                             'options': [{'key': 'A', 'text': '甲'},
                                         {'key': 'B', 'text': '乙'}],
                             'answer': 'A', 'score': 5}
                    cur.execute(
                        "INSERT INTO exam_paper_items (paper_id,item_order,"
                        "item_no,draft,confidence,warnings) "
                        "VALUES (%s,%s,%s,%s,1,'[]')",
                        (paper_id, no, no, json.dumps(draft,
                                                      ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()
        orig_fetch = exam_paper_routes._fetch_items
        barrier = threading.Barrier(4)

        def slow_fetch(cur, pid):
            rows = orig_fetch(cur, pid)
            try:
                barrier.wait(timeout=2)
            except threading.BrokenBarrierError:
                pass
            return rows
        with mock.patch.object(exam_paper_routes, '_fetch_items',
                               slow_fetch):
            rs = _concurrent(lambda i, c: c.post(
                '/api/exam-papers/%d/confirm' % paper_id, headers=self.h(),
                json={}))
        self.assertEqual([r.status_code for r in rs], [200] * 4,
                         [r.get_data(as_text=True) for r in rs])
        rows = self._sql("SELECT COUNT(*) AS c FROM questions "
                         "WHERE owner_id=%s AND source_type='exam' "
                         "AND source_id=%s", (self.uid, paper_id))
        self.assertEqual(rows[0]['c'], 2, rows)

    # ⑥ 专注 finish 并发：计划分钟与赚币只记一次
    def test_focus_finish_concurrent_once(self):
        r = self.client.post('/api/plans', headers=self.h(), json={
            'title': '六走计划', 'target_type': 'minutes',
            'target_value': 1000})
        plan_id = r.get_json()['plan']['id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO focus_sessions (user_id,plan_id,"
                    "duration_min,started_at) VALUES (%s,%s,30,"
                    "NOW()-INTERVAL 30 MINUTE)", (self.uid, plan_id))
                sid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        orig_feed = plans_routes.feed_pet
        barrier = threading.Barrier(2)

        def slow_feed(*a, **k):
            try:
                barrier.wait(timeout=3)
            except threading.BrokenBarrierError:
                pass
            return orig_feed(*a, **k)
        with mock.patch.object(plans_routes, 'feed_pet', slow_feed):
            rs = _concurrent(lambda i, c: c.post(
                '/api/focus/finish', headers=self.h(),
                json={'session_id': sid, 'status': 'done'}), n=2)
        self.assertEqual([r.status_code for r in rs], [200] * 2,
                         [r.get_data(as_text=True) for r in rs])
        rows = self._sql("SELECT current_value FROM plans WHERE id=%s",
                         (plan_id,))
        self.assertEqual(rows[0]['current_value'], 30, rows)
        rows = self._sql("SELECT COUNT(*) AS c FROM point_logs "
                         "WHERE user_id=%s AND reason='focus_done'",
                         (self.uid,))
        self.assertEqual(rows[0]['c'], 1, rows)

    # ⑦ 专注 start 并发：只留一场进行中，不双开双记
    def test_focus_start_concurrent_one_running(self):
        orig_conn = plans_routes.get_conn
        barrier = threading.Barrier(4)

        def slow_conn():
            conn = orig_conn()
            barrier.wait(timeout=10)
            return conn
        with mock.patch.object(plans_routes, 'get_conn', slow_conn):
            rs = _concurrent(lambda i, c: c.post(
                '/api/focus/start', headers=self.h(),
                json={'duration_min': 25}))
        self.assertEqual([r.status_code for r in rs], [200] * 4,
                         [r.get_data(as_text=True) for r in rs])
        rows = self._sql("SELECT COUNT(*) AS c FROM focus_sessions "
                         "WHERE user_id=%s AND ended_at IS NULL", (self.uid,))
        self.assertEqual(rows[0]['c'], 1, rows)
        self._sql("UPDATE focus_sessions SET ended_at=NOW(),"
                  "status='interrupted' WHERE user_id=%s AND ended_at IS NULL",
                  (self.uid,))

    # ⑧ 专注分类并发首读种预置/同名新建不 500、不重复
    def test_focus_categories_concurrent(self):
        orig_conn = plans_routes.get_conn
        barrier = threading.Barrier(4)

        def slow_conn():
            conn = orig_conn()
            barrier.wait(timeout=10)
            return conn
        with mock.patch.object(plans_routes, 'get_conn', slow_conn):
            rs = _concurrent(lambda i, c: c.get(
                '/api/focus/categories', headers=self.h(self.tok_b)))
        self.assertEqual([r.status_code for r in rs], [200] * 4,
                         [r.get_data(as_text=True) for r in rs])
        rows = self._sql("SELECT COUNT(*) AS c FROM focus_categories "
                         "WHERE user_id=%s", (self.uid_b,))
        self.assertEqual(rows[0]['c'], 5, rows)
        rs = _concurrent(lambda i, c: c.post(
            '/api/focus/categories', headers=self.h(),
            json={'name': '六走分类'}), n=2)
        self.assertTrue(all(r.status_code in (200, 400) for r in rs),
                        [r.get_data(as_text=True) for r in rs])
        rows = self._sql("SELECT COUNT(*) AS c FROM focus_categories "
                         "WHERE user_id=%s AND name='六走分类'", (self.uid,))
        self.assertEqual(rows[0]['c'], 1, rows)

    # ⑨ 掌握度地图不漏他人私密笔记标题（伪造 source_id）
    def test_mastery_summary_no_foreign_title(self):
        title = '六走私密标题' + self.suffix
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,"
                    "user_id,visibility) VALUES ('note',%s,%s,%s,'正文',%s,"
                    "'private')",
                    (title, 'l6b-' + self.suffix, secrets.token_hex(8),
                     self.uid_b))
                doc_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO resources (id,user_id,kind,type,slug,"
                    "content,title,visibility) VALUES (%s,%s,'note','note',"
                    "%s,'正文',%s,'private')",
                    (doc_id, self.uid_b, 'l6b-r-' + self.suffix, title))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/questions', headers=self.h(), json={
            'stem': '伪造来源题？', 'qtype': 'judge', 'answer': True,
            'source_type': 'note', 'source_id': doc_id})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        r = self.client.get('/api/questions/mastery-summary',
                            headers=self.h())
        self.assertEqual(r.status_code, 200)
        data = r.get_json()['data']
        titles = [g['title'] for g in data['groups']] + \
            [g['source_note_title'] for g in data['knowledge_groups']]
        self.assertNotIn(title, titles, titles)

    # ⑩ 判分：AI 回 NaN/Infinity 不许变满分；编造 evidence 不展示
    def test_grading_nonfinite_and_fake_evidence(self):
        q = {'qtype': 'essay', 'stem': '题', 'answer': '答', 'score': 100}
        for bad in ('NaN', 'Infinity', '-Infinity'):
            res, err = grade_subjective(
                q, '我的作答',
                call_fn=lambda *a, **k: (
                    '{"score": %s, "comment": "x"}' % bad, ''))
            self.assertIsNone(res, (bad, res))
            self.assertTrue(err)
        self.assertIsNone(_norm_points(
            [{'text': '要点', 'score': float('nan')}], 100))
        self.assertIsNone(_norm_points(
            [{'text': '要点', 'score': float('inf')}], 100))
        rubric = [{'text': '要点一', 'score': 100, 'criteria': None}]
        res, err = grade_with_rubric(
            q, '学生只写了这一句', rubric,
            call_fn=lambda *a, **k: (json.dumps({
                'points': [{'text': '要点一', 'earned_score': float('nan'),
                            'evidence': '编的原句', 'missing': ''}],
                'comment': 'x'}), ''))
        self.assertIsNone(res, res)
        res, err = grade_with_rubric(
            q, '学生只写了这一句', rubric,
            call_fn=lambda *a, **k: (json.dumps({
                'points': [{'text': '要点一', 'earned_score': 50,
                            'evidence': '编的原句不在作答里',
                            'missing': ''}],
                'comment': 'x'}, ensure_ascii=False), ''))
        self.assertIsNotNone(res, err)
        self.assertEqual(res['points'][0]['evidence'], '')

    # ⑪ 成就领取档位不截断：1.9 / true 不许当 1 档领币
    def test_achievement_claim_tier_not_truncated(self):
        self._sql("INSERT IGNORE INTO achievement_rewards "
                  "(user_id,achievement_key,tier,coins,status) "
                  "VALUES (%s,'streak',1,50,'pending')", (self.uid,))
        for bad_tier in (1.9, True, '1x'):
            r = self.client.post('/api/achievements/claim',
                                 headers=self.h(),
                                 json={'key': 'streak', 'tier': bad_tier})
            self.assertEqual(r.status_code, 400,
                             (bad_tier, r.get_data(as_text=True)))
        rows = self._sql("SELECT status FROM achievement_rewards "
                         "WHERE user_id=%s AND achievement_key='streak' "
                         "AND tier=1", (self.uid,))
        self.assertEqual(rows[0]['status'], 'pending', rows)

    # ⑫ 参数校验：超大/小数不截断成合法值、不 500；游客 401
    def test_param_validation_and_guest(self):
        r = self.client.post('/api/plans', headers=self.h(), json={
            'title': '超大目标', 'target_type': 'minutes',
            'target_value': 10 ** 30})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.post('/api/plans', headers=self.h(), json={
            'title': '小数目标', 'target_type': 'minutes',
            'target_value': 1.9})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.post('/api/focus/start', headers=self.h(),
                             json={'duration_min': 25.9})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        for method, path in (('get', '/api/questions'),
                             ('get', '/api/flashcards/due'),
                             ('get', '/api/exam-papers'),
                             ('get', '/api/plans'),
                             ('get', '/api/achievements'),
                             ('post', '/api/focus/finish')):
            r = getattr(self.client, method)(path, json={})
            self.assertEqual(r.status_code, 401, (path, r.status_code))
        # 选项 key 重复答案歧义、超长题干不许 500
        r = self.client.post('/api/questions', headers=self.h(), json={
            'stem': '重复key？', 'qtype': 'single',
            'options': [{'key': 'A', 'text': '甲'}, {'key': 'A', 'text': '乙'}],
            'answer': 'A'})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.post('/api/questions', headers=self.h(), json={
            'stem': '长' * 30000, 'qtype': 'judge', 'answer': True})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
