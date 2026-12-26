# -*- coding: utf-8 -*-
"""编辑资料/账号安全守卫（2026-12-26 网页走查）：
- 改 ID 改成和现在一样：明说不用改，不占用每月一次次数。
- PUT /user/profile 传空昵称：400 明说，不把昵称悄悄清成 NULL。
- 传非法/未来生日：400 明说，不假装保存成功却保留旧值。
跑法（backend 目录）：venv/bin/python -m pytest tests/test_profile_edit_guards.py -v
连本地 MariaDB 开发库，用完清理自建数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class ProfileEditGuardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _make_user(self):
        suffix = secrets.token_hex(4)
        username = 'peg' + suffix
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', %s)",
                    (username, '守卫' + suffix))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, username, {'Authorization': 'Bearer ' + tok}

    def test_same_username_does_not_consume_monthly_change(self):
        uid, username, h = self._make_user()
        r = self.client.post('/api/auth/update-username', headers=h, json={'username': username})
        self.assertEqual(r.status_code, 400)
        self.assertIn('一样', r.get_json()['error'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT username_changed_at FROM users WHERE id=%s", (uid,))
                self.assertIsNone(cur.fetchone()['username_changed_at'])
        finally:
            conn.close()

    def test_empty_nickname_rejected_not_cleared(self):
        uid, username, h = self._make_user()
        r = self.client.put('/api/user/profile', headers=h, json={'nickname': '  '})
        self.assertEqual(r.status_code, 400)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT nickname FROM users WHERE id=%s", (uid,))
                self.assertTrue(cur.fetchone()['nickname'])
        finally:
            conn.close()

    def test_invalid_or_future_birthday_rejected(self):
        uid, username, h = self._make_user()
        for bad in ('2999-01-01', '2000-13-40', '不是日期'):
            r = self.client.put('/api/user/profile', headers=h, json={'birthday': bad})
            self.assertEqual(r.status_code, 400, bad)

    def test_signature_roundtrip_and_clear(self):
        uid, username, h = self._make_user()
        r = self.client.put('/api/user/profile', headers=h, json={'home_signature': '好好学习'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['home_signature'], '好好学习')
        r = self.client.put('/api/user/profile', headers=h, json={'home_signature': ''})
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.get_json()['home_signature'])


if __name__ == '__main__':
    unittest.main()
