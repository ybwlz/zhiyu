# -*- coding: utf-8 -*-
"""通知偏好真接口 + 管理后台第三刀后端校验。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_notification_prefs.py -v
口径：默认全开；关掉的类别不再生成新通知、列表与未读数也不显（旧通知不删，
重新打开还在）；系统通知（admin_notice/admin_coins/redeem）不可关。
"""
import os, secrets, sys, unittest, uuid
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash
from db import get_conn, init_db
from app import app
from utils import notify


class NotificationPrefsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM user_notification_prefs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, role='user'):
        suffix = secrets.token_hex(4); username = f'np-{role}-{suffix}'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,email,email_verified,public_id,role) VALUES (%s,%s,%s,%s,1,%s,%s)",
                    (username, generate_password_hash('Pass12345'), f'通知{role}',
                     f'{username}@example.com', secrets.token_hex(8), role))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token,session_id,user_id,device_name,platform,ip_address,last_seen_at,expires_at,created_at) VALUES (%s,%s,%s,'测试','web','127.0.0.1',%s,%s,%s)",
                    (tok, str(uuid.uuid4()), uid, datetime.now(),
                     datetime.now() + timedelta(days=30), datetime.now()))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': f'Bearer {tok}'}

    def test_prefs_auth_and_defaults(self):
        self.assertEqual(self.client.get('/api/notifications/prefs').status_code, 401)
        self.assertEqual(self.client.put('/api/notifications/prefs', json={}).status_code, 401)
        _, h = self._user()
        r = self.client.get('/api/notifications/prefs', headers=h)
        self.assertEqual(r.status_code, 200)
        prefs = r.get_json()['prefs']
        for k in ('like', 'favorite', 'comment', 'message', 'friend_request', 'updates', 'digest'):
            self.assertIs(prefs[k], True, k)

    def test_put_partial_validate_and_isolation(self):
        uid, h = self._user()
        _, h2 = self._user()
        r = self.client.put('/api/notifications/prefs', json={'like': False}, headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertIs(r.get_json()['prefs']['like'], False)
        self.assertIs(r.get_json()['prefs']['comment'], True)
        # 别人不受影响（只改自己的）
        r2 = self.client.get('/api/notifications/prefs', headers=h2)
        self.assertIs(r2.get_json()['prefs']['like'], True)
        # 未知键 / 非布尔 / 系统通知不可关 → 400 明说
        self.assertEqual(self.client.put('/api/notifications/prefs',
                                         json={'nope': False}, headers=h).status_code, 400)
        self.assertEqual(self.client.put('/api/notifications/prefs',
                                         json={'like': 'yes'}, headers=h).status_code, 400)
        self.assertEqual(self.client.put('/api/notifications/prefs',
                                         json={'admin_notice': False}, headers=h).status_code, 400)

    def test_disabled_type_not_created_and_hidden(self):
        uid, h = self._user()
        actor, _ = self._user()
        conn = get_conn()
        try:
            notify(conn, uid, actor, 'like')      # 开着：生成
            notify(conn, uid, actor, 'comment')   # 开着：生成
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/notifications', headers=h)
        types = [n['type'] for n in r.get_json()['list']]
        self.assertIn('like', types); self.assertIn('comment', types)
        self.assertEqual(r.get_json()['unread'], 2)
        # 关掉点赞：旧的列表/未读不显，新的不再生成；评论照常
        self.client.put('/api/notifications/prefs', json={'like': False}, headers=h)
        conn = get_conn()
        try:
            notify(conn, uid, actor, 'like')
            notify(conn, uid, actor, 'comment')
            conn.commit()
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM notifications WHERE user_id=%s AND type='like'", (uid,))
                self.assertEqual(cur.fetchone()['c'], 1, '关掉后不应再生成新点赞通知（旧的不删）')
        finally:
            conn.close()
        r = self.client.get('/api/notifications', headers=h)
        types = [n['type'] for n in r.get_json()['list']]
        self.assertNotIn('like', types)
        self.assertEqual(types.count('comment'), 2)
        self.assertEqual(r.get_json()['unread'], 2)
        # 重新打开：旧点赞通知还在
        self.client.put('/api/notifications/prefs', json={'like': True}, headers=h)
        r = self.client.get('/api/notifications', headers=h)
        self.assertIn('like', [n['type'] for n in r.get_json()['list']])

    def test_admin_input_validation(self):
        _, ha = self._user('admin')
        uid, _ = self._user()
        # 非数字金额不再 500
        r = self.client.post('/api/admin/coins/grant', json={'user_id': uid, 'amount': 'abc'}, headers=ha)
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/admin/codes/generate', json={'amount': 'abc', 'count': 1}, headers=ha)
        self.assertEqual(r.status_code, 400)
        # 负有效期不再生成出生即过期的码
        r = self.client.post('/api/admin/codes/generate', json={'amount': 10, 'count': 1, 'days': -3}, headers=ha)
        self.assertEqual(r.status_code, 400)
        # 空收件人不再假成功
        r = self.client.post('/api/admin/notices', json={'target': [], 'content': 'hi'}, headers=ha)
        self.assertEqual(r.status_code, 400)
        # 历史通知给人数口径，不再是 xN 原始串
        r = self.client.get('/api/admin/notices/history', headers=ha)
        self.assertEqual(r.status_code, 200)
        for it in r.get_json()['items']:
            self.assertIn('sent_count', it)
            self.assertIsInstance(it['sent_count'], int)


if __name__ == '__main__':
    unittest.main()
