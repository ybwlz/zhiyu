# -*- coding: utf-8 -*-
"""帮助与反馈（2026-12-11）：提交/游客可交/防刷/管理员可查改状态。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_help_feedback.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class HelpFeedbackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.users = {}
                for name, role in (('u', 'user'), ('admin', 'admin')):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname, role) "
                        "VALUES (%s, 'x', %s, %s)",
                        ('hfb-' + name + '-' + cls.suffix, '反馈' + name, role))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM user_feedback WHERE content LIKE %s",
                            ('%hfb-' + cls.suffix + '%',))
                for uid, _ in cls.users.values():
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _auth(self, name):
        return {'Authorization': 'Bearer ' + self.users[name][1]}

    def test_submit_and_admin_flow(self):
        c = self.client
        # 游客也能交（崩了登不进去的人最需要）
        r = c.post('/api/feedback', json={
            'category': 'bug', 'content': '闪退了 hfb-' + self.suffix,
            'device_info': 'Android 测试机', 'app_version': '1.16.0+80',
            'crash_log': 'stack...'})
        self.assertEqual(r.status_code, 200, r.get_json())
        guest_id = r.get_json()['id']
        # 登录用户交，带账号
        r = c.post('/api/feedback', headers=self._auth('u'), json={
            'category': 'suggestion', 'content': '想要夜间模式 hfb-' + self.suffix})
        self.assertEqual(r.status_code, 200, r.get_json())
        # 内容太短拒绝
        r = c.post('/api/feedback', json={'content': 'x'})
        self.assertEqual(r.status_code, 400)
        # 普通用户看不了后台列表
        r = c.get('/api/admin/feedback', headers=self._auth('u'))
        self.assertEqual(r.status_code, 403)
        # 管理员能看，游客那条带崩溃日志标记
        r = c.get('/api/admin/feedback?status=new', headers=self._auth('admin'))
        self.assertEqual(r.status_code, 200, r.get_json())
        mine = [i for i in r.get_json()['items']
                if self.suffix in i['content']]
        self.assertEqual(len(mine), 2)
        guest = [i for i in mine if i['id'] == guest_id][0]
        self.assertTrue(guest['has_crash_log'])
        self.assertIsNone(guest['user_id'])
        # 改状态
        r = c.patch('/api/admin/feedback/%d' % guest_id,
                    headers=self._auth('admin'), json={'status': 'done'})
        self.assertEqual(r.status_code, 200)
        r = c.patch('/api/admin/feedback/%d' % guest_id,
                    headers=self._auth('admin'), json={'status': 'nope'})
        self.assertEqual(r.status_code, 400)
        # 联系邮箱接口公开
        r = c.get('/api/feedback/contact-info')
        self.assertEqual(r.status_code, 200)
        self.assertIn('@', r.get_json()['contact_email'])


    def test_api_errors_are_human_json(self):
        r = self.client.get('/api/no-such-thing-hfb')
        self.assertEqual(r.status_code, 404)
        body = r.get_data(as_text=True)
        self.assertIn('error', r.get_json())
        self.assertNotIn('/home/', body)
        self.assertNotIn('Traceback', body)


if __name__ == '__main__':
    unittest.main()
