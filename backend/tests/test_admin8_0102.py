# -*- coding: utf-8 -*-
"""网页管理员第八刀后端核真（2027-01-02）：
- 只有 coins / notices 权限的辅助管理员也要能搜人（发币选人、通知选人），
  但只能拿到 id/用户名/昵称，不许顺带看到邮箱/知屿币/封禁状态；
  没有 users/coins/notices 任一权限仍 403，普通用户 403。
- 有 users 权限的辅助管理员不能封禁/解封/删除其他辅助管理员
  （与设管理员同口径：动管理员只能站长），站长可以，普通用户照常可管。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin8_0102.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Admin8Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.admin_id, cls.admin_tok = cls._mkuser('admin')
        cls.coins_id, cls.coins_tok = cls._mkuser('moderator', '["coins"]')
        cls.notices_id, cls.notices_tok = cls._mkuser('moderator', '["notices"]')
        cls.users_id, cls.users_tok = cls._mkuser('moderator', '["users"]')
        cls.audit_id, cls.audit_tok = cls._mkuser('moderator', '["audit"]')
        cls.victim_mod_id, _ = cls._mkuser('moderator', '["admins"]')
        cls.plain_id, cls.plain_tok = cls._mkuser('user')
        cls.target_id, _ = cls._mkuser('user')

    @classmethod
    def _mkuser(cls, role, perms=None):
        username = 'a8-%s-%s' % (role, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname,"
                    " role, admin_perms, email, points)"
                    " VALUES (%s,'x',%s,%s,%s,%s,777)",
                    (username, username, role, perms,
                     username + '@example.com'))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at)"
                            " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                            (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM admin_logs WHERE admin_id IN (%s,%s,%s,%s,%s)",
                    (cls.admin_id, cls.coins_id, cls.notices_id,
                     cls.users_id, cls.audit_id))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def test_coins_mod_can_search_users_trimmed(self):
        r = self.client.get('/api/admin/users', query_string={'q': 'a8-'},
                            headers=self._h(self.coins_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['items']
        self.assertTrue(items)
        for it in items:
            self.assertEqual(set(it.keys()),
                             {'id', 'username', 'nickname'},
                             '发币选人只该拿到 id/用户名/昵称：%r' % it)

    def test_notices_mod_can_search_users_trimmed(self):
        r = self.client.get('/api/admin/users', query_string={'q': 'a8-'},
                            headers=self._h(self.notices_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        for it in r.get_json()['items']:
            self.assertNotIn('email', it)
            self.assertNotIn('points', it)

    def test_audit_mod_and_plain_user_cannot_search_users(self):
        for tok in (self.audit_tok, self.plain_tok):
            r = self.client.get('/api/admin/users',
                                query_string={'q': 'a8-'},
                                headers=self._h(tok))
            self.assertEqual(r.status_code, 403, r.get_data(as_text=True))

    def test_users_mod_full_fields_unchanged(self):
        r = self.client.get('/api/admin/users', query_string={'q': 'a8-'},
                            headers=self._h(self.users_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        it = r.get_json()['items'][0]
        self.assertIn('email', it)
        self.assertIn('points', it)
        self.assertNotIn('@example.com', it['email'].split('***')[-1]
                         .replace('@example.com', ''))

    def test_users_mod_cannot_ban_other_moderator(self):
        r = self.client.post('/api/admin/users/%d/ban' % self.victim_mod_id,
                             headers=self._h(self.users_tok))
        self.assertEqual(r.status_code, 403, r.get_data(as_text=True))

    def test_users_mod_cannot_delete_other_moderator(self):
        r = self.client.delete('/api/admin/users/%d' % self.victim_mod_id,
                               headers=self._h(self.users_tok))
        self.assertEqual(r.status_code, 403, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM users WHERE id=%s",
                            (self.victim_mod_id,))
                self.assertIsNotNone(cur.fetchone(), '其他管理员被删了')
        finally:
            conn.close()

    def test_users_mod_can_ban_plain_user_and_admin_can_ban_mod(self):
        r = self.client.post('/api/admin/users/%d/ban' % self.target_id,
                             headers=self._h(self.users_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/admin/users/%d/unban' % self.target_id,
                             headers=self._h(self.users_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/admin/users/%d/ban' % self.victim_mod_id,
                             headers=self._h(self.admin_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/admin/users/%d/unban' % self.victim_mod_id,
                             headers=self._h(self.admin_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
