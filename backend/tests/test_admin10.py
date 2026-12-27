# -*- coding: utf-8 -*-
"""管理后台第十刀后端核真：
- 站长不可被封禁/删除（前端藏了按钮，接口以前照样能调，辅助管理员能封站长）；
- 辅助管理员（有 admins 权限）不能降级站长、不能给别人授 admins 权限；
- 列表 page/size 传非数字不再 500；
- 搜索词里的 %/_ 是普通字面，不当通配符（搜 % 以前回全部）；
- 通知指定用户去重+只发真实存在的用户，sent 数真实；标题/内容超长明说。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin10.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Admin10Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.admin_id, cls.admin_tok = cls._mkuser('admin')
        cls.admin2_id, _ = cls._mkuser('admin')
        cls.mod_id, cls.mod_tok = cls._mkuser(
            'moderator', perms='["users","admins","notices","notes"]')
        cls.user_id, _ = cls._mkuser('user')

    @classmethod
    def _mkuser(cls, role, perms=None):
        username = 'a10-%s-%s' % (role, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname,"
                    " role, admin_perms) VALUES (%s,'x',%s,%s,%s)",
                    (username, username, role, perms))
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
                cur.execute("DELETE FROM notifications WHERE actor_id IN (%s,%s)",
                            (cls.admin_id, cls.mod_id))
                cur.execute("DELETE FROM admin_logs WHERE admin_id IN (%s,%s)",
                            (cls.admin_id, cls.mod_id))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def test_ban_or_delete_admin_forbidden(self):
        r = self.client.post('/api/admin/users/%d/ban' % self.admin2_id,
                             headers=self._h(self.mod_tok))
        self.assertIn(r.status_code, (400, 403), r.get_json())
        r = self.client.delete('/api/admin/users/%d' % self.admin2_id,
                               headers=self._h(self.mod_tok))
        self.assertIn(r.status_code, (400, 403), r.get_json())
        # 站长本人调也不行（口径：站长不可封/删）
        r = self.client.post('/api/admin/users/%d/ban' % self.admin2_id,
                             headers=self._h(self.admin_tok))
        self.assertIn(r.status_code, (400, 403), r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT banned FROM users WHERE id=%s",
                            (self.admin2_id,))
                self.assertEqual(cur.fetchone()['banned'], 0)
        finally:
            conn.close()

    def test_moderator_cannot_demote_admin_or_grant_admins(self):
        r = self.client.post('/api/admin/managers',
                             json={'user_id': self.admin2_id,
                                   'role': 'user', 'perms': []},
                             headers=self._h(self.mod_tok))
        self.assertIn(r.status_code, (400, 403), r.get_json())
        r = self.client.post('/api/admin/managers',
                             json={'user_id': self.user_id,
                                   'role': 'moderator',
                                   'perms': ['admins']},
                             headers=self._h(self.mod_tok))
        self.assertIn(r.status_code, (400, 403), r.get_json())

    def test_page_size_non_numeric_not_500(self):
        for path in ('/api/admin/users', '/api/admin/docs',
                     '/api/admin/comments', '/api/admin/codes',
                     '/api/admin/logs', '/api/admin/series',
                     '/api/admin/ai-logs', '/api/admin/notices/history',
                     '/api/admin/mall/orders', '/api/admin/coins/logs',
                     '/api/admin/audits', '/api/admin/digests'):
            r = self.client.get(path + '?page=abc&size=xyz',
                                headers=self._h(self.admin_tok))
            self.assertEqual(r.status_code, 200, path)

    def test_search_percent_is_literal(self):
        r = self.client.get('/api/admin/users?q=%25',
                            headers=self._h(self.admin_tok))
        self.assertEqual(r.status_code, 200)
        # 没有用户名/昵称/邮箱含 %，搜 % 不该回全部用户
        self.assertEqual(r.get_json()['total'], 0)

    def test_notice_dedupe_and_real_recipients(self):
        r = self.client.post('/api/admin/notices',
                             json={'target': [self.user_id, self.user_id,
                                              999999999],
                                   'title': '十刀测试', 'content': '去重核真'},
                             headers=self._h(self.admin_tok))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['sent'], 1)

    def test_notice_too_long_rejected(self):
        r = self.client.post('/api/admin/notices',
                             json={'target': [self.user_id],
                                   'title': '题' * 101, 'content': 'x'},
                             headers=self._h(self.admin_tok))
        self.assertEqual(r.status_code, 400, r.get_json())


if __name__ == '__main__':
    unittest.main()
