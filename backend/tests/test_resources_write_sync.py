# -*- coding: utf-8 -*-
"""写重定向第一片（对账 30 步第 23 步，路线 A）：resources 补齐 18 列 +
双写同步补全。只做加法：写路径仍 docs 先行、双写不停、读路径不动。

背景：resources 比 docs 少 18 列（type/slug/public_id/content/extracted_md/
cover/hide_annotations/四计数/pinned_until/商城三列/format/attachment/
audit_reason；origin_id 是改名映射到 origin_resource_id，不算缺口）。
落点方案见 ~/workspace/tmp/resources-write-redirect-plan.md §2.2/§3。
本片：迁移 20261208_resources_full_columns.sql 给 resources 补齐 18 列
（类型/可空/默认照 docs 实际定义；slug/public_id 的 UNIQUE 按方案推迟到
回填校验后另加，本片不加——第三片迁移 20261208_resources_slug_public_id_unique.sql
已加，全量迁移后的全新库测试见 test_resources_verify.py），resource_sync 双写把 18 列一并同步。

覆盖：
- 开发库：种子 docs 带齐 18 列特征值 → sync_doc → resources 逐列一致；
  再 UPDATE docs 改其中一片 → 再 sync → resources 跟随新值。
  （downloadable 特意取 0：默认值是 1，若同步写成 `or 1` 会把 0 冲成 1，
  这条断言守这个坑。）
- 全新库（隔离临时库子进程，走文档化顺序 init_db + migrations 全序）：
  init_db 后 18 列已齐（2026-12-29 起 init_db 与迁移同步）→ 全部迁移后 18 列存在且类型/可空
  与 docs 一致、slug/public_id 已带 UNIQUE（第三片迁移，见
  test_resources_verify.py）→ 新迁移重复执行不报错（幂等）
  → 全新库上 sync 一篇带齐 18 列的 docs，resources 逐列一致。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_resources_write_sync.py -v
开发库 document 须已应用全部迁移（既有纪律）；不要在生产库上跑。
"""
import os
import secrets
import subprocess
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pymysql  # noqa: E402

import config  # noqa: E402
from db import get_conn  # noqa: E402
from resource_sync import sync_doc  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMP_DB = 'document_fresh_ws_test'
SOCKET_CANDIDATES = ('/run/mysqld/mysqld.sock', '/var/run/mysqld/mysqld.sock')

# 18 列（方案 §2.2，本地库 SHOW COLUMNS 实测与 docs 逐列核对一致）
NEW_COLS = (
    'type', 'slug', 'public_id', 'content', 'extracted_md', 'cover',
    'hide_annotations', 'likes_count', 'favorites_count', 'comments_count',
    'downloads_count', 'pinned_until', 'downloadable', 'price',
    'preview_only', 'format', 'attachment', 'audit_reason',
)


def _feature_values(suffix):
    """18 列的特征值：全部取非默认值，同步漏抄/抄错任何一列都会露馅。"""
    return {
        'type': '中学公式',
        'slug': 'wsync-' + suffix,
        'public_id': 'ws' + suffix,
        'content': '# 标题\n正文 wsync ' + suffix,
        'extracted_md': '提取文本 wsync ' + suffix,
        'cover': 'covers/wsync-' + suffix + '.jpg',
        'hide_annotations': 1,
        'likes_count': 7,
        'favorites_count': 8,
        'comments_count': 9,
        'downloads_count': 10,
        'pinned_until': datetime(2027, 1, 2, 3, 4, 5),
        'downloadable': 0,
        'price': 42,
        'preview_only': 1,
        'format': 'pdf',
        'attachment': 'uploads/wsync-' + suffix + '.pdf',
        'audit_reason': '驳回原因 wsync',
    }


def _insert_doc(cur, uid, vals):
    cols = ', '.join(NEW_COLS)
    ph = ', '.join(['%s'] * len(NEW_COLS))
    cur.execute(
        "INSERT INTO docs (title, user_id, visibility, audit_status, %s) "
        "VALUES ('写同步种子', %%s, 'public', 'blocked', %s)" % (cols, ph),
        [uid] + [vals[c] for c in NEW_COLS])
    return cur.lastrowid


def _fetch(cur, table, row_id):
    cur.execute("SELECT * FROM %s WHERE id=%%s" % table, (row_id,))
    return cur.fetchone()


def _assert_cols_equal(test, drow, rrow):
    for col in NEW_COLS:
        test.assertIn(col, rrow, 'resources 缺列 %s' % col)
        test.assertEqual(
            rrow[col], drow[col],
            '列 %s 不一致：resources=%r docs=%r' % (col, rrow[col], drow[col]))


class WriteSyncDevDbTest(unittest.TestCase):
    """开发库：双写把 18 列带过去，逐列与 docs 一致；更新后再同步跟随。"""

    def setUp(self):
        self.suffix = secrets.token_hex(4)
        self.conn = get_conn()
        self.cur = self.conn.cursor()
        self.cur.execute(
            "INSERT INTO users (username, password_hash, nickname) "
            "VALUES (%s, 'x', '写同步测试')", ('wsync-' + self.suffix,))
        self.uid = self.cur.lastrowid
        self.doc_id = None
        self.conn.commit()

    def tearDown(self):
        try:
            if self.doc_id:
                self.cur.execute(
                    "DELETE FROM resources WHERE id=%s", (self.doc_id,))
                self.cur.execute(
                    "DELETE FROM docs WHERE id=%s", (self.doc_id,))
            self.cur.execute("DELETE FROM users WHERE id=%s", (self.uid,))
            self.conn.commit()
        finally:
            self.conn.close()

    def test_sync_carries_all_18_columns(self):
        vals = _feature_values(self.suffix)
        self.doc_id = _insert_doc(self.cur, self.uid, vals)
        self.assertTrue(
            sync_doc(self.cur, self.doc_id),
            'sync_doc 返回 False（双写失败，先看日志里的 resource_sync 异常）')
        self.conn.commit()
        drow = _fetch(self.cur, 'docs', self.doc_id)
        rrow = _fetch(self.cur, 'resources', self.doc_id)
        self.assertIsNotNone(rrow, 'resources 无对应行')
        _assert_cols_equal(self, drow, rrow)
        # kind 派生不许被 format 直抄带歪：format='pdf' → kind='paper'
        self.assertEqual(rrow['kind'], 'paper')

    def test_sync_follows_updates(self):
        vals = _feature_values(self.suffix)
        self.doc_id = _insert_doc(self.cur, self.uid, vals)
        self.assertTrue(sync_doc(self.cur, self.doc_id))
        self.conn.commit()
        self.cur.execute(
            "UPDATE docs SET type='高等数学', content='改后正文', "
            "likes_count=70, pinned_until=NULL, downloadable=1, price=43, "
            "audit_reason=NULL, hide_annotations=0 WHERE id=%s",
            (self.doc_id,))
        self.assertTrue(sync_doc(self.cur, self.doc_id))
        self.conn.commit()
        drow = _fetch(self.cur, 'docs', self.doc_id)
        rrow = _fetch(self.cur, 'resources', self.doc_id)
        _assert_cols_equal(self, drow, rrow)


_FRESH_SCRIPT = r'''
import glob
import os
import secrets
import sys

sys.path.insert(0, os.getcwd())

from db import init_db, get_conn  # noqa: E402
from resource_sync import sync_doc  # noqa: E402

NEW_COLS = (
    'type', 'slug', 'public_id', 'content', 'extracted_md', 'cover',
    'hide_annotations', 'likes_count', 'favorites_count', 'comments_count',
    'downloads_count', 'pinned_until', 'downloadable', 'price',
    'preview_only', 'format', 'attachment', 'audit_reason',
)
EXPECT = {
    'type': ('varchar(100)', 'NO'), 'slug': ('varchar(255)', 'NO'),
    'public_id': ('varchar(16)', 'YES'), 'content': ('longtext', 'NO'),
    'extracted_md': ('longtext', 'YES'), 'cover': ('varchar(255)', 'YES'),
    'hide_annotations': ('tinyint(1)', 'NO'), 'likes_count': ('int(11)', 'NO'),
    'favorites_count': ('int(11)', 'NO'),
    'comments_count': ('int(11)', 'NO'),
    'downloads_count': ('int(11)', 'NO'), 'pinned_until': ('datetime', 'YES'),
    'downloadable': ('tinyint(4)', 'NO'), 'price': ('int(11)', 'NO'),
    'preview_only': ('tinyint(4)', 'NO'), 'format': ('varchar(16)', 'NO'),
    'attachment': ('varchar(255)', 'YES'),
    'audit_reason': ('varchar(255)', 'YES'),
}


def res_cols():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_KEY "
                "FROM information_schema.COLUMNS "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='resources'")
            return {r['COLUMN_NAME']: r for r in cur.fetchall()}
    finally:
        conn.close()


def apply_sql(path):
    sql = open(path, encoding='utf-8').read()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # DELIMITER 感知切分：存储过程迁移（如第三片 UNIQUE 索引迁移
            # 20261208_resources_slug_public_id_unique.sql）用 DELIMITER //
            # 包裹过程体，体内的 ';' 不是语句结束符；朴素按 ';' 切分会切碎
            # 过程体。无 DELIMITER 的普通迁移文件行为与旧切分一致。
            delim = ';'
            buf = []

            def _flush():
                body = '\n'.join(
                    l for l in buf
                    if not l.strip().startswith('--')).strip()
                buf.clear()
                if body:
                    cur.execute(body)

            for line in sql.splitlines():
                stripped = line.strip()
                if stripped.upper().startswith('DELIMITER '):
                    _flush()
                    delim = stripped.split(None, 1)[1].strip()
                    continue
                buf.append(line)
                if stripped.endswith(delim):
                    buf[-1] = line[:line.rfind(delim)]
                    _flush()
            _flush()
        conn.commit()
    finally:
        conn.close()


init_db()
before = res_cols()
# 2026-12-29：init_db 已与迁移同步补齐 18 列（此前只有迁移有、
# 本地重建缺 comments_count 等列致相邻测试红），故 init_db 后应齐。
missing = [c for c in NEW_COLS if c not in before]
assert not missing, 'init_db 后 18 列应已齐，实际缺: %r' % (missing,)

for f in sorted(glob.glob('migrations/*.sql')):
    apply_sql(f)

cols = res_cols()
for name, (typ, nullable) in EXPECT.items():
    assert name in cols, '迁移后缺列 %s' % name
    assert cols[name]['COLUMN_TYPE'] == typ, \
        '%s 类型 %r != %r' % (name, cols[name]['COLUMN_TYPE'], typ)
    assert cols[name]['IS_NULLABLE'] == nullable, \
        '%s 可空性 %r != %r' % (name, cols[name]['IS_NULLABLE'], nullable)
    if name in ('slug', 'public_id'):
        # 第三片（20261208_resources_slug_public_id_unique.sql）已加 UNIQUE：
        # 全量迁移后这两列应带唯一索引；其余 16 列仍不许有 UNIQUE。
        assert cols[name]['COLUMN_KEY'] == 'UNI', \
            '%s 全量迁移后应有 UNIQUE（第三片已加）' % name
    else:
        assert cols[name]['COLUMN_KEY'] != 'UNI', \
            '%s 不许加 UNIQUE' % name

# 幂等：本片迁移重复执行不报错
apply_sql('migrations/20261208_resources_full_columns.sql')
apply_sql('migrations/20261208_resources_full_columns.sql')

# 全新库上同步一篇带齐 18 列的 docs，resources 逐列一致
suffix = secrets.token_hex(4)
conn = get_conn()
try:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO users (username, password_hash, nickname) "
            "VALUES (%s, 'x', '全新库写同步')", ('freshws-' + suffix,))
        uid = cur.lastrowid
        cur.execute(
            "INSERT INTO docs (title, user_id, visibility, audit_status, "
            "type, slug, public_id, content, extracted_md, cover, "
            "hide_annotations, likes_count, favorites_count, comments_count, "
            "downloads_count, pinned_until, downloadable, price, preview_only, "
            "format, attachment, audit_reason) VALUES ("
            "'全新库种子', %s, 'public', 'blocked', "
            "'中学公式', %s, %s, '正文 fresh', '提取 fresh', 'covers/f.jpg', "
            "1, 7, 8, 9, 10, '2027-01-02 03:04:05', 0, 42, 1, "
            "'pdf', 'uploads/f.pdf', '驳回原因 fresh')",
            (uid, 'freshws-' + suffix, 'fw' + suffix))
        doc_id = cur.lastrowid
        assert sync_doc(cur, doc_id), '全新库上 sync_doc 返回 False'
    conn.commit()
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM docs WHERE id=%s", (doc_id,))
        drow = cur.fetchone()
        cur.execute("SELECT * FROM resources WHERE id=%s", (doc_id,))
        rrow = cur.fetchone()
    assert rrow is not None, 'resources 无对应行'
    for c in NEW_COLS:
        assert rrow[c] == drow[c], \
            '列 %s 不一致：resources=%r docs=%r' % (c, rrow[c], drow[c])
finally:
    conn.close()
print('FRESH_WSYNC_OK')
'''


def _root_conn():
    for sock in SOCKET_CANDIDATES:
        if not os.path.exists(sock):
            continue
        try:
            return pymysql.connect(user='root', unix_socket=sock,
                                   charset='utf8mb4')
        except Exception:
            continue
    return None


class ResourcesFullColumnsMigrationTest(unittest.TestCase):
    """全新库：init_db 缺 18 列 → 迁移补齐（类型照 docs、UNIQUE 推迟）→
    幂等重跑 → 同步逐列一致。"""

    @classmethod
    def setUpClass(cls):
        cls.root = _root_conn()
        if cls.root is None:
            raise unittest.SkipTest(
                '拿不到本机 MariaDB 管理员连接，无法建隔离临时库')
        with cls.root.cursor() as cur:
            cur.execute("DROP DATABASE IF EXISTS `%s`" % TEMP_DB)
            cur.execute(
                "CREATE DATABASE `%s` DEFAULT CHARACTER SET utf8mb4" % TEMP_DB)
            cur.execute(
                "GRANT ALL PRIVILEGES ON `%s`.* TO '%s'@'localhost'"
                % (TEMP_DB, config.DB_USER))
        cls.root.commit()

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, 'root', None) is None:
            return
        try:
            with cls.root.cursor() as cur:
                cur.execute("DROP DATABASE IF EXISTS `%s`" % TEMP_DB)
                cur.execute(
                    "REVOKE ALL PRIVILEGES ON `%s`.* FROM '%s'@'localhost'"
                    % (TEMP_DB, config.DB_USER))
            cls.root.commit()
        finally:
            cls.root.close()

    def test_fresh_db_columns_idempotent_and_sync(self):
        env = dict(os.environ)
        env['DB_HOST'] = '127.0.0.1'
        env['DB_NAME'] = TEMP_DB
        proc = subprocess.run(
            [sys.executable, '-c', _FRESH_SCRIPT],
            cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
            timeout=900)
        self.assertEqual(
            proc.returncode, 0,
            '全新库子进程失败\nstdout:\n%s\nstderr:\n%s'
            % (proc.stdout[-3000:], proc.stderr[-3000:]))
        self.assertIn('FRESH_WSYNC_OK', proc.stdout)


if __name__ == '__main__':
    unittest.main()
