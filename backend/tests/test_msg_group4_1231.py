# -*- coding: utf-8 -*-
"""网页消息/群聊四走后端（2026-12-31）。

- 清空私聊：网页传对方 public_id（openConv 认 public_id），后端
  int(to_user_id) 对随机串直接抛 ValueError 500，清空永远失败。
  应与发送/历史同口径认 public_id 或数字 id，非法参数 400 不 500。
- 群详情成员带好友备注 remark：网页成员列表/@候选认备注，
  此前只有昵称，备注了「同桌」在群里还是认不出人。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_msg_group4_1231.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class MsgGroup4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        cls.pub_b = 'PubB' + suffix
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.ids = {}
                for name in ('a', 'b'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " public_id) VALUES (%s, 'x', %s, %s)",
                        ('msg4-' + name + '-' + suffix, '四走' + name + suffix,
                         cls.pub_b if name == 'b' else 'PubA' + suffix))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.ids[name] = (uid, tok)
                a, b = cls.ids['a'][0], cls.ids['b'][0]
                cur.execute(
                    "INSERT INTO messages (sender_id, receiver_id, content) "
                    "VALUES (%s, %s, '四走清空我'), (%s, %s, '四走回一句')",
                    (a, b, b, a))
                cur.execute(
                    "INSERT INTO friend_remarks (user_id, friend_id, remark) "
                    "VALUES (%s, %s, '同桌四走')", (a, b))
                cur.execute("INSERT INTO chat_groups (name, owner_id) "
                            "VALUES (%s, %s)", ('四走群' + suffix, a))
                cls.gid = cur.lastrowid
                for uid in (a, b):
                    cur.execute("INSERT INTO chat_group_members "
                                "(group_id, user_id) VALUES (%s, %s)",
                                (cls.gid, uid))
            conn.commit()
        finally:
            conn.close()

    def _h(self, who):
        return {'Authorization': 'Bearer ' + self.ids[who][1]}

    def test_clear_by_public_id(self):
        r = self.client.post('/api/messages/clear', headers=self._h('a'),
                             json={'to_user_id': self.pub_b})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM messages WHERE "
                            "content LIKE '四走%%' AND (sender_id=%s OR "
                            "receiver_id=%s)",
                            (self.ids['a'][0], self.ids['a'][0]))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()

    def test_clear_bad_param_400_not_500(self):
        for bad in ({'to_user_id': ['x']}, {'to_user_id': True},
                    {'to_user_id': '不存在的人xyz'}, {}):
            r = self.client.post('/api/messages/clear', headers=self._h('a'),
                                 json=bad)
            self.assertIn(r.status_code, (400, 404),
                          (bad, r.status_code, r.get_data(as_text=True)))

    def test_group_detail_member_remark(self):
        r = self.client.get('/api/groups/%d' % self.gid, headers=self._h('a'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        members = {m['id']: m for m in r.get_json()['members']}
        self.assertEqual(members[self.ids['b'][0]].get('remark'), '同桌四走')
        self.assertEqual(members[self.ids['a'][0]].get('remark') or '', '')
