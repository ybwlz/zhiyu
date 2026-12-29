# -*- coding: utf-8 -*-
"""排行榜不散列合集章节（2026-12-29 广场合集复走）。

定案：合集章节在广场只占一个入口（信息流/分类/搜索笔记区已排除），
排行榜此前没排除——一整套 29 章能把榜单刷满。榜单只排单篇，
合集靠合集入口被发现。移出合集后自动回榜（NOT EXISTS 实时判）。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class RankingsSeriesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', '榜单作者')",
                    ('rank-' + cls.suffix,))
                cls.uid = cur.lastrowid
                cls.doc_ids = []
                # 单篇：点赞 5；合集章节两篇：点赞 99/98（不该进榜）
                for title, likes in (('榜单单篇', 5), ('合集第一章', 99),
                                     ('合集第二章', 98)):
                    sfx = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility, likes_count) VALUES "
                        "('笔记', %s, %s, %s, '正文', %s, 'public', %s)",
                        (title + cls.suffix, 'rank-' + sfx, 'rk' + sfx,
                         cls.uid, likes))
                    cls.doc_ids.append(cur.lastrowid)
                cur.execute(
                    "INSERT INTO note_series (user_id, title) VALUES (%s, %s)",
                    (cls.uid, '榜单合集' + cls.suffix))
                cls.series_id = cur.lastrowid
                for i, did in enumerate(cls.doc_ids[1:]):
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                        (cls.series_id, did, i))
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
                cur.execute("DELETE FROM note_series WHERE id=%s",
                            (cls.series_id,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def test_series_chapters_not_in_rankings(self):
        for rtype in ('likes', 'heat'):
            r = self.client.get('/api/rankings?type=%s&limit=50' % rtype)
            self.assertEqual(r.status_code, 200, r.data)
            ids = [x['doc_id'] for x in r.get_json()['rankings']]
            self.assertIn(self.doc_ids[0], ids, '单篇要进榜')
            self.assertNotIn(self.doc_ids[1], ids, '合集章节不散列进榜')
            self.assertNotIn(self.doc_ids[2], ids, '合集章节不散列进榜')


if __name__ == '__main__':
    unittest.main()
