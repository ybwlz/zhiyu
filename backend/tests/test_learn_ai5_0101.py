# -*- coding: utf-8 -*-
"""网页学习/AI 五走（2027-01-01）：
①整卷主观题无分值时总分按 1 分计、评分标准按 100 分打分，
  得分不许超过总分（交卷与补打分两条路）。
②错题本不被未判分的最新作答顶掉消失。
③考试记录列表带整卷得分/总分。
④开考题数只算已确认题，未确认数明说。
⑤AI 开场建议卡带英文 action/prompt（英文界面不漏中文标签）。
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

GRADE_FAKE = json.dumps({
    'points': [{'text': '要点', 'earned_score': 80,
                'evidence': '答了', 'missing': ''}],
    'comment': '不错。'}, ensure_ascii=False)


class LearnAi5Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        s = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x','五走')", ('l5-' + s,))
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
                for t, col in (("exam_sessions", "user_id"),
                               ("exam_paper_items", None),
                               ("exam_papers", "owner_id"),
                               ("grading_rubrics", "owner_id"),
                               ("question_attempts", "user_id"),
                               ("question_mastery", "user_id"),
                               ("questions", "owner_id"),
                               ("tokens", "user_id"), ("users", "id")):
                    if col:
                        cur.execute(f"DELETE FROM {t} WHERE {col}=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def mk_essay(self, stem='简述连续的定义'):
        r = self.client.post('/api/questions', headers=self.h(), json={
            'stem': stem, 'qtype': 'essay', 'options': None,
            'answer': '极限等于函数值。'})  # 不带 score：导入卷常见
        self.assertEqual(r.status_code, 201, r.get_json())
        qid = r.get_json()['data']['id']
        # 手动评分标准直接确认：无分值题满分按 100 校准
        r = self.client.post(f'/api/questions/{qid}/rubric', headers=self.h(),
                             json={'points': [{'text': '要点', 'score': 100}]})
        self.assertEqual(r.status_code, 201, r.get_json())
        return qid

    def mk_paper(self, qids, extra_unconfirmed=0):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO exam_papers (owner_id,title,status) "
                            "VALUES (%s,'五走卷','confirmed')", (self.uid,))
                pid = cur.lastrowid
                item_ids = []
                for i, qid in enumerate(qids):
                    cur.execute("INSERT INTO exam_paper_items "
                                "(paper_id,item_order,item_no,confirmed,question_id) "
                                "VALUES (%s,%s,%s,1,%s)", (pid, i, i + 1, qid))
                    item_ids.append(cur.lastrowid)
                for j in range(extra_unconfirmed):
                    cur.execute("INSERT INTO exam_paper_items "
                                "(paper_id,item_order,item_no,confirmed) "
                                "VALUES (%s,%s,%s,0)",
                                (pid, len(qids) + j, len(qids) + j + 1))
            conn.commit()
        finally:
            conn.close()
        return pid, item_ids

    def test_exam_subjective_score_not_over_total(self):
        qid = self.mk_essay()
        pid, items = self.mk_paper([qid])
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(GRADE_FAKE, '')):
            r = self.client.post(f'/api/exam-papers/{pid}/attempts',
                                 headers=self.h(), json={
                                     'duration_sec': 60,
                                     'answers': [{'item_id': items[0],
                                                  'given_answer': '极限等于函数值'}]})
        self.assertEqual(r.status_code, 201, r.get_json())
        d = r.get_json()['data']
        self.assertLessEqual(d['score'], d['total_score'],
                             f"得分 {d['score']} 超过总分 {d['total_score']}")
        self.assertAlmostEqual(d['score'], 0.8, places=2)
        self.assertAlmostEqual(d['items'][0]['earned_score'], 0.8, places=2)
        # 考试记录列表带整卷得分
        r = self.client.get('/api/questions/exam-sessions', headers=self.h())
        rows = [x for x in r.get_json()['data']['items']
                if x['session_id'] == d['session_id']]
        self.assertTrue(rows)
        self.assertAlmostEqual(rows[0]['score'], 0.8, places=2)
        self.assertEqual(rows[0]['total_score'], 1)

    def test_exam_start_counts_confirmed_only(self):
        qid = self.mk_essay('简述可导与连续')
        pid, _ = self.mk_paper([qid], extra_unconfirmed=2)
        r = self.client.post(f'/api/exam-papers/{pid}/start',
                             headers=self.h(), json={})
        self.assertEqual(r.status_code, 200, r.get_json())
        d = r.get_json()['data']
        self.assertEqual(d['item_count'], 1, '开考题数只算已确认题')
        self.assertEqual(d.get('unconfirmed_count'), 2, '未确认题数要明说')

    def test_wrong_book_keeps_ungraded_latest(self):
        # 单选题答错进错题本，再交一次未判分作答（直插 correct=NULL
        # 模拟主观题待确认/判分失败），题不许从错题本消失
        r = self.client.post('/api/questions', headers=self.h(), json={
            'stem': '五走错题', 'qtype': 'single', 'answer': 'A',
            'options': [{'key': 'A', 'text': '甲'}, {'key': 'B', 'text': '乙'}]})
        qid = r.get_json()['data']['id']
        r = self.client.post(f'/api/questions/{qid}/attempts', headers=self.h(),
                             json={'given_answer': 'B'})
        self.assertEqual(r.status_code, 200, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO question_attempts "
                            "(user_id,question_id,given_answer,correct,created_at) "
                            "VALUES (%s,%s,%s,NULL,NOW())",
                            (self.uid, qid, json.dumps('重做未判分')))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/questions/wrong-book', headers=self.h())
        ids = [x['id'] for x in r.get_json()['data']['items']]
        self.assertIn(qid, ids, '未判分作答不许把错题顶出本子')

    def test_ai_suggestions_bilingual(self):
        r = self.client.get('/api/ai/suggestions', headers=self.h())
        self.assertEqual(r.status_code, 200, r.get_json())
        cards = r.get_json()['cards']
        self.assertTrue(cards)
        for c in cards:
            self.assertTrue(c.get('action_en'), f"建议卡缺英文标签: {c}")
            self.assertTrue(c.get('prompt_en'), f"建议卡缺英文提问: {c}")


if __name__ == '__main__':
    unittest.main()
