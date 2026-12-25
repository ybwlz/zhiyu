# -*- coding: utf-8 -*-
"""合集真搜索（2026-12-26）：GET /api/series?q= 后端搜索 + /api/search
合集结果隐私。匹配合集标题/简介/作者 + 章节标题/正文（公开章节）；
私密章节的标题/正文不许把合集带进别人的搜索结果；无公开章节的
合集不进公开搜索；分页 total/has_more 真。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_series_search.py -v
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

TAG = 'srch' + secrets.token_hex(3)  # 本轮唯一词根，避免撞存量数据


def _q(s):
    return urllib.parse.quote(s)


class SeriesSearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.doc_ids, cls.series_ids = [], [], []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                def user(name, nick):
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)",
                        (TAG + '-' + name, nick))
                    uid = cur.lastrowid
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.uids.append(uid)
                    return uid, tok

                def doc(uid, title, content, visibility='public', type_='笔记'):
                    sfx = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (type_, title, TAG + '-' + sfx, 's' + sfx,
                         content, uid, visibility))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    return did

                def series(uid, title, desc, doc_ids):
                    cur.execute(
                        "INSERT INTO note_series (user_id, title, description) "
                        "VALUES (%s, %s, %s)", (uid, title, desc))
                    sid = cur.lastrowid
                    cls.series_ids.append(sid)
                    for i, did in enumerate(doc_ids):
                        cur.execute(
                            "INSERT INTO note_series_items "
                            "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                            (sid, did, i))
                    return sid

                cls.uid_a, cls.tok_a = user('a', TAG + '作者甲')
                cls.uid_b, cls.tok_b = user('b', TAG + '作者乙')

                # S1：正文里有唯一词，标题/简介没有
                d1 = doc(cls.uid_a, TAG + '第一章', '正文讲 ' + TAG + 'bodyword 的原理')
                d2 = doc(cls.uid_a, TAG + '第二章', '普通正文')
                cls.s_body = series(cls.uid_a, TAG + '合集甲', '简介甲', [d1, d2])

                # S2：章节标题有唯一词
                d3 = doc(cls.uid_a, TAG + '章题词 篇', '普通正文')
                cls.s_chapter_title = series(
                    cls.uid_a, TAG + '合集乙', '简介乙', [d3])

                # S3：有公开章 + 私密章，私密章标题/正文有唯一词
                d4 = doc(cls.uid_a, TAG + '公开章', '公开正文')
                d5 = doc(cls.uid_a, TAG + '私密章题词', TAG + '私密正文词',
                         visibility='private')
                cls.s_mixed = series(cls.uid_a, TAG + '合集丙', '简介丙', [d4, d5])

                # S4：全部私密（无公开章节）
                d6 = doc(cls.uid_a, TAG + '全私密章', 'x', visibility='private')
                cls.s_all_private = series(
                    cls.uid_a, TAG + '全私密合集', '简介丁', [d6])

                # S5/S6/S7：分页用，三本同词
                cls.s_page = []
                for i in range(3):
                    dd = doc(cls.uid_b, TAG + '分页章%d' % i, '正文')
                    cls.s_page.append(series(
                        cls.uid_b, TAG + '分页合集%d' % i,
                        TAG + 'pageword', [dd]))

                # S8：LIKE 转义，标题含 100%
                d7 = doc(cls.uid_b, TAG + '折扣章', '正文')
                cls.s_percent = series(
                    cls.uid_b, TAG + '折扣100%合集', '简介', [d7])
                d8 = doc(cls.uid_b, TAG + '折扣章二', '正文')
                cls.s_percent_no = series(
                    cls.uid_b, TAG + '折扣1000合集', '简介', [d8])
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for sid in cls.series_ids:
                    cur.execute("DELETE FROM note_series_items WHERE series_id=%s", (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _ids(self, url, tok=None):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        r = self.client.get(url, headers=headers)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        return [x['id'] for x in data['items']], data

    def test_search_by_chapter_body(self):
        ids, data = self._ids('/api/series?q=' + _q(TAG + 'bodyword'))
        self.assertEqual(ids, [self.s_body])
        self.assertEqual(data['total'], 1)

    def test_search_by_chapter_title_desc_author(self):
        ids, _ = self._ids('/api/series?q=' + _q(TAG + '章题词'))
        self.assertIn(self.s_chapter_title, ids)
        ids, _ = self._ids('/api/series?q=' + _q('简介乙'))
        self.assertIn(self.s_chapter_title, ids)
        ids, _ = self._ids('/api/series?q=' + _q(TAG + '作者甲'))
        self.assertIn(self.s_body, ids)
        self.assertNotIn(self.s_page[0], ids)

    def test_private_chapter_does_not_leak(self):
        for term in (TAG + '私密章题词', TAG + '私密正文词'):
            ids, _ = self._ids('/api/series?q=' + _q(term))
            self.assertNotIn(self.s_mixed, ids, term)
            # 登录成别人也一样
            ids, _ = self._ids('/api/series?q=' + _q(term), self.tok_b)
            self.assertNotIn(self.s_mixed, ids, term)
            # /api/search 合集结果同样不许漏（public 与他人 mixed）
            for scope, tok in (('public', None), ('mixed', self.tok_b),
                               ('mixed', None)):
                headers = {'Authorization': 'Bearer ' + tok} if tok else {}
                r = self.client.get(
                    '/api/search?q=%s&scope=%s' % (_q(term), scope),
                    headers=headers)
                sids = [x['id'] for x in r.get_json()['series_results']]
                self.assertNotIn(self.s_mixed, sids, (term, scope))

    def test_owner_mixed_search_finds_own_private_chapter_series(self):
        r = self.client.get('/api/search?q=%s&scope=mixed' % _q(TAG + '私密章题词'),
                            headers={'Authorization': 'Bearer ' + self.tok_a})
        sids = [x['id'] for x in r.get_json()['series_results']]
        self.assertIn(self.s_mixed, sids)

    def test_all_private_series_not_in_public_search(self):
        ids, _ = self._ids('/api/series?q=' + _q(TAG + '全私密合集'))
        self.assertNotIn(self.s_all_private, ids)
        ids, _ = self._ids('/api/series?q=' + _q(TAG + '全私密合集'), self.tok_b)
        self.assertNotIn(self.s_all_private, ids)

    def test_pagination(self):
        ids1, d1 = self._ids('/api/series?q=%s&limit=2&page=1' % _q(TAG + 'pageword'))
        self.assertEqual(d1['total'], 3)
        self.assertTrue(d1['has_more'])
        self.assertEqual(len(ids1), 2)
        ids2, d2 = self._ids('/api/series?q=%s&limit=2&page=2' % _q(TAG + 'pageword'))
        self.assertEqual(len(ids2), 1)
        self.assertFalse(d2['has_more'])
        self.assertEqual(sorted(ids1 + ids2), sorted(self.s_page))

    def test_multi_term_and(self):
        ids, _ = self._ids('/api/series?q=' + _q(TAG + '合集甲 ' + TAG + 'bodyword'))
        self.assertEqual(ids, [self.s_body])
        ids, _ = self._ids('/api/series?q=' + _q(TAG + '合集甲 不存在的词xyz'))
        self.assertEqual(ids, [])

    def test_like_escaping(self):
        ids, _ = self._ids('/api/series?q=' + _q('100%'))
        self.assertIn(self.s_percent, ids)
        self.assertNotIn(self.s_percent_no, ids)

    def test_empty_q_is_plain_list_and_long_q_400(self):
        r = self.client.get('/api/series?q=')
        self.assertEqual(r.status_code, 200)
        r = self.client.get('/api/series?q=' + 'x' * 101)
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_type_filter_with_q(self):
        ids, _ = self._ids('/api/series?q=%s&type=%s' % (_q(TAG + 'bodyword'), _q('笔记')))
        self.assertIn(self.s_body, ids)
        ids, _ = self._ids('/api/series?q=%s&type=%s' % (_q(TAG + 'bodyword'), _q('不存在的科目')))
        self.assertNotIn(self.s_body, ids)


if __name__ == '__main__':
    unittest.main()
