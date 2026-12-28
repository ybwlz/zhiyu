# -*- coding: utf-8 -*-
"""群消息 around 定位接口（2026-12-28）。

核真缺口：网页/App 点群 @ 通知定位消息靠往前翻页，上限 2000 条，
超老的消息明说没找到。本批补后端 around 窗口接口：
GET /api/groups/<gid>/messages/around?message_id=<id>&before=25&after=25
- 回 {messages(升序,含目标), target_id, has_more_before, next_before,
  has_more_after, next_after, member_count}；before/after 默认 25、
  各 0-100（超限钳到 100，非整数/负数 400 人话），message_id 缺失/
  非整数 400。
- 游客 401；群已解散 404「这个群已经解散了」；被移出/不在群 403
  「你已不在这个群里了」；消息不存在或不在本群 404「那条消息已经
  不在了」（不泄露别群消息存在）。
- 撤回消息（含目标本身）只回占位，原文/附件不泄露。
- 只读定位：不标记已读（点 @ 进来不等于读完整个群）。
顺手核：单聊 @ 不生成 mention 通知（口径不变）。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_grouparound_1228.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class GroupAroundTest(unittest.TestCase):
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
                    cur.execute("DELETE FROM message_reads WHERE message_id IN "
                                "(SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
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

    def _user(self, nickname):
        uname = f"ga-{secrets.token_hex(4)}"
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x',%s)", (uname, nickname))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, uname, {'Authorization': 'Bearer ' + tok}

    def _group(self, owner, members, n_msgs=30):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO chat_groups (name, owner_id) VALUES (%s,%s)",
                            ('around群' + secrets.token_hex(3), owner))
                gid = cur.lastrowid
                for uid in members:
                    cur.execute("INSERT INTO chat_group_members (group_id,user_id) "
                                "VALUES (%s,%s)", (gid, uid))
                ids = []
                for i in range(n_msgs):
                    cur.execute("INSERT INTO group_messages (group_id,sender_id,content) "
                                "VALUES (%s,%s,%s)", (gid, owner, f'第{i}条'))
                    ids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()
        self.gids.append(gid)
        return gid, ids

    def _around(self, gid, mid, hdr, extra=''):
        return self.client.get(
            f'/api/groups/{gid}/messages/around?message_id={mid}{extra}',
            headers=hdr)

    def test_window_before_after(self):
        a, _, ha = self._user('甲')
        b, _, hb = self._user('乙')
        gid, ids = self._group(a, [a, b])
        r = self._around(gid, ids[15], hb, '&before=5&after=5')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual([m['id'] for m in d['messages']], ids[10:21])
        self.assertEqual(d['target_id'], ids[15])
        self.assertTrue(d['has_more_before'])
        self.assertEqual(d['next_before'], ids[10])
        self.assertTrue(d['has_more_after'])
        self.assertEqual(d['next_after'], ids[20])
        self.assertEqual(d['member_count'], 2)
        # 只读定位不标已读
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM message_reads WHERE user_id=%s", (b,))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()

    def test_window_edges_and_defaults(self):
        a, _, ha = self._user('甲')
        gid, ids = self._group(a, [a])
        d = self._around(gid, ids[0], ha, '&before=5&after=5').get_json()
        self.assertEqual([m['id'] for m in d['messages']], ids[0:6])
        self.assertFalse(d['has_more_before'])
        self.assertIsNone(d['next_before'])
        d = self._around(gid, ids[-1], ha, '&before=5&after=5').get_json()
        self.assertEqual([m['id'] for m in d['messages']], ids[-6:])
        self.assertFalse(d['has_more_after'])
        self.assertIsNone(d['next_after'])
        # 默认 before/after 各 25：30 条全在窗口里
        d = self._around(gid, ids[15], ha).get_json()
        self.assertEqual([m['id'] for m in d['messages']], ids)
        # before=0&after=N 只往后取（网页填定位缺口用）
        d = self._around(gid, ids[10], ha, '&before=0&after=3').get_json()
        self.assertEqual([m['id'] for m in d['messages']], ids[10:14])

    def test_bad_params_400(self):
        a, _, ha = self._user('甲')
        gid, ids = self._group(a, [a], n_msgs=3)
        for url in (f'/api/groups/{gid}/messages/around',
                    f'/api/groups/{gid}/messages/around?message_id=abc',
                    f'/api/groups/{gid}/messages/around?message_id={ids[0]}&before=-1',
                    f'/api/groups/{gid}/messages/around?message_id={ids[0]}&after=x'):
            r = self.client.get(url, headers=ha)
            self.assertEqual(r.status_code, 400, url)
            self.assertTrue(r.get_json().get('error'))
        # 超限钳到 100 不报错
        r = self._around(gid, ids[1], ha, '&before=9999&after=9999')
        self.assertEqual(r.status_code, 200)

    def test_guest_401_member_403_dissolved_404_missing_404(self):
        a, _, ha = self._user('甲')
        outsider, _, ho = self._user('路人')
        gid, ids = self._group(a, [a], n_msgs=3)
        self.assertEqual(self._around(gid, ids[0], {}).status_code, 401)
        r = self._around(gid, ids[0], ho)
        self.assertEqual(r.status_code, 403)
        self.assertIn('不在这个群', r.get_json()['error'])
        r = self._around(999999999, ids[0], ha)
        self.assertEqual(r.status_code, 404)
        self.assertIn('解散', r.get_json()['error'])
        r = self._around(gid, 999999999, ha)
        self.assertEqual(r.status_code, 404)
        self.assertIn('那条消息', r.get_json()['error'])
        # 别群的消息 id 不泄露存在
        gid2, ids2 = self._group(a, [a], n_msgs=2)
        r = self._around(gid, ids2[0], ha)
        self.assertEqual(r.status_code, 404)

    def test_recalled_target_placeholder_no_leak(self):
        a, _, ha = self._user('甲')
        b, _, hb = self._user('乙')
        gid, ids = self._group(a, [a, b], n_msgs=5)
        secret = '撤回原文-' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE group_messages SET content=%s, recalled_at=NOW() "
                            "WHERE id=%s", (secret, ids[2]))
            conn.commit()
        finally:
            conn.close()
        r = self._around(gid, ids[2], hb, '&before=2&after=2')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(secret, r.get_data(as_text=True))
        target = [m for m in r.get_json()['messages'] if m['id'] == ids[2]][0]
        self.assertEqual(target['kind'], 'recalled')
        self.assertIsNone(target['attachment'])

    def test_dm_at_no_mention(self):
        a, _, ha = self._user('甲')
        b, bname, hb = self._user('乙')
        c, cname, hc = self._user('丙')
        r = self.client.post('/api/messages', headers=ha, json={
            'to_user_id': str(b), 'content': f'@{cname} 你看这个'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM notifications "
                            "WHERE type='mention' AND actor_id=%s", (a,))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
