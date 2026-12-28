# -*- coding: utf-8 -*-
"""网页消息页深走后端侧（2026-12-28）：会话列表预览一致性。

走查发现：单聊/群聊列表只回最后一条 content，文件消息预览只剩
文件名（看不出是文件）、群聊预览不显谁发的（多人群里分不清）。
补 last_kind（单聊+群聊）与群 last_sender_id/last_sender_name/
last_recalled，网页据此拼 [文件] 名 / 发送者：预览；撤回占位不叠前缀。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_web_msgwalk_1228.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class MsgWalkPreview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.ids = {}
                for name, nick in (('a', '走查甲'), ('b', '走查乙')):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)",
                        ('msgwalk-' + name + '-' + suffix, nick + suffix))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.ids[name] = (uid, tok)
                a, b = cls.ids['a'][0], cls.ids['b'][0]
                # 单聊最后一条是文件
                cur.execute(
                    "INSERT INTO messages (sender_id, receiver_id, content, kind) "
                    "VALUES (%s, %s, '报告.pdf', 'file')", (b, a))
                cur.execute(
                    "INSERT INTO chat_groups (name, owner_id) VALUES (%s, %s)",
                    ('走查群' + suffix, a))
                cls.gid = cur.lastrowid
                for uid in (a, b):
                    cur.execute(
                        "INSERT INTO chat_group_members (group_id, user_id) "
                        "VALUES (%s, %s)", (cls.gid, uid))
                cur.execute(
                    "INSERT INTO group_messages (group_id, sender_id, content, kind) "
                    "VALUES (%s, %s, '[语音] 8秒', 'voice')", (cls.gid, b))
            conn.commit()
        finally:
            conn.close()
        cls.suffix = suffix

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM group_messages WHERE group_id=%s", (cls.gid,))
                cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (cls.gid,))
                cur.execute("DELETE FROM chat_groups WHERE id=%s", (cls.gid,))
                for uid, _ in cls.ids.values():
                    cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s", (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, who='a'):
        return {'Authorization': 'Bearer ' + self.ids[who][1]}

    def test_direct_last_kind_file(self):
        d = self.client.get('/api/messages/conversations', headers=self._h()).get_json()
        row = [c for c in d['list'] if c['peer']['id'] == self.ids['b'][0]]
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0].get('last_kind'), 'file')
        self.assertEqual(row[0]['last'], '报告.pdf')

    def test_group_last_kind_and_sender(self):
        rows = self.client.get('/api/groups', headers=self._h()).get_json()
        row = [g for g in rows if g['id'] == self.gid]
        self.assertEqual(len(row), 1)
        g = row[0]
        self.assertEqual(g.get('last_kind'), 'voice')
        self.assertEqual(g.get('last_sender_id'), self.ids['b'][0])
        self.assertEqual(g.get('last_sender_name'), '走查乙' + self.suffix)
        self.assertFalse(g.get('last_recalled'))


if __name__ == '__main__':
    unittest.main()
