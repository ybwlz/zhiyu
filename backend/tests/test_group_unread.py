# -*- coding: utf-8 -*-
"""群聊未读数（2026-12-10，yao 问消息红点时盘出：底栏红点不含群聊）。

后端已读机制早已有（build 46）：GET /api/groups 每群带 unread_count，
按 message_reads 算（不含自己发的）；GET /api/groups/<gid>/messages
返回即写 message_reads 标记已读。本测试把走查钉死：
A 发群消息 → B 的 unread_count 亮、A 自己的不计 → B 进群拉消息 →
B 清零 → A 再发 → B 只亮新的一条。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_group_unread.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的
测试数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed_users():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)",
                    ('gunread-' + name + '-' + suffix, '群未读' + name))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                ids[name] = (uid, tok)
        conn.commit()
    finally:
        conn.close()
    return ids


def _cleanup(uids, gid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if gid:
                cur.execute(
                    "DELETE FROM message_reads WHERE message_id IN "
                    "(SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
                cur.execute(
                    "DELETE FROM group_messages WHERE group_id=%s", (gid,))
                cur.execute(
                    "DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
                cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
            for uid in uids:
                cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s", (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class GroupUnreadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users = _seed_users()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']
        # 建群只能拉好友（2026-12-27 后端真拦截）：先让 a/b 成为好友
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO friendships (user_id, friend_id, status) VALUES (%s, %s, 'accepted')",
                            (cls.uid_a, cls.uid_b))
            conn.commit()
        finally:
            conn.close()
        resp = cls.client.post(
            '/api/groups',
            json={'name': '未读走查群', 'member_ids': [cls.uid_b]},
            headers=cls._h(cls.tok_a))
        assert resp.status_code == 200, resp.get_json()
        cls.gid = resp.get_json()['id']

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.uid_a, cls.uid_b], cls.gid)

    @staticmethod
    def _h(tok):
        return {'Authorization': 'Bearer ' + tok}

    def _unread(self, tok):
        resp = self.client.get('/api/groups', headers=self._h(tok))
        self.assertEqual(resp.status_code, 200)
        rows = [g for g in resp.get_json() if g['id'] == self.gid]
        self.assertEqual(len(rows), 1)
        return rows[0]['unread_count']

    def _send(self, tok, content):
        resp = self.client.post(
            '/api/groups/%d/messages' % self.gid,
            json={'content': content}, headers=self._h(tok))
        self.assertEqual(resp.status_code, 200, resp.get_json())

    def test_walkthrough_unread_lights_and_clears(self):
        # A 连发两条：B 亮 2，A 自己发的不计入 A 的未读。
        self._send(self.tok_a, '大家早啊')
        self._send(self.tok_a, '今天一起刷数据结构')
        self.assertEqual(self._unread(self.tok_b), 2)
        self.assertEqual(self._unread(self.tok_a), 0)

        # B 进群拉消息 = 已读，红点灭。
        resp = self.client.get(
            '/api/groups/%d/messages' % self.gid, headers=self._h(self.tok_b))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self._unread(self.tok_b), 0)

        # A 再发一条：B 只亮新的一条，旧的不复活。
        self._send(self.tok_a, '习题册我带上了')
        self.assertEqual(self._unread(self.tok_b), 1)

        # B 回一条：A 亮 1（B 这条），B 自己的不计、且 B 拉过历史后
        # A 的上一条已读，B 归零。
        self._send(self.tok_b, '好，我马上到')
        self.assertEqual(self._unread(self.tok_a), 1)
        resp = self.client.get(
            '/api/groups/%d/messages' % self.gid, headers=self._h(self.tok_b))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(self._unread(self.tok_b), 0)


if __name__ == '__main__':
    unittest.main()
