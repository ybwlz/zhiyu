# -*- coding: utf-8 -*-
"""登录防刷：连错出图形验证码、再错锁定（密码对也拒）、验证码对放行、
成功清计数、注册防刷。跑法（backend 目录）：
DB_HOST=127.0.0.1 <venv>/python -m pytest tests/test_login_hardening.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

import login_guard  # noqa: E402
from auth import EMAIL_CODES  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

IP = {'X-Forwarded-For': '203.0.113.77'}


class LoginHardeningTest(unittest.TestCase):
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

    def setUp(self):
        login_guard._RECORDS.clear()
        login_guard._CAPTCHAS.clear()
        suffix = secrets.token_hex(4)
        self.email = f'guard-{suffix}@example.com'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, email, public_id) "
                    "VALUES (%s,%s,%s,%s,%s)",
                    (f'guard-{suffix}', generate_password_hash('right-pass'),
                     '防刷测试', self.email, secrets.token_hex(6)))
                self.uids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()

    def _login(self, password, **extra):
        return self.client.post('/api/auth/login', headers=IP, json={
            'email': self.email, 'password': password, **extra})

    def _captcha(self):
        r = self.client.get('/api/auth/captcha')
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertTrue(data['image'])  # base64 PNG
        return data['captcha_id'], login_guard._CAPTCHAS[data['captcha_id']]['answer']

    def test_wrong_passwords_trigger_captcha_then_correct_captcha_passes(self):
        # 前两次错：不要验证码
        for _ in range(2):
            r = self._login('wrong')
            self.assertEqual(r.status_code, 401)
            self.assertFalse(r.get_json()['captcha_required'])
        # 第三次错：开始要验证码
        r = self._login('wrong')
        self.assertEqual(r.status_code, 401)
        self.assertTrue(r.get_json()['captcha_required'])
        # 密码对但没填验证码：拒绝
        r = self._login('right-pass')
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()['captcha_required'])
        # 验证码填错：拒绝（且该验证码作废）
        cid, _ans = self._captcha()
        r = self._login('right-pass', captcha_id=cid, captcha='XXXX')
        self.assertEqual(r.status_code, 400)
        # 验证码对 + 密码对：放行，并清计数
        cid, ans = self._captcha()
        r = self._login('right-pass', captcha_id=cid, captcha=ans.lower())
        self.assertEqual(r.status_code, 200, r.get_json())
        # 清计数后错一次不要验证码
        r = self._login('wrong')
        self.assertEqual(r.status_code, 401)
        self.assertFalse(r.get_json()['captcha_required'])

    def test_lockout_rejects_even_correct_password(self):
        for _ in range(3):
            self._login('wrong')
        # 已要验证码阶段继续错（带对验证码、错密码）累计到 8 次锁定
        for _ in range(5):
            cid, ans = self._captcha()
            r = self._login('wrong', captcha_id=cid, captcha=ans)
        self.assertEqual(r.status_code, 429)
        self.assertGreater(r.get_json()['retry_after_seconds'], 0)
        self.assertIn('分钟', r.get_json()['error'])
        # 锁定期间密码+验证码都对也拒绝
        cid, ans = self._captcha()
        r = self._login('right-pass', captcha_id=cid, captcha=ans)
        self.assertEqual(r.status_code, 429)

    def test_register_ip_throttle_requires_captcha(self):
        headers = {'X-Forwarded-For': '203.0.113.88'}
        # 前 5 次尝试（邮箱验证码错）不要图形验证码
        for i in range(5):
            email = f'reg-{secrets.token_hex(3)}@example.com'
            from datetime import datetime, timedelta
            EMAIL_CODES[email] = {'code': '123456',
                                  'expires': datetime.now() + timedelta(minutes=10),
                                  'last_sent': datetime.now()}
            r = self.client.post('/api/auth/register', headers=headers, json={
                'email': email, 'password': 'secret1', 'code': '000000'})
            self.assertEqual(r.status_code, 400)
            self.assertNotIn('captcha_required', r.get_json())
        # 第 6 次：要图形验证码
        email = f'reg-{secrets.token_hex(3)}@example.com'
        from datetime import datetime, timedelta
        EMAIL_CODES[email] = {'code': '123456',
                              'expires': datetime.now() + timedelta(minutes=10),
                              'last_sent': datetime.now()}
        r = self.client.post('/api/auth/register', headers=headers, json={
            'email': email, 'password': 'secret1', 'code': '000000'})
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.get_json()['captcha_required'])
        # 带对图形验证码后回到正常校验（邮箱验证码错）
        cid, ans = self._captcha()
        r = self.client.post('/api/auth/register', headers=headers, json={
            'email': email, 'password': 'secret1', 'code': '000000',
            'captcha_id': cid, 'captcha': ans})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error'], '验证码错误')


if __name__ == '__main__':
    unittest.main()
