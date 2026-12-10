# -*- coding: utf-8 -*-
"""写重定向第二片（对账 30 步第 23 步，路线 A）：存量回填脚本
scripts/backfill_resources_18cols.py 的测试。

背景：第一片给 resources 补齐 18 列并让双写带上新列，但存量行的新列还是
迁移时的空/默认值。本片回填：把 docs 的 18 列按 sync_doc 同口径归一化后
抄进已有 resources 行。脚本只 UPDATE resources、绝不改 docs、不建行。

覆盖：
- 特征值全非默认的存量行：回填后 18 列与 docs 逐列一致；
- 边界值：downloadable=0（存量默认 1，按默认值判空会漏）、计数 0、
  format='md'、可空列 NULL —— 与 docs 逐行比对后该填的填、已对齐的不动；
- 与 sync_doc 等价：同一篇 docs 先 sync 出快照、把 resources 打回存量
  默认，再回填，结果与快照逐列一致（守脚本归一化与双写漂移）；
- dry-run 只报数不落库；重跑幂等（第二次 updated=0）；
- 断点续跑：--start-id 只处理其后的行，小批次全程跑完不漏不重；
- docs 无 resources 行只计数不建行；resources 孤儿行不碰；
- docs 本行回填前后逐列不变（脚本绝不写 docs）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_resources_backfill.py -v
只许在开发库上跑，绝不连生产。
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
    'backfill_resources_18cols',
    os.path.join(BACKEND_DIR, 'scripts', 'backfill_resources_18cols.py'))
bf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bf)

NEW_COLS = bf.COLS

# 存量行 18 列的迁移后状态（ADD COLUMN 时的隐含/显式默认值）
STOCK = {
    'type': '', 'slug': '', 'public_id': None, 'content': '',
    'extracted_md': None, 'cover': None, 'hide_annotations': 0,
    'likes_count': 0, 'favorites_count': 0, 'comments_count': 0,
    'downloads_count': 0, 'pinned_until': None, 'downloadable': 1,
    'price': 0, 'preview_only': 0, 'format': 'md', 'attachment': None,
    'audit_reason': None,
}


def _feature_values(suffix):
    return {
        'type': '中学公式',
        'slug': 'bfill-' + suffix,
        'public_id': 'bf' + suffix,
        'content': '# 标题\n正文 bfill ' + suffix,
        'extracted_md': '提取文本 bfill ' + suffix,
        'cover': 'covers/bfill-' + suffix + '.jpg',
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
        'attachment': 'uploads/bfill-' + suffix + '.pdf',
        'audit_reason': '驳回原因 bfill',
    }


def _edge_values(suffix):
    """边界：downloadable=0 与存量默认 1 不同（必须回填）；其余多项与存量
    默认同形（计数 0 / format='md' / 空串 / NULL），只能逐行比对、不能按
    默认值判空。"""
    return {
        'type': '',
        'slug': 'bfedge-' + suffix,
        'public_id': None,
        'content': '边界正文 ' + suffix,
        'extracted_md': None,
        'cover': None,
        'hide_annotations': 0,
        'likes_count': 0,
        'favorites_count': 0,
        'comments_count': 0,
        'downloads_count': 0,
        'pinned_until': None,
        'downloadable': 0,
        'price': 0,
        'preview_only': 0,
        'format': 'md',
        'attachment': None,
        'audit_reason': None,
    }


def _insert_doc(cur, uid, vals):
    cols = ', '.join(NEW_COLS)
    ph = ', '.join(['%s'] * len(NEW_COLS))
    cur.execute(
        "INSERT INTO docs (title, user_id, visibility, audit_status, %s) "
        "VALUES ('回填种子', %%s, 'public', 'blocked', %s)" % (cols, ph),
        [uid] + [vals[c] for c in NEW_COLS])
    return cur.lastrowid


def _insert_stock_resource(cur, doc_id, uid, slug=''):
    """写一行 resources：18 新列逐列填加列时的初值（STOCK），行状态与
    生产存量行（先有行、后 ADD COLUMN 补列）逐列一致。不能靠 INSERT
    省略列取默认——严格模式下 type/slug/content 无默认会直接报错，
    而 ADD COLUMN 给存量行填隐含默认是另一条路径。

    注意：slug='' 是补列时的隐含默认，但 20261208 迁移已给 slug 加了
    UNIQUE 索引（uq_resources_slug），库里不可能同时存在两行 slug=''
    的存量行。一次要种多行存量行时，调用方必须传各不相同的 slug
    （如 'stock-<suffix>-<i>'），否则第二行 INSERT 即撞唯一键——
    这是测试种子数据的约束，不是回填脚本的问题（脚本只 UPDATE、
    从不 INSERT，不会造出空 slug 行）。"""
    cols = ', '.join(NEW_COLS)
    ph = ', '.join(['%s'] * len(NEW_COLS))
    stock = dict(STOCK)
    stock['slug'] = slug
    cur.execute(
        "INSERT INTO resources (id, user_id, kind, title, visibility, "
        "audit_status, %s) VALUES (%%s, %%s, 'note', '回填种子', "
        "'public', 'blocked', %s)" % (cols, ph),
        [doc_id, uid] + [stock[c] for c in NEW_COLS])


def _reset_stock(cur, doc_id):
    sets = ', '.join('%s=%%s' % c for c in NEW_COLS)
    cur.execute(
        "UPDATE resources SET %s WHERE id=%%s" % sets,
        [STOCK[c] for c in NEW_COLS] + [doc_id])


def _fetch(cur, table, row_id):
    cur.execute("SELECT * FROM %s WHERE id=%%s" % table, (row_id,))
    return cur.fetchone()


def _cols_of(row):
    return {c: row[c] for c in NEW_COLS}


class BackfillTest(unittest.TestCase):
    def setUp(self):
        self.suffix = secrets.token_hex(4)
        self.conn = get_conn()
        self.cur = self.conn.cursor()
        self.cur.execute(
            "INSERT INTO users (username, password_hash, nickname) "
            "VALUES (%s, 'x', '回填测试')", ('bfill-' + self.suffix,))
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
    def _seed(self, vals, with_resource=True, stock_slug=''):
        doc_id = _insert_doc(self.cur, self.uid, vals)
        self.doc_ids.append(doc_id)
        if with_resource:
            _insert_stock_resource(self.cur, doc_id, self.uid, stock_slug)
        self.conn.commit()
        return doc_id

    def _run(self, **kw):
        kw.setdefault('log', self.logs.append)
        stats = bf.run_backfill(self.conn, **kw)
        self.conn.commit()
        return stats

    def _window(self):
        ids = sorted(self.doc_ids)
        return {'start_id': ids[0] - 1, 'end_id': ids[-1]}

    # ── 用例 ──
    def test_fills_feature_values(self):
        vals = _feature_values(self.suffix)
        doc_id = self._seed(vals)
        stats = self._run(**self._window())
        self.assertEqual(stats['updated'], 1)
        self.assertEqual(stats['scanned'], 1)
        rrow = _fetch(self.cur, 'resources', doc_id)
        self.assertEqual(_cols_of(rrow), vals)

    def test_edge_values_compared_not_default_guessed(self):
        vals = _edge_values(self.suffix)
        doc_id = self._seed(vals)
        stats = self._run(**self._window())
        rrow = _fetch(self.cur, 'resources', doc_id)
        self.assertEqual(_cols_of(rrow), vals)
        # downloadable 存量默认 1、docs 是 0：判据若按默认值必漏，此行必被填
        self.assertEqual(stats['updated'], 1)
        self.assertEqual(rrow['downloadable'], 0)

    def test_matches_sync_doc_snapshot(self):
        vals = _feature_values(self.suffix)
        vals['public_id'] = None
        vals['extracted_md'] = None
        vals['pinned_until'] = None
        doc_id = _insert_doc(self.cur, self.uid, vals)
        self.doc_ids.append(doc_id)
        self.assertTrue(sync_doc(self.cur, doc_id))
        self.conn.commit()
        snapshot = _cols_of(_fetch(self.cur, 'resources', doc_id))
        _reset_stock(self.cur, doc_id)
        self.conn.commit()
        self._run(**self._window())
        rrow = _fetch(self.cur, 'resources', doc_id)
        self.assertEqual(_cols_of(rrow), snapshot)

    def test_dry_run_writes_nothing(self):
        doc_id = self._seed(_feature_values(self.suffix))
        before_r = _fetch(self.cur, 'resources', doc_id)
        before_d = _fetch(self.cur, 'docs', doc_id)
        stats = self._run(dry_run=True, **self._window())
        self.assertEqual(stats['need_update'], 1)
        self.assertEqual(stats['updated'], 0)
        self.assertEqual(_fetch(self.cur, 'resources', doc_id), before_r)
        self.assertEqual(_fetch(self.cur, 'docs', doc_id), before_d)

    def test_rerun_idempotent(self):
        doc_id = self._seed(_feature_values(self.suffix))
        self._run(**self._window())
        first = _cols_of(_fetch(self.cur, 'resources', doc_id))
        stats2 = self._run(**self._window())
        self.assertEqual(stats2['updated'], 0)
        self.assertEqual(stats2['already_ok'], 1)
        self.assertEqual(_cols_of(_fetch(self.cur, 'resources', doc_id)), first)

    def test_resume_start_id_and_small_batches(self):
        # 存量行 slug 各不相同：uq_resources_slug 下库里容不下两行
        # slug=''（见 _insert_stock_resource 注释），未动行的断言按
        # 各自种下的 slug 比（其余 17 列仍是 STOCK 原值）。
        stock_slugs = ['stock-' + self.suffix + str(i) for i in range(3)]
        ids = [self._seed(_feature_values(self.suffix + str(i)),
                          stock_slug=stock_slugs[i])
               for i in range(3)]
        ids.sort()
        # 只从第二篇之后续跑：前两篇保持存量，第三篇被填
        stats = self._run(batch_size=1, start_id=ids[1],
                          end_id=ids[-1])
        self.assertEqual(stats['scanned'], 1)
        for j, did in enumerate(ids[:2]):
            expected = dict(STOCK)
            expected['slug'] = stock_slugs[j]
            self.assertEqual(
                _cols_of(_fetch(self.cur, 'resources', did)), expected,
                'start_id 之前的行不许动 id=%s' % did)
        self.assertNotEqual(
            _cols_of(_fetch(self.cur, 'resources', ids[2])), STOCK)
        # 全量补跑：不漏（前两篇被填）不重（第三篇不计数）
        stats2 = self._run(batch_size=1, **self._window())
        self.assertEqual(stats2['scanned'], 3)
        self.assertEqual(stats2['updated'], 2)
        self.assertEqual(stats2['already_ok'], 1)

    def test_missing_counted_not_created_orphan_untouched(self):
        doc_id = self._seed(_feature_values(self.suffix),
                            with_resource=False)
        # 孤儿 resources 行（无 docs 对应），18 列塞哨兵值
        orphan_id = doc_id + 100000
        _insert_stock_resource(self.cur, orphan_id, self.uid)
        self.extra_res_ids.append(orphan_id)
        self.cur.execute(
            "UPDATE resources SET content='孤儿哨兵' WHERE id=%s",
            (orphan_id,))
        self.conn.commit()
        stats = self._run(start_id=doc_id - 1, end_id=orphan_id)
        self.assertEqual(stats['missing'], 1)
        self.assertEqual(stats['orphans'], 1)
        self.assertIsNone(_fetch(self.cur, 'resources', doc_id),
                          '缺行不许由本脚本新建')
        orow = _fetch(self.cur, 'resources', orphan_id)
        self.assertEqual(orow['content'], '孤儿哨兵', '孤儿行不许动')

    def test_docs_row_never_modified(self):
        doc_id = self._seed(_edge_values(self.suffix))
        before = _fetch(self.cur, 'docs', doc_id)
        self._run(**self._window())
        self.assertEqual(_fetch(self.cur, 'docs', doc_id), before)


if __name__ == '__main__':
    unittest.main()
