# -*- coding: utf-8 -*-
"""聊天历史分页（2026-12-26）：单聊旧实现 ORDER BY id ASC LIMIT 500、
群聊 ASC LIMIT 200，超限后最新消息永远拉不到。改倒序取最新一页 +
before 游标加载更早；无参旧调用形状不变（messages 升序、默认条数
单聊 500/群聊 200，只是取最新那批）；带 before 翻更早不标已读，
只有拉最新（打开会话）才标已读。

跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_chat_history_pagination.py -v
连本地 MariaDB，用完清理自己建的测试数据。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)",
                    ('chpage-' + name + '-' + suffix, '分页' + name))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                ids[name] = (uid, tok)
            a, b = ids['a'][0], ids['b'][0]
            # 单聊 12 条：b 发给 a（a 的未读），内容带序号
            for i in range(1, 13):
                cur.execute(
                    "INSERT INTO messages (sender_id, receiver_id, content) "
                    "VALUES (%s, %s, %s)", (b, a, '单聊第%d条' % i))
            # 群聊 12 条：a 发，b 未读
            cur.execute(
                "INSERT INTO chat_groups (name, owner_id) VALUES (%s, %s)",
                ('分页走查群' + suffix, a))
            gid = cur.lastrowid
            for uid in (a, b):
                cur.execute(
                    "INSERT INTO chat_group_members (group_id, user_id) "
                    "VALUES (%s, %s)", (gid, uid))
            for i in range(1, 13):
                cur.execute(
                    "INSERT INTO group_messages (group_id, sender_id, content) "
                    "VALUES (%s, %s, %s)", (gid, a, '群聊第%d条' % i))
        conn.commit()
    finally:
        conn.close()
    return ids, gid


def _cleanup(uids, gid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM message_reads WHERE message_id IN "
                "(SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
            cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
            cur.execute(
                "DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
            cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
            for uid in uids:
                cur.execute(
                    "DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s",
                    (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class ChatHistoryPaginationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users, cls.gid = _seed()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.uid_a, cls.uid_b], cls.gid)

    @staticmethod
    def _h(tok):
        return {'Authorization': 'Bearer ' + tok}

    def _direct(self, qs=''):
        resp = self.client.get(
            '/api/messages?with=%d%s' % (self.uid_b, qs),
            headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        return resp.get_json()

    def _group(self, qs=''):
        resp = self.client.get(
            '/api/groups/%d/messages%s' % (self.gid, qs),
            headers=self._h(self.tok_b))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        return resp.get_json()

    def test_1_direct_before_page_does_not_mark_read(self):
        # 先翻更早（before=一个很大的 id 等价于从最新往前翻一页）：
        # 还没打开会话看最新，不许把未读标掉。
        data = self._direct('&limit=5&before=999999999')
        contents = [m['content'] for m in data['messages']]
        self.assertEqual(contents, ['单聊第%d条' % i for i in range(8, 13)])
        self.assertTrue(data['has_more'])
        self.assertEqual(data['next_before'], data['messages'][0]['id'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) c FROM messages WHERE sender_id=%s "
                    "AND receiver_id=%s AND read_at IS NULL",
                    (self.uid_b, self.uid_a))
                self.assertEqual(cur.fetchone()['c'], 12, '翻更早误标已读')
        finally:
            conn.close()

    def test_2_direct_latest_page_then_earlier(self):
        data = self._direct('&limit=5')
        contents = [m['content'] for m in data['messages']]
        self.assertEqual(contents, ['单聊第%d条' % i for i in range(8, 13)],
                         '最新一页应是最后 5 条且升序')
        self.assertTrue(data['has_more'])
        older = self._direct('&limit=5&before=%d' % data['next_before'])
        self.assertEqual([m['content'] for m in older['messages']],
                         ['单聊第%d条' % i for i in range(3, 8)])
        self.assertTrue(older['has_more'])
        oldest = self._direct('&limit=5&before=%d' % older['next_before'])
        self.assertEqual([m['content'] for m in oldest['messages']],
                         ['单聊第1条', '单聊第2条'])
        self.assertFalse(oldest['has_more'])
        self.assertIsNone(oldest['next_before'])
        # 拉最新已标已读
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) c FROM messages WHERE sender_id=%s "
                    "AND receiver_id=%s AND read_at IS NULL",
                    (self.uid_b, self.uid_a))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()

    def test_3_direct_legacy_no_params(self):
        # App 旧调用：无 limit/before，形状不变、升序、含最新一条
        data = self._direct()
        self.assertEqual(len(data['messages']), 12)
        self.assertEqual(data['messages'][-1]['content'], '单聊第12条')
        self.assertIn('peer', data)
        self.assertFalse(data['has_more'])

    def test_4_group_before_page_does_not_mark_read(self):
        data = self._group('?limit=5&before=999999999')
        self.assertEqual([m['content'] for m in data['messages']],
                         ['群聊第%d条' % i for i in range(8, 13)])
        self.assertTrue(data['has_more'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) c FROM message_reads WHERE user_id=%s",
                    (self.uid_b,))
                self.assertEqual(cur.fetchone()['c'], 0, '翻更早误标已读')
        finally:
            conn.close()

    def test_5_group_latest_then_earlier_and_legacy(self):
        data = self._group('?limit=5')
        self.assertEqual([m['content'] for m in data['messages']],
                         ['群聊第%d条' % i for i in range(8, 13)])
        self.assertTrue(data['has_more'])
        self.assertIn('member_count', data)
        older = self._group('?limit=10&before=%d' % data['next_before'])
        self.assertEqual([m['content'] for m in older['messages']],
                         ['群聊第%d条' % i for i in range(1, 8)])
        self.assertFalse(older['has_more'])
        legacy = self._group()
        self.assertEqual(len(legacy['messages']), 12)
        self.assertEqual(legacy['messages'][-1]['content'], '群聊第12条')
        # 拉最新已标已读
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) c FROM message_reads WHERE user_id=%s",
                    (self.uid_b,))
                self.assertEqual(cur.fetchone()['c'], 12)
        finally:
            conn.close()

    def test_6_bad_params_fall_back_not_500(self):
        data = self._direct('&limit=abc&before=xyz')
        self.assertEqual(data['messages'][-1]['content'], '单聊第12条')
        g = self._group('?limit=-3&before=-1')
        self.assertEqual(g['messages'][-1]['content'], '群聊第12条')


if __name__ == '__main__':
    unittest.main()
