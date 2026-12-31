# -*- coding: utf-8 -*-
"""网页广场/动态/好友三走（2026-12-31）：关注/粉丝列表最多回 200 人，
tab 数字拿上限冒充总数。真总数走 X-Total-Count 响应头（列表形状不变，
App 不破）；隐私隐藏时不回总数头、不泄数。本地 MariaDB，跑完清理。"""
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
                            ('wsf3-%s-%s' % (n, sfx), '三走' + n))
                uid = cur.lastrowid; tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                out[n] = (uid, tok)
        conn.commit()
    finally: conn.close()
    return out


def cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM follows WHERE follower_id=%s OR followee_id=%s", (uid, uid))
                cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            for uid in uids:
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally: conn.close()


class FollowTotalHeader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.u = seed(['me', 'a', 'b', 'c'])
        cls.client = app.test_client()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                me = cls.u['me'][0]
                for n in ('a', 'b'):
                    cur.execute("INSERT INTO follows (follower_id,followee_id) VALUES (%s,%s)", (me, cls.u[n][0]))
                cur.execute("INSERT INTO follows (follower_id,followee_id) VALUES (%s,%s)", (cls.u['c'][0], me))
            conn.commit()
        finally: conn.close()

    @classmethod
    def tearDownClass(cls):
        cleanup([v[0] for v in cls.u.values()])

    def hdr(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def test_following_total_header(self):
        me, tok = self.u['me']
        r = self.client.get('/api/users/%d/following' % me, headers=self.hdr(tok))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()), 2)
        self.assertEqual(r.headers.get('X-Total-Count'), '2')

    def test_followers_total_header(self):
        me, tok = self.u['me']
        r = self.client.get('/api/users/%d/followers' % me, headers=self.hdr(tok))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()), 1)
        self.assertEqual(r.headers.get('X-Total-Count'), '1')


if __name__ == '__main__':
    unittest.main()
