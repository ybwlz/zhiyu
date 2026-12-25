# -*- coding: utf-8 -*-
"""管理后台兑换码作废：未使用的可作废（防泄露）、已使用的不能删、普通用户无权限。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin_codes_revoke.py -v
"""
import os, secrets, sys, unittest, uuid
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash
from db import get_conn, init_db
from app import app


class AdminCodesRevokeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []; cls.code_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for cid in cls.code_ids:
                    cur.execute("DELETE FROM redeem_codes WHERE id=%s", (cid,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, role='user'):
        suffix = secrets.token_hex(4); username = f'code-{role}-{suffix}'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname,email,email_verified,public_id,role) VALUES (%s,%s,%s,%s,1,%s,%s)",
                            (username, generate_password_hash('Pass12345'), f'码{role}',
                             f'{username}@example.com', secrets.token_hex(8), role))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,session_id,user_id,device_name,platform,ip_address,last_seen_at,expires_at,created_at) VALUES (%s,%s,%s,'测试','android','127.0.0.1',%s,%s,%s)",
                            (tok, str(uuid.uuid4()), uid, datetime.now(),
                             datetime.now() + timedelta(days=30), datetime.now()))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid); return uid, tok

    def _code(self, created_by, used_by=None):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO redeem_codes (code, amount, created_by, used_by) VALUES (%s,100,%s,%s)",
                            ('TEST' + secrets.token_hex(4).upper(), created_by, used_by))
                cid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.code_ids.append(cid); return cid

    def test_revoke_unused_only(self):
        admin_id, admin_tok = self._user('admin')
        user_id, user_tok = self._user('user')
        ha = {'Authorization': f'Bearer {admin_tok}'}
        hu = {'Authorization': f'Bearer {user_tok}'}
        unused = self._code(admin_id)
        used = self._code(admin_id, used_by=user_id)
        # 普通用户无权限
        self.assertEqual(self.client.delete(f'/api/admin/codes/{unused}', headers=hu).status_code, 403)
        # 已使用的不能作废（保留兑换记录）
        r = self.client.delete(f'/api/admin/codes/{used}', headers=ha)
        self.assertEqual(r.status_code, 400)
        # 不存在 404
        self.assertEqual(self.client.delete('/api/admin/codes/999999999', headers=ha).status_code, 404)
        # 未使用的作废成功且列表里消失
        r = self.client.delete(f'/api/admin/codes/{unused}', headers=ha)
        self.assertEqual(r.status_code, 200)
        items = self.client.get('/api/admin/codes?size=50', headers=ha).get_json()['items']
        self.assertNotIn(unused, [i['id'] for i in items])


if __name__ == '__main__':
    unittest.main()
