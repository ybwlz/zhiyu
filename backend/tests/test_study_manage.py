# -*- coding: utf-8 -*-
"""错题本管理 + 闪卡分组（2026-12-12 yao 截图）。

错题本：按题型/到期筛选、标记掌握、移出、他人够不着；
闪卡：建卡带分组、改分组、按组筛选、分组一览（含到期数）。
跑法：backend 目录 venv/bin/python -m pytest tests/test_study_manage.py
"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db  # noqa
from app import app  # noqa

OPTS = [{'key': 'A', 'text': '1'}, {'key': 'B', 'text': '2'}]

def _seed():
    suffix = secrets.token_hex(4); ids = {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for name in ('a', 'b'):
                cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s,'x',%s)",
                            ('sm-' + name + '-' + suffix, '管理' + name))
                uid = cur.lastrowid; tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                ids[name] = (uid, tok)
        conn.commit()
    finally:
        conn.close()
    return ids

class StudyManageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.users = _seed()
        cls.uid_a, cls.tok_a = cls.users['a']; cls.uid_b, cls.tok_b = cls.users['b']
    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM flashcards WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()
    def _h(self, tok): return {'Authorization': 'Bearer ' + tok}
    def _wrong(self, qtype='single', due='past'):
        body = {'stem': '题-' + secrets.token_hex(3), 'qtype': qtype,
                'options': OPTS if qtype == 'single' else None,
                'answer': 'B' if qtype == 'single' else '答'}
        r = self.client.post('/api/questions', json=body, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        qid = r.get_json()['data']['id']
        when = "NOW() - INTERVAL 1 HOUR" if due == 'past' else "NOW() + INTERVAL 3 DAY"
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f"INSERT INTO question_mastery (user_id,question_id,mastery,due_at,updated_at) VALUES (%s,%s,0,{when},NOW())", (self.uid_a, qid))
                cur.execute("INSERT INTO question_attempts (user_id,question_id,given_answer,correct,created_at) VALUES (%s,%s,'\"A\"',0,NOW())", (self.uid_a, qid))
            conn.commit()
        finally:
            conn.close()
        return qid
    def _wrong_ids(self, qs=''):
        r = self.client.get('/api/questions/wrong-book' + qs, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return [i['id'] for i in r.get_json()['data']['items']]

    def test_wrong_book_filter_and_manage(self):
        q_single = self._wrong('single', 'past')
        q_blank = self._wrong('blank', 'future')
        self.assertIn(q_single, self._wrong_ids('?qtype=single'))
        self.assertNotIn(q_blank, self._wrong_ids('?qtype=single'))
        self.assertIn(q_single, self._wrong_ids('?status=due'))
        self.assertNotIn(q_blank, self._wrong_ids('?status=due'))
        self.assertIn(q_blank, self._wrong_ids('?status=upcoming'))
        r = self.client.get('/api/questions/wrong-book?qtype=bogus', headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)
        # 他人不能管
        r = self.client.post(f'/api/questions/{q_single}/wrong-book/action',
                             json={'action': 'mastered'}, headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        # 标记掌握：出本子，题还在
        r = self.client.post(f'/api/questions/{q_single}/wrong-book/action',
                             json={'action': 'mastered'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertNotIn(q_single, self._wrong_ids())
        r = self.client.get(f'/api/questions/{q_single}', headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['mastery'], 1.0)
        # 移出：出本子，题还在
        r = self.client.post(f'/api/questions/{q_blank}/wrong-book/action',
                             json={'action': 'remove'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(q_blank, self._wrong_ids())
        r = self.client.get(f'/api/questions/{q_blank}', headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        r = self.client.post(f'/api/questions/{q_blank}/wrong-book/action',
                             json={'action': 'bogus'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

    def test_flashcard_decks(self):
        r = self.client.post('/api/flashcards', json={'front': 'q1', 'back': 'a1', 'deck': '数据结构'},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        c1 = r.get_json()['data']; self.assertEqual(c1['deck'], '数据结构')
        r = self.client.post('/api/flashcards', json={'front': 'q2', 'back': 'a2'},
                             headers=self._h(self.tok_a))
        c2 = r.get_json()['data']; self.assertEqual(c2['deck'], '')
        r = self.client.get('/api/flashcards?deck=' + '数据结构', headers=self._h(self.tok_a))
        ids = [c['id'] for c in r.get_json()['data']['items']]
        self.assertEqual(ids, [c1['id']])
        r = self.client.get('/api/flashcards/decks', headers=self._h(self.tok_a))
        decks = {d['deck']: d for d in r.get_json()['data']['items']}
        self.assertEqual(decks['数据结构']['total'], 1)
        self.assertEqual(decks['数据结构']['due'], 1)
        self.assertEqual(decks['']['total'], 1)
        # 改分组
        r = self.client.patch(f"/api/flashcards/{c2['id']}", json={'deck': '数据结构'},
                              headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['deck'], '数据结构')
        # 超长组名拒绝
        r = self.client.post('/api/flashcards', json={'front': 'q', 'back': 'a', 'deck': 'x' * 61},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

if __name__ == '__main__':
    unittest.main()
