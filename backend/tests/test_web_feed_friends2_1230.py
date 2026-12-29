# -*- coding: utf-8 -*-
"""网页动态/好友二走（2026-12-30）：搜人框提示写「输入 ID（@用户名）」，
用户真带 @ 搜却搜不到——@ 前缀须剥掉；按 @用户名直加好友同理。
本地 MariaDB，跑完清理自建数据。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


def seed(names):
    sfx = secrets.token_hex(4); out = {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for n in names:
                cur.execute("INSERT INTO users (username,password_hash,nickname) VALUES (%s,'x',%s)",
                            ('wff2-%s-%s' % (n, sfx), '二走' + n))
                uid = cur.lastrowid; tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                out[n] = (uid, tok, 'wff2-%s-%s' % (n, sfx))
        conn.commit()
    finally:
        conn.close()
    return out


def cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s", (uid, uid))
                cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            for uid in uids:
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class AtUsernameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.c = app.test_client()
        cls.u = seed(['a', 'b'])

    @classmethod
    def tearDownClass(cls):
        cleanup([v[0] for v in cls.u.values()])

    def h(self, n):
        return {'Authorization': 'Bearer ' + self.u[n][1]}

    def test_search_with_at_prefix_finds_user(self):
        uname = self.u['b'][2]
        r = self.c.get('/api/users/search?q=@' + uname + '&offset=0&limit=20', headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        names = [x['username'] for x in r.get_json()['items']]
        self.assertIn(uname, names, '带 @ 搜用户名须搜得到')

    def test_search_at_only_is_honest_400(self):
        r = self.c.get('/api/users/search?q=@&offset=0&limit=20', headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())

    def test_friend_request_with_at_username(self):
        uname = self.u['b'][2]
        r = self.c.post('/api/friends/request', json={'user_id': '@' + uname}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
