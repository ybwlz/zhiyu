# -*- coding: utf-8 -*-
"""兑换码有效期天数封顶：超大 days 以前 timedelta 溢出直接 500，
现在明说 400；3650 天内照常生成。跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin_codes_days_cap_1228.py -v
"""
import os, secrets, sys, unittest, uuid
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash
from db import get_conn, init_db
from app import app


class AdminCodesDaysCapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []; cls.codes = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for c in cls.codes:
                    cur.execute("DELETE FROM redeem_codes WHERE code=%s", (c,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _admin(self):
        suffix = secrets.token_hex(4); username = f'days-{suffix}'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname,email,email_verified,public_id,role) VALUES (%s,%s,%s,%s,1,%s,'admin')",
                            (username, generate_password_hash('Pass12345'), '天数',
                             f'{username}@example.com', secrets.token_hex(8)))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,session_id,user_id,device_name,platform,ip_address,last_seen_at,expires_at,created_at) VALUES (%s,%s,%s,'测试','android','127.0.0.1',%s,%s,%s)",
                            (tok, str(uuid.uuid4()), uid, datetime.now(),
                             datetime.now() + timedelta(days=30), datetime.now()))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid); return {'Authorization': f'Bearer {tok}'}

    def test_huge_days_400_not_500(self):
        h = self._admin()
        r = self.client.post('/api/admin/codes/generate', headers=h,
                             json={'amount': 10, 'count': 1, 'days': 999999999})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True)[:200])
        self.assertIn('3650', r.get_json()['error'])
        r = self.client.post('/api/admin/codes/generate', headers=h,
                             json={'amount': 10, 'count': 1, 'days': 3651})
        self.assertEqual(r.status_code, 400)

    def test_normal_days_still_works(self):
        h = self._admin()
        r = self.client.post('/api/admin/codes/generate', headers=h,
                             json={'amount': 10, 'count': 1, 'days': 3650})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True)[:200])
        self.codes += r.get_json()['codes']
