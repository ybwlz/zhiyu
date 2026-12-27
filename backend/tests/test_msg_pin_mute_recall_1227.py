# -*- coding: utf-8 -*-
"""消息置顶/免打扰/撤回 + 群头像校验（2026-12-27）。

核真结论：此前无会话置顶/静音表与接口、无撤回接口；群头像 PATCH
只验长度、任意字符串可塞。本批补齐：
- conversation_prefs 按用户维度存单聊/群聊 pinned/muted，
  列表置顶在前（内部按最近消息稳定），静音不吞未读数、
  只不生成私信通知，取消恢复。
- 撤回仅作者、2 分钟内（App 无撤回口径，取通用 2 分钟），
  撤回后占位文案、游标/已读不回退、搜索不命中原文。
- 群头像只收本站图片路径（上传走 /api/upload/image 魔数校验），
  普通成员 403 人话，可清空恢复拼贴。

跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_msg_pin_mute_recall_1227.py -v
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
            for name in ('a', 'b', 'c'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)",
                    ('msgpin-' + name + '-' + suffix, '置顶' + name))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                ids[name] = (uid, tok)
            a, b, c = ids['a'][0], ids['b'][0], ids['c'][0]
            # a-b 单聊较旧、a-c 单聊较新：默认 c 在前，置顶 b 后 b 应在前
            cur.execute("INSERT INTO messages (sender_id, receiver_id, content) "
                        "VALUES (%s, %s, 'b的旧消息')", (b, a))
            cur.execute("INSERT INTO messages (sender_id, receiver_id, content) "
                        "VALUES (%s, %s, 'c的新消息')", (c, a))
            cur.execute("INSERT INTO chat_groups (name, owner_id) VALUES (%s, %s)",
                        ('置顶走查群' + suffix, a))
            gid = cur.lastrowid
            for uid in (a, b):
                cur.execute("INSERT INTO chat_group_members (group_id, user_id) "
                            "VALUES (%s, %s)", (gid, uid))
            cur.execute("INSERT INTO chat_groups (name, owner_id) VALUES (%s, %s)",
                        ('置顶走查群二' + suffix, a))
            gid2 = cur.lastrowid
            for uid in (a, b):
                cur.execute("INSERT INTO chat_group_members (group_id, user_id) "
                            "VALUES (%s, %s)", (gid2, uid))
            # gid2 有更新的群消息，默认排前
            cur.execute("INSERT INTO group_messages (group_id, sender_id, content) "
                        "VALUES (%s, %s, '群一旧消息')", (gid, b))
            cur.execute("INSERT INTO group_messages (group_id, sender_id, content) "
                        "VALUES (%s, %s, '群二新消息')", (gid2, b))
        conn.commit()
    finally:
        conn.close()
    return ids, gid, gid2


def _cleanup(uids, gids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for gid in gids:
                cur.execute("DELETE FROM message_reads WHERE message_id IN "
                            "(SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
                cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
                cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
                cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
            for uid in uids:
                try:
                    cur.execute("DELETE FROM conversation_prefs WHERE user_id=%s", (uid,))
                except Exception:
                    pass
                cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s",
                            (uid, uid))
                cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s",
                            (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class MsgPinMuteRecallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users, cls.gid, cls.gid2 = _seed()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']
        cls.uid_c, cls.tok_c = cls.users['c']

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.uid_a, cls.uid_b, cls.uid_c], [cls.gid, cls.gid2])

    @staticmethod
    def _h(tok):
        return {'Authorization': 'Bearer ' + tok}

    def _pref(self, tok, scope, target, **kw):
        body = {'scope': scope, 'target_id': target}
        body.update(kw)
        return self.client.put('/api/messages/conversation-pref',
                               json=body, headers=self._h(tok))

    def _convs(self, tok):
        resp = self.client.get('/api/messages/conversations', headers=self._h(tok))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        return resp.get_json()['list']

    def _groups(self, tok):
        resp = self.client.get('/api/groups', headers=self._h(tok))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        return resp.get_json()

    # ── 置顶/静音 ──
    def test_01_direct_pin_sorts_first_and_unpin_restores(self):
        before = [c['peer']['id'] for c in self._convs(self.tok_a)]
        self.assertLess(before.index(self.uid_c), before.index(self.uid_b))
        resp = self._pref(self.tok_a, 'direct', self.uid_b, pinned=True)
        self.assertEqual(resp.status_code, 200, resp.get_json())
        self.assertTrue(resp.get_json()['pinned'])
        convs = self._convs(self.tok_a)
        self.assertEqual(convs[0]['peer']['id'], self.uid_b)
        self.assertTrue(convs[0]['pinned'])
        # 置顶只对自己生效：b 的列表里 a 不置顶
        bconvs = self._convs(self.tok_b)
        mine = [c for c in bconvs if c['peer']['id'] == self.uid_a]
        self.assertTrue(mine and not mine[0].get('pinned'))
        resp = self._pref(self.tok_a, 'direct', self.uid_b, pinned=False)
        self.assertEqual(resp.status_code, 200, resp.get_json())
        after = [c['peer']['id'] for c in self._convs(self.tok_a)]
        self.assertLess(after.index(self.uid_c), after.index(self.uid_b))

    def test_02_group_pin_and_mute_keeps_unread(self):
        resp = self._pref(self.tok_a, 'group', self.gid, pinned=True, muted=True)
        self.assertEqual(resp.status_code, 200, resp.get_json())
        groups = self._groups(self.tok_a)
        mine = [g for g in groups if g['id'] in (self.gid, self.gid2)]
        self.assertEqual(mine[0]['id'], self.gid, '置顶群应在前')
        self.assertTrue(mine[0]['pinned'])
        self.assertTrue(mine[0]['muted'])
        self.assertGreaterEqual(mine[0]['unread_count'], 1, '静音不吞未读数')
        resp = self._pref(self.tok_a, 'group', self.gid, pinned=False, muted=False)
        self.assertEqual(resp.status_code, 200, resp.get_json())
        g = [x for x in self._groups(self.tok_a) if x['id'] == self.gid][0]
        self.assertFalse(g['pinned'])
        self.assertFalse(g['muted'])

    def test_03_muted_direct_no_notification_but_unread_counts(self):
        resp = self._pref(self.tok_a, 'direct', self.uid_b, muted=True)
        self.assertEqual(resp.status_code, 200, resp.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM notifications "
                            "WHERE user_id=%s AND actor_id=%s AND type='message'",
                            (self.uid_a, self.uid_b))
                before = cur.fetchone()['c']
        finally:
            conn.close()
        resp = self.client.post('/api/messages',
                                json={'to_user_id': self.uid_a, 'content': '静音期间的消息'},
                                headers=self._h(self.tok_b))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM notifications "
                            "WHERE user_id=%s AND actor_id=%s AND type='message'",
                            (self.uid_a, self.uid_b))
                after = cur.fetchone()['c']
        finally:
            conn.close()
        self.assertEqual(before, after, '静音后不生成私信通知')
        conv = [c for c in self._convs(self.tok_a) if c['peer']['id'] == self.uid_b][0]
        self.assertTrue(conv['muted'])
        self.assertGreaterEqual(conv['unread'], 1, '未读照常计数，不假装没消息')
        self._pref(self.tok_a, 'direct', self.uid_b, muted=False)

    def test_04_pref_validation(self):
        # 未登录 401 非 404
        resp = self.client.put('/api/messages/conversation-pref',
                               json={'scope': 'direct', 'target_id': self.uid_b, 'pinned': True})
        self.assertEqual(resp.status_code, 401)
        # 非群成员不能给群设偏好
        resp = self._pref(self.tok_c, 'group', self.gid, pinned=True)
        self.assertEqual(resp.status_code, 403, resp.get_json())
        # 坏参数
        resp = self._pref(self.tok_a, 'nope', self.uid_b, pinned=True)
        self.assertEqual(resp.status_code, 400)
        resp = self.client.put('/api/messages/conversation-pref',
                               json={'scope': 'direct', 'target_id': self.uid_b},
                               headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 400, 'pinned/muted 至少传一个')

    # ── 撤回 ──
    def test_05_direct_recall_placeholder_both_sides(self):
        resp = self.client.post('/api/messages',
                                json={'to_user_id': self.uid_b, 'content': '发错了这条'},
                                headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        mid = resp.get_json()['id']
        # 对方不能撤回我的
        resp = self.client.post('/api/messages/%d/recall' % mid,
                                headers=self._h(self.tok_b))
        self.assertEqual(resp.status_code, 403, resp.get_json())
        resp = self.client.post('/api/messages/%d/recall' % mid,
                                headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        # 双方占位文案一致口径、原文不再出现
        for tok, peer, expect in ((self.tok_a, self.uid_b, '你撤回了一条消息'),
                                  (self.tok_b, self.uid_a, '对方撤回了一条消息')):
            data = self.client.get('/api/messages?with=%d' % peer,
                                   headers=self._h(tok)).get_json()
            row = [m for m in data['messages'] if m['id'] == mid][0]
            self.assertEqual(row['content'], expect)
            self.assertEqual(row['kind'], 'recalled')
        # 会话列表预览也是占位
        conv = [c for c in self._convs(self.tok_b) if c['peer']['id'] == self.uid_a][0]
        self.assertNotIn('发错了这条', conv['last'] or '')
        # 重复撤回明说
        resp = self.client.post('/api/messages/%d/recall' % mid,
                                headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 400, resp.get_json())

    def test_06_recall_timeout_and_cursor_read_unchanged(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO messages (sender_id, receiver_id, content, "
                            "created_at, read_at) VALUES (%s, %s, '三分钟前的', "
                            "NOW() - INTERVAL 3 MINUTE, NOW())",
                            (self.uid_a, self.uid_b))
                mid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        resp = self.client.post('/api/messages/%d/recall' % mid,
                                headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 400, resp.get_json())
        self.assertIn('2 分钟', resp.get_json()['error'])
        # 已读不回退、原文还在（超时没撤成）
        data = self.client.get('/api/messages?with=%d' % self.uid_b,
                               headers=self._h(self.tok_a)).get_json()
        row = [m for m in data['messages'] if m['id'] == mid][0]
        self.assertEqual(row['content'], '三分钟前的')
        self.assertTrue(row['read_at'])

    def test_07_group_recall_and_search_excludes(self):
        resp = self.client.post('/api/groups/%d/messages' % self.gid,
                                json={'content': '群里发错的秘密词'},
                                headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        data = self.client.get('/api/groups/%d/messages' % self.gid,
                               headers=self._h(self.tok_a)).get_json()
        mid = [m for m in data['messages'] if m['content'] == '群里发错的秘密词'][0]['id']
        resp = self.client.post('/api/groups/%d/messages/%d/recall' % (self.gid, mid),
                                headers=self._h(self.tok_b))
        self.assertEqual(resp.status_code, 403, '别人不能撤回')
        resp = self.client.post('/api/groups/%d/messages/%d/recall' % (self.gid, mid),
                                headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        data = self.client.get('/api/groups/%d/messages' % self.gid,
                               headers=self._h(self.tok_b)).get_json()
        row = [m for m in data['messages'] if m['id'] == mid][0]
        self.assertEqual(row['kind'], 'recalled')
        self.assertNotIn('秘密词', row['content'])
        self.assertIn('撤回了一条消息', row['content'])
        # 群内搜索不命中已撤回原文
        data = self.client.get('/api/groups/%d/messages/search?q=秘密词' % self.gid,
                               headers=self._h(self.tok_b)).get_json()
        self.assertEqual(data['total'], 0)
        # 群列表预览不露原文（撤回的是最后一条时）
        g = [x for x in self._groups(self.tok_b) if x['id'] == self.gid][0]
        self.assertNotIn('秘密词', g['last_content'] or '')

    def test_08_recall_unauthenticated_401(self):
        resp = self.client.post('/api/messages/1/recall')
        self.assertEqual(resp.status_code, 401)
        resp = self.client.post('/api/groups/1/messages/1/recall')
        self.assertEqual(resp.status_code, 401)

    # ── 群头像 ──
    def test_09_group_avatar_validation_and_member_403(self):
        # 普通成员改群头像 403 人话
        resp = self.client.patch('/api/groups/%d' % self.gid,
                                 json={'avatar': '/uploads/images/x.png'},
                                 headers=self._h(self.tok_b))
        self.assertEqual(resp.status_code, 403, resp.get_json())
        self.assertIn('群主', resp.get_json()['error'])
        # 群主塞外站地址/任意字符串拒绝
        for bad in ('https://example.com/a.png', '随便写', '/uploads/chat/a.png',
                    '/uploads/images/a.exe'):
            resp = self.client.patch('/api/groups/%d' % self.gid,
                                     json={'avatar': bad},
                                     headers=self._h(self.tok_a))
            self.assertEqual(resp.status_code, 400, bad)
        # 本站图片路径可设、列表随行带回、清空恢复拼贴
        resp = self.client.patch('/api/groups/%d' % self.gid,
                                 json={'avatar': '/uploads/images/n1_abc123.png'},
                                 headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        g = [x for x in self._groups(self.tok_b) if x['id'] == self.gid][0]
        self.assertEqual(g['avatar'], '/uploads/images/n1_abc123.png')
        self.assertTrue(g['member_preview'], '随行预览不破')
        resp = self.client.patch('/api/groups/%d' % self.gid,
                                 json={'avatar': ''},
                                 headers=self._h(self.tok_a))
        self.assertEqual(resp.status_code, 200, resp.get_json())
        g = [x for x in self._groups(self.tok_b) if x['id'] == self.gid][0]
        self.assertFalse(g['avatar'])


if __name__ == '__main__':
    unittest.main()
