# -*- coding: utf-8 -*-
"""主页签名（2026-12-12 yao 定）：首页顶部胶囊显示用户签名，
空=默认鼓励句轮换。签名存 users.home_signature 跟账号走：
PUT /api/user/profile 可设/可清空，未传保持原值；
/api/auth/me 与本人资料带回，他人资料不露。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_home_signature.py
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '签名甲')", ('hs-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '签名乙')", ('hs-b-' + suffix,))
            uid_b = cur.lastrowid
            toks = {}
            for name, uid in (('a', uid_a), ('b', uid_b)):
                tok = secrets.token_hex(24)
                toks[name] = tok
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return {'a': uid_a, 'b': uid_b, 'toks': toks}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in (seed['a'], seed['b']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class HomeSignatureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.seed = _seed()
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _h(self, who):
        return {'Authorization': 'Bearer ' + self.seed['toks'][who]}

    def test_set_clear_and_visibility(self):
        c, s = self.client, self.seed
        # 初始为空（前端用默认鼓励句）
        r = c.get('/api/auth/me', headers=self._h('a'))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json().get('home_signature'))

        # 设置签名
        r = c.put('/api/user/profile', headers=self._h('a'),
                  json={'home_signature': '  每天进步一点点  '})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json().get('home_signature'), '每天进步一点点')

        # me 与本人资料带回
        r = c.get('/api/auth/me', headers=self._h('a'))
        self.assertEqual(r.get_json().get('home_signature'), '每天进步一点点')
        r = c.get(f"/api/users/{s['a']}", headers=self._h('a'))
        self.assertEqual(r.get_json().get('home_signature'), '每天进步一点点')

        # 他人看不到
        r = c.get(f"/api/users/{s['a']}", headers=self._h('b'))
        self.assertNotIn('home_signature', r.get_json())

        # 未传字段不清空（只改简介）
        r = c.put('/api/user/profile', headers=self._h('a'),
                  json={'bio': '新简介'})
        self.assertEqual(r.get_json().get('home_signature'), '每天进步一点点')

        # 超长截断 40 字
        r = c.put('/api/user/profile', headers=self._h('a'),
                  json={'home_signature': '学' * 60})
        self.assertEqual(len(r.get_json().get('home_signature')), 40)

        # 传空串清空，回默认轮换
        r = c.put('/api/user/profile', headers=self._h('a'),
                  json={'home_signature': ''})
        self.assertIsNone(r.get_json().get('home_signature'))
        r = c.get('/api/auth/me', headers=self._h('a'))
        self.assertFalse(r.get_json().get('home_signature'))


if __name__ == '__main__':
    unittest.main()
