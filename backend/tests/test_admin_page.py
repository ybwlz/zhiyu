# -*- coding: utf-8 -*-
"""App 管理员页后端：鉴权、邮箱脱敏、概览待办数。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin_page.py -v
"""
import os, secrets, sys, unittest, uuid
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash
from db import get_conn, init_db
from app import app
from routes.admin_routes import mask_email

class AdminPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids=[]
    @classmethod
    def tearDownClass(cls):
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s",(uid,))
                    cur.execute("DELETE FROM users WHERE id=%s",(uid,))
            conn.commit()
        finally: conn.close()
    def _user(self, role='user'):
        suffix=secrets.token_hex(4); username=f'adm-{role}-{suffix}'
        email=f'{username}@example.com'; conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname,email,email_verified,public_id,role) VALUES (%s,%s,%s,%s,1,%s,%s)",
                    (username,generate_password_hash('Pass12345'),f'管理{role}',email,secrets.token_hex(8),role))
                uid=cur.lastrowid
                tok=secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,session_id,user_id,device_name,platform,ip_address,last_seen_at,expires_at,created_at) VALUES (%s,%s,%s,'测试','android','127.0.0.1',%s,%s,%s)",
                    (tok,str(uuid.uuid4()),uid,datetime.now(),datetime.now()+timedelta(days=30),datetime.now()))
            conn.commit()
        finally: conn.close()
        self.uids.append(uid); return uid,email,tok
    def test_mask(self):
        self.assertEqual(mask_email('yao123@qq.com'),'y***@qq.com')
        self.assertEqual(mask_email(''),'')
    def test_auth_and_masking(self):
        _,_,admin_tok=self._user('admin')
        uid,email,user_tok=self._user('user')
        h={'Authorization':f'Bearer {user_tok}'}
        self.assertEqual(self.client.get('/api/admin/stats',headers=h).status_code,403)
        self.assertEqual(self.client.get('/api/admin/users',headers=h).status_code,403)
        self.assertEqual(self.client.get('/api/admin/stats').status_code,401)
        ha={'Authorization':f'Bearer {admin_tok}'}
        r=self.client.get('/api/admin/stats',headers=ha)
        self.assertEqual(r.status_code,200)
        self.assertIn('feedback_pending',r.get_json()); self.assertIn('banned_users',r.get_json())
        r=self.client.get(f'/api/admin/users?q={email.split("@")[0]}',headers=ha)
        self.assertEqual(r.status_code,200)
        items=r.get_json()['items']; self.assertTrue(items)
        self.assertNotIn(email,str(items)); self.assertIn('***@example.com',str(items))
        self.assertNotIn('password',str(items).lower())
if __name__=='__main__': unittest.main()
