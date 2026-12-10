# -*- coding: utf-8 -*-
"""广场系列（2026-12-10，yao 点名：文章按套系成书）：建系列 / 编入排序 /
广场公开列表（书形）/ 详情目录顺序 / 可见性取严 / 整本收藏进阅览室 / 权限隔离。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_series.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。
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
                    "VALUES (%s, 'x', %s)", ('series-' + name + '-' + suffix, '系列' + name))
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


def _seed_doc(uid, title, visibility):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('笔记', %s, %s, %s, '正文', %s, %s)",
                (title, 'series-doc-' + suffix, 'sd' + suffix, uid, visibility))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return doc_id


def _set_visibility(doc_id, visibility):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE docs SET visibility=%s WHERE id=%s",
                        (visibility, doc_id))
        conn.commit()
    finally:
        conn.close()


def _cleanup(uids, doc_ids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM note_series_items WHERE series_id IN "
                            "(SELECT id FROM note_series WHERE user_id=%s)", (uid,))
                cur.execute("DELETE FROM note_series WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM reading_list WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            for did in doc_ids:
                cur.execute("DELETE FROM docs WHERE id=%s", (did,))
        conn.commit()
    finally:
        conn.close()


class SeriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users = _seed_users()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']
        cls.pub1 = _seed_doc(cls.uid_a, '智能小车（一）', 'public')
        cls.pub2 = _seed_doc(cls.uid_a, '智能小车（二）', 'public')
        cls.pub3 = _seed_doc(cls.uid_a, '智能小车（三）', 'public')
        cls.priv1 = _seed_doc(cls.uid_a, '未公开草稿', 'private')
        cls.bpub = _seed_doc(cls.uid_b, '别人的公开文', 'public')

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.uid_a, cls.uid_b],
                 [cls.pub1, cls.pub2, cls.pub3, cls.priv1, cls.bpub])

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _create(self, tok, **over):
        body = {'title': '智能小车', 'cover': None, 'description': '从零做一辆小车'}
        body.update(over)
        r = self.client.post('/api/series', json=body, headers=self._h(tok))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']

    def _set_items(self, tok, sid, doc_ids, expect=200):
        r = self.client.put('/api/series/%d/items' % sid,
                            json={'doc_ids': doc_ids}, headers=self._h(tok))
        self.assertEqual(r.status_code, expect, r.get_data(as_text=True))
        return r.get_json()

    # ── 建系列 + 我的系列 ────────────────────────────────────
    def test_create_and_mine(self):
        r = self.client.post('/api/series', json={'title': 'x'})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()['error']['code'], 'unauthorized')
        s = self._create(self.tok_a)
        self.assertEqual(s['title'], '智能小车')
        self.assertEqual(s['chapter_count'], 0)
        self.assertIsInstance(s['created_at'], int)
        self.assertEqual(s['user_id'], self.uid_a)
        r = self.client.get('/api/series/mine', headers=self._h(self.tok_a))
        ids = [x['id'] for x in r.get_json()['data']['items']]
        self.assertIn(s['id'], ids)
        r = self.client.get('/api/series/mine', headers=self._h(self.tok_b))
        ids = [x['id'] for x in r.get_json()['data']['items']]
        self.assertNotIn(s['id'], ids)

    def test_create_validation(self):
        r = self.client.post('/api/series', json={'title': '  '},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'validation_error')
        r = self.client.post('/api/series', json={'title': '长' * 121},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

    # ── 编入 / 排序 / 可见性取严 ─────────────────────────────
    def test_items_order(self):
        s = self._create(self.tok_a)
        d = self._set_items(self.tok_a, s['id'],
                            [self.pub2, self.pub1, self.pub3])['data']
        got = [c['doc_id'] for c in d['chapters']]
        self.assertEqual(got, [self.pub2, self.pub1, self.pub3])
        # 重排
        d = self._set_items(self.tok_a, s['id'], [self.pub3, self.pub1])['data']
        got = [c['doc_id'] for c in d['chapters']]
        self.assertEqual(got, [self.pub3, self.pub1])

    def test_items_strict_visibility_and_ownership(self):
        s = self._create(self.tok_a)
        # 未公开文章不许编入
        r = self._set_items(self.tok_a, s['id'], [self.priv1], expect=400)
        self.assertEqual(r['error']['code'], 'validation_error')
        # 别人的文章不许编入
        self._set_items(self.tok_a, s['id'], [self.bpub], expect=400)
        # 重复不许
        self._set_items(self.tok_a, s['id'], [self.pub1, self.pub1], expect=400)
        # 不存在的文章不许
        self._set_items(self.tok_a, s['id'], [987654321], expect=400)
        # 非作者改不了目录
        r = self.client.put('/api/series/%d/items' % s['id'],
                            json={'doc_ids': [self.pub1]},
                            headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)

    # ── 广场公开列表 + 详情（书形 + 目录顺序）────────────────
    def test_public_list_and_detail(self):
        s = self._create(self.tok_a)
        self._set_items(self.tok_a, s['id'], [self.pub2, self.pub1])
        # 游客能看到广场列表里的这本书
        r = self.client.get('/api/series')
        items = {x['id']: x for x in r.get_json()['data']['items']}
        self.assertIn(s['id'], items)
        book = items[s['id']]
        self.assertEqual(book['chapter_count'], 2)
        self.assertEqual(book['author_nickname'], '系列a')
        # 详情目录顺序与编入顺序一致
        r = self.client.get('/api/series/%d' % s['id'])
        d = r.get_json()['data']
        self.assertEqual([c['doc_id'] for c in d['chapters']],
                         [self.pub2, self.pub1])
        self.assertEqual(d['chapters'][0]['title'], '智能小车（二）')
        self.assertTrue(d['chapters'][0]['public_id'])

    def test_chapter_turned_private_hides_for_guests(self):
        s = self._create(self.tok_a)
        self._set_items(self.tok_a, s['id'], [self.pub1, self.pub2])
        _set_visibility(self.pub1, 'private')
        try:
            # 游客详情只剩公开的那篇
            r = self.client.get('/api/series/%d' % s['id'])
            d = r.get_json()['data']
            self.assertEqual([c['doc_id'] for c in d['chapters']], [self.pub2])
            # 作者自己看得到全部，带可见性标记
            r = self.client.get('/api/series/%d' % s['id'],
                                headers=self._h(self.tok_a))
            d = r.get_json()['data']
            self.assertEqual([c['doc_id'] for c in d['chapters']],
                             [self.pub1, self.pub2])
            vis = {c['doc_id']: c['visibility'] for c in d['chapters']}
            self.assertEqual(vis[self.pub1], 'private')
            # 全部转私密后：游客列表/详情都看不到这本书
            _set_visibility(self.pub2, 'private')
            r = self.client.get('/api/series')
            ids = [x['id'] for x in r.get_json()['data']['items']]
            self.assertNotIn(s['id'], ids)
            r = self.client.get('/api/series/%d' % s['id'])
            self.assertEqual(r.status_code, 404)
        finally:
            _set_visibility(self.pub1, 'public')
            _set_visibility(self.pub2, 'public')

    # ── 改名 / 删除权限 ──────────────────────────────────────
    def test_update_delete_permissions(self):
        s = self._create(self.tok_a)
        r = self.client.put('/api/series/%d' % s['id'], json={'title': '改名'},
                            headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        r = self.client.put('/api/series/%d' % s['id'],
                            json={'title': '智能小车 Pro'},
                            headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['title'], '智能小车 Pro')
        r = self.client.delete('/api/series/%d' % s['id'],
                               headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        r = self.client.delete('/api/series/%d' % s['id'],
                               headers=self._h(self.tok_a))
        self.assertTrue(r.get_json()['data']['deleted'])
        r = self.client.get('/api/series/%d' % s['id'],
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)

    # ── 整本收藏（加入阅览室）────────────────────────────────
    def test_collect_whole_series(self):
        s = self._create(self.tok_a)
        self._set_items(self.tok_a, s['id'], [self.pub1, self.pub2, self.pub3])
        r = self.client.post('/api/series/%d/collect' % s['id'])
        self.assertEqual(r.status_code, 401)
        r = self.client.post('/api/series/%d/collect' % s['id'],
                             headers=self._h(self.tok_b))
        d = r.get_json()['data']
        self.assertEqual(d['total'], 3)
        self.assertEqual(d['added'], 3)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT doc_id, source FROM reading_list "
                            "WHERE user_id=%s ORDER BY doc_id", (self.uid_b,))
                rows = cur.fetchall()
        finally:
            conn.close()
        self.assertEqual({r['doc_id'] for r in rows},
                         {self.pub1, self.pub2, self.pub3})
        self.assertTrue(all(r['source'] == 'series' for r in rows))
        # 幂等：再收一次 added=0
        r = self.client.post('/api/series/%d/collect' % s['id'],
                             headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['data']['added'], 0)

    def test_reading_list_annotates_series_and_uncollect(self):
        # 整本收藏后阅览室接口给章节标注所属合集（前端收成一本书）；
        # 单篇收藏不标注；整本移出只删整本进来的行。
        s = self._create(self.tok_a)
        fresh = [_seed_doc(self.uid_a, '收拢章%d' % i, 'public')
                 for i in range(3)]
        self._set_items(self.tok_a, s['id'], fresh)
        r = self.client.post('/api/series/%d/collect' % s['id'],
                             headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['data']['total'], 3)
        # 单篇收藏另一篇（不在合集里）
        solo = _seed_doc(self.uid_a, '单篇收藏', 'public')
        try:
            r = self.client.post('/api/reading-list',
                                 json={'doc_id': solo, 'source': 'square'},
                                 headers=self._h(self.tok_b))
            self.assertEqual(r.status_code, 200)
            r = self.client.get('/api/reading-list',
                                headers=self._h(self.tok_b))
            rows = {row['id']: row for row in r.get_json()}
            for did in fresh:
                self.assertEqual(rows[did].get('series_id'), s['id'])
                self.assertTrue(rows[did].get('series_title'))
                self.assertEqual(rows[did].get('series_chapter_count'), 3)
            self.assertIsNone(rows[solo].get('series_id'))
            orders = [rows[d]['series_sort_order'] for d in fresh]
            self.assertEqual(orders, [0, 1, 2])
            # 整本移出：合集三篇没了，单篇还在
            r = self.client.delete('/api/series/%d/collect' % s['id'],
                                   headers=self._h(self.tok_b))
            self.assertEqual(r.get_json()['data']['removed'], 3)
            r = self.client.get('/api/reading-list',
                                headers=self._h(self.tok_b))
            ids = {row['id'] for row in r.get_json()}
            self.assertIn(solo, ids)
            self.assertTrue(set(fresh).isdisjoint(ids))
        finally:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    for did in fresh + [solo]:
                        cur.execute("DELETE FROM reading_list WHERE doc_id=%s", (did,))
                        cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                conn.commit()
            finally:
                conn.close()


if __name__ == '__main__':
    unittest.main()
