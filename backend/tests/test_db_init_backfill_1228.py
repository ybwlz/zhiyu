# -*- coding: utf-8 -*-
"""本地测试库重建核真（2026-12-28）：老 docs 表缺 type 列时 init_db 必须补上，
迁移文件必须可重复执行（幂等）。

背景：VM 替换后本地库重建，遗留「本地库 type 列缺失致 test_series 1 红」。
核真发现 init_db 的 CREATE TABLE docs 带 type，但给老表补列的清单里没有
type——docs 表若先于 type 列存在，init_db 永远补不上。生产库只读核对
docs.type 存在（varchar(100) NOT NULL），本批只修代码/迁移不部署。

跑法（backend 目录）：venv/bin/python -m pytest tests/test_db_init_backfill_1228.py -v
连本地 MariaDB；scratch 库 zhiyu_scratch_1228 用完即删，不要在生产库跑。
"""
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _column_exists(cur, table, column):
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (table, column),
    )
    return cur.fetchone()['c'] > 0


class DocsTypeBackfillTest(unittest.TestCase):
    def test_docs_type_exists_after_init(self):
        init_db()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.assertTrue(
                    _column_exists(cur, 'docs', 'type'),
                    'init_db 后 docs.type 应存在',
                )
        finally:
            conn.close()

    def test_legacy_docs_without_type_gets_backfilled(self):
        # scratch 库里先建一张没有 type 列的老 docs 表，再跑 init_db，
        # type 必须被补上（旧代码补列清单缺 type，此用例先红）。
        script = r'''
import db
conn = db.get_server_conn()
with conn.cursor() as cur:
    cur.execute("DROP DATABASE IF EXISTS zhiyu_scratch_1228")
    cur.execute("CREATE DATABASE zhiyu_scratch_1228 DEFAULT CHARACTER SET utf8mb4")
conn.commit(); conn.close()
conn = db.get_conn()
with conn.cursor() as cur:
    cur.execute(
        "CREATE TABLE docs (id BIGINT PRIMARY KEY AUTO_INCREMENT, "
        "title VARCHAR(255) NOT NULL, slug VARCHAR(255) NOT NULL UNIQUE, "
        "content LONGTEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"
    )
    cur.execute(
        "INSERT INTO docs (title, slug, content) VALUES ('旧笔记', 'legacy-1', '正文')"
    )
conn.commit(); conn.close()
db.init_db()
conn = db.get_conn()
with conn.cursor() as cur:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'docs' "
        "AND COLUMN_NAME = 'type'"
    )
    has_type = cur.fetchone()['c'] > 0
    row = None
    if has_type:
        cur.execute("SELECT type FROM docs WHERE slug = 'legacy-1'")
        row = cur.fetchone()
    cur.execute("DROP DATABASE zhiyu_scratch_1228")
conn.commit(); conn.close()
print('HAS_TYPE', has_type)
print('LEGACY_ROW', row)
'''
        env = dict(os.environ)
        env['DB_NAME'] = 'zhiyu_scratch_1228'
        env.setdefault('DB_HOST', '127.0.0.1')
        proc = subprocess.run(
            [sys.executable, '-c', script],
            cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300,
        )
        if proc.returncode != 0 and 'Access denied' in proc.stderr \
                and 'zhiyu_scratch_1228' in proc.stderr:
            self.skipTest('本地 DB 用户无 scratch 库权限（环境问题非代码）：'
                          'GRANT ALL ON zhiyu_scratch_1228.* 后可跑')
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])
        self.assertIn('HAS_TYPE True', proc.stdout,
                      '老 docs 表缺 type 时 init_db 应补列；输出: ' + proc.stdout)
        self.assertIn('LEGACY_ROW', proc.stdout)


class MigrationIdempotentTest(unittest.TestCase):
    def _run_migration_twice(self, filename):
        path = os.path.join(BACKEND, 'migrations', filename)
        with open(path, encoding='utf-8') as f:
            sql = f.read()
        statements = [s.strip() for s in sql.split(';') if s.strip()
                      and not all(line.strip().startswith('--')
                                  for line in s.splitlines() if line.strip())]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for _ in range(2):
                    for stmt in statements:
                        cur.execute(stmt)
            conn.commit()
        finally:
            conn.close()

    def test_focus_pause_migration_idempotent(self):
        # init_db 已建 paused_at/paused_total_sec，迁移再跑两遍不应报错。
        self._run_migration_twice('20261227_focus_pause.sql')

    def test_docs_type_migration_idempotent(self):
        self._run_migration_twice('20261228_docs_type_backfill.sql')


if __name__ == '__main__':
    unittest.main()
