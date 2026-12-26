# -*- coding: utf-8 -*-
"""笔记搜索分页 offset（2026-12-26）：GET /api/search 与 /api/docs?search=
超过一页（旧上限 50）后面的结果要能翻到；total 只数当前用户可见的，
私密/未公开不许靠总数或分页泄露；非法 offset/limit 400 说人话；
offset 超界回空页不报错；不带新参数行为与旧版一致。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_search_offset.py -v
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

TAG = 'srchoff' + secrets.token_hex(3)  # 本轮唯一词根，避免撞存量数据
N_PUBLIC = 55  # 超过旧上限 50，验真分页


def _q(s):
    return urllib.parse.quote(s)


class SearchOffsetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.doc_ids = [], []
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

                def doc(uid, title, visibility='public'):
                    sfx = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility) "
                        "VALUES ('笔记', %s, %s, %s, %s, %s, %s)",
                        (title, TAG + '-' + sfx, 'o' + sfx,
                         TAG + ' 正文', uid, visibility))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    return did

                cls.uid_a, cls.tok_a = user('a')
                cls.uid_b, cls.tok_b = user('b')
                cls.public_ids = [doc(cls.uid_a, TAG + '公开篇%d' % i)
                                  for i in range(N_PUBLIC)]
                cls.a_private = [doc(cls.uid_a, TAG + '甲私密%d' % i, 'private')
                                 for i in range(2)]
                cls.b_hidden = ([doc(cls.uid_b, TAG + '乙私密%d' % i, 'private')
                                 for i in range(3)]
                                + [doc(cls.uid_b, TAG + '乙未公开', 'unlisted')])
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id IN (%s)"
                                % ','.join(['%s'] * len(cls.doc_ids)),
                                cls.doc_ids)
                if cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id IN (%s)"
                                % ','.join(['%s'] * len(cls.uids)), cls.uids)
                    cur.execute("DELETE FROM users WHERE id IN (%s)"
                                % ','.join(['%s'] * len(cls.uids)), cls.uids)
            conn.commit()
        finally:
            conn.close()

    def _search(self, qs, tok=None):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        return self.client.get('/api/search?q=' + _q(TAG) + qs,
                               headers=headers)

    def test_guest_pages_cover_all_without_dup_or_gap(self):
        seen, offset = [], 0
        while True:
            r = self._search('&scope=public&limit=20&offset=%d' % offset)
            self.assertEqual(r.status_code, 200, r.data)
            d = r.get_json()
            self.assertEqual(d['total'], N_PUBLIC)
            self.assertEqual(d['offset'], offset)
            self.assertEqual(d['limit'], 20)
            seen += [x['id'] for x in d['results']]
            if not d['has_more']:
                break
            offset += 20
            self.assertLess(offset, 200)  # 防死循环
        self.assertEqual(len(seen), N_PUBLIC)
        self.assertEqual(set(seen), set(self.public_ids))

    def test_no_new_params_behaves_like_before(self):
        r = self._search('&scope=public')
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(len(d['results']), 20)  # 旧默认 limit
        self.assertEqual(d['total'], N_PUBLIC)
        self.assertTrue(d['has_more'])
        r2 = self._search('&scope=public&limit=50')
        self.assertEqual(len(r2.get_json()['results']), 50)
        self.assertTrue(r2.get_json()['has_more'])

    def test_offset_beyond_end_empty_page(self):
        r = self._search('&scope=public&limit=20&offset=10000')
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d['results'], [])
        self.assertEqual(d['total'], N_PUBLIC)
        self.assertFalse(d['has_more'])

    def test_invalid_params_400_human(self):
        for qs in ('&offset=-1', '&offset=abc', '&offset=1.5',
                   '&limit=abc', '&limit=0', '&limit=-5'):
            r = self._search('&scope=public' + qs)
            self.assertEqual(r.status_code, 400, qs)
            self.assertTrue(r.get_json().get('error'), qs)

    def test_total_only_counts_visible(self):
        # 游客 mixed：只有公开，私密/未公开不进总数
        d = self._search('&scope=mixed&limit=1').get_json()
        self.assertEqual(d['total'], N_PUBLIC)
        # 甲 mixed：公开 + 自己私密，不含乙的
        d = self._search('&scope=mixed&limit=1', self.tok_a).get_json()
        self.assertEqual(d['total'], N_PUBLIC + 2)
        # 甲 mine：只自己的（含私密）
        d = self._search('&scope=mine&limit=50&offset=50',
                         self.tok_a).get_json()
        self.assertEqual(d['total'], N_PUBLIC + 2)
        self.assertEqual(len(d['results']), N_PUBLIC + 2 - 50)
        # 乙翻完 mixed 不许出现甲的私密
        seen, offset = [], 0
        while True:
            d = self._search('&scope=mixed&limit=20&offset=%d' % offset,
                             self.tok_b).get_json()
            seen += [x['id'] for x in d['results']]
            if not d['has_more']:
                break
            offset += 20
        self.assertEqual(d['total'], N_PUBLIC + 4)
        self.assertTrue(set(self.a_private).isdisjoint(seen))
        self.assertEqual(len(seen), len(set(seen)))

    def test_series_only_first_page(self):
        d = self._search('&scope=public&limit=20&offset=20').get_json()
        self.assertEqual(d['series_results'], [])

    def test_docs_search_paging_is_real(self):
        # /api/docs?search= 带 page/limit：总数与翻页都要越过旧 50 上限
        ids = []
        for page in (1, 2, 3):
            r = self.client.get(
                '/api/docs?scope=public&search=' + _q(TAG)
                + '&page=%d&limit=20' % page)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.headers.get('X-Total-Count'), str(N_PUBLIC))
            rows = r.get_json()
            ids += [x['id'] for x in rows]
            self.assertEqual(r.headers.get('X-Has-More'),
                             '1' if page < 3 else '0')
        self.assertEqual(set(ids), set(self.public_ids))
        self.assertEqual(len(ids), N_PUBLIC)


if __name__ == '__main__':
    unittest.main()
