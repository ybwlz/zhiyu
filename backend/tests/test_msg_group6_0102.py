# -*- coding: utf-8 -*-
"""网页消息/群聊六走后端（2027-01-02）。

① 关注切换是 toggle：弱网响应丢了重试会把刚关注的又取关。
   客户端带期望状态 following 时按期望落账，重复发同一期望
   不翻转、不重复通知；不带的老客户端 toggle 行为不变。
② 封禁/注销遮蔽口径不齐：好友列表遮了，私聊会话列表/会话头/
   群成员却还露昵称头像用户名。
③ 对方发了又撤回，未读徽标还亮着逼人点开看占位。
④ 标已读 ids=[true] 被 int(True)=1 误标 1 号通知。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_msg_group6_0102.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class MsgGroup6(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        cls.suffix = suffix
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.ids = {}
                for name in ('a', 'b', 'c', 'd'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " avatar) VALUES (%s, 'x', %s, %s)",
                        ('msg6-' + name + '-' + suffix,
                         '六走' + name + suffix,
                         '/uploads/images/msg6' + name + suffix + '.png'))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.ids[name] = (uid, tok)
                a, b, c, d = (cls.ids[k][0] for k in 'abcd')
                # d 封禁：遮蔽口径与注销一致
                cur.execute("UPDATE users SET banned=1 WHERE id=%s", (d,))
                cur.execute("INSERT INTO chat_groups (name, owner_id) "
                            "VALUES (%s, %s)", ('六走群' + suffix, a))
                cls.gid = cur.lastrowid
                for uid in (a, b, c, d):
                    cur.execute("INSERT INTO chat_group_members "
                                "(group_id, user_id) VALUES (%s, %s)",
                                (cls.gid, uid))
            conn.commit()
        finally:
            conn.close()

    def _h(self, who):
        return {'Authorization': 'Bearer ' + self.ids[who][1]}

    def _count(self, sql, params):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()['c']
        finally:
            conn.close()

    def test_follow_desired_state_idempotent(self):
        a, b = self.ids['a'][0], self.ids['b'][0]
        body = {'user_id': b, 'following': True}
        r1 = self.client.post('/api/follows/toggle', headers=self._h('a'),
                              json=body)
        self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
        self.assertTrue(r1.get_json()['following'])
        # 弱网重试同一期望：不许翻转成取关
        r2 = self.client.post('/api/follows/toggle', headers=self._h('a'),
                              json=body)
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        self.assertTrue(r2.get_json()['following'])
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM follows WHERE follower_id=%s "
            "AND followee_id=%s", (a, b)), 1)
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM notifications WHERE user_id=%s "
            "AND actor_id=%s AND type='follow'", (b, a)), 1)
        off = {'user_id': b, 'following': False}
        for _ in range(2):
            r = self.client.post('/api/follows/toggle', headers=self._h('a'),
                                 json=off)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            self.assertFalse(r.get_json()['following'])
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM follows WHERE follower_id=%s "
            "AND followee_id=%s", (a, b)), 0)
        # 期望状态写坏明说，不当 toggle 猜
        r = self.client.post('/api/follows/toggle', headers=self._h('a'),
                             json={'user_id': b, 'following': 'yes'})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_banned_peer_masked_in_conversations_and_group(self):
        a, d = self.ids['a'][0], self.ids['d'][0]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO messages (sender_id, receiver_id, content) "
                    "VALUES (%s, %s, '封禁前消息')", (d, a))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/messages/conversations', headers=self._h('a'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        row = [c for c in r.get_json()['list'] if c['peer']['id'] == d]
        self.assertTrue(row, '与封禁者的会话应还在列表')
        peer = row[0]['peer']
        self.assertEqual(peer['nickname'], '已注销用户')
        self.assertFalse(peer['avatar'])
        self.assertFalse(peer['username'])
        r = self.client.get('/api/messages?with=%s' % d, headers=self._h('a'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        peer = r.get_json()['peer']
        self.assertEqual(peer['nickname'], '已注销用户')
        self.assertFalse(peer['avatar'])
        self.assertFalse(peer['username'])
        r = self.client.get('/api/groups/%s' % self.gid, headers=self._h('a'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        member = [m for m in r.get_json()['members'] if m['id'] == d][0]
        self.assertEqual(member['nickname'], '已注销用户')
        self.assertFalse(member['avatar'])
        self.assertFalse(member['username'])

    def test_recalled_message_not_unread(self):
        a, b, c = (self.ids[k][0] for k in 'abc')
        r = self.client.post('/api/messages', headers=self._h('b'),
                             json={'to_user_id': a, 'content': '马上撤回'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        mid = r.get_json()['id']
        r = self.client.post('/api/messages/%s/recall' % mid,
                             headers=self._h('b'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get('/api/messages/conversations', headers=self._h('a'))
        row = [x for x in r.get_json()['list'] if x['peer']['id'] == b]
        self.assertTrue(row)
        self.assertEqual(row[0]['unread'], 0, '撤回的消息不该还计未读')
        # 群聊同口径
        r = self.client.post('/api/groups/%s/messages' % self.gid,
                             headers=self._h('c'),
                             json={'content': '群里马上撤回'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        gmid = r.get_json()['id']
        r = self.client.post(
            '/api/groups/%s/messages/%s/recall' % (self.gid, gmid),
            headers=self._h('c'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get('/api/groups', headers=self._h('a'))
        grow = [g for g in r.get_json() if g['id'] == self.gid][0]
        self.assertEqual(grow['unread_count'], 0, '群里撤回的不该计未读')

    def test_read_ids_bool_not_id_one(self):
        r = self.client.post('/api/notifications/read', headers=self._h('a'),
                             json={'ids': [True]})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.post('/api/notices/read', headers=self._h('a'),
                             json={'ids': [True]})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.post('/api/notifications/read', headers=self._h('a'),
                             json={'ids': [1.5]})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
