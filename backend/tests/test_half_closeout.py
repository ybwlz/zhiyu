# -*- coding: utf-8 -*-
"""半成品收口（2026-12-12）定向测试：计数两表同写不漂移 + 过期清理脚本。

本地 MariaDB，自建数据用完清理；不要在生产库跑。
"""
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from db import get_conn  # noqa: E402
from utils import bump_doc_count  # noqa: E402
from resource_sync import sync_doc  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'scripts'))
import cleanup_expired  # noqa: E402


class HalfCloseoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash, "
                    "nickname) VALUES ('halfclose1', 'halfclose1@t.local', "
                    "'x', '收口测')")
                cls.uid = cur.lastrowid
                old = datetime.now() - timedelta(days=40)
                cur.execute(
                    "INSERT INTO docs (type, title, slug, content, user_id, "
                    "visibility, format, created_at, updated_at, trashed_at) "
                    "VALUES ('', '收口计数篇', 'half-close-1', '正文', %s, "
                    "'private', 'md', %s, %s, NULL)", (cls.uid, old, old))
                cls.doc_id = cur.lastrowid
                sync_doc(cur, cls.doc_id)
                # 回收站过期篇：trashed 40 天前
                cur.execute(
                    "INSERT INTO docs (type, title, slug, content, user_id, "
                    "visibility, format, created_at, updated_at, trashed_at) "
                    "VALUES ('', '收口过期篇', 'half-close-2', '正文', %s, "
                    "'private', 'md', %s, %s, %s)",
                    (cls.uid, old, old, old))
                cls.trash_id = cur.lastrowid
                sync_doc(cur, cls.trash_id)
                cur.execute(
                    "INSERT INTO mcp_tokens (user_id, name, token_hash, "
                    "token_prefix, scopes) VALUES (%s, '收口测', %s, "
                    "'zy_mcp_h', 'notes:read')",
                    (cls.uid, 'h' * 64))
                cls.token_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO mcp_confirmations (token_id, action, "
                    "payload, status, created_at) VALUES (%s, 'delete', "
                    "'{}', 'pending', %s)",
                    (cls.token_id, datetime.now() - timedelta(days=8)))
                cls.conf_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM mcp_confirmations WHERE id=%s",
                            (cls.conf_id,))
                cur.execute("DELETE FROM mcp_tokens WHERE id=%s",
                            (cls.token_id,))
                for did in (cls.doc_id, cls.trash_id):
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def test_bump_writes_both_tables_without_touching_updated_at(self):
        conn = get_conn()
        try:
            bump_doc_count(conn, self.doc_id, 'downloads_count', 3)
            bump_doc_count(conn, self.doc_id, 'likes_count', 1)
            conn.commit()
            with conn.cursor() as cur:
                cur.execute("SELECT downloads_count, likes_count, "
                            "updated_at FROM docs WHERE id=%s",
                            (self.doc_id,))
                d = cur.fetchone()
                cur.execute("SELECT downloads_count, likes_count, "
                            "updated_at FROM resources WHERE id=%s",
                            (self.doc_id,))
                r = cur.fetchone()
            self.assertEqual(d['downloads_count'], 3)
            self.assertEqual(r['downloads_count'], 3)
            self.assertEqual(d['likes_count'], r['likes_count'])
            self.assertEqual(d['updated_at'], r['updated_at'])
            self.assertLess(d['updated_at'],
                            datetime.now() - timedelta(days=39))
        finally:
            conn.close()

    def test_cleanup_scan_and_apply(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                found = cleanup_expired.scan(cur)
            self.assertIn(self.trash_id, found['recycle_ids'])
            self.assertGreaterEqual(found['mcp_confirmations'], 1)
            purged, deleted, failed = cleanup_expired.apply_cleanup(conn)
            self.assertEqual(failed, 0)
            self.assertGreaterEqual(purged, 1)
            self.assertGreaterEqual(deleted, 1)
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM docs WHERE id=%s",
                            (self.trash_id,))
                self.assertIsNone(cur.fetchone())
                cur.execute("SELECT id FROM resources WHERE id=%s",
                            (self.trash_id,))
                self.assertIsNone(cur.fetchone())
                cur.execute("SELECT id FROM mcp_confirmations WHERE id=%s",
                            (self.conf_id,))
                self.assertIsNone(cur.fetchone())
                # 没过期的计数篇不受影响
                cur.execute("SELECT id FROM docs WHERE id=%s",
                            (self.doc_id,))
                self.assertIsNotNone(cur.fetchone())
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
