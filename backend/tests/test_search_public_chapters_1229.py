# -*- coding: utf-8 -*-
"""公开搜索章节不散列（2026-12-29 网页搜索复走）：搜合集名时笔记区
此前把整本章节一篇篇散列出来（29 篇占满结果），与广场信息流/
热门词/排行榜「整本一个入口」口径不一致。定案：scope=public 的
笔记搜索排除已编进合集的章节，整本走合集区入口；scope=mine
（书房搜自己）照常能搜到自己的章节；总数只数显示口径。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_search_public_chapters_1229.py -v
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

TAG = 'srchchap' + secrets.token_hex(3)


def _q(s):
    return urllib.parse.quote(s)


class SearchPublicChaptersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.doc_ids, cls.series_ids = [], [], []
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
                        "VALUES ('笔记', %s, %s, %s, %s, %s, %s)",
                        (title, TAG + '-' + sfx, 't' + sfx,
                         TAG + '正文', cls.uid, visibility))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    return did

                # 一本合集两章 + 一篇散篇，标题都带同一个词
                cls.chapters = [doc(TAG + '小车第一章'),
                                doc(TAG + '小车第二章')]
                cls.loose = doc(TAG + '小车散篇')
                cur.execute(
                    "INSERT INTO note_series (user_id, title, description) "
                    "VALUES (%s, %s, '整本')", (cls.uid, TAG + '小车合集'))
                cls.sid = cur.lastrowid
                cls.series_ids.append(cls.sid)
                for i, did in enumerate(cls.chapters):
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                        (cls.sid, did, i))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for sid in cls.series_ids:
                    cur.execute(
                        "DELETE FROM note_series_items WHERE series_id=%s",
                        (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s",
                                (sid,))
                if cls.doc_ids:
                    ph = ','.join(['%s'] * len(cls.doc_ids))
                    cur.execute(
                        f"DELETE FROM resources WHERE id IN ({ph})",
                        cls.doc_ids)
                    cur.execute(f"DELETE FROM docs WHERE id IN ({ph})",
                                cls.doc_ids)
                if cls.uids:
                    ph = ','.join(['%s'] * len(cls.uids))
                    cur.execute(
                        f"DELETE FROM tokens WHERE user_id IN ({ph})",
                        cls.uids)
                    cur.execute(f"DELETE FROM users WHERE id IN ({ph})",
                                cls.uids)
            conn.commit()
        finally:
            conn.close()

    def _search(self, scope, tok=None):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        r = self.client.get(
            '/api/search?q=' + _q(TAG + '小车') + '&scope=' + scope,
            headers=headers)
        self.assertEqual(r.status_code, 200, r.data[:200])
        return r.get_json()

    def test_public_notes_exclude_chapters_series_card_present(self):
        d = self._search('public')
        ids = [x['id'] for x in d['results']]
        self.assertIn(self.loose, ids, '散篇照常搜到')
        for cid in self.chapters:
            self.assertNotIn(cid, ids, '章节不散列进公开笔记结果')
        self.assertEqual(d['total'], 1, '总数只数显示口径')
        sids = [x['id'] for x in d['series_results']]
        self.assertIn(self.sid, sids, '整本走合集区入口')
        self.assertEqual(d['series_total'], 1)

    def test_mine_still_finds_own_chapters(self):
        d = self._search('mine', tok=self.tok)
        ids = [x['id'] for x in d['results']]
        for cid in self.chapters:
            self.assertIn(cid, ids, '书房搜自己章节照常')
        self.assertIn(self.loose, ids)
        self.assertEqual(d['total'], 3)


if __name__ == '__main__':
    unittest.main()
