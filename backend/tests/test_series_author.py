# -*- coding: utf-8 -*-
"""按作者查合集（2026-12-26，他人主页合集 tab 的接口底座）：
GET /api/series?author_id=<uid> 分页与广场列表同口径（page/limit/total/
has_more）。隐私真拦截：
- 游客/他人/管理员看别人：只回有公开章节且未被管理员隐藏的合集，
  chapter_count 只数公开章节；私密合集（章节全私密/空合集）与隐藏
  合集的标题、篇数一律不泄露。管理员看全量走 /api/admin/series，
  公开列表不给管理员开后门（与详情非作者 hidden 404 同口径）。
- 作者本人查自己：自己的全回（含空合集/全私密/被隐藏，hidden 标记
  如实带回），chapter_count 是总篇数、另带 public_count（与
  /api/series/mine 同口径）。
- author_id 非法（非数字/<=0）400；作者不存在回空列表不 404。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_series_author.py -v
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


def _seed_user(name, role='user'):
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, role) "
                "VALUES (%s, 'x', %s, %s)",
                ('series-author-' + name + '-' + suffix, '作者' + name, role))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _seed_doc(uid, title, visibility):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('笔记', %s, %s, %s, '正文', %s, %s)",
                (title, 'series-author-doc-' + suffix, 'sa' + suffix, uid, visibility))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return doc_id


def _seed_series(uid, title, doc_ids=(), hidden=0):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO note_series (user_id, title, description, hidden) "
                "VALUES (%s, %s, '简介', %s)", (uid, title, hidden))
            sid = cur.lastrowid
            for idx, did in enumerate(doc_ids):
                cur.execute(
                    "INSERT INTO note_series_items (series_id, doc_id, sort_order) "
                    "VALUES (%s, %s, %s)", (sid, did, idx))
        conn.commit()
    finally:
        conn.close()
    return sid


class SeriesAuthorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid_a, cls.tok_a = _seed_user('a')
        cls.uid_b, cls.tok_b = _seed_user('b')
        cls.uid_admin, cls.tok_admin = _seed_user('admin', role='admin')
        cls.pub1 = _seed_doc(cls.uid_a, '公开章一', 'public')
        cls.pub2 = _seed_doc(cls.uid_a, '公开章二', 'public')
        cls.priv1 = _seed_doc(cls.uid_a, '私密章不许泄露', 'private')
        cls.bpub = _seed_doc(cls.uid_b, '别人的公开章', 'public')
        tag = secrets.token_hex(3)
        cls.tag = tag
        # A 的合集：公开（含一章后来转私密）/ 全私密 / 空 / 被管理员隐藏
        cls.s_pub = _seed_series(cls.uid_a, '公开合集' + tag,
                                 [cls.pub1, cls.pub2, cls.priv1])
        cls.s_priv = _seed_series(cls.uid_a, '私密合集不许泄露' + tag,
                                  [cls.priv1])
        cls.s_empty = _seed_series(cls.uid_a, '空合集不许泄露' + tag, [])
        cls.s_hidden = _seed_series(cls.uid_a, '隐藏合集不许泄露' + tag,
                                    [cls.pub1], hidden=1)
        # 分页用：再补两本公开合集，A 公开口径共 3 本
        cls.s_pub2 = _seed_series(cls.uid_a, '公开合集二' + tag, [cls.pub2])
        cls.s_pub3 = _seed_series(cls.uid_a, '公开合集三' + tag, [cls.pub1])
        # B 的公开合集：按作者过滤时不能串进来
        cls.s_b = _seed_series(cls.uid_b, '别人合集' + tag, [cls.bpub])
        cls.public_ids = {cls.s_pub, cls.s_pub2, cls.s_pub3}
        cls.all_a_ids = cls.public_ids | {cls.s_priv, cls.s_empty, cls.s_hidden}

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (cls.uid_a, cls.uid_b, cls.uid_admin):
                    cur.execute(
                        "DELETE FROM note_series_items WHERE series_id IN "
                        "(SELECT id FROM note_series WHERE user_id=%s)", (uid,))
                    cur.execute("DELETE FROM note_series WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
                for did in (cls.pub1, cls.pub2, cls.priv1, cls.bpub):
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _by_author(self, author_id, tok=None, **params):
        params['author_id'] = author_id
        headers = self._h(tok) if tok else {}
        r = self.client.get('/api/series', query_string=params, headers=headers)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r

    def test_guest_sees_only_public_unhidden(self):
        r = self._by_author(self.uid_a)
        d = r.get_json()['data']
        ids = {x['id'] for x in d['items']}
        self.assertEqual(ids, self.public_ids)
        self.assertEqual(d['total'], 3)
        self.assertFalse(d['has_more'])
        book = {x['id']: x for x in d['items']}[self.s_pub]
        # chapter_count 只数公开章节，私密章不进篇数
        self.assertEqual(book['chapter_count'], 2)
        self.assertFalse(book['hidden'])
        # 私密/空/隐藏合集标题一律不出现在响应里
        body = r.get_data(as_text=True)
        self.assertNotIn('私密合集不许泄露', body)
        self.assertNotIn('空合集不许泄露', body)
        self.assertNotIn('隐藏合集不许泄露', body)
        self.assertNotIn('私密章不许泄露', body)

    def test_other_user_and_admin_same_as_guest(self):
        for tok in (self.tok_b, self.tok_admin):
            d = self._by_author(self.uid_a, tok=tok).get_json()['data']
            self.assertEqual({x['id'] for x in d['items']}, self.public_ids)
            self.assertEqual(d['total'], 3)

    def test_owner_sees_all_own(self):
        d = self._by_author(self.uid_a, tok=self.tok_a).get_json()['data']
        ids = {x['id'] for x in d['items']}
        self.assertEqual(ids, self.all_a_ids)
        self.assertEqual(d['total'], 6)
        by_id = {x['id']: x for x in d['items']}
        self.assertTrue(by_id[self.s_hidden]['hidden'])
        self.assertEqual(by_id[self.s_pub]['chapter_count'], 3)
        self.assertEqual(by_id[self.s_pub]['public_count'], 2)
        self.assertEqual(by_id[self.s_priv]['public_count'], 0)

    def test_pagination(self):
        d1 = self._by_author(self.uid_a, limit=2, page=1).get_json()['data']
        self.assertEqual(len(d1['items']), 2)
        self.assertEqual(d1['total'], 3)
        self.assertTrue(d1['has_more'])
        d2 = self._by_author(self.uid_a, limit=2, page=2).get_json()['data']
        self.assertEqual(len(d2['items']), 1)
        self.assertFalse(d2['has_more'])
        seen = [x['id'] for x in d1['items']] + [x['id'] for x in d2['items']]
        self.assertEqual(set(seen), self.public_ids)
        # 本人分页 total 是自己的全部
        dm = self._by_author(self.uid_a, tok=self.tok_a,
                             limit=4, page=2).get_json()['data']
        self.assertEqual(dm['total'], 6)
        self.assertEqual(len(dm['items']), 2)
        self.assertFalse(dm['has_more'])

    def test_invalid_and_missing_author(self):
        for bad in ('abc', '0', '-1', '1.5'):
            r = self.client.get('/api/series', query_string={'author_id': bad})
            self.assertEqual(r.status_code, 400, bad)
            self.assertEqual(r.get_json()['error']['code'], 'validation_error')
        d = self._by_author(987654321).get_json()['data']
        self.assertEqual(d['items'], [])
        self.assertEqual(d['total'], 0)
        self.assertFalse(d['has_more'])

    def test_author_with_search_stays_private_safe(self):
        # q 命中公开合集标题：按作者 + 搜索组合可用
        d = self._by_author(self.uid_a, q='公开合集二' + self.tag).get_json()['data']
        self.assertEqual([x['id'] for x in d['items']], [self.s_pub2])
        # q 命中私密合集标题：游客仍看不到（搜索不许把私密合集带出来）
        r = self._by_author(self.uid_a, q='私密合集不许泄露' + self.tag)
        self.assertEqual(r.get_json()['data']['items'], [])
        self.assertNotIn('私密合集不许泄露', r.get_data(as_text=True))

    def test_square_list_unchanged_without_author(self):
        r = self.client.get('/api/series', query_string={'limit': 100})
        ids = {x['id'] for x in r.get_json()['data']['items']}
        self.assertTrue(self.public_ids <= ids)
        self.assertIn(self.s_b, ids)
        self.assertNotIn(self.s_priv, ids)
        self.assertNotIn(self.s_empty, ids)
        self.assertNotIn(self.s_hidden, ids)


if __name__ == '__main__':
    unittest.main()
