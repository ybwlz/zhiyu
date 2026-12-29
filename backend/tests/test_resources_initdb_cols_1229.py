# -*- coding: utf-8 -*-
"""本地库迁移补齐核真（2026-12-29）：resources 的 comments_count 等 18 列
只有迁移 20261208_resources_full_columns.sql，init_db 没同步——本地库
重建（VM 替换后 init_db + 只跑部分迁移）就缺列，相邻测试红（rankings/
resource_sync 读 d.comments_count、写 resources.comments_count 全炸）。
生产已跑迁移（/api/rankings?type=heat 200 带 comments_count 实测），
根因是 init_db 与迁移脱节。修：init_db 幂等补齐这 18 列，与迁移同定义；
本测试锁住「init_db 后 resources 必有 18 列」。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_resources_initdb_cols_1229.py -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402

COLS_18 = ['type', 'slug', 'public_id', 'content', 'extracted_md', 'cover',
           'hide_annotations', 'likes_count', 'favorites_count',
           'comments_count', 'downloads_count', 'pinned_until',
           'downloadable', 'price', 'preview_only', 'format', 'attachment',
           'audit_reason']


class TestResourcesInitDbCols(unittest.TestCase):
    def test_init_db_gives_resources_all_18_cols(self):
        init_db()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='resources'")
                have = {r['COLUMN_NAME'] for r in cur.fetchall()}
        finally:
            conn.close()
        missing = [c for c in COLS_18 if c not in have]
        self.assertEqual(missing, [], f'init_db 后 resources 缺列: {missing}')


if __name__ == '__main__':
    unittest.main()
