# -*- coding: utf-8 -*-
"""后端/网页遗留组七（2026-12-28）：
1. /api/search 合集区封顶 10 本无总数无分页 → series_offset/
   series_limit 分页 + series_total/series_has_more 明说，
   不带新参数与旧版一致（第一页 10 本），私密不靠总数泄露。
2. 已翻旧消息撤回需重进 → 单聊/群聊 GET 带 recalled_since 时
   回增量 recalled 占位列表 + server_time 水位，轮询原地替换；
   不带参数行为不变，非法水位 400 说人话。

跑法（backend 目录）：
DB_HOST=127.0.0.1 <venv>/python -m pytest tests/test_be_legacy7_1228.py -v
连本地 MariaDB 开发库，用完清理自己建的数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

TAG = 'legacy7' + secrets.token_hex(3)
N_SERIES = 12  # 超过旧封顶 10


def _q(s):
    return urllib.parse.quote(s)


class BeLegacy7Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.doc_ids, cls.series_ids, cls.gids = [], [], [], []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                def user(name):
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)", (TAG + '-' + name, TAG + name))
                    uid = cur.lastrowid
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.uids.append(uid)
                    return uid, tok

                cls.uid_a, cls.tok_a = user('a')
                cls.uid_b, cls.tok_b = user('b')
                # 12 本公开合集同词命中 + 1 本全私密同词（总数不许泄露它）
                for i in range(N_SERIES):
                    sfx = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility) VALUES "
                        "('笔记', %s, %s, %s, '正文', %s, 'public')",
                        (TAG + '章%d' % i, TAG + '-' + sfx, 'o' + sfx,
                         cls.uid_a))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    cur.execute(
                        "INSERT INTO note_series (user_id, title, description) "
                        "VALUES (%s, %s, %s)",
                        (cls.uid_a, TAG + '合集%02d' % i, TAG + 'seriesword'))
                    sid = cur.lastrowid
                    cls.series_ids.append(sid)
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order) VALUES (%s, %s, 0)",
                        (sid, did))
                sfx = secrets.token_hex(6)
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, "
                    "content, user_id, visibility) VALUES "
                    "('笔记', %s, %s, %s, '正文', %s, 'private')",
                    (TAG + '私密章', TAG + '-' + sfx, 'o' + sfx, cls.uid_a))
                did = cur.lastrowid
                cls.doc_ids.append(did)
                cur.execute(
                    "INSERT INTO note_series (user_id, title, description) "
                    "VALUES (%s, %s, %s)",
                    (cls.uid_a, TAG + '私密合集', TAG + 'seriesword'))
                sid = cur.lastrowid
                cls.series_ids.append(sid)
                cur.execute(
                    "INSERT INTO note_series_items "
                    "(series_id, doc_id, sort_order) VALUES (%s, %s, 0)",
                    (sid, did))
                # 单聊：b 发给 a 一条（稍后撤回，模拟已翻到的旧消息）
                cur.execute(
                    "INSERT INTO messages (sender_id, receiver_id, content) "
                    "VALUES (%s, %s, %s)", (cls.uid_b, cls.uid_a, TAG + '旧消息'))
                cls.direct_mid = cur.lastrowid
                # 群聊同理
                cur.execute(
                    "INSERT INTO chat_groups (name, owner_id) VALUES (%s, %s)",
                    (TAG + '群', cls.uid_a))
                cls.gid = cur.lastrowid
                cls.gids.append(cls.gid)
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute(
                        "INSERT INTO chat_group_members (group_id, user_id) "
                        "VALUES (%s, %s)", (cls.gid, uid))
                cur.execute(
                    "INSERT INTO group_messages (group_id, sender_id, content) "
                    "VALUES (%s, %s, %s)", (cls.gid, cls.uid_b, TAG + '群旧消息'))
                cls.group_mid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for gid in cls.gids:
                    cur.execute(
                        "DELETE FROM message_reads WHERE message_id IN "
                        "(SELECT id FROM group_messages WHERE group_id=%s)",
                        (gid,))
                    cur.execute(
                        "DELETE FROM group_messages WHERE group_id=%s", (gid,))
                    cur.execute(
                        "DELETE FROM chat_group_members WHERE group_id=%s",
                        (gid,))
                    cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
                for sid in cls.series_ids:
                    cur.execute(
                        "DELETE FROM note_series_items WHERE series_id=%s",
                        (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in cls.uids:
                    cur.execute(
                        "DELETE FROM notifications WHERE user_id=%s OR "
                        "actor_id=%s", (uid, uid))
                    cur.execute(
                        "DELETE FROM messages WHERE sender_id=%s OR "
                        "receiver_id=%s", (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def _h(tok):
        return {'Authorization': 'Bearer ' + tok}

    # ── 搜索合集分页 ──
    def test_search_series_total_and_paging(self):
        r = self.client.get('/api/search?q=' + _q(TAG + 'seriesword'))
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(len(d['series_results']), 10, '默认第一页仍 10 本')
        self.assertEqual(d['series_total'], N_SERIES,
                         '明说共几本，私密合集不进总数')
        self.assertTrue(d['series_has_more'])
        first_ids = [x['id'] for x in d['series_results']]
        r2 = self.client.get(
            '/api/search?q=' + _q(TAG + 'seriesword') +
            '&series_offset=10&series_limit=10')
        d2 = r2.get_json()
        self.assertEqual(len(d2['series_results']), N_SERIES - 10)
        self.assertEqual(d2['series_total'], N_SERIES)
        self.assertFalse(d2['series_has_more'])
        self.assertFalse(set(first_ids) &
                         {x['id'] for x in d2['series_results']},
                         '第二页不与第一页重复')
        # 笔记翻到第二页时显式要合集页也能拿到（独立分页）
        r3 = self.client.get(
            '/api/search?q=' + _q(TAG + 'seriesword') +
            '&offset=20&series_offset=10')
        self.assertEqual(len(r3.get_json()['series_results']),
                         N_SERIES - 10)
        # 不显式要合集页、笔记翻页时仍不重复给合集（旧行为）
        r4 = self.client.get(
            '/api/search?q=' + _q(TAG + 'seriesword') + '&offset=20')
        self.assertEqual(r4.get_json()['series_results'], [])
        self.assertEqual(r4.get_json()['series_total'], N_SERIES)

    def test_search_series_bad_paging_400(self):
        for qs in ('series_offset=-1', 'series_offset=x',
                   'series_limit=0', 'series_limit=x'):
            r = self.client.get('/api/search?q=' + _q(TAG) + '&' + qs)
            self.assertEqual(r.status_code, 400, qs)
            self.assertTrue(r.get_json().get('error'))

    # ── 已翻旧消息撤回增量 ──
    def test_direct_recalled_since_incremental(self):
        # a 打开会话拿到水位（此时消息还没撤回）
        r = self.client.get('/api/messages?with=%s&limit=50' % self.uid_b,
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertTrue(d.get('server_time'), '响应带服务端水位')
        since = d['server_time']
        mine = [m for m in d['messages'] if m['id'] == self.direct_mid]
        self.assertEqual(mine[0]['content'], TAG + '旧消息')
        # b 撤回（2 分钟内）
        rr = self.client.post('/api/messages/%d/recall' % self.direct_mid,
                              headers=self._h(self.tok_b))
        self.assertEqual(rr.status_code, 200)
        # a 轮询带水位：增量里有这条占位，不用重进/翻页
        r2 = self.client.get(
            '/api/messages?with=%s&limit=1&recalled_since=%s'
            % (self.uid_b, _q(since)), headers=self._h(self.tok_a))
        d2 = r2.get_json()
        inc = [x for x in d2.get('recalled', [])
               if x['id'] == self.direct_mid]
        self.assertEqual(len(inc), 1, '已翻旧消息撤回进增量')
        self.assertEqual(inc[0]['kind'], 'recalled')
        self.assertIn('撤回了一条消息', inc[0]['content'])
        self.assertNotIn(TAG + '旧消息', inc[0]['content'], '原文不回')
        self.assertTrue(d2.get('server_time'))
        # 不带水位不回增量（旧行为）；非法水位 400
        r3 = self.client.get('/api/messages?with=%s' % self.uid_b,
                             headers=self._h(self.tok_a))
        self.assertEqual(r3.get_json().get('recalled', []), [])
        r4 = self.client.get(
            '/api/messages?with=%s&recalled_since=garbage' % self.uid_b,
            headers=self._h(self.tok_a))
        self.assertEqual(r4.status_code, 400)

    def test_group_recalled_since_incremental(self):
        r = self.client.get('/api/groups/%d/messages?limit=50' % self.gid,
                            headers=self._h(self.tok_a))
        d = r.get_json()
        self.assertTrue(d.get('server_time'))
        since = d['server_time']
        rr = self.client.post(
            '/api/groups/%d/messages/%d/recall' % (self.gid, self.group_mid),
            headers=self._h(self.tok_b))
        self.assertEqual(rr.status_code, 200)
        r2 = self.client.get(
            '/api/groups/%d/messages?limit=1&recalled_since=%s'
            % (self.gid, _q(since)), headers=self._h(self.tok_a))
        inc = [x for x in r2.get_json().get('recalled', [])
               if x['id'] == self.group_mid]
        self.assertEqual(len(inc), 1)
        self.assertIn('撤回了一条消息', inc[0]['content'])
        self.assertNotIn(TAG + '群旧消息', inc[0]['content'])
