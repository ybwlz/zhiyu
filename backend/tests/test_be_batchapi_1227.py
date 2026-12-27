# -*- coding: utf-8 -*-
"""后端批量接口组（2026-12-27）：群成员头像随行预览 + 合集批量详情。

背景盘点：App 消息页逐群调 GET /api/groups/<gid> 拼成员头像（无封顶），
广场合集栏为前 3 章标题逐本 getSeries（封顶 6 本），均无批量口径。

- 群：GET /api/groups 随行带 member_preview（每群最多 9 位、按入群
  顺序，字段与群详情 members 同形：id/username/nickname/avatar/
  author_avatar_index，已注销成员昵称/头像打码同详情口径）。选随行
  不选批量接口：群列表本来就要拉，随行是零额外请求，比再发一次
  批量请求更省；列表只回自己所在群，非成员群不出现、不泄露成员。
- 合集：POST /api/series/batch {ids:[...]} 一次最多 100 本，回
  {ok, data:{items:{"<id>": {...}}}}，每本带标题/封面/简介/作者/
  chapter_count（公开篇数，与单查详情同口径）/first_chapters
  （前 3 章 doc_id/title/public_id/visibility/sort_order）。
  可见性与单查 GET /api/series/<id> 一致：非作者看隐藏合集、
  无公开章节合集直接不在 items 里（不泄露存在，同单查 404）；
  游客只见公开；作者本人见自己的全部（含隐藏/空/全私密，
  hidden 如实、first_chapters 含私密章并带 visibility）。
  不带全量 chapters/is_following/follower_count/pending_sync_count
  （栏预览用不上，要全量走单查）。
- 非法参数 400 说人话（新信封 validation_error）；空列表回空 items。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_batchapi_1227.py -v
连本地 MariaDB 开发库，用完清理自己建的测试数据。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

SUF = secrets.token_hex(4)


def _seed_user(name, avatar=None, avatar_index=None, cancelled=False,
               with_token=True):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, avatar, "
                "avatar_index, cancelled_at) VALUES (%s, 'x', %s, %s, %s, %s)",
                ('batchapi-' + name + '-' + SUF, '批量' + name, avatar,
                 avatar_index, '2026-12-27 00:00:00' if cancelled else None))
            uid = cur.lastrowid
            tok = None
            if with_token:
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _seed_group(name, owner_id, member_ids, avatar=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO chat_groups (name, owner_id, avatar) "
                "VALUES (%s, %s, %s)", (name, owner_id, avatar))
            gid = cur.lastrowid
            for uid in member_ids:
                cur.execute(
                    "INSERT INTO chat_group_members (group_id, user_id) "
                    "VALUES (%s, %s)", (gid, uid))
        conn.commit()
    finally:
        conn.close()
    return gid


def _seed_doc(uid, title, visibility='public'):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, "
                "user_id, visibility) VALUES ('笔记', %s, %s, %s, '正文', %s, %s)",
                (title, 'batchapi-' + suffix, 'ba' + suffix, uid, visibility))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return doc_id


def _seed_series(uid, title, doc_ids, hidden=0, cover=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO note_series (user_id, title, cover, description, "
                "hidden) VALUES (%s, %s, %s, %s, %s)",
                (uid, title, cover, title + '简介', hidden))
            sid = cur.lastrowid
            for i, did in enumerate(doc_ids):
                cur.execute(
                    "INSERT INTO note_series_items (series_id, doc_id, "
                    "sort_order) VALUES (%s, %s, %s)", (sid, did, i))
        conn.commit()
    finally:
        conn.close()
    return sid


class BatchApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid_a, cls.tok_a = _seed_user('a', avatar='/uploads/a.png')
        cls.uid_b, cls.tok_b = _seed_user(
            'b', avatar='/uploads/b.png', avatar_index=3)
        cls.uid_c, cls.tok_c = _seed_user('c')
        cls.uid_d, _ = _seed_user(
            'd', avatar='/uploads/d.png', cancelled=True, with_token=False)
        cls.extra_uids = [
            _seed_user('x%d' % i, with_token=False)[0] for i in range(11)]
        # g1：A 群主 + B + 已注销 D；g2：B 的群（A 不在）；g_big：12 人验封顶
        cls.g1 = _seed_group('批量群一', cls.uid_a,
                             [cls.uid_a, cls.uid_b, cls.uid_d])
        cls.g2 = _seed_group('批量群二', cls.uid_b, [cls.uid_b, cls.uid_c],
                             avatar='/uploads/g2.png')
        cls.g_big = _seed_group('批量大群', cls.uid_a,
                                [cls.uid_a] + cls.extra_uids)
        # 合集：s_pub 私密章排第一 + 5 公开章；隐藏/全私密/空/别人的
        cls.doc_priv = _seed_doc(cls.uid_a, '批量私密章', 'private')
        cls.doc_pubs = [_seed_doc(cls.uid_a, '批量公开章%d' % i)
                        for i in range(1, 6)]
        cls.doc_hidden = _seed_doc(cls.uid_a, '批量隐藏合集章')
        cls.doc_other = _seed_doc(cls.uid_b, '批量别人章')
        cls.s_pub = _seed_series(
            cls.uid_a, '批量公开合集',
            [cls.doc_priv] + cls.doc_pubs, cover='/uploads/cover.png')
        cls.s_hidden = _seed_series(cls.uid_a, '批量隐藏合集',
                                    [cls.doc_hidden], hidden=1)
        cls.s_privonly = _seed_series(cls.uid_a, '批量全私密合集',
                                      [cls.doc_priv])
        cls.s_empty = _seed_series(cls.uid_a, '批量空合集', [])
        cls.s_other = _seed_series(cls.uid_b, '批量别人合集',
                                   [cls.doc_other])

    @classmethod
    def tearDownClass(cls):
        uids = [cls.uid_a, cls.uid_b, cls.uid_c, cls.uid_d] + cls.extra_uids
        doc_ids = ([cls.doc_priv, cls.doc_hidden, cls.doc_other]
                   + cls.doc_pubs)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for gid in (cls.g1, cls.g2, cls.g_big):
                    cur.execute("DELETE FROM chat_group_members "
                                "WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
                for uid in uids:
                    cur.execute(
                        "DELETE FROM note_series_items WHERE series_id IN "
                        "(SELECT id FROM note_series WHERE user_id=%s)", (uid,))
                    cur.execute("DELETE FROM note_series WHERE user_id=%s",
                                (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
                for did in doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    # ── 群列表随行成员预览 ──────────────────────────────────
    def test_group_list_requires_login(self):
        r = self.client.get('/api/groups')
        self.assertEqual(r.status_code, 401)

    def test_group_list_member_preview(self):
        r = self.client.get('/api/groups', headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        groups = {g['id']: g for g in r.get_json()}
        # 只回自己所在群：B 的 g2 不出现，成员不泄露
        self.assertIn(self.g1, groups)
        self.assertIn(self.g_big, groups)
        self.assertNotIn(self.g2, groups)
        g1 = groups[self.g1]
        # 旧字段不动
        self.assertEqual(g1['member_count'], 3)
        self.assertIn('unread_count', g1)
        self.assertIn('last_content', g1)
        preview = g1['member_preview']
        self.assertEqual([m['id'] for m in preview],
                         [self.uid_a, self.uid_b, self.uid_d])
        b = preview[1]
        self.assertEqual(b['avatar'], '/uploads/b.png')
        self.assertEqual(b['author_avatar_index'], 3)
        self.assertEqual(b['nickname'], '批量b')
        # 已注销成员打码与群详情同口径
        d = preview[2]
        self.assertEqual(d['nickname'], '已注销用户')
        self.assertIsNone(d['avatar'])

    def test_group_list_preview_capped_at_9(self):
        r = self.client.get('/api/groups', headers=self._h(self.tok_a))
        groups = {g['id']: g for g in r.get_json()}
        big = groups[self.g_big]
        self.assertEqual(big['member_count'], 12)
        self.assertEqual(len(big['member_preview']), 9)
        self.assertEqual(big['member_preview'][0]['id'], self.uid_a)

    def test_group_list_preview_for_member(self):
        r = self.client.get('/api/groups', headers=self._h(self.tok_b))
        groups = {g['id']: g for g in r.get_json()}
        self.assertIn(self.g2, groups)
        self.assertEqual(
            [m['id'] for m in groups[self.g2]['member_preview']],
            [self.uid_b, self.uid_c])
        self.assertEqual(groups[self.g2]['avatar'], '/uploads/g2.png')

    # ── 合集批量详情 ────────────────────────────────────────
    def _batch(self, ids, tok=None):
        headers = self._h(tok) if tok else {}
        return self.client.post('/api/series/batch', json={'ids': ids},
                                headers=headers)

    def test_series_batch_guest_only_public(self):
        r = self._batch([self.s_pub, self.s_hidden, self.s_privonly,
                         self.s_empty, self.s_other, 999999999])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertTrue(body['ok'])
        items = body['data']['items']
        # 隐藏/全私密/空/不存在：不在 items 里，不泄露存在
        self.assertEqual(set(items),
                         {str(self.s_pub), str(self.s_other)})
        pub = items[str(self.s_pub)]
        self.assertEqual(pub['title'], '批量公开合集')
        self.assertEqual(pub['cover'], '/uploads/cover.png')
        self.assertEqual(pub['chapter_count'], 5)
        self.assertFalse(pub['is_mine'])
        self.assertFalse(pub['hidden'])
        self.assertNotIn('public_count', pub)
        # 前 3 章只回公开章（私密章排第一也不进游客预览）
        self.assertEqual([c['title'] for c in pub['first_chapters']],
                         ['批量公开章1', '批量公开章2', '批量公开章3'])
        self.assertTrue(all(c['visibility'] == 'public'
                            for c in pub['first_chapters']))
        self.assertEqual(pub['first_chapters'][0]['doc_id'],
                         self.doc_pubs[0])
        self.assertTrue(pub['first_chapters'][0]['public_id'])

    def test_series_batch_owner_sees_own_all(self):
        r = self._batch([self.s_pub, self.s_hidden, self.s_privonly,
                         self.s_empty, self.s_other], tok=self.tok_a)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(set(items), {str(self.s_pub), str(self.s_hidden),
                                      str(self.s_privonly),
                                      str(self.s_empty), str(self.s_other)})
        self.assertTrue(items[str(self.s_hidden)]['hidden'])
        self.assertTrue(items[str(self.s_hidden)]['is_mine'])
        self.assertEqual(items[str(self.s_empty)]['chapter_count'], 0)
        self.assertEqual(items[str(self.s_empty)]['first_chapters'], [])
        pub = items[str(self.s_pub)]
        self.assertTrue(pub['is_mine'])
        self.assertEqual(pub['public_count'], 5)
        # 作者前 3 章含私密章并带 visibility（与单查详情同口径）
        self.assertEqual(pub['first_chapters'][0]['title'], '批量私密章')
        self.assertEqual(pub['first_chapters'][0]['visibility'], 'private')
        self.assertFalse(items[str(self.s_other)]['is_mine'])

    def test_series_batch_non_owner_no_leak(self):
        r = self._batch([self.s_hidden, self.s_privonly, self.s_other],
                        tok=self.tok_b)
        items = r.get_json()['data']['items']
        self.assertEqual(set(items), {str(self.s_other)})
        self.assertTrue(items[str(self.s_other)]['is_mine'])

    def test_series_batch_empty_and_duplicates(self):
        r = self._batch([])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['data']['items'], {})
        r = self._batch([self.s_pub, self.s_pub])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(set(r.get_json()['data']['items']),
                         {str(self.s_pub)})

    def test_series_batch_validation(self):
        for payload in ({}, {'ids': 'x'}, {'ids': [0]}, {'ids': [-1]},
                        {'ids': ['1']}, {'ids': [True]}, {'ids': [1.5]},
                        {'ids': list(range(1, 102))}):
            r = self.client.post('/api/series/batch', json=payload)
            self.assertEqual(r.status_code, 400,
                             (payload, r.get_data(as_text=True)))
            body = r.get_json()
            self.assertFalse(body['ok'])
            self.assertEqual(body['error']['code'], 'validation_error')
            self.assertTrue(body['error']['message'])


if __name__ == '__main__':
    unittest.main()
