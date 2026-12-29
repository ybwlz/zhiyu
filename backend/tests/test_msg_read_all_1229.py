# -*- coding: utf-8 -*-
"""消息全部已读（2026-12-29 网页消息/群聊复走）。

此前消息列表没有全部已读：未读攒多了只能逐个点开会话清。
POST /api/messages/read-all 一次清单聊（messages.read_at）、
群聊（message_reads，只清自己所在群、自己发的不算）、系统
通知（admin_notice，与消息页系统通知同口径）；只清自己的，
别人的未读不动；未登录 401。回各路清掉的条数。
跑法：DB_HOST=127.0.0.1 python3 -m pytest tests/test_msg_read_all_1229.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class MsgReadAll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.ids = {}
                for name in ('a', 'b', 'c'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)",
                        ('readall-' + name + '-' + suffix, '已读' + name + suffix))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.ids[name] = (uid, tok)
                a, b, c = (cls.ids[k][0] for k in 'abc')
                # a 收到 2 条未读单聊；c 收到 1 条（不许被 a 的全部已读清掉）
                cur.execute("INSERT INTO messages (sender_id, receiver_id, content) "
                            "VALUES (%s, %s, '一'), (%s, %s, '二')", (b, a, b, a))
                cur.execute("INSERT INTO messages (sender_id, receiver_id, content) "
                            "VALUES (%s, %s, '给丙')", (b, c))
                cur.execute("INSERT INTO chat_groups (name, owner_id) VALUES (%s, %s)",
                            ('已读群' + suffix, a))
                cls.gid = cur.lastrowid
                for uid in (a, b):
                    cur.execute("INSERT INTO chat_group_members (group_id, user_id) "
                                "VALUES (%s, %s)", (cls.gid, uid))
                # 群里 b 发 2 条（a 未读）、a 自己发 1 条（不算未读）
                cur.execute("INSERT INTO group_messages (group_id, sender_id, content) "
                            "VALUES (%s, %s, '群一'), (%s, %s, '群二'), (%s, %s, '我发的')",
                            (cls.gid, b, cls.gid, b, cls.gid, a))
                cur.execute(
                    "INSERT INTO notifications (user_id, actor_id, type, extra, is_read) "
                    "VALUES (%s, %s, 'admin_notice', '{}', 0), (%s, %s, 'like', '{}', 0)",
                    (a, b, a, b))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM message_reads WHERE message_id IN "
                            "(SELECT id FROM group_messages WHERE group_id=%s)", (cls.gid,))
                cur.execute("DELETE FROM group_messages WHERE group_id=%s", (cls.gid,))
                cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (cls.gid,))
                cur.execute("DELETE FROM chat_groups WHERE id=%s", (cls.gid,))
                for uid, _ in cls.ids.values():
                    cur.execute("DELETE FROM notifications WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s",
                                (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, who='a'):
        return {'Authorization': 'Bearer ' + self.ids[who][1]}

    def test_read_all_clears_mine_only(self):
        r = self.client.post('/api/messages/read-all', headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(d.get('direct'), 2)
        self.assertEqual(d.get('group'), 2)
        self.assertEqual(d.get('notices'), 1)
        # 列表口径复核：a 单聊/群未读清零
        convs = self.client.get('/api/messages/conversations',
                                headers=self._h()).get_json()['list']
        self.assertTrue(all(c['unread'] == 0 for c in convs))
        groups = self.client.get('/api/groups', headers=self._h()).get_json()
        row = [g for g in groups if g['id'] == self.gid]
        self.assertEqual(row[0]['unread_count'], 0)
        # c 的未读没被 a 清掉；a 的 like 通知不归消息页全部已读管
        convs_c = self.client.get('/api/messages/conversations',
                                  headers=self._h('c')).get_json()['list']
        self.assertEqual(sum(c['unread'] for c in convs_c), 1)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT is_read FROM notifications "
                            "WHERE user_id=%s AND type='like'", (self.ids['a'][0],))
                self.assertEqual(cur.fetchone()['is_read'], 0)
        finally:
            conn.close()
        # 再点一次：没有未读也成功，回 0 不报错
        r2 = self.client.post('/api/messages/read-all', headers=self._h())
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.get_json().get('direct'), 0)

    def test_read_all_requires_login(self):
        r = self.client.post('/api/messages/read-all')
        self.assertEqual(r.status_code, 401)


if __name__ == '__main__':
    unittest.main()
