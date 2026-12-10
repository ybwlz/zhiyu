# -*- coding: utf-8 -*-
"""登录态维护：滑动续期、登录设备列表/下线、改密与退出失效。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest \
    tests/test_auth_sessions.py -v
连本地开发库，测试用户/令牌均自建并清理。
"""
import os
import secrets
import sys
import unittest
import uuid
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class AuthSessionsTest(unittest.TestCase):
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

    def _user(self, tag):
        suffix = secrets.token_hex(4)
        username = f'sess-{tag}-{suffix}'
        email = f'{username}@example.com'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, email, "
                    "email_verified, public_id) VALUES (%s,%s,%s,%s,1,%s)",
                    (username, generate_password_hash('OldPass123'),
                     f'会话{tag}', email, secrets.token_hex(8)))
                uid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return {'uid': uid, 'username': username, 'email': email}

    def _token(self, uid, *, expires_days=30, created_days_ago=0,
               device='测试手机'):
        tok = secrets.token_hex(24)
        sid = str(uuid.uuid4())
        now = datetime.now()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO tokens (token, session_id, user_id, device_name, "
                    "platform, ip_address, last_seen_at, expires_at, created_at) "
                    "VALUES (%s,%s,%s,%s,'android','127.0.0.1',%s,%s,%s)",
                    (tok, sid, uid, device,
                     now - timedelta(days=1),
                     now + timedelta(days=expires_days),
                     now - timedelta(days=created_days_ago)))
            conn.commit()
        finally:
            conn.close()
        return tok, sid

    @staticmethod
    def _hdr(tok):
        return {'Authorization': 'Bearer ' + tok}

    def _expires(self, tok):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT expires_at FROM tokens WHERE token=%s", (tok,))
                row = cur.fetchone()
                return row['expires_at'] if row else None
        finally:
            conn.close()

    def test_login_returns_session_and_device_metadata(self):
        u = self._user('login')
        r = self.client.post('/api/auth/login', json={
            'email': u['email'], 'password': 'OldPass123',
            'device_name': '姚博文的手机', 'platform': 'android',
        }, headers={'User-Agent': 'ZhiyuTest/Android'})
        self.assertEqual(r.status_code, 200, r.data[:300])
        data = r.get_json()
        self.assertTrue(data['token'])
        self.assertEqual(data['session']['device_name'], '姚博文的手机')
        self.assertEqual(data['session']['platform'], 'android')
        self.assertTrue(data['session']['session_id'])
        self.assertTrue(data['session']['expires_at'])

    def test_active_session_sliding_renewal(self):
        u = self._user('renew')
        tok, _sid = self._token(u['uid'], expires_days=2)
        before = self._expires(tok)
        r = self.client.post('/api/auth/refresh', headers=self._hdr(tok))
        self.assertEqual(r.status_code, 200, r.data[:300])
        after = self._expires(tok)
        self.assertGreater(after, before + timedelta(days=20))
        self.assertEqual(r.get_json()['session']['is_current'], True)

    def test_absolute_cap_stops_renewal(self):
        u = self._user('cap')
        tok, _sid = self._token(
            u['uid'], expires_days=1, created_days_ago=89)
        r = self.client.get('/api/auth/me', headers=self._hdr(tok))
        self.assertEqual(r.status_code, 200, r.data[:300])
        # 最多延到首次登录后 90 天，不会再给满 30 天。
        self.assertLess(self._expires(tok), datetime.now() + timedelta(days=2))

    def test_sessions_list_and_revoke_other(self):
        u = self._user('list')
        tok1, _sid1 = self._token(u['uid'], device='本机')
        tok2, sid2 = self._token(u['uid'], device='平板')
        r = self.client.get('/api/auth/sessions', headers=self._hdr(tok1))
        self.assertEqual(r.status_code, 200, r.data[:300])
        sessions = r.get_json()['sessions']
        self.assertEqual(len(sessions), 2)
        self.assertEqual(sum(1 for s in sessions if s['is_current']), 1)
        # 列表绝不暴露 token 本身。
        self.assertNotIn(tok1, r.get_data(as_text=True))
        self.assertNotIn(tok2, r.get_data(as_text=True))

        r = self.client.delete(f'/api/auth/sessions/{sid2}',
                               headers=self._hdr(tok1))
        self.assertEqual(r.status_code, 200, r.data[:300])
        r = self.client.get('/api/auth/me', headers=self._hdr(tok2))
        self.assertEqual(r.status_code, 401)

    def test_revoke_others_and_logout_really_invalidates(self):
        u = self._user('logout')
        tok1, _ = self._token(u['uid'], device='本机')
        tok2, _ = self._token(u['uid'], device='电脑')
        r = self.client.post('/api/auth/sessions/revoke-others',
                             headers=self._hdr(tok1))
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['revoked'], 1)
        self.assertEqual(
            self.client.get('/api/auth/me', headers=self._hdr(tok2)).status_code,
            401)

        r = self.client.post('/api/auth/logout', headers=self._hdr(tok1))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            self.client.get('/api/auth/me', headers=self._hdr(tok1)).status_code,
            401)

    def test_change_password_revokes_other_sessions(self):
        u = self._user('password')
        tok1, _ = self._token(u['uid'], device='本机')
        tok2, _ = self._token(u['uid'], device='旧手机')
        r = self.client.post('/api/auth/change-password', json={
            'old_password': 'OldPass123', 'new_password': 'NewPass123',
        }, headers=self._hdr(tok1))
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(
            self.client.get('/api/auth/me', headers=self._hdr(tok1)).status_code,
            200)
        self.assertEqual(
            self.client.get('/api/auth/me', headers=self._hdr(tok2)).status_code,
            401)


if __name__ == '__main__':
    unittest.main()
