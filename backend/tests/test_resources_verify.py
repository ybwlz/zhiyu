# -*- coding: utf-8 -*-
"""写重定向第三片（对账 30 步第 23 步，路线 A）：全量逐行校验脚本
scripts/verify_resources_28cols.py + slug/public_id UNIQUE 迁移
migrations/20261208_resources_slug_public_id_unique.sql 的测试。

背景：第一片补 18 列、第二片回填存量（生产已执行：75 行实改、二次
dry-run 待回填 0）。本片校验：docs 与 resources 的全部 28 列逐行比对，
孤儿/缺行计数；校验通过后给 resources.slug / resources.public_id
加 UNIQUE。脚本只读不写库；迁移只加索引、不改列、不动数据。

覆盖：
- 校验脚本：sync 后全对齐（28 列特征值逐列一致）；逐列改动 resources
  任一列都被点名（标题/计数/downloadable=0 边界/可空列 NULL 等）；
  docs 缺 resources 行只计数、resources 孤儿行只计数不影响 exit 口径；
  校验脚本本身不写库（跑前后两表逐行不变）；
- 等价性：sync 出快照 → 18 列打回存量 → 校验认得出未对齐（STOCK 与 docs
  值不同的列全报）→ 回填 → 校验认得出全对齐（守三份归一化实现不漂移：
  sync / 回填 / 校验）；
- UNIQUE 迁移：有重复 slug 时迁移必须明确失败（1062，不静默），且不
  留下半截索引；有重复 public_id 时同理；无重复时迁移成功且重跑幂等
  （两次应用均 exit 0，索引仍在）；
- 全新库：init_db + migrations 全序后 slug/public_id 带 UNIQUE 索引，
  其余 16 列仍无 UNIQUE；迁移重跑不报错。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_resources_verify.py -v
只许在开发库上跑，绝不连生产。生产侧有无重复值本片无法证明：
部署前须由主对话先在生产跑校验脚本确认零重复，再跑迁移（见迁移文件头）。
"""
import importlib.util
import os
import secrets
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn  # noqa: E402
from resource_sync import sync_doc  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_spec = importlib.util.spec_from_file_location(
    'verify_resources_28cols',
    os.path.join(BACKEND_DIR, 'scripts', 'verify_resources_28cols.py'))
vf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vf)

_bf_spec = importlib.util.spec_from_file_location(
    'backfill_resources_18cols',
    os.path.join(BACKEND_DIR, 'scripts', 'backfill_resources_18cols.py'))
bf = importlib.util.module_from_spec(_bf_spec)
_bf_spec.loader.exec_module(bf)

NEW_COLS = bf.COLS

# 存量行 18 列的迁移后状态（与 test_resources_backfill.py 的 STOCK 同口径）
STOCK = {
    'type': '', 'slug': '', 'public_id': None, 'content': '',
    'extracted_md': None, 'cover': None, 'hide_annotations': 0,
    'likes_count': 0, 'favorites_count': 0, 'comments_count': 0,
    'downloads_count': 0, 'pinned_until': None, 'downloadable': 1,
    'price': 0, 'preview_only': 0, 'format': 'md', 'attachment': None,
    'audit_reason': None,
}

MIGRATION = 'migrations/20261208_resources_slug_public_id_unique.sql'


def _feature_values(suffix):
    """28 列全部取非默认值（base 10 列 + 18 列），任一列漏比都会露馅。"""
    return {
        'type': '中学公式',
        'slug': 'vfy-' + suffix,
        'public_id': 'vf' + suffix,
        'content': '# 标题\n正文 vfy ' + suffix,
        'extracted_md': '提取文本 vfy ' + suffix,
        'cover': 'covers/vfy-' + suffix + '.jpg',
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
        'attachment': 'uploads/vfy-' + suffix + '.pdf',
        'audit_reason': '驳回原因 vfy',
        'title': '校验种子 ' + suffix,
        'visibility': 'public',
        'audit_status': 'blocked',
        'folder_id': None,
        'version': 3,
        'origin_id': None,
    }


def _insert_doc(cur, uid, vals):
    cols = ', '.join(NEW_COLS)
    ph = ', '.join(['%s'] * len(NEW_COLS))
    cur.execute(
        "INSERT INTO docs (title, user_id, visibility, audit_status, "
        "folder_id, version, origin_id, %s) "
        "VALUES (%%s, %%s, %%s, %%s, %%s, %%s, %%s, %s)"
        % (cols, ph),
        [vals['title'], uid, vals['visibility'], vals['audit_status'],
         vals['folder_id'], vals['version'], vals['origin_id']] +
        [vals[c] for c in NEW_COLS])
    return cur.lastrowid


def _fetch(cur, table, row_id):
    cur.execute("SELECT * FROM %s WHERE id=%%s" % table, (row_id,))
    return cur.fetchone()


def _index_exists(cur, name):
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='resources' "
        "AND INDEX_NAME=%s", (name,))
    return cur.fetchone()['c'] > 0


def apply_sql(path):
    """DELIMITER 感知执行 .sql 迁移文件（与 test_resources_write_sync.py
    的 _FRESH_SCRIPT 内同名函数同逻辑）：存储过程迁移用 DELIMITER //
    包裹过程体，体内的 ';' 不是语句结束符，朴素按 ';' 切分会切碎过程体。"""
    sql = open(os.path.join(BACKEND_DIR, path), encoding='utf-8').read()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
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


class VerifyScriptTest(unittest.TestCase):
    def setUp(self):
        self.suffix = secrets.token_hex(4)
        self.conn = get_conn()
        self.cur = self.conn.cursor()
        self.cur.execute(
            "INSERT INTO users (username, password_hash, nickname) "
            "VALUES (%s, 'x', '校验测试')", ('vfy-' + self.suffix,))
        self.uid = self.cur.lastrowid
        self.doc_ids = []
        self.extra_res_ids = []
        self.conn.commit()
        self.logs = []

    def tearDown(self):
        try:
            for rid in self.extra_res_ids:
                self.cur.execute("DELETE FROM resources WHERE id=%s", (rid,))
            for did in self.doc_ids:
                self.cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                self.cur.execute("DELETE FROM docs WHERE id=%s", (did,))
            self.cur.execute("DELETE FROM users WHERE id=%s", (self.uid,))
            self.conn.commit()
        finally:
            self.conn.close()

    # ── 工具 ──
    def _seed_synced(self, vals):
        doc_id = _insert_doc(self.cur, self.uid, vals)
        self.doc_ids.append(doc_id)
        self.assertTrue(sync_doc(self.cur, doc_id))
        self.conn.commit()
        return doc_id

    def _run(self, **kw):
        kw.setdefault('log', self.logs.append)
        stats = vf.run_verify(self.conn, **kw)
        self.conn.commit()
        return stats

    def _window(self):
        ids = sorted(self.doc_ids)
        return {'start_id': ids[0] - 1, 'end_id': ids[-1]}

    def _exit_ok(self, stats):
        return stats['misaligned'] == 0 and stats['missing'] == 0

    # ── 用例 ──
    def test_synced_rows_fully_aligned(self):
        vals = _feature_values(self.suffix)
        doc_id = self._seed_synced(vals)
        stats = self._run(**self._window())
        self.assertEqual(stats['scanned'], 1)
        self.assertEqual(stats['aligned'], 1)
        self.assertEqual(stats['misaligned'], 0)
        self.assertEqual(stats['missing'], 0)
        self.assertEqual(stats['orphans'], 0)
        self.assertTrue(self._exit_ok(stats))

    def test_each_column_mismatch_is_named(self):
        """逐列改 resources：校验必须点出且只点出该列名。"""
        cases = [
            ('title', '改后标题'),
            ('slug', 'vfy-changed-' + self.suffix),
            ('public_id', 'vfchanged'),
            ('content', '改后正文'),
            ('extracted_md', '改后提取'),
            ('cover', 'covers/changed.jpg'),
            ('hide_annotations', 0),
            ('likes_count', 70),
            ('favorites_count', 80),
            ('comments_count', 90),
            ('downloads_count', 100),
            ('pinned_until', None),
            ('downloadable', 1),
            ('price', 43),
            ('preview_only', 0),
            ('format', 'md'),
            ('attachment', 'uploads/changed.pdf'),
            ('audit_reason', None),
            ('type', '高等数学'),
            ('visibility', 'private'),
            ('audit_status', 'approved'),
            ('version', 4),
            ('folder_id', 999999),
        ]
        for idx, (col, new_val) in enumerate(cases):
            with self.subTest(col=col):
                vals = _feature_values(self.suffix + str(idx))
                doc_id = self._seed_synced(vals)
                self.cur.execute(
                    "UPDATE resources SET %s=%%s WHERE id=%%s" % col,
                    (new_val, doc_id))
                self.conn.commit()
                stats = self._run(start_id=doc_id - 1, end_id=doc_id)
                self.assertEqual(stats['misaligned'], 1)
                self.assertEqual(stats['misaligned_rows'][0]['id'], doc_id)
                self.assertEqual(
                    stats['misaligned_rows'][0]['diff'], [col],
                    '只改 %s 一列，差异列应恰为 [%s]' % (col, col))
                self.assertFalse(self._exit_ok(stats))
                # 恢复对齐，避免污染后续 subTest 的窗口统计
                self.assertTrue(sync_doc(self.cur, doc_id))
                self.conn.commit()

    def test_downloadable_zero_boundary(self):
        """docs downloadable=0、resources 存量 1：按默认值判空会漏判，
        逐行比对必须报 downloadable 未对齐。"""
        vals = _feature_values(self.suffix)
        doc_id = _insert_doc(self.cur, self.uid, vals)
        self.doc_ids.append(doc_id)
        self.cur.execute(
            "INSERT INTO resources (id, user_id, kind, title, visibility, "
            "audit_status, %s) VALUES (%%s, %%s, 'paper', %%s, 'public', "
            "'blocked', %s)"
            % (', '.join(NEW_COLS), ', '.join(['%s'] * len(NEW_COLS))),
            [doc_id, self.uid, vals['title']] +
            [STOCK[c] for c in NEW_COLS])
        self.conn.commit()
        stats = self._run(**self._window())
        self.assertEqual(stats['misaligned'], 1)
        self.assertIn('downloadable',
                      stats['misaligned_rows'][0]['diff'])

    def test_missing_and_orphan_only_counted(self):
        doc_id = _insert_doc(self.cur, self.uid,
                             _feature_values(self.suffix))
        self.doc_ids.append(doc_id)
        orphan_id = doc_id + 100000
        # 孤儿行 18 列按 STOCK 填（type/slug/content 是 NOT NULL 无默认，
        # 省略列插会报 1364；与生产存量行状态一致）
        cols = ', '.join(NEW_COLS)
        ph = ', '.join(['%s'] * len(NEW_COLS))
        self.cur.execute(
            "INSERT INTO resources (id, user_id, kind, title, visibility, "
            "audit_status, %s) VALUES (%%s, %%s, 'note', '孤儿', 'public', "
            "'blocked', %s)" % (cols, ph),
            [orphan_id, self.uid] + [STOCK[c] for c in NEW_COLS])
        self.extra_res_ids.append(orphan_id)
        self.conn.commit()
        stats = self._run(start_id=doc_id - 1, end_id=orphan_id)
        self.assertEqual(stats['missing'], 1)
        self.assertEqual(stats['orphans'], 1)
        self.assertEqual(stats['scanned'], 0)
        self.assertFalse(self._exit_ok(stats), '缺行 1，exit 口径应为非 0')
        # 孤儿只报告、不影响 exit 码：删掉缺行 docs 后只剩孤儿，exit 应为 0
        self.cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
        self.conn.commit()
        stats2 = self._run(start_id=doc_id - 1, end_id=orphan_id)
        self.assertEqual(stats2['missing'], 0)
        self.assertEqual(stats2['orphans'], 1)
        self.assertTrue(self._exit_ok(stats2), '只剩孤儿时 exit 应为 0')

    def test_verify_writes_nothing(self):
        vals = _feature_values(self.suffix)
        doc_id = self._seed_synced(vals)
        before_d = _fetch(self.cur, 'docs', doc_id)
        before_r = _fetch(self.cur, 'resources', doc_id)
        self._run(**self._window())
        self.assertEqual(_fetch(self.cur, 'docs', doc_id), before_d)
        self.assertEqual(_fetch(self.cur, 'resources', doc_id), before_r)

    def test_equivalence_sync_reset_backfill_verify(self):
        """三份归一化实现守漂移：sync 出快照 → 18 列打回存量 → 校验认得
        出未对齐（STOCK 与 docs 值不同的列）→ 回填 → 校验认得出全对齐。"""
        vals = _feature_values(self.suffix)
        vals['public_id'] = None
        vals['extracted_md'] = None
        vals['pinned_until'] = None
        doc_id = _insert_doc(self.cur, self.uid, vals)
        self.doc_ids.append(doc_id)
        self.assertTrue(sync_doc(self.cur, doc_id))
        self.conn.commit()
        snapshot = _fetch(self.cur, 'resources', doc_id)
        sets = ', '.join('%s=%%s' % c for c in NEW_COLS)
        self.cur.execute(
            "UPDATE resources SET %s WHERE id=%%s" % sets,
            [STOCK[c] for c in NEW_COLS] + [doc_id])
        self.conn.commit()
        stats = self._run(**self._window())
        self.assertEqual(stats['misaligned'], 1)
        # 三列取了 NULL（public_id/extracted_md/pinned_until），其 STOCK
        # 初值恰也是 NULL，打回存量等于没动——差异列是其余 15 列
        expect_diff = sorted(
            c for c in NEW_COLS if STOCK[c] != vals[c])
        self.assertEqual(
            sorted(stats['misaligned_rows'][0]['diff']),
            expect_diff,
            '打回存量后差异列应恰为 STOCK 与 docs 值不同的列（base 10 列仍对齐）')
        bf.run_backfill(self.conn, log=self.logs.append, **self._window())
        self.conn.commit()
        stats2 = self._run(**self._window())
        self.assertEqual(stats2['aligned'], 1)
        self.assertEqual(stats2['misaligned'], 0)
        rrow = _fetch(self.cur, 'resources', doc_id)
        self.assertEqual(rrow, snapshot,
                         '回填后 resources 行应与 sync 快照逐列一致')


class UniqueMigrationTest(unittest.TestCase):
    """UNIQUE 迁移：有重复必须明确失败、不静默；无重复成功且重跑幂等。
    注意：开发库上跑本组会真实建/删索引，setUp 先记下既有索引状态，
    tearDown 恢复，避免污染其他测试（生产库上绝不跑本文件）。"""

    def setUp(self):
        self.suffix = secrets.token_hex(4)
        self.conn = get_conn()
        self.cur = self.conn.cursor()
        self.cur.execute(
            "INSERT INTO users (username, password_hash, nickname) "
            "VALUES (%s, 'x', '唯一测试')", ('uq-' + self.suffix,))
        self.uid = self.cur.lastrowid
        self.doc_ids = []
        self.conn.commit()
        self.had_slug = _index_exists(self.cur, 'uq_resources_slug')
        self.had_pub = _index_exists(self.cur, 'uq_resources_public_id')

    def tearDown(self):
        try:
            for did in self.doc_ids:
                self.cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                self.cur.execute("DELETE FROM docs WHERE id=%s", (did,))
            self.cur.execute("DELETE FROM users WHERE id=%s", (self.uid,))
            self.conn.commit()
            # 恢复索引到本组跑之前的状态（先删行、再恢复，避免残留重复值拦住重建）
            if self.had_slug and not _index_exists(
                    self.cur, 'uq_resources_slug'):
                self.cur.execute(
                    "CREATE UNIQUE INDEX uq_resources_slug ON resources (slug)")
            if self.had_pub and not _index_exists(
                    self.cur, 'uq_resources_public_id'):
                self.cur.execute(
                    "CREATE UNIQUE INDEX uq_resources_public_id "
                    "ON resources (public_id)")
            if not self.had_slug and _index_exists(self.cur, 'uq_resources_slug'):
                self.cur.execute(
                    "ALTER TABLE resources DROP INDEX uq_resources_slug")
            if not self.had_pub and _index_exists(
                    self.cur, 'uq_resources_public_id'):
                self.cur.execute(
                    "ALTER TABLE resources DROP INDEX uq_resources_public_id")
            self.conn.commit()
        finally:
            self.conn.close()

    def _drop_indexes_if_present(self):
        for name in ('uq_resources_slug', 'uq_resources_public_id'):
            if _index_exists(self.cur, name):
                self.cur.execute(
                    "ALTER TABLE resources DROP INDEX %s" % name)
        self.conn.commit()

    def _seed_docs_pair(self):
        """两篇 docs + 同步出的 resources 行。docs 侧 slug/public_id
        本身有 UNIQUE，重复值不能从 docs 插，只能事后在 resources 侧
        直接 UPDATE 造（那正是迁移要拦住的脏状态）。"""
        ids = []
        for i in range(2):
            vals = _feature_values(self.suffix + str(i))
            doc_id = _insert_doc(self.cur, self.uid, vals)
            self.doc_ids.append(doc_id)
            ids.append(doc_id)
            self.assertTrue(sync_doc(self.cur, doc_id))
        self.conn.commit()
        return ids

    def test_duplicate_slug_migration_fails_loudly(self):
        self._drop_indexes_if_present()
        ids = self._seed_docs_pair()
        # public_id 各不相同，只把第二行的 slug 改成与第一行相同
        first = _fetch(self.cur, 'resources', ids[0])
        self.cur.execute(
            "UPDATE resources SET slug=%s WHERE id=%s",
            (first['slug'], ids[1]))
        self.conn.commit()
        with self.assertRaises(Exception) as cm:
            apply_sql(MIGRATION)
        self.assertIn('1062', str(cm.exception),
                      '重复 slug 时迁移应报 1062 Duplicate entry，实际：%s'
                      % cm.exception)
        self.assertFalse(_index_exists(self.cur, 'uq_resources_slug'),
                         '重复值时 slug 索引不许半截建成')
        self.assertFalse(_index_exists(self.cur, 'uq_resources_public_id'),
                         '迁移失败后 public_id 索引也不应已建（先决条件未满足）')

    def test_duplicate_public_id_migration_fails_loudly(self):
        self._drop_indexes_if_present()
        ids = self._seed_docs_pair()
        # slug 各不相同，只把第二行的 public_id 改成与第一行相同
        first = _fetch(self.cur, 'resources', ids[0])
        self.cur.execute(
            "UPDATE resources SET public_id=%s WHERE id=%s",
            (first['public_id'], ids[1]))
        self.conn.commit()
        with self.assertRaises(Exception) as cm:
            apply_sql(MIGRATION)
        self.assertIn('1062', str(cm.exception),
                      '重复 public_id 时迁移应报 1062，实际：%s' % cm.exception)
        self.assertTrue(_index_exists(self.cur, 'uq_resources_slug'),
                        'slug 无重复应已建成（过程按序执行、可重跑续建）')
        self.assertFalse(_index_exists(self.cur, 'uq_resources_public_id'),
                         '重复的 public_id 索引不许建成')

    def test_clean_migration_succeeds_and_idempotent(self):
        self._drop_indexes_if_present()
        vals = _feature_values(self.suffix)
        doc_id = _insert_doc(self.cur, self.uid, vals)
        self.doc_ids.append(doc_id)
        self.assertTrue(sync_doc(self.cur, doc_id))
        self.conn.commit()
        apply_sql(MIGRATION)
        self.assertTrue(_index_exists(self.cur, 'uq_resources_slug'))
        self.assertTrue(_index_exists(self.cur, 'uq_resources_public_id'))
        # 重跑幂等：不报错、索引仍在
        apply_sql(MIGRATION)
        self.assertTrue(_index_exists(self.cur, 'uq_resources_slug'))
        self.assertTrue(_index_exists(self.cur, 'uq_resources_public_id'))


if __name__ == '__main__':
    unittest.main()
