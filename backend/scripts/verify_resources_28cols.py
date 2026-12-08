# -*- coding: utf-8 -*-
"""全量逐行校验第三片：逐行比对 docs 与 resources 的全部 28 列
（对账 30 步第 23 步，写重定向路线 A 第 3 片）。

背景：第一片补 18 列、第二片回填存量（生产已执行：75 行实改、二次
dry-run 待回填 0）。本片校验是给 slug/public_id 加 UNIQUE 之前的一道门：
逐行确认两表 28 列完全一致、docs 无缺行，孤儿行只报告。

28 列口径（docs 列 → resources 列，期望值与 resource_sync._sync_one
及 backfill_resources_18cols.target_values() 逐列同口径——三份实现，
靠 test_resources_verify.py 的等价性测试守漂移）：
- 原样抄：public_id / extracted_md / cover / pinned_until / attachment /
  audit_reason / user_id / folder_id / origin_id（→origin_resource_id）/
  created_at / updated_at；
- None/空回退：type / slug / content 空回 ''、format 空回 'md'、
  title 空回 '' 再截 255（与 sync 一致）、audit_status 空回 ''、
  version 空回 1；
- None 回 0/1：hide_annotations / 四计数 / price / preview_only 的 None
  回 0，downloadable 的 None 回 1；
- visibility 白名单 private/unlisted/public 之外回 private（与 sync 一致）。

逐列判据（与回填脚本同理）：downloadable=1 与 format='md' 恰是多数
真实行的真值，计数 0、type '' 亦常见——按默认值判空必漏判/误判，
故全部 28 列统一做 NULL 安全逐行比对（Python 里 None 与 '' 严格区分），
任一列不等即未对齐。

纪律：本脚本只读不写库。
- 不 UPDATE/INSERT/DELETE 任何表；docs 缺 resources 行与 resources
  孤儿行只计数报告，不建行、不删行、不碰 deleted_at；
- 孤儿行只报告、不影响退出码（沿回填口径：未来有原生 resources 行）；
- 分批按 id 升序键集推进（--batch-size 默认 200，--start-id 只处理
  id 大于此值的行，--end-id 封顶）；--dry-run 为与回填脚本同 CLI 而
  保留的空操作（本脚本从不写库，有无该旗行为一致）。

退出码：未对齐 0 且缺行 0 时为 0，否则为 1（孤儿只报告，不影响）。

用法（backend 目录下）：
    python scripts/verify_resources_28cols.py [--batch-size 200]
        [--start-id 0] [--end-id N] [--dry-run]
生产预检（部署前置，见迁移文件头）：先在生产跑本脚本确认零重复
（slug/public_id 的重复值会在未对齐里以差异列名报出），再应用迁移
20261208_resources_slug_public_id_unique.sql。生产执行由主对话把关，
本脚本本身不区分环境。
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

# (docs 列, resources 列)：全部 28 列。kind 不在其中——kind 是 resources
# 侧由 format 派生的列（resource_sync._kind_of），docs 无对应列；
# format 一致且派生是确定性函数时 kind 随之确定，等价性测试另在全行
# 快照上守 kind（见 test_resources_verify.py）。
COLS = (
    ('id', 'id'),
    ('type', 'type'),
    ('title', 'title'),
    ('slug', 'slug'),
    ('public_id', 'public_id'),
    ('content', 'content'),
    ('downloadable', 'downloadable'),
    ('price', 'price'),
    ('preview_only', 'preview_only'),
    ('format', 'format'),
    ('attachment', 'attachment'),
    ('created_at', 'created_at'),
    ('updated_at', 'updated_at'),
    ('cover', 'cover'),
    ('extracted_md', 'extracted_md'),
    ('user_id', 'user_id'),
    ('visibility', 'visibility'),
    ('likes_count', 'likes_count'),
    ('favorites_count', 'favorites_count'),
    ('comments_count', 'comments_count'),
    ('downloads_count', 'downloads_count'),
    ('pinned_until', 'pinned_until'),
    ('origin_id', 'origin_resource_id'),
    ('audit_status', 'audit_status'),
    ('audit_reason', 'audit_reason'),
    ('folder_id', 'folder_id'),
    ('version', 'version'),
    ('hide_annotations', 'hide_annotations'),
)

_VISIBILITIES = ('private', 'unlisted', 'public')


def _nn(value, default):
    return default if value is None else value


def expected_values(drow):
    """docs 行 → resources 28 列的期望值。与 resource_sync._sync_one
    的归一化逐列对应（改一处必须同步另两处，等价性测试守着）。"""
    visibility = drow.get('visibility')
    if visibility not in _VISIBILITIES:
        visibility = 'private'
    return {
        'id': drow.get('id'),
        'type': drow.get('type') or '',
        'title': (drow.get('title') or '')[:255],
        'slug': drow.get('slug') or '',
        'public_id': drow.get('public_id'),
        'content': drow.get('content') or '',
        'downloadable': _nn(drow.get('downloadable'), 1),
        'price': _nn(drow.get('price'), 0),
        'preview_only': _nn(drow.get('preview_only'), 0),
        'format': drow.get('format') or 'md',
        'attachment': drow.get('attachment'),
        'created_at': drow.get('created_at'),
        'updated_at': drow.get('updated_at'),
        'cover': drow.get('cover'),
        'extracted_md': drow.get('extracted_md'),
        'user_id': drow.get('user_id'),
        'visibility': visibility,
        'likes_count': _nn(drow.get('likes_count'), 0),
        'favorites_count': _nn(drow.get('favorites_count'), 0),
        'comments_count': _nn(drow.get('comments_count'), 0),
        'downloads_count': _nn(drow.get('downloads_count'), 0),
        'pinned_until': drow.get('pinned_until'),
        'origin_id': drow.get('origin_id'),
        'audit_status': drow.get('audit_status') or '',
        'audit_reason': drow.get('audit_reason'),
        'folder_id': drow.get('folder_id'),
        'version': drow.get('version') or 1,
        'hide_annotations': _nn(drow.get('hide_annotations'), 0),
    }


def _scan_sql():
    dcols = ', '.join('d.%s AS d_%s' % (c, c) for c, _ in COLS)
    rcols = ', '.join('r.%s AS r_%s' % (r, r) for _, r in COLS)
    return (
        "SELECT d.id AS rid, %s, %s FROM docs d "
        "JOIN resources r ON r.id = d.id "
        "WHERE d.id > %%s AND (%%s IS NULL OR d.id <= %%s) "
        "ORDER BY d.id LIMIT %%s" % (dcols, rcols))


def _check_columns(cur):
    cur.execute(
        "SELECT COLUMN_NAME FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='resources'")
    have = {r['COLUMN_NAME'] for r in cur.fetchall()}
    need = {r for _, r in COLS}
    missing = sorted(need - have)
    if missing:
        raise RuntimeError(
            'resources 缺列 %r：先应用迁移 '
            '20261208_resources_full_columns.sql 再校验' % (missing,))


def run_verify(conn, batch_size=200, start_id=0, end_id=None, log=print):
    """执行校验，返回统计 dict。本函数只读不写：不发任何 UPDATE/INSERT/
    DELETE，不提交也不回滚（调用方自行管理连接）。"""
    stats = {
        'scanned': 0, 'aligned': 0, 'misaligned': 0, 'missing': 0,
        'orphans': 0, 'batches': 0, 'last_id': start_id,
        'misaligned_rows': [],
    }
    with conn.cursor() as cur:
        _check_columns(cur)
        cur.execute(
            "SELECT COUNT(*) AS c FROM docs d "
            "LEFT JOIN resources r ON r.id = d.id "
            "WHERE r.id IS NULL AND d.id > %s "
            "AND (%s IS NULL OR d.id <= %s)", (start_id, end_id, end_id))
        stats['missing'] = cur.fetchone()['c']
        cur.execute(
            "SELECT COUNT(*) AS c FROM resources r "
            "LEFT JOIN docs d ON d.id = r.id "
            "WHERE d.id IS NULL AND r.id > %s "
            "AND (%s IS NULL OR r.id <= %s)", (start_id, end_id, end_id))
        stats['orphans'] = cur.fetchone()['c']
    log('[verify28] 窗口 id>(%s) .. <=(%s)：docs 缺 resources 行 %s，'
        'resources 孤儿行 %s（均只报告不处理）'
        % (start_id, end_id, stats['missing'], stats['orphans']))

    scan_sql = _scan_sql()
    last = start_id
    while True:
        with conn.cursor() as cur:
            cur.execute(scan_sql, (last, end_id, end_id, batch_size))
            rows = cur.fetchall()
        if not rows:
            break
        stats['batches'] += 1
        for row in rows:
            dvals = {c: row['d_' + c] for c, _ in COLS}
            expected = expected_values(dvals)
            diff = [c for c, r in COLS
                    if row['r_' + r] != expected[c]]
            if diff:
                stats['misaligned'] += 1
                stats['misaligned_rows'].append(
                    {'id': row['rid'], 'diff': diff})
                log('[verify28] id=%s 未对齐，差异列：%s'
                    % (row['rid'], ', '.join(diff)))
            else:
                stats['aligned'] += 1
        stats['scanned'] += len(rows)
        last = rows[-1]['rid']
        stats['last_id'] = last
        log('[verify28] 批次 %s：id ..%s 本批扫描 %s；累计扫描 %s '
            '已对齐 %s 未对齐 %s；续跑点 --start-id %s'
            % (stats['batches'], last, len(rows), stats['scanned'],
               stats['aligned'], stats['misaligned'], last))
    log('[verify28] 完成：扫描 %s，已对齐 %s，未对齐 %s，缺行 %s，'
        '孤儿 %s，last_id=%s'
        % (stats['scanned'], stats['aligned'], stats['misaligned'],
           stats['missing'], stats['orphans'], stats['last_id']))
    return stats


def main():
    parser = argparse.ArgumentParser(
        description='逐行校验 docs 与 resources 的全部 28 列（只读不写库）')
    parser.add_argument('--batch-size', type=int, default=200)
    parser.add_argument('--start-id', type=int, default=0,
                        help='只处理 id 大于此值的行（断点续跑）')
    parser.add_argument('--end-id', type=int, default=None,
                        help='只处理 id 小于等于此值的行（默认不限）')
    parser.add_argument('--dry-run', action='store_true',
                        help='空操作：本脚本从不写库，保留该旗只为与回填脚本同 CLI')
    args = parser.parse_args()

    from db import get_conn
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES LIKE 'resources'")
            if not cur.fetchone():
                print('[拒绝] resources 表不存在：先部署含建表的代码'
                      '（init_db 建表）再校验。')
                return 1
        stats = run_verify(conn, batch_size=args.batch_size,
                           start_id=args.start_id, end_id=args.end_id)
        if stats['misaligned'] == 0 and stats['missing'] == 0:
            print('[通过] 全部 %s 行 28 列对齐，缺行 0（孤儿 %s 行只报告）'
                  % (stats['scanned'], stats['orphans']))
            return 0
        print('[未通过] 未对齐 %s 行，缺行 %s 行：先修漂移/补缺行，'
              '再跑 UNIQUE 迁移。' % (stats['misaligned'], stats['missing']))
        return 1
    except Exception:
        import traceback
        traceback.print_exc()
        print('[失败] 校验中途异常。')
        return 1
    finally:
        conn.close()


if __name__ == '__main__':
    sys.exit(main())
