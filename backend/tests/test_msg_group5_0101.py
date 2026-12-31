# -*- coding: utf-8 -*-
"""网页消息/群聊五走后端（2027-01-01）。

发送队列幂等：弱网下请求其实到了服务器、响应丢了，网页点重发
会再发一条一模一样的（私聊/群聊都中招，还重复弹通知/@提醒）。
客户端给每条消息带 client_msg_id，重发复用同一个，后端认出来
只回原消息 id、不再落第二行、不再通知。没带的老客户端行为不变。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_msg_group5_0101.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class MsgGroup5(unittest.TestCase):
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
                for name in ('a', 'b', 'c'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname)"
                        " VALUES (%s, 'x', %s)",
                        ('msg5-' + name + '-' + suffix, '五走' + name + suffix))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.ids[name] = (uid, tok)
                a, b, c = (cls.ids[k][0] for k in 'abc')
                cur.execute("INSERT INTO chat_groups (name, owner_id) "
                            "VALUES (%s, %s)", ('五走群' + suffix, a))
                cls.gid = cur.lastrowid
                for uid in (a, b, c):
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

    def test_direct_resend_same_client_id_no_duplicate(self):
        cmid = 'cm-' + secrets.token_hex(8)
        body = {'to_user_id': self.ids['b'][0], 'content': '五走幂等私聊',
                'client_msg_id': cmid}
        noti_sql = ("SELECT COUNT(*) c FROM notifications WHERE user_id=%s "
                    "AND actor_id=%s AND type='message'")
        noti_before = self._count(noti_sql, (self.ids['b'][0], self.ids['a'][0]))
        r1 = self.client.post('/api/messages', headers=self._h('a'), json=body)
        self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
        r2 = self.client.post('/api/messages', headers=self._h('a'), json=body)
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        self.assertEqual(r1.get_json()['id'], r2.get_json()['id'])
        self.assertTrue(r2.get_json().get('duplicate'))
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM messages WHERE sender_id=%s "
            "AND content='五走幂等私聊'", (self.ids['a'][0],)), 1)
        # 通知只弹一次
        self.assertEqual(self._count(
            noti_sql, (self.ids['b'][0], self.ids['a'][0])) - noti_before, 1)

    def test_group_resend_same_client_id_no_duplicate(self):
        cmid = 'cm-' + secrets.token_hex(8)
        uname_b = 'msg5-b-' + self.suffix
        body = {'content': '五走幂等群聊 @' + uname_b, 'client_msg_id': cmid}
        url = '/api/groups/%d/messages' % self.gid
        r1 = self.client.post(url, headers=self._h('a'), json=body)
        self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
        self.assertTrue(r1.get_json().get('id'), r1.get_data(as_text=True))
        r2 = self.client.post(url, headers=self._h('a'), json=body)
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        self.assertEqual(r1.get_json()['id'], r2.get_json()['id'])
        self.assertTrue(r2.get_json().get('duplicate'))
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM group_messages WHERE group_id=%s "
            "AND content LIKE '五走幂等群聊%%'", (self.gid,)), 1)

    def test_same_client_id_different_sender_allowed(self):
        cmid = 'cm-' + secrets.token_hex(8)
        r1 = self.client.post('/api/messages', headers=self._h('a'), json={
            'to_user_id': self.ids['b'][0], 'content': '五走同号甲',
            'client_msg_id': cmid})
        r2 = self.client.post('/api/messages', headers=self._h('b'), json={
            'to_user_id': self.ids['a'][0], 'content': '五走同号乙',
            'client_msg_id': cmid})
        self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        self.assertNotEqual(r1.get_json()['id'], r2.get_json()['id'])

    def test_bad_client_id_400_and_no_id_old_behavior(self):
        for bad in ('x' * 65, 'has space!', 123, ['a']):
            r = self.client.post('/api/messages', headers=self._h('a'), json={
                'to_user_id': self.ids['b'][0], 'content': '五走坏号',
                'client_msg_id': bad})
            self.assertEqual(r.status_code, 400, (bad, r.get_data(as_text=True)))
        # 没带 client_msg_id 的老客户端照常能发（两条就是两条）
        for _ in range(2):
            r = self.client.post('/api/messages', headers=self._h('a'), json={
                'to_user_id': self.ids['b'][0], 'content': '五走老客户端'})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM messages WHERE sender_id=%s "
            "AND content='五走老客户端'", (self.ids['a'][0],)), 2)
