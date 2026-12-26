# -*- coding: utf-8 -*-
"""管理后台第七刀：反馈后台搜索/详情/同状态不误报不存在/分页参数容错。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin7_feedback.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Admin7FeedbackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, role) "
                    "VALUES (%s, 'x', %s, 'admin')",
                    ('adm7-' + cls.suffix, '第七刀管理员'))
                cls.admin_id = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (tok, cls.admin_id))
                cls.tok = tok
                cur.execute(
                    "INSERT INTO user_feedback "
                    "(user_id, category, content, contact, crash_log, status) "
                    "VALUES (%s, 'bug', %s, %s, %s, 'new')",
                    (cls.admin_id, 'adm7 反馈正文 ' + cls.suffix,
                     'adm7-contact-' + cls.suffix, 'STACK adm7 ' + cls.suffix))
                cls.fid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM user_feedback WHERE id=%s", (cls.fid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s",
                            (cls.admin_id,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.admin_id,))
            conn.commit()
        finally:
            conn.close()

    def _auth(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def test_search_by_content_and_contact(self):
        r = self.client.get('/api/admin/feedback?q=adm7-contact-' + self.suffix,
                            headers=self._auth())
        self.assertEqual(r.status_code, 200)
        ids = [i['id'] for i in r.get_json()['items']]
        self.assertIn(self.fid, ids)
        r = self.client.get('/api/admin/feedback?q=不存在的词' + self.suffix,
                            headers=self._auth())
        self.assertEqual(r.get_json()['total'], 0)

    def test_detail_returns_crash_log(self):
        r = self.client.get('/api/admin/feedback/%d' % self.fid,
                            headers=self._auth())
        self.assertEqual(r.status_code, 200)
        self.assertIn('STACK adm7', r.get_json()['crash_log'])
        r = self.client.get('/api/admin/feedback/999999999',
                            headers=self._auth())
        self.assertEqual(r.status_code, 404)

    def test_patch_same_status_not_404(self):
        r = self.client.patch('/api/admin/feedback/%d' % self.fid,
                              json={'status': 'new'}, headers=self._auth())
        self.assertEqual(r.status_code, 200)

    def test_bad_page_param_not_500(self):
        r = self.client.get('/api/admin/feedback?page=abc&size=xyz',
                            headers=self._auth())
        self.assertEqual(r.status_code, 200)

    def test_unauth_401(self):
        self.assertEqual(self.client.get('/api/admin/feedback').status_code, 401)
        self.assertEqual(
            self.client.get('/api/admin/feedback/%d' % self.fid).status_code,
            401)


if __name__ == '__main__':
    unittest.main()
