# -*- coding: utf-8 -*-
"""AI 设置与自带密钥：模型/联网/额度、密钥加密只回尾号、无效密钥人话报错、
自带密钥不限额度且走自己密钥。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_settings.py -v
"""
import os
import secrets
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('AI_KEY_ENCRYPTION_SECRET', 'test-secret-for-ai-settings')

from werkzeug.security import generate_password_hash  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
import ai_user_settings  # noqa: E402
from routes import ai_settings_routes  # noqa: E402

FAKE_KEY = 'sk-testfake-key-1234567890abcd'


class AiSettingsTest(unittest.TestCase):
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
                    cur.execute("DELETE FROM user_ai_settings WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, tag, ai_used=0):
        suffix = secrets.token_hex(4)
        username = f'aiset-{tag}-{suffix}'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, email, "
                    "email_verified, public_id, ai_used) VALUES (%s,%s,%s,%s,1,%s,%s)",
                    (username, generate_password_hash('Pass12345'), f'AI设置{tag}',
                     f'{username}@example.com', secrets.token_hex(8), ai_used))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s,%s,DATE_ADD(NOW(), INTERVAL 30 DAY))", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def test_get_defaults_and_quota(self):
        uid, h = self._user('get', ai_used=3)
        r = self.client.get('/api/ai/settings', headers=h)
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d['model_id'], 'deepseek-v4-flash')
        self.assertTrue(d['web_search_enabled'])
        self.assertEqual(d['quota']['used'], 3)
        self.assertFalse(d['quota']['unlimited'])
        self.assertFalse(d['byok']['configured'])
        caps = {m['id']: m['capabilities'] for m in d['models']}
        self.assertTrue(caps['deepseek-v4-flash']['web_search'])
        self.assertFalse(caps['deepseek-v4-flash']['vision'])
        self.assertTrue(caps['deepseek-chat']['vision'])
        self.assertFalse(caps['deepseek-chat']['file_generation'])

    def test_put_model_and_web_toggle(self):
        uid, h = self._user('put')
        r = self.client.put('/api/ai/settings', headers=h, json={
            'model_id': 'deepseek-chat', 'web_search_enabled': False})
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d['model_id'], 'deepseek-chat')
        self.assertFalse(d['web_search_enabled'])
        r = self.client.put('/api/ai/settings', headers=h,
                            json={'model_id': 'no-such-model'})
        self.assertEqual(r.status_code, 400)
        cred = ai_user_settings.resolve_ai_credential(uid)
        self.assertEqual(cred['model_id'], 'deepseek-chat')
        self.assertFalse(cred['web_search'])

    def test_byok_save_encrypted_tail_only_and_unlimited(self):
        uid, h = self._user('byok', ai_used=999)
        with patch.object(ai_settings_routes, 'validate_byok_key',
                          return_value=(True, '')):
            r = self.client.put('/api/ai/settings/byok', headers=h,
                                json={'api_key': FAKE_KEY})
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        self.assertNotIn(FAKE_KEY, body)
        d = r.get_json()
        self.assertTrue(d['byok']['configured'])
        self.assertEqual(d['byok']['key_tail'], FAKE_KEY[-4:])
        self.assertTrue(d['byok']['enabled'])
        self.assertTrue(d['quota']['unlimited'])
        # 库里是密文不是明文
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT byok_key_enc FROM user_ai_settings WHERE user_id=%s", (uid,))
                enc = cur.fetchone()['byok_key_enc']
        finally:
            conn.close()
        self.assertNotIn(FAKE_KEY, enc)
        cred = ai_user_settings.resolve_ai_credential(uid)
        self.assertEqual(cred['api_key'], FAKE_KEY)
        self.assertTrue(cred['unlimited'])
        # 关掉自带密钥 → 回平台口径
        r = self.client.put('/api/ai/settings', headers=h,
                            json={'byok_enabled': False})
        self.assertFalse(r.get_json()['quota']['unlimited'])
        # 删除
        r = self.client.delete('/api/ai/settings/byok', headers=h)
        self.assertFalse(r.get_json()['byok']['configured'])

    def test_byok_invalid_key_human_error_not_saved(self):
        uid, h = self._user('bad')
        with patch.object(ai_settings_routes, 'validate_byok_key',
                          return_value=(False, '密钥无效，DeepSeek 那边不认这串密钥')):
            r = self.client.put('/api/ai/settings/byok', headers=h,
                                json={'api_key': FAKE_KEY})
        self.assertEqual(r.status_code, 400)
        self.assertIn('密钥无效', r.get_json()['error'])
        self.assertNotIn(FAKE_KEY, r.get_data(as_text=True))
        d = self.client.get('/api/ai/settings', headers=h).get_json()
        self.assertFalse(d['byok']['configured'])

    def test_validate_key_format_and_401(self):
        ok, err = ai_user_settings.validate_byok_key('short')
        self.assertFalse(ok)
        self.assertIn('不对', err)
        import urllib.error
        def boom(req, timeout=15):
            raise urllib.error.HTTPError(req.full_url, 401, 'unauthorized', {}, None)
        with patch.object(ai_user_settings.urllib.request, 'urlopen', boom):
            ok, err = ai_user_settings.validate_byok_key(FAKE_KEY)
        self.assertFalse(ok)
        self.assertIn('密钥无效', err)
        self.assertNotIn(FAKE_KEY, err)

    def test_unauth_401(self):
        r = self.client.get('/api/ai/settings')
        self.assertEqual(r.status_code, 401)


if __name__ == '__main__':
    unittest.main()
