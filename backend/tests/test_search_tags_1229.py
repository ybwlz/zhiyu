# -*- coding: utf-8 -*-
"""搜索标签区（2026-12-29 网页搜索复走）：此前网页搜索只有合集+笔记，
搜标签名找不到带该标签的笔记（标题/正文没这个词就漏），也没有标签
结果区。补：GET /api/search/tags?q= 回命中标签+公开篇数（分页、
私密不计数、通配符按字面）；/api/search 命中口径含标签名，
点标签搜笔记真能搜到带标签的篇。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_search_tags_1229.py -v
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

TAG = 'srchtag' + secrets.token_hex(3)


def _q(s):
    return urllib.parse.quote(s)


class SearchTagsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.doc_ids, cls.tag_ids = [], [], []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)", (TAG + '-a', TAG + '甲'))
                cls.uid = cur.lastrowid
                cls.uids.append(cls.uid)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, cls.uid))
                cls.tok = tok

                def doc(title, visibility='public'):
                    sfx = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility) "
                        "VALUES ('笔记', %s, %s, %s, '正文没有关键词', %s, %s)",
                        (title, TAG + '-' + sfx, 't' + sfx, cls.uid,
                         visibility))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    return did

                def tag(name, doc_ids):
                    cur.execute(
                        "INSERT INTO tags (name, user_id) VALUES (%s, %s)",
                        (name, cls.uid))
                    tid = cur.lastrowid
                    cls.tag_ids.append(tid)
                    for did in doc_ids:
                        cur.execute(
                            "INSERT INTO note_tags (note_id, tag_id) "
                            "VALUES (%s, %s)", (did, tid))
                    return tid

                # 标签名只出现在标签上，标题/正文都没有这个词
                cls.tagged = [doc(TAG + '公开篇%d' % i) for i in range(3)]
                cls.priv = doc(TAG + '私密篇', 'private')
                tag(TAG + '复习', cls.tagged + [cls.priv])
                tag(TAG + '复习提纲', cls.tagged[:1])
                tag(TAG + '只有私密', [cls.priv])
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if cls.tag_ids:
                    ph = ','.join(['%s'] * len(cls.tag_ids))
                    cur.execute(
                        f"DELETE FROM note_tags WHERE tag_id IN ({ph})",
                        cls.tag_ids)
                    cur.execute(f"DELETE FROM tags WHERE id IN ({ph})",
                                cls.tag_ids)
                if cls.doc_ids:
                    ph = ','.join(['%s'] * len(cls.doc_ids))
                    cur.execute(f"DELETE FROM docs WHERE id IN ({ph})",
                                cls.doc_ids)
                if cls.uids:
                    ph = ','.join(['%s'] * len(cls.uids))
                    cur.execute(f"DELETE FROM tokens WHERE user_id IN ({ph})",
                                cls.uids)
                    cur.execute(f"DELETE FROM users WHERE id IN ({ph})",
                                cls.uids)
            conn.commit()
        finally:
            conn.close()

    def test_tags_endpoint_counts_public_only(self):
        r = self.client.get('/api/search/tags?q=' + _q(TAG + '复习'))
        self.assertEqual(r.status_code, 200, r.data[:200])
        d = r.get_json()
        items = {x['name']: x['count'] for x in d['items']}
        self.assertEqual(items.get(TAG + '复习'), 3, '只数公开篇，私密不算')
        self.assertEqual(items.get(TAG + '复习提纲'), 1)
        self.assertEqual(d['total'], 2)
        self.assertFalse(d['has_more'])

    def test_tags_endpoint_private_only_tag_hidden(self):
        r = self.client.get('/api/search/tags?q=' + _q(TAG + '只有私密'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['items'], [],
                         '只有私密篇的标签不许露出来')

    def test_tags_endpoint_pagination_and_validation(self):
        r = self.client.get(
            '/api/search/tags?q=' + _q(TAG) + '&limit=1&offset=0')
        d = r.get_json()
        self.assertEqual(len(d['items']), 1)
        self.assertEqual(d['total'], 2)
        self.assertTrue(d['has_more'])
        r2 = self.client.get(
            '/api/search/tags?q=' + _q(TAG) + '&limit=1&offset=1')
        self.assertEqual(len(r2.get_json()['items']), 1)
        self.assertNotEqual(d['items'][0]['name'],
                            r2.get_json()['items'][0]['name'])
        self.assertEqual(self.client.get('/api/search/tags').status_code,
                         400)
        self.assertEqual(
            self.client.get('/api/search/tags?q=x&limit=0').status_code, 400)
        self.assertEqual(
            self.client.get('/api/search/tags?q=x&offset=-1').status_code,
            400)
        # 通配符按字面：搜 % 不许放大成全站标签
        r3 = self.client.get('/api/search/tags?q=' + _q('%'))
        self.assertEqual(r3.get_json()['items'], [])

    def test_search_matches_tag_name(self):
        h = {'Authorization': 'Bearer ' + self.tok}
        r = self.client.get(
            '/api/search?q=' + _q(TAG + '复习') + '&scope=public',
            headers=h)
        self.assertEqual(r.status_code, 200, r.data[:200])
        ids = [x['id'] for x in r.get_json()['results']]
        for did in self.tagged:
            self.assertIn(did, ids, '带标签的公开篇要能按标签名搜到')
        self.assertNotIn(self.priv, ids, '私密篇不许靠标签漏出来')
        self.assertGreaterEqual(r.get_json()['total'], 3)


if __name__ == '__main__':
    unittest.main()
