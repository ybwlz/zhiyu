# -*- coding: utf-8 -*-
"""通知 types-scoped 未读与全部已读（2026-12-28）。

背景：App 互动 tab 用 types 过滤但后端 unread 不跟 types，客户端只能
扣账；/notifications/read 不传 ids 会连系统通知一起清；互动未读超一页
时按 ids 全部已读清不完。口径：
- GET /api/notifications 带 types：unread 只数该 types；不带旧口径不变。
- POST /api/notifications/read 带 types（数组或逗号串）：只标该 types；
  不带旧口径（全部）不变；types 全非法 400，绝不顺手全清。
- mention：后端目前从不生成（无 @ 提醒生成侧），但进白名单——App
  「提到我」类传 types=mention 时回空列表+unread 0，而不是回全部。
- ids 全非法：400，不再误标全部已读（与 /api/notices/read 同口径）。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_noticescope_1228.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class NoticeScopeTest(unittest.TestCase):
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
                    cur.execute("DELETE FROM notifications WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self):
        sfx = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x',%s)", (f'ns-{sfx}', '范围'))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _noti(self, uid, typ, is_read=0):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO notifications (user_id,actor_id,type,is_read) "
                            "VALUES (%s,%s,%s,%s)", (uid, uid, typ, is_read))
                nid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return nid

    def _seed(self):
        uid, h = self._user()
        for _ in range(3):
            self._noti(uid, 'like')
        self._noti(uid, 'comment')
        self._noti(uid, 'admin_notice')   # 系统通知
        self._noti(uid, 'like', is_read=1)
        return uid, h

    def test_unread_scoped_by_types(self):
        uid, h = self._seed()
        d = self.client.get('/api/notifications', headers=h).get_json()
        self.assertEqual(d['unread'], 5)  # 不带 types 旧口径
        d = self.client.get('/api/notifications?types=like,comment', headers=h).get_json()
        self.assertEqual(d['unread'], 4)
        self.assertTrue(all(n['type'] in ('like', 'comment') for n in d['list']))
        d = self.client.get('/api/notifications?types=admin_notice', headers=h).get_json()
        self.assertEqual(d['unread'], 1)

    def test_mention_whitelisted_but_never_generated(self):
        uid, h = self._seed()
        d = self.client.get('/api/notifications?types=mention', headers=h).get_json()
        self.assertEqual(d['list'], [])
        self.assertEqual(d['unread'], 0)

    def test_unknown_types_only_returns_empty_not_all(self):
        uid, h = self._seed()
        d = self.client.get('/api/notifications?types=garbage', headers=h).get_json()
        self.assertEqual(d['list'], [])
        self.assertEqual(d['unread'], 0)

    def test_read_all_scoped_by_types(self):
        uid, h = self._seed()
        r = self.client.post('/api/notifications/read',
                             json={'types': ['like', 'comment']}, headers=h)
        self.assertEqual(r.status_code, 200)
        d = self.client.get('/api/notifications', headers=h).get_json()
        self.assertEqual(d['unread'], 1)  # 系统通知没被误清
        d = self.client.get('/api/notifications?types=admin_notice', headers=h).get_json()
        self.assertEqual(d['unread'], 1)

    def test_read_all_scoped_comma_string_and_beyond_page(self):
        uid, h = self._user()
        for _ in range(35):  # 超一页 30
            self._noti(uid, 'like')
        self._noti(uid, 'admin_notice')
        r = self.client.post('/api/notifications/read',
                             json={'types': 'like'}, headers=h)
        self.assertEqual(r.status_code, 200)
        d = self.client.get('/api/notifications', headers=h).get_json()
        self.assertEqual(d['unread'], 1)

    def test_read_without_types_old_behavior(self):
        uid, h = self._seed()
        r = self.client.post('/api/notifications/read', json={}, headers=h)
        self.assertEqual(r.status_code, 200)
        d = self.client.get('/api/notifications', headers=h).get_json()
        self.assertEqual(d['unread'], 0)

    def test_read_unknown_types_400_never_clears_all(self):
        uid, h = self._seed()
        r = self.client.post('/api/notifications/read',
                             json={'types': ['garbage']}, headers=h)
        self.assertEqual(r.status_code, 400)
        d = self.client.get('/api/notifications', headers=h).get_json()
        self.assertEqual(d['unread'], 5)

    def test_read_all_invalid_ids_400_never_clears_all(self):
        uid, h = self._seed()
        r = self.client.post('/api/notifications/read',
                             json={'ids': ['abc', None]}, headers=h)
        self.assertEqual(r.status_code, 400)
        d = self.client.get('/api/notifications', headers=h).get_json()
        self.assertEqual(d['unread'], 5)

    def test_read_ids_intersect_types(self):
        uid, h = self._seed()
        d = self.client.get('/api/notifications?types=admin_notice', headers=h).get_json()
        sys_id = d['list'][0]['id']
        # ids 里是系统通知但 types 限定 like：不许标
        r = self.client.post('/api/notifications/read',
                             json={'ids': [sys_id], 'types': ['like']}, headers=h)
        self.assertEqual(r.status_code, 200)
        d = self.client.get('/api/notifications', headers=h).get_json()
        self.assertEqual(d['unread'], 5)


if __name__ == '__main__':
    unittest.main()
