# -*- coding: utf-8 -*-
"""安全红线（2026-12-11）：响应不带密码/他人邮箱明文，本人邮箱脱敏；
设备席位手机/平板/电脑/网页每类只许 1 个，网页同浏览器 cookie 算一个，
不同浏览器踢旧并提醒。

跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest \
    tests/test_security_audit.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from utils import mask_email, mask_phone, scrub_sensitive  # noqa: E402
from auth import classify_device_category  # noqa: E402


class ScrubUnitTest(unittest.TestCase):
    def test_mask_and_scrub(self):
        self.assertEqual(mask_email('yao123@qq.com'), 'y***@qq.com')
        self.assertEqual(mask_phone('13812345678'), '138****5678')
        out = scrub_sensitive({
            'user': {'email': 'a@b.com', 'password_hash': 'x',
                     'phone': '13812345678', 'nickname': 'n'},
            'items': [{'password': 'p', 'email': 'c@d.com'}],
        })
        self.assertEqual(out['user']['email'], 'a***@b.com')
        self.assertNotIn('password_hash', out['user'])
        self.assertEqual(out['user']['phone'], '138****5678')
        self.assertNotIn('password', out['items'][0])
        self.assertEqual(out['items'][0]['email'], 'c***@d.com')

    def test_classify(self):
        self.assertEqual(classify_device_category(None, 'android', 'x', '手机'), 'phone')
        self.assertEqual(classify_device_category(None, 'android', 'x', '小米 Pad'), 'tablet')
        self.assertEqual(classify_device_category(None, 'windows', 'x', '电脑'), 'desktop')
        self.assertEqual(
            classify_device_category(None, None, 'Mozilla/5.0 (Windows NT)', ''), 'web')
        self.assertEqual(classify_device_category('tablet', 'android', '', ''), 'tablet')


class SecurityAuditTest(unittest.TestCase):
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
                    cur.execute("DELETE FROM revoked_tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, tag, role='user'):
        suffix = secrets.token_hex(4)
        username = f'sec-{tag}-{suffix}'
        email = f'{username}@example.com'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, role, nickname, "
                    "email, email_verified, public_id) VALUES (%s,%s,%s,%s,%s,1,%s)",
                    (username, generate_password_hash('Pass12345'), role,
                     f'安全{tag}', email, secrets.token_hex(8)))
                uid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return {'uid': uid, 'username': username, 'email': email}

    def _login(self, u, **kw):
        body = {'email': u['email'], 'password': 'Pass12345'}
        body.update(kw.pop('json', {}))
        return self.client.post('/api/auth/login', json=body, **kw)

    def test_login_and_me_mask_email_no_password(self):
        u = self._user('mask')
        r = self._login(u, json={'platform': 'android', 'device_name': '手机'})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertNotIn(u['email'].encode(), r.data)
        self.assertNotIn(b'password', r.data)
        data = r.get_json()
        self.assertTrue(data['user']['email'].endswith('@example.com'))
        self.assertIn('***', data['user']['email'])
        r2 = self.client.get('/api/auth/me',
                             headers={'Authorization': 'Bearer ' + data['token']})
        self.assertEqual(r2.status_code, 200, r2.data[:300])
        self.assertNotIn(u['email'].encode(), r2.data)
        self.assertNotIn(b'password_hash', r2.data)

    def test_other_profile_and_admin_list_no_plaintext_email(self):
        victim = self._user('victim')
        admin = self._user('admin', role='admin')
        r = self.client.get(f"/api/users/{victim['uid']}")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertNotIn(victim['email'].encode(), r.data)
        self.assertNotIn('email', r.get_json())
        ra = self._login(admin, json={'platform': 'android'})
        tok = ra.get_json()['token']
        r2 = self.client.get('/api/admin/users?q=' + victim['username'],
                             headers={'Authorization': 'Bearer ' + tok})
        self.assertEqual(r2.status_code, 200, r2.data[:300])
        self.assertNotIn(victim['email'].encode(), r2.data)
        self.assertNotIn(b'password', r2.data)

    def test_phone_seat_kicks_old_with_notice(self):
        u = self._user('seat')
        r1 = self._login(u, json={'platform': 'android', 'device_name': '旧手机'})
        tok1 = r1.get_json()['token']
        r2 = self._login(u, json={'platform': 'android', 'device_name': '新手机'})
        data2 = r2.get_json()
        self.assertEqual(data2['seat']['device_category'], 'phone')
        self.assertEqual(data2['seat']['kicked'], 1)
        self.assertTrue(data2['seat']['notice'])
        # 旧手机被踢且收到明确提醒
        ro = self.client.get('/api/auth/me',
                             headers={'Authorization': 'Bearer ' + tok1})
        self.assertEqual(ro.status_code, 401)
        self.assertEqual(ro.get_json()['error'], 'session_revoked')
        self.assertIn('下线', ro.get_json()['message'])
        # 平板是另一类，不受影响
        r3 = self._login(u, json={'platform': 'android', 'device_type': 'tablet',
                                  'device_name': '平板'})
        self.assertEqual(r3.get_json()['seat']['kicked'], 0)
        rn = self.client.get('/api/auth/me', headers={
            'Authorization': 'Bearer ' + data2['token']})
        self.assertEqual(rn.status_code, 200)

    def test_web_same_browser_cookie_one_seat_other_browser_kicks(self):
        u = self._user('web')
        ua = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0) Chrome/120'}
        r1 = self._login(u, headers=ua)
        self.assertEqual(r1.get_json()['seat']['device_category'], 'web')
        cookie = r1.headers.get('Set-Cookie', '')
        self.assertIn('zhiyu_browser_id=', cookie)
        browser_id = cookie.split('zhiyu_browser_id=')[1].split(';')[0]
        tok1 = r1.get_json()['token']
        # 同浏览器新窗口再登录：替换、不算踢人
        r2 = self._login(u, headers={**ua, 'Cookie': f'zhiyu_browser_id={browser_id}'})
        self.assertEqual(r2.get_json()['seat']['kicked'], 0)
        tok2 = r2.get_json()['token']
        # 不同浏览器：踢旧并提醒（新客户端=没有旧 cookie）
        other = app.test_client()
        r3 = other.post('/api/auth/login', json={
            'email': u['email'], 'password': 'Pass12345'}, headers=ua)
        self.assertEqual(r3.get_json()['seat']['kicked'], 1)
        ro = self.client.get('/api/auth/me',
                             headers={'Authorization': 'Bearer ' + tok2})
        self.assertEqual(ro.status_code, 401)
        self.assertEqual(ro.get_json()['error'], 'session_revoked')
        self.assertNotEqual(tok1, tok2)


if __name__ == '__main__':
    unittest.main()
