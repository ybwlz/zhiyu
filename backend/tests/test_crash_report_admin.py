# -*- coding: utf-8 -*-
"""崩溃报告可见性核真（2026-12-28）。

核真结论（改前）：POST /api/crash-report 只认写死口令、原文落盘
backend/crash/*.txt、无大小上限（吃满全局 50MB）、无限流、空内容也收、
敏感明文原样存、管理员后台完全看不到（假功能）。
改后口径：
- 上报：旧口令或已登录二选一；空 400、超 256KB 413、同 IP 一小时 10 条 429；
  入库前脱敏（邮箱/手机号/Bearer/口令类赋值）；只留最新 500 条。
- 查看：仅站长（admin）可列表/详情/删除，辅助管理员 403、未登录 401；
  列表不带全文，详情才给，删不存在的 404 人话。

跑法（backend 目录）：
DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_crash_report_admin.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

CRASH_TOKEN = 'zhiyu-crash-2026'


class CrashReportAdminTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        cls.ip_seq = 0
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.users = {}
                for role in ('admin', 'moderator', 'user'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " role, admin_perms) VALUES (%s, 'x', %s, %s, %s)",
                        (f'crash-{role}-{cls.suffix}', f'崩溃{role}',
                         role, '["audit","notes","users","admins"]'))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[role] = (uid, tok)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                try:
                    cur.execute(
                        "DELETE FROM crash_reports WHERE title LIKE %s",
                        ('%' + cls.suffix + '%',))
                except Exception:
                    pass
                for uid, _ in cls.users.values():
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def fresh_ip(self):
        type(self).ip_seq += 1
        return f'10.99.{self.suffix[:2]}.{self.ip_seq}'

    def post_crash(self, body, token=CRASH_TOKEN, ip=None, auth=None):
        headers = {'X-Forwarded-For': ip or self.fresh_ip()}
        if token is not None:
            headers['X-Crash-Token'] = token
        if auth:
            headers['Authorization'] = 'Bearer ' + auth
        return self.client.post('/api/crash-report', data=body,
                                headers=headers,
                                content_type='text/plain; charset=utf-8')

    def auth(self, role):
        return {'Authorization': 'Bearer ' + self.users[role][1]}

    def test_no_token_no_login_rejected_and_not_stored(self):
        marker = 'CRASHMARK-notoken-' + self.suffix
        r = self.post_crash(marker, token=None)
        self.assertEqual(r.status_code, 403)
        r = self.post_crash(marker, token='wrong')
        self.assertEqual(r.status_code, 403)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM crash_reports "
                            "WHERE title LIKE %s", ('%' + marker + '%',))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()

    def test_valid_report_stored_scrubbed_and_admin_visible(self):
        marker = 'CRASHMARK-main-' + self.suffix
        body = (marker + ' NullPointer at Foo.bar\n'
                'user someone@example.com phone 13812345678\n'
                'Authorization: Bearer abcdef0123456789secret\n'
                'password=hunter2 token: xyz98765\n'
                'stack line 2')
        r = self.post_crash(body)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(r.get_json().get('ok'))

        # 列表：站长看得到标题、不带全文；未登录 401、普通用户与辅助管理员 403
        r = self.client.get('/api/admin/crash-reports',
                            query_string={'q': marker})
        self.assertEqual(r.status_code, 401)
        for role in ('user', 'moderator'):
            r = self.client.get('/api/admin/crash-reports',
                                query_string={'q': marker},
                                headers=self.auth(role))
            self.assertEqual(r.status_code, 403, role)
        r = self.client.get('/api/admin/crash-reports',
                            query_string={'q': marker},
                            headers=self.auth('admin'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['items']
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertIn(marker, item['title'])
        self.assertNotIn('body', item)
        self.assertGreater(item['byte_size'], 0)

        # 详情：全文已脱敏
        rid = item['id']
        r = self.client.get(f'/api/admin/crash-reports/{rid}',
                            headers=self.auth('moderator'))
        self.assertEqual(r.status_code, 403)
        r = self.client.get(f'/api/admin/crash-reports/{rid}',
                            headers=self.auth('admin'))
        self.assertEqual(r.status_code, 200)
        text = r.get_json()['body']
        self.assertIn('stack line 2', text)
        for leaked in ('someone@example.com', '13812345678',
                       'abcdef0123456789secret', 'hunter2', 'xyz98765'):
            self.assertNotIn(leaked, text)

        # 删除：辅助管理员删不掉、站长删掉、再删 404 人话
        r = self.client.delete(f'/api/admin/crash-reports/{rid}',
                               headers=self.auth('moderator'))
        self.assertEqual(r.status_code, 403)
        r = self.client.delete(f'/api/admin/crash-reports/{rid}',
                               headers=self.auth('admin'))
        self.assertEqual(r.status_code, 200)
        r = self.client.delete(f'/api/admin/crash-reports/{rid}',
                               headers=self.auth('admin'))
        self.assertEqual(r.status_code, 404)
        self.assertIn('不存在', r.get_json().get('error', ''))
        r = self.client.get(f'/api/admin/crash-reports/{rid}',
                            headers=self.auth('admin'))
        self.assertEqual(r.status_code, 404)

    def test_empty_and_oversize_rejected(self):
        self.assertEqual(self.post_crash('').status_code, 400)
        self.assertEqual(self.post_crash('   \n  ').status_code, 400)
        big = 'CRASHMARK-big-' + self.suffix + '\n' + 'x' * (300 * 1024)
        r = self.post_crash(big)
        self.assertEqual(r.status_code, 413, r.get_data(as_text=True)[:200])

    def test_rate_limit_per_ip(self):
        ip = self.fresh_ip()
        for i in range(10):
            r = self.post_crash(f'CRASHMARK-rate-{self.suffix} {i}', ip=ip)
            self.assertEqual(r.status_code, 200, i)
        r = self.post_crash(f'CRASHMARK-rate-{self.suffix} over', ip=ip)
        self.assertEqual(r.status_code, 429)

    def test_logged_in_user_can_report_without_crash_token(self):
        marker = 'CRASHMARK-login-' + self.suffix
        r = self.post_crash(marker + ' boom', token=None,
                            auth=self.users['user'][1])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get('/api/admin/crash-reports',
                            query_string={'q': marker},
                            headers=self.auth('admin'))
        items = r.get_json()['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['user_id'], self.users['user'][0])

    def test_list_pagination_garbage_params_not_500(self):
        r = self.client.get('/api/admin/crash-reports',
                            query_string={'page': 'abc', 'size': 'xyz'},
                            headers=self.auth('admin'))
        self.assertEqual(r.status_code, 200)

    def test_retention_cap_prunes_oldest(self):
        import routes.crash_routes as crash_routes
        old = crash_routes.MAX_KEEP
        crash_routes.MAX_KEEP = 5
        try:
            for i in range(8):
                r = self.post_crash(f'CRASHMARK-keep-{self.suffix} {i}')
                self.assertEqual(r.status_code, 200)
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT COUNT(*) c FROM crash_reports")
                    self.assertLessEqual(cur.fetchone()['c'], 5)
            finally:
                conn.close()
        finally:
            crash_routes.MAX_KEEP = old


if __name__ == '__main__':
    unittest.main()
