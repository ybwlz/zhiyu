# -*- coding: utf-8 -*-
"""通知中心后端：分页 has_more、分类 types 筛选、ids 批量已读/删除只动本人。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_notification_center.py -v
"""
import os, secrets, sys, unittest, uuid
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash
from db import get_conn, init_db
from app import app


class NotificationCenterTest(unittest.TestCase):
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
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self):
        suffix = secrets.token_hex(4); username = f'nc-{suffix}'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,email,email_verified,public_id,role) VALUES (%s,%s,%s,%s,1,%s,'user')",
                    (username, generate_password_hash('Pass12345'), '通知中心',
                     f'{username}@example.com', secrets.token_hex(8)))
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

    def _noti(self, uid, ntype='like'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO notifications (user_id,actor_id,type) VALUES (%s,%s,%s)", (uid, uid, ntype))
                nid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return nid

    def test_pagination_and_types(self):
        uid, h = self._user()
        for _ in range(3):
            self._noti(uid, 'like')
        self._noti(uid, 'comment')
        r = self.client.get('/api/notifications?limit=2&offset=0', headers=h)
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(len(d['list']), 2)
        self.assertTrue(d['has_more'])
        self.assertEqual(d['unread'], 4)
        r = self.client.get('/api/notifications?limit=2&offset=2', headers=h)
        d = r.get_json()
        self.assertEqual(len(d['list']), 2)
        self.assertFalse(d['has_more'])
        r = self.client.get('/api/notifications?types=comment,reply', headers=h)
        d = r.get_json()
        self.assertEqual(len(d['list']), 1)
        self.assertEqual(d['list'][0]['type'], 'comment')
        # 2026-12-28 起带 types 时 unread 只数该 types（App 互动 tab
        # 不再客户端扣账）；不带 types 仍是全局未读，见上面 unread=4。
        self.assertEqual(d['unread'], 1)

    def test_batch_read_delete_only_own(self):
        uid, h = self._user()
        other, _ = self._user()
        a = self._noti(uid); b = self._noti(uid); c = self._noti(other)
        r = self.client.post('/api/notifications/read', json={'ids': [a, c]}, headers=h)
        self.assertEqual(r.status_code, 200)
        d = self.client.get('/api/notifications', headers=h).get_json()
        by_id = {n['id']: n for n in d['list']}
        self.assertEqual(by_id[a]['is_read'], 1)
        self.assertEqual(by_id[b]['is_read'], 0)
        r = self.client.post('/api/notifications/delete', json={'ids': [a, b, c]}, headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['deleted'], 2)
        # 别人的通知还在
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM notifications WHERE id=%s", (c,))
                self.assertEqual(cur.fetchone()['c'], 1)
        finally:
            conn.close()
        r = self.client.post('/api/notifications/delete', json={'ids': []}, headers=h)
        self.assertEqual(r.status_code, 400)


if __name__ == '__main__':
    unittest.main()
