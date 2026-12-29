# -*- coding: utf-8 -*-
"""网页通知中心复走后端（2026-12-29）。

- GET /api/notifications 回 unread_by_type：tab 徽标按类数、各类不重叠，
  带 types 筛选时 by_type 仍是全量（切 tab 不跳数），偏好关掉的类不计。
- 读完私信（打开会话）清掉该对方的 message 通知：消息未读与通知未读
  不双计；别人的 message 通知不动。
- 打开群聊清掉本群 mention 通知；别群/评论 mention 不动。
- messages/read-all 同步清 message 通知。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_notices1229.py -v
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Notices1229Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.gids = [], []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for gid in cls.gids:
                    cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s", (uid, uid))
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
                            "VALUES (%s,'x',%s)", (f'nt29-{sfx}', '通知'))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _noti(self, uid, actor, typ, extra=None):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO notifications (user_id,actor_id,type,extra) "
                            "VALUES (%s,%s,%s,%s)",
                            (uid, actor, typ, json.dumps(extra) if extra else None))
                nid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return nid

    def _is_read(self, nid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT is_read FROM notifications WHERE id=%s", (nid,))
                return cur.fetchone()['is_read']
        finally:
            conn.close()

    def test_unread_by_type_full_even_when_filtered(self):
        uid, h = self._user()
        for _ in range(2):
            self._noti(uid, uid, 'like')
        self._noti(uid, uid, 'admin_notice')
        self._noti(uid, uid, 'message')
        r = self.client.get('/api/notifications?types=like,favorite', headers=h)
        self.assertEqual(r.status_code, 200, r.data)
        d = r.get_json()
        self.assertEqual(d['unread'], 2)
        self.assertEqual(d.get('unread_by_type'),
                         {'like': 2, 'admin_notice': 1, 'message': 1}, d)

    def test_read_dm_clears_message_noti_from_peer_only(self):
        me, h = self._user()
        peer, _ = self._user()
        other, _ = self._user()
        n1 = self._noti(me, peer, 'message')
        n2 = self._noti(me, other, 'message')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO messages (sender_id,receiver_id,content) "
                            "VALUES (%s,%s,'hi')", (peer, me))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get(f'/api/messages?with={peer}', headers=h)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self._is_read(n1), 1, '读完私信通知还未读=双计')
        self.assertEqual(self._is_read(n2), 0, '别人的私信通知被误清')

    def test_open_group_clears_that_group_mention_only(self):
        me, h = self._user()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO chat_groups (name,owner_id) VALUES ('群A',%s)", (me,))
                gid = cur.lastrowid
                cur.execute("INSERT INTO chat_group_members (group_id,user_id) VALUES (%s,%s)",
                            (gid, me))
            conn.commit()
        finally:
            conn.close()
        self.gids.append(gid)
        n1 = self._noti(me, me, 'mention', {'kind': 'group', 'group_id': gid, 'message_id': 1})
        n2 = self._noti(me, me, 'mention', {'kind': 'group', 'group_id': gid + 99999})
        n3 = self._noti(me, me, 'mention', {'comment_id': 5})
        r = self.client.get(f'/api/groups/{gid}/messages', headers=h)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self._is_read(n1), 1, '进群后本群@通知还未读=双计')
        self.assertEqual(self._is_read(n2), 0)
        self.assertEqual(self._is_read(n3), 0)

    def test_read_all_messages_clears_message_noti(self):
        me, h = self._user()
        peer, _ = self._user()
        n1 = self._noti(me, peer, 'message')
        n2 = self._noti(me, peer, 'like')
        r = self.client.post('/api/messages/read-all', headers=h)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self._is_read(n1), 1)
        self.assertEqual(self._is_read(n2), 0, 'read-all 不该清点赞通知')


if __name__ == '__main__':
    unittest.main()
