# -*- coding: utf-8 -*-
"""用户主页互相关注标记：GET /api/users/<id> 要带 is_followed_by（TA 关注我）。

客户端据此显示三态：未关注=「关注」、单向=「已关注」、双向=「互相关注」。
原来只有 is_following（我关注 TA），缺反向标记，主页分不出双向。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_follow_mutual.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn  # noqa: E402
from app import app  # noqa: E402


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '查看者甲')", ('fm-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '被看者乙')", ('fm-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok_a, uid_a))
        conn.commit()
    finally:
        conn.close()
    return {'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b, 'tok_a': tok_a}


def _set_follow(follower_id, followee_id, on):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM follows WHERE follower_id=%s AND followee_id=%s",
                (follower_id, followee_id))
            if on:
                cur.execute(
                    "INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                    (follower_id, followee_id))
        conn.commit()
    finally:
        conn.close()


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM follows WHERE follower_id=%s OR followee_id=%s", (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class FollowMutualProfileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _profile(self, headers=None):
        r = self.client.get('/api/users/%s' % self.seed['uid_b'],
                            headers=self.h_a if headers is None else headers)
        self.assertEqual(r.status_code, 200)
        return r.get_json()

    def test_no_follow_either_way(self):
        a, b = self.seed['uid_a'], self.seed['uid_b']
        _set_follow(a, b, False)
        _set_follow(b, a, False)
        u = self._profile()
        self.assertIn('is_followed_by', u)
        self.assertFalse(u['is_following'])
        self.assertFalse(u['is_followed_by'])

    def test_i_follow_them_only(self):
        a, b = self.seed['uid_a'], self.seed['uid_b']
        _set_follow(a, b, True)
        _set_follow(b, a, False)
        u = self._profile()
        self.assertTrue(u['is_following'])
        self.assertFalse(u['is_followed_by'])

    def test_they_follow_me_only(self):
        a, b = self.seed['uid_a'], self.seed['uid_b']
        _set_follow(a, b, False)
        _set_follow(b, a, True)
        u = self._profile()
        self.assertFalse(u['is_following'])
        self.assertTrue(u['is_followed_by'])

    def test_mutual(self):
        a, b = self.seed['uid_a'], self.seed['uid_b']
        _set_follow(a, b, True)
        _set_follow(b, a, True)
        u = self._profile()
        self.assertTrue(u['is_following'])
        self.assertTrue(u['is_followed_by'])

    def test_anonymous_gets_false(self):
        a, b = self.seed['uid_a'], self.seed['uid_b']
        _set_follow(a, b, True)
        _set_follow(b, a, True)
        u = self._profile(headers={})
        self.assertIn('is_followed_by', u)
        self.assertFalse(u['is_following'])
        self.assertFalse(u['is_followed_by'])


if __name__ == '__main__':
    unittest.main()
