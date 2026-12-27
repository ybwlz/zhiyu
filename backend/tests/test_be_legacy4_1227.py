# -*- coding: utf-8 -*-
"""后端遗留组四（2026-12-27）：评论分页 + 合集进度批量 + 热门搜索词服务端。

- GET /api/notes/<id>/comments?limit=&offset=：带分页参数回
  {items,total,offset,limit,has_more}，排序 created_at+id 稳定；
  不带参数保持旧口径直接回全量列表（App 在用，接入分页留后续）。
  非法参数 400 说人话；私密/回收站笔记可见性口径不变。
- POST /api/reading-progress/batch {doc_ids:[...]}：一次回多章进度，
  上限 500；只回当前用户自己的，未登录 401，他人进度不泄露。
- GET /api/search/hot：服务端全量统计（公开、未进回收站、未编进
  合集的笔记，与广场信息流同口径）的科目+标签按篇数排，不再只取
  网页当前页；没数据回空列表，不编假词。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_legacy4_1227.py -v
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


def _seed_user(name):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)", ('legacy4-' + name + '-' + SUF, '遗留四' + name))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _seed_doc(uid, title, visibility='public', type_='笔记', trashed=False):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                "visibility, trashed_at) VALUES (%s, %s, %s, %s, '正文', %s, %s, %s)",
                (type_, title, 'legacy4-' + suffix, 'l4' + suffix, uid, visibility,
                 '2026-12-27 00:00:00' if trashed else None))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return doc_id


def _seed_comment(doc_id, uid, content, created_at):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO note_comments (doc_id, user_id, content, created_at) "
                "VALUES (%s, %s, %s, %s)", (doc_id, uid, content, created_at))
            cid = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return cid


def _seed_tag(uid, doc_id, name):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO tags (user_id, name) VALUES (%s, %s) "
                        "ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)", (uid, name))
            tid = cur.lastrowid
            cur.execute("INSERT INTO note_tags (note_id, tag_id) VALUES (%s, %s)",
                        (doc_id, tid))
        conn.commit()
    finally:
        conn.close()
    return tid


def _seed_progress(uid, doc_id, pct, finished=0):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO reading_progress (user_id, doc_id, pct, finished) "
                "VALUES (%s, %s, %s, %s) ON DUPLICATE KEY UPDATE pct=VALUES(pct), "
                "finished=VALUES(finished)", (uid, doc_id, pct, finished))
        conn.commit()
    finally:
        conn.close()


class Legacy4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid_a, cls.tok_a = _seed_user('a')
        cls.uid_b, cls.tok_b = _seed_user('b')
        cls.doc_ids = []
        cls.tag_ids = []

        # 评论分页：5 条，前 3 条同一秒（验 id 兜底稳定排序）
        cls.pub = _seed_doc(cls.uid_a, '遗留四评论页')
        cls.doc_ids.append(cls.pub)
        cls.cids = [
            _seed_comment(cls.pub, cls.uid_b, 'c%d' % i,
                          '2026-12-27 10:00:00' if i < 3 else
                          '2026-12-27 10:0%d:00' % i)
            for i in range(5)
        ]
        cls.priv = _seed_doc(cls.uid_a, '遗留四私密', visibility='private')
        cls.trashed = _seed_doc(cls.uid_a, '遗留四回收站', trashed=True)
        cls.doc_ids += [cls.priv, cls.trashed]
        _seed_comment(cls.priv, cls.uid_a, '私密评论', '2026-12-27 10:00:00')
        _seed_comment(cls.trashed, cls.uid_a, '回收站评论', '2026-12-27 10:00:00')

        # 进度批量：a 读了 pub(40%) 与 priv(读完)，b 读了 pub(90%)
        _seed_progress(cls.uid_a, cls.pub, 40)
        _seed_progress(cls.uid_a, cls.priv, 100, finished=1)
        _seed_progress(cls.uid_b, cls.pub, 90)

        # 热门词：科目甲 3 篇公开 > 标签乙 2 篇 > 科目丙 1 篇；
        # 私密/回收站/合集章节的独有词不许出现
        cls.type_a = '科目甲' + SUF
        cls.type_c = '科目丙' + SUF
        cls.tag_b = '标签乙' + SUF
        for i in range(3):
            d = _seed_doc(cls.uid_a, '热门甲%d' % i, type_=cls.type_a)
            cls.doc_ids.append(d)
            if i < 2:
                cls.tag_ids.append(_seed_tag(cls.uid_a, d, cls.tag_b))
        d = _seed_doc(cls.uid_b, '热门丙', type_=cls.type_c)
        cls.doc_ids.append(d)
        cls.type_priv = '私密科' + SUF
        cls.type_trash = '回收站科' + SUF
        cls.type_series = '合集科' + SUF
        for t, kw in ((cls.type_priv, {'visibility': 'private'}),
                      (cls.type_trash, {'trashed': True}),
                      (cls.type_series, {})):
            d = _seed_doc(cls.uid_a, '不该上热门', type_=t, **kw)
            cls.doc_ids.append(d)
            if t == cls.type_series:
                cls.series_doc = d
        # 把合集科那篇编进一个合集（章节不散列，与信息流同口径）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO note_series (user_id, title) VALUES (%s, %s)",
                    (cls.uid_a, '遗留四合集' + SUF))
                cls.series_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO note_series_items (series_id, doc_id, sort_order) "
                    "VALUES (%s, %s, 0)", (cls.series_id, cls.series_doc))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_series_items WHERE series_id=%s",
                            (cls.series_id,))
                cur.execute("DELETE FROM note_series WHERE id=%s", (cls.series_id,))
                for tid in cls.tag_ids:
                    cur.execute("DELETE FROM note_tags WHERE tag_id=%s", (tid,))
                    cur.execute("DELETE FROM tags WHERE id=%s", (tid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM note_comments WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM reading_progress WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    # ── 评论分页 ──────────────────────────────────────────────
    def test_comments_legacy_no_params_full_list(self):
        r = self.client.get('/api/notes/%d/comments' % self.pub)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rows = r.get_json()
        self.assertIsInstance(rows, list)  # App 旧调用：直接回列表
        self.assertEqual([x['id'] for x in rows], self.cids)

    def test_comments_paged(self):
        r = self.client.get('/api/notes/%d/comments?limit=2&offset=0' % self.pub)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual(d['total'], 5)
        self.assertEqual(d['limit'], 2)
        self.assertEqual(d['offset'], 0)
        self.assertTrue(d['has_more'])
        self.assertEqual([x['id'] for x in d['items']], self.cids[:2])

        r = self.client.get('/api/notes/%d/comments?limit=2&offset=4' % self.pub)
        d = r.get_json()
        self.assertEqual([x['id'] for x in d['items']], self.cids[4:])
        self.assertFalse(d['has_more'])

        # 翻过头回空页不报错，总数如实
        r = self.client.get('/api/notes/%d/comments?limit=2&offset=99' % self.pub)
        d = r.get_json()
        self.assertEqual(d['items'], [])
        self.assertEqual(d['total'], 5)
        self.assertFalse(d['has_more'])

        # 只带 offset：limit 走默认 30
        r = self.client.get('/api/notes/%d/comments?offset=3' % self.pub)
        d = r.get_json()
        self.assertEqual(d['limit'], 30)
        self.assertEqual([x['id'] for x in d['items']], self.cids[3:])

        # limit 超上限收敛到 100 并如实回
        r = self.client.get('/api/notes/%d/comments?limit=9999' % self.pub)
        self.assertEqual(r.get_json()['limit'], 100)

    def test_comments_paged_bad_params_400(self):
        for q in ('limit=0', 'limit=-1', 'limit=abc', 'offset=-1', 'offset=x'):
            r = self.client.get('/api/notes/%d/comments?%s' % (self.pub, q))
            self.assertEqual(r.status_code, 400, q)
            self.assertTrue(r.get_json().get('error'), q)

    def test_comments_visibility_unchanged(self):
        # 私密笔记：别人和游客都看不到评论（分页与否同口径）
        for headers in ({}, self._h(self.tok_b)):
            r = self.client.get('/api/notes/%d/comments?limit=2' % self.priv,
                                headers=headers)
            self.assertIn(r.status_code, (403, 404))
        # 作者本人能看
        r = self.client.get('/api/notes/%d/comments?limit=2' % self.priv,
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['total'], 1)
        # 回收站笔记：作者也 404（与详情同口径）
        r = self.client.get('/api/notes/%d/comments?limit=2' % self.trashed,
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)

    # ── 合集进度批量 ──────────────────────────────────────────
    def test_progress_batch(self):
        r = self.client.post('/api/reading-progress/batch',
                             json={'doc_ids': [self.pub, self.priv, 999999999]})
        self.assertEqual(r.status_code, 401)  # 未登录

        r = self.client.post('/api/reading-progress/batch',
                             json={'doc_ids': [self.pub, self.priv, 999999999]},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['items']
        self.assertEqual(items[str(self.pub)]['pct'], 40)
        self.assertEqual(items[str(self.priv)]['pct'], 100)
        self.assertTrue(items[str(self.priv)]['finished'])
        self.assertNotIn('999999999', items)  # 没读过的不编造

        # b 只看到自己的 90%，看不到 a 的私密笔记进度
        r = self.client.post('/api/reading-progress/batch',
                             json={'doc_ids': [self.pub, self.priv]},
                             headers=self._h(self.tok_b))
        items = r.get_json()['items']
        self.assertEqual(items[str(self.pub)]['pct'], 90)
        self.assertNotIn(str(self.priv), items)

        # 重复 id 去重不报错；空列表回空
        r = self.client.post('/api/reading-progress/batch',
                             json={'doc_ids': [self.pub, self.pub]},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/reading-progress/batch',
                             json={'doc_ids': []}, headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['items'], {})

    def test_progress_batch_bad_input_400(self):
        h = self._h(self.tok_a)
        for body in ({}, {'doc_ids': 'x'}, {'doc_ids': [1, 'a']},
                     {'doc_ids': list(range(1, 502))}):  # 超上限 500
            r = self.client.post('/api/reading-progress/batch', json=body, headers=h)
            self.assertEqual(r.status_code, 400, body)
            self.assertTrue(r.get_json().get('error'))

    # ── 热门搜索词 ────────────────────────────────────────────
    def test_hot_searches_server_wide(self):
        r = self.client.get('/api/search/hot?limit=50')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        terms = [x['term'] for x in r.get_json()['items']]
        # 全量统计排序：科目甲(3) > 标签乙(2) > 科目丙(1)
        self.assertIn(self.type_a, terms)
        self.assertIn(self.tag_b, terms)
        self.assertIn(self.type_c, terms)
        self.assertLess(terms.index(self.type_a), terms.index(self.tag_b))
        self.assertLess(terms.index(self.tag_b), terms.index(self.type_c))
        # 私密 / 回收站 / 合集章节的词不出现（与广场信息流同口径）
        for t in (self.type_priv, self.type_trash, self.type_series):
            self.assertNotIn(t, terms)
        # limit 生效且非法参数 400
        r = self.client.get('/api/search/hot?limit=1')
        self.assertEqual(len(r.get_json()['items']), 1)
        r = self.client.get('/api/search/hot?limit=abc')
        self.assertEqual(r.status_code, 400)


if __name__ == '__main__':
    unittest.main()
