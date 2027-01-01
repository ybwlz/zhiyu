# -*- coding: utf-8 -*-
"""网页学习遗留四（2027-01-01）：
①整卷交卷带 client_request_id 幂等：超时重试不建第二场、掌握度不重复涨；
  交卷建场次（exam-sessions）同理；同键异卷明说冲突。
②我的题目按题干搜索（?q=，% 不当通配符）。
③闪卡/复习打分带 client_request_id 幂等：重试不重复推进排程；
  同键异档明说冲突。
④继续阅读按最近阅读时间（reading_progress.updated_at）排，
  不是按加入阅览室的时间。
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class LearnLegacy4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        s = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x','遗留四')", ('l4-' + s,))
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
                cur.execute("DELETE a FROM question_attempts a JOIN exam_sessions s "
                            "ON a.exam_session_id=s.id WHERE s.user_id=%s", (cls.uid,))
                cur.execute("DELETE i FROM exam_paper_items i JOIN exam_papers p "
                            "ON i.paper_id=p.id WHERE p.owner_id=%s", (cls.uid,))
                for t, col in (("exam_sessions", "user_id"),
                               ("exam_papers", "owner_id"),
                               ("question_attempts", "user_id"),
                               ("question_mastery", "user_id"),
                               ("questions", "owner_id"),
                               ("flashcards", "user_id"),
                               ("review_log", "user_id"),
                               ("review_schedule", "user_id"),
                               ("reading_list", "user_id"),
                               ("reading_progress", "user_id"),
                               ("docs", "user_id"),
                               ("tokens", "user_id"), ("users", "id")):
                    try:
                        cur.execute(f"DELETE FROM {t} WHERE {col}=%s", (cls.uid,))
                    except Exception:
                        pass
            conn.commit()
        finally:
            conn.close()

    def h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def mk_single(self, stem):
        r = self.client.post('/api/questions', headers=self.h(), json={
            'stem': stem, 'qtype': 'single', 'answer': 'A',
            'options': [{'key': 'A', 'text': '甲'}, {'key': 'B', 'text': '乙'}]})
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()['data']['id']

    def mk_paper(self, qids):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO exam_papers (owner_id,title,status) "
                            "VALUES (%s,'遗留四卷','confirmed')", (self.uid,))
                pid = cur.lastrowid
                item_ids = []
                for i, qid in enumerate(qids):
                    cur.execute("INSERT INTO exam_paper_items "
                                "(paper_id,item_order,item_no,confirmed,question_id) "
                                "VALUES (%s,%s,%s,1,%s)", (pid, i, i + 1, qid))
                    item_ids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()
        return pid, item_ids

    def scalar(self, sql, vals):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, vals)
                row = cur.fetchone() or {}
                return list(row.values())[0]
        finally:
            conn.close()

    # ① 整卷交卷幂等
    def test_exam_paper_attempt_idempotent(self):
        qid = self.mk_single('遗留四整卷题')
        pid, items = self.mk_paper([qid])
        body = {'duration_sec': 30, 'client_request_id': 'l4-exam-1',
                'answers': [{'item_id': items[0], 'given_answer': 'A'}]}
        r1 = self.client.post(f'/api/exam-papers/{pid}/attempts',
                              headers=self.h(), json=body)
        self.assertEqual(r1.status_code, 201, r1.get_json())
        d1 = r1.get_json()['data']
        # 超时重试：同一幂等键原样重发
        r2 = self.client.post(f'/api/exam-papers/{pid}/attempts',
                              headers=self.h(), json=body)
        self.assertIn(r2.status_code, (200, 201), r2.get_json())
        d2 = r2.get_json()['data']
        self.assertEqual(d2['session_id'], d1['session_id'],
                         '重试应回原场次，不建第二场')
        self.assertEqual(d2['score'], d1['score'])
        self.assertEqual(len(d2['items']), len(d1['items']))
        n = self.scalar("SELECT COUNT(*) FROM exam_sessions "
                        "WHERE user_id=%s AND paper_id=%s", (self.uid, pid))
        self.assertEqual(n, 1, '只许一场')
        n = self.scalar("SELECT COUNT(*) FROM question_attempts "
                        "WHERE user_id=%s AND question_id=%s", (self.uid, qid))
        self.assertEqual(n, 1, '作答只落一次')
        m = self.scalar("SELECT mastery FROM question_mastery "
                        "WHERE user_id=%s AND question_id=%s", (self.uid, qid))
        # 答对一次的掌握度步长见 MASTERY_STEP；重复交卷不许涨两步
        from routes.question_routes import MASTERY_STEP
        self.assertAlmostEqual(float(m), MASTERY_STEP, places=4)

    def test_exam_paper_attempt_key_conflict_other_paper(self):
        qid = self.mk_single('遗留四冲突题')
        pid1, items1 = self.mk_paper([qid])
        pid2, items2 = self.mk_paper([qid])
        body = {'duration_sec': 10, 'client_request_id': 'l4-exam-conflict',
                'answers': [{'item_id': items1[0], 'given_answer': 'A'}]}
        r = self.client.post(f'/api/exam-papers/{pid1}/attempts',
                             headers=self.h(), json=body)
        self.assertEqual(r.status_code, 201, r.get_json())
        body2 = {'duration_sec': 10, 'client_request_id': 'l4-exam-conflict',
                 'answers': [{'item_id': items2[0], 'given_answer': 'A'}]}
        r = self.client.post(f'/api/exam-papers/{pid2}/attempts',
                             headers=self.h(), json=body2)
        self.assertEqual(r.status_code, 409, r.get_json())

    def test_exam_session_create_idempotent(self):
        qid = self.mk_single('遗留四建场题')
        r = self.client.post(f'/api/questions/{qid}/attempts',
                             headers=self.h(), json={'given_answer': 'A'})
        self.assertEqual(r.status_code, 200, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT MAX(id) AS id FROM question_attempts "
                            "WHERE user_id=%s AND question_id=%s",
                            (self.uid, qid))
                aid = cur.fetchone()['id']
        finally:
            conn.close()
        body = {'attempt_ids': [aid], 'total_count': 1, 'duration_sec': 5,
                'client_request_id': 'l4-session-1'}
        r1 = self.client.post('/api/questions/exam-sessions',
                              headers=self.h(), json=body)
        self.assertEqual(r1.status_code, 201, r1.get_json())
        r2 = self.client.post('/api/questions/exam-sessions',
                              headers=self.h(), json=body)
        self.assertIn(r2.status_code, (200, 201), r2.get_json())
        self.assertEqual(r2.get_json()['data']['session_id'],
                         r1.get_json()['data']['session_id'])

    # ② 我的题目题干搜索
    def test_questions_search_by_stem(self):
        self.mk_single('遗留四搜索目标题干甲')
        self.mk_single('完全无关的另一道题')
        self.mk_single('含百分号%字面的题')
        r = self.client.get('/api/questions', headers=self.h(),
                            query_string={'q': '搜索目标'})
        self.assertEqual(r.status_code, 200, r.get_json())
        stems = [i['stem'] for i in r.get_json()['data']['items']]
        self.assertEqual(stems, ['遗留四搜索目标题干甲'])
        self.assertEqual(r.get_json()['data']['total'], 1)
        # % 是字面量不是通配符：搜 % 只命中含 % 的那道
        r = self.client.get('/api/questions', headers=self.h(),
                            query_string={'q': '%'})
        stems = [i['stem'] for i in r.get_json()['data']['items']]
        self.assertEqual(stems, ['含百分号%字面的题'])

    # ③ 闪卡打分幂等
    def test_flashcard_grade_idempotent(self):
        r = self.client.post('/api/flashcards', headers=self.h(), json={
            'front': '遗留四闪卡正面', 'back': '背面'})
        self.assertIn(r.status_code, (200, 201), r.get_json())
        cid = (r.get_json().get('data') or r.get_json())['id']
        body = {'grade': 'good', 'client_request_id': 'l4-card-1'}
        r1 = self.client.post(f'/api/flashcards/{cid}/grade',
                              headers=self.h(), json=body)
        self.assertEqual(r1.status_code, 200, r1.get_json())
        reps1 = (r1.get_json().get('data') or r1.get_json())['reps']
        r2 = self.client.post(f'/api/flashcards/{cid}/grade',
                              headers=self.h(), json=body)
        self.assertEqual(r2.status_code, 200, r2.get_json())
        reps2 = (r2.get_json().get('data') or r2.get_json())['reps']
        self.assertEqual(reps2, reps1, '重试不许再推进一档')
        # 同键换档 = 冲突，明说
        r3 = self.client.post(f'/api/flashcards/{cid}/grade',
                              headers=self.h(),
                              json={'grade': 'forgot',
                                    'client_request_id': 'l4-card-1'})
        self.assertEqual(r3.status_code, 409, r3.get_json())
        # 新键照常打分
        r4 = self.client.post(f'/api/flashcards/{cid}/grade',
                              headers=self.h(),
                              json={'grade': 'good',
                                    'client_request_id': 'l4-card-2'})
        self.assertEqual(r4.status_code, 200, r4.get_json())
        self.assertEqual((r4.get_json().get('data') or r4.get_json())['reps'],
                         reps1 + 1)

    # ③ 复习打分幂等
    def test_review_grade_idempotent(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO docs (type,slug,user_id,title,content,visibility) "
                            "VALUES ('note',%s,%s,'遗留四复习篇','正文','private')",
                            ('l4-review-' + secrets.token_hex(3), self.uid))
                did = cur.lastrowid
                cur.execute("INSERT INTO review_schedule "
                            "(user_id,doc_id,next_review_at,interval_days,ease,reps,lapses,origin) "
                            "VALUES (%s,%s,NOW(),1,2.5,0,0,'manual')",
                            (self.uid, did))
            conn.commit()
        finally:
            conn.close()
        body = {'grade': 'good', 'client_request_id': 'l4-review-1'}
        r1 = self.client.post(f'/api/review/{did}/grade',
                              headers=self.h(), json=body)
        self.assertEqual(r1.status_code, 200, r1.get_json())
        r2 = self.client.post(f'/api/review/{did}/grade',
                              headers=self.h(), json=body)
        self.assertEqual(r2.status_code, 200, r2.get_json())
        reps = self.scalar("SELECT reps FROM review_schedule "
                           "WHERE user_id=%s AND doc_id=%s", (self.uid, did))
        self.assertEqual(reps, 1, '重试不许再推进一档')
        n = self.scalar("SELECT COUNT(*) FROM review_log "
                        "WHERE user_id=%s AND doc_id=%s", (self.uid, did))
        self.assertEqual(n, 1, '复习日志只记一次')
        r3 = self.client.post(f'/api/review/{did}/grade',
                              headers=self.h(),
                              json={'grade': 'forgot',
                                    'client_request_id': 'l4-review-1'})
        self.assertEqual(r3.status_code, 409, r3.get_json())

    # ④ 继续阅读按最近阅读排
    def test_reading_list_order_by_last_read(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ids = {}
                for name in ('先加入后读的', '后加入没读的'):
                    cur.execute("INSERT INTO docs (type,slug,user_id,title,content,visibility) "
                                "VALUES ('note',%s,%s,%s,'正文','private')",
                                ('l4-read-' + secrets.token_hex(3),
                                 self.uid, '遗留四' + name))
                    ids[name] = cur.lastrowid
                # 先加入的那篇加入时间早、但刚刚读过；后加入的没读过
                cur.execute("INSERT INTO reading_list (user_id,doc_id,source,created_at) "
                            "VALUES (%s,%s,'square',NOW()-INTERVAL 10 DAY)",
                            (self.uid, ids['先加入后读的']))
                cur.execute("INSERT INTO reading_list (user_id,doc_id,source,created_at) "
                            "VALUES (%s,%s,'square',NOW()-INTERVAL 1 DAY)",
                            (self.uid, ids['后加入没读的']))
                cur.execute("INSERT INTO reading_progress "
                            "(user_id,doc_id,pct,finished,updated_at) "
                            "VALUES (%s,%s,50,0,NOW())",
                            (self.uid, ids['先加入后读的']))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/reading-list', headers=self.h())
        self.assertEqual(r.status_code, 200, r.get_json())
        titles = [x['title'] for x in r.get_json()
                  if str(x.get('title', '')).startswith('遗留四')]
        self.assertEqual(titles[0], '遗留四先加入后读的',
                         '继续阅读第一篇应是最近读过的，不是最近加入的')


if __name__ == '__main__':
    unittest.main()
