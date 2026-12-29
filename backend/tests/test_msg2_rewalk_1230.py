# -*- coding: utf-8 -*-
"""网页消息/群聊二走后端（2026-12-30）。

- 全部已读此前不清群 @ 通知：进群会清、全部已读不清，铃铛
  里 @ 还亮着与群未读双计。全部已读应清 extra kind=group 的
  mention，评论 @（kind 非 group）不动。
- 搜索摘要词：气泡摘要写 [图片]/[文件]，搜「图片/文件」却
  搜不到（图片正文是 URL、文件正文是文件名）；语音 [语音]
  可搜。群聊/单聊搜索都应按摘要词命中，total 同口径。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_msg2_rewalk_1230.py -v
"""
import json
import os
import secrets
import sys
import unittest
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Msg2Rewalk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.ids = {}
                for name in ('a', 'b'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)",
                        ('msg2-' + name + '-' + suffix, '二走' + name + suffix))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.ids[name] = (uid, tok)
                a, b = cls.ids['a'][0], cls.ids['b'][0]
                cur.execute("INSERT INTO chat_groups (name, owner_id) "
                            "VALUES (%s, %s)", ('二走群' + suffix, a))
                cls.gid = cur.lastrowid
                for uid in (a, b):
                    cur.execute("INSERT INTO chat_group_members "
                                "(group_id, user_id) VALUES (%s, %s)",
                                (cls.gid, uid))
                # 群里：图片（正文 URL）、文件、普通文字各一条
                cur.execute(
                    "INSERT INTO group_messages "
                    "(group_id, sender_id, content, kind, attachment) VALUES "
                    "(%s,%s,'/uploads/images/pic1.png','text',NULL),"
                    "(%s,%s,'讲义.pdf','file',%s),"
                    "(%s,%s,'今晚刷题','text',NULL)",
                    (cls.gid, b, cls.gid, b,
                     json.dumps({'name': '讲义.pdf', 'url': '/uploads/files/x.pdf'}),
                     cls.gid, b))
                # 单聊：图片、文件各一条
                cur.execute(
                    "INSERT INTO messages "
                    "(sender_id, receiver_id, content, kind, attachment) VALUES "
                    "(%s,%s,'/uploads/images/pic2.jpg','text',NULL),"
                    "(%s,%s,'笔记.docx','file',%s)",
                    (b, a, b, a,
                     json.dumps({'name': '笔记.docx', 'url': '/uploads/files/y.docx'})))
                # a 的通知：群 @ 一条、评论 @ 一条
                cur.execute(
                    "INSERT INTO notifications "
                    "(user_id, actor_id, type, extra, is_read) VALUES "
                    "(%s,%s,'mention',%s,0),(%s,%s,'mention',%s,0)",
                    (a, b, json.dumps({'kind': 'group', 'group_id': cls.gid}),
                     a, b, json.dumps({'kind': 'comment', 'doc_id': 1})))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM message_reads WHERE message_id IN "
                            "(SELECT id FROM group_messages WHERE group_id=%s)",
                            (cls.gid,))
                cur.execute("DELETE FROM group_messages WHERE group_id=%s",
                            (cls.gid,))
                cur.execute("DELETE FROM chat_group_members WHERE group_id=%s",
                            (cls.gid,))
                cur.execute("DELETE FROM chat_groups WHERE id=%s", (cls.gid,))
                for uid, _ in cls.ids.values():
                    cur.execute("DELETE FROM notifications WHERE user_id=%s",
                                (uid,))
                    cur.execute("DELETE FROM messages WHERE sender_id=%s "
                                "OR receiver_id=%s", (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, who='a'):
        return {'Authorization': 'Bearer ' + self.ids[who][1]}

    def test_group_search_summary_words(self):
        for q, kind in (('图片', 'text'), ('文件', 'file')):
            r = self.client.get(
                '/api/groups/%d/messages/search?q=%s' % (self.gid, quote(q)),
                headers=self._h())
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            d = r.get_json()
            self.assertEqual(d['total'], 1, (q, d))
            self.assertEqual(d['messages'][0]['kind'], kind)

    def test_dm_search_summary_words(self):
        b = self.ids['b'][0]
        for q, kind in (('图片', 'text'), ('文件', 'file')):
            r = self.client.get(
                '/api/messages/search?with=%s&q=%s' % (b, quote(q)),
                headers=self._h())
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            d = r.get_json()
            self.assertEqual(d['total'], 1, (q, d))
            self.assertEqual(d['messages'][0]['kind'], kind)

    def test_read_all_clears_group_mention_only(self):
        r = self.client.post('/api/messages/read-all', headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json().get('mentions'), 1)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT extra, is_read FROM notifications "
                            "WHERE user_id=%s AND type='mention' ORDER BY id",
                            (self.ids['a'][0],))
                rows = cur.fetchall()
        finally:
            conn.close()
        by_kind = {json.loads(r['extra'])['kind']: r['is_read'] for r in rows}
        self.assertEqual(by_kind.get('group'), 1, '群 @ 应被全部已读清掉')
        self.assertEqual(by_kind.get('comment'), 0, '评论 @ 不归全部已读管')


if __name__ == '__main__':
    unittest.main()
