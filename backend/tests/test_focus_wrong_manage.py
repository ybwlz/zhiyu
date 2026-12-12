# -*- coding: utf-8 -*-
"""专注记录删改 + 错题手动删除（2026-12-12 yao：列表要能管理）。

专注：DELETE/PATCH /api/focus/records/<id> 只动自己的，进行中不能删，
改分类刷快照、null 回未分类、别人的分类 404、没传字段 400。
错题：wrong-book/action action=delete 题与作答/掌握度一起删，
他人的 404。
跑法：backend 目录 DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_focus_wrong_manage.py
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
                            ('fw-' + name + '-' + suffix, '管理' + name))
                uid = cur.lastrowid; tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                ids[name] = (uid, tok)
        conn.commit()
    finally:
        conn.close()
    return ids


class FocusWrongManageTest(unittest.TestCase):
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
                    cur.execute("DELETE FROM focus_sessions WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM focus_categories WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok): return {'Authorization': 'Bearer ' + tok}

    def _session(self, uid, ended=True, category_id=None, category_name=None):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO focus_sessions (user_id, duration_min, actual_min, status,"
                    " started_at, ended_at, category_id, category_name)"
                    " VALUES (%s,25,25,'done',NOW()-INTERVAL 1 HOUR,%s,%s,%s)",
                    (uid, '2026-12-12 10:00:00' if ended else None,
                     category_id, category_name))
                sid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return sid

    def _category(self, uid, name):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO focus_categories (user_id,name,sort_order) VALUES (%s,%s,0)",
                            (uid, name))
                cid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return cid

    def _record_ids(self, tok):
        r = self.client.get('/api/focus/records', headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return {x['id']: x for x in r.get_json()['records']}

    def test_focus_record_patch_and_delete(self):
        cat = self._category(self.uid_a, '刷题-' + secrets.token_hex(2))
        other_cat = self._category(self.uid_b, '别人的-' + secrets.token_hex(2))
        sid = self._session(self.uid_a)
        # 改分类：快照同步，列表带 category_id
        r = self.client.patch(f'/api/focus/records/{sid}',
                              json={'category_id': cat}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rec = self._record_ids(self.tok_a)[sid]
        self.assertEqual(rec['category_id'], cat)
        self.assertTrue(rec['category'])
        # 改回未分类
        r = self.client.patch(f'/api/focus/records/{sid}',
                              json={'category_id': None}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        rec = self._record_ids(self.tok_a)[sid]
        self.assertIsNone(rec['category_id']); self.assertIsNone(rec['category'])
        # 没传字段 / 类型不对 400；别人的分类 404；别人改我的 404
        self.assertEqual(self.client.patch(f'/api/focus/records/{sid}', json={},
                                           headers=self._h(self.tok_a)).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/focus/records/{sid}',
                                           json={'category_id': 'x'},
                                           headers=self._h(self.tok_a)).status_code, 400)
        self.assertEqual(self.client.patch(f'/api/focus/records/{sid}',
                                           json={'category_id': other_cat},
                                           headers=self._h(self.tok_a)).status_code, 404)
        self.assertEqual(self.client.patch(f'/api/focus/records/{sid}',
                                           json={'category_id': None},
                                           headers=self._h(self.tok_b)).status_code, 404)
        # 进行中不能删
        active = self._session(self.uid_a, ended=False)
        self.assertEqual(self.client.delete(f'/api/focus/records/{active}',
                                            headers=self._h(self.tok_a)).status_code, 409)
        # 别人删我的 404；我删自己的成功且列表消失；再删 404
        self.assertEqual(self.client.delete(f'/api/focus/records/{sid}',
                                            headers=self._h(self.tok_b)).status_code, 404)
        r = self.client.delete(f'/api/focus/records/{sid}', headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertNotIn(sid, self._record_ids(self.tok_a))
        self.assertEqual(self.client.delete(f'/api/focus/records/{sid}',
                                            headers=self._h(self.tok_a)).status_code, 404)
        # 未登录 401
        self.assertEqual(self.client.delete(f'/api/focus/records/{active}').status_code, 401)

    def test_wrong_book_manual_delete(self):
        body = {'stem': '题-' + secrets.token_hex(3), 'qtype': 'single',
                'options': OPTS, 'answer': 'B'}
        r = self.client.post('/api/questions', json=body, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        qid = r.get_json()['data']['id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO question_mastery (user_id,question_id,mastery,due_at,updated_at)"
                            " VALUES (%s,%s,0,NOW()-INTERVAL 1 HOUR,NOW())", (self.uid_a, qid))
                cur.execute("INSERT INTO question_attempts (user_id,question_id,given_answer,correct,created_at)"
                            " VALUES (%s,%s,'\"A\"',0,NOW())", (self.uid_a, qid))
            conn.commit()
        finally:
            conn.close()
        # 他人删不了
        r = self.client.post(f'/api/questions/{qid}/wrong-book/action',
                             json={'action': 'delete'}, headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        # 手动删除：题、作答、掌握度一起没，错题本与题库都查不到
        r = self.client.post(f'/api/questions/{qid}/wrong-book/action',
                             json={'action': 'delete'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.client.get(f'/api/questions/{qid}',
                                         headers=self._h(self.tok_a)).status_code, 404)
        r = self.client.get('/api/questions/wrong-book', headers=self._h(self.tok_a))
        self.assertNotIn(qid, [i['id'] for i in r.get_json()['data']['items']])


if __name__ == '__main__':
    unittest.main()
