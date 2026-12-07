# -*- coding: utf-8 -*-
"""存量回填第二片：把 docs 的 18 列回填进已有 resources 行
（对账 30 步第 23 步，写重定向路线 A 第 2 片）。

背景：第一片（迁移 20261208_resources_full_columns.sql）给 resources 补齐
18 列、双写（resource_sync.sync_doc）也带上新列——但那只对新写/被改的文档
生效；存量行的新列仍是加列时的空/默认值。本脚本把存量逐行对齐到
「sync_doc 今天会写出的状态」。

关联键：resources.id == docs.id（resource_sync 映射约定）。

目标值口径（与 resource_sync._sync_one 逐列一致，测试里有等价性用例守漂移）：
- 原样抄：public_id / extracted_md / cover / pinned_until / attachment /
  audit_reason（docs 为 NULL 就抄 NULL）；
- None/空回退：type / slug / content 用 docs 值或 ''；format 用 docs 值
  或 'md'；hide_annotations / 四计数 / price / preview_only 为 None 时
  回 0；downloadable 为 None 时回 1。

逐列「未回填」判据（为什么只能逐行比对，不能按默认值判空）：
加列后存量行的初值是：可空列（public_id / extracted_md / cover /
pinned_until / attachment / audit_reason）= NULL；NOT NULL 无显式默认的
type / slug / content = ''；hide_annotations / 四计数 / price /
preview_only = 0；downloadable = 1；format = 'md'。
其中 downloadable=1 与 format='md' 恰是绝大多数真实行的真值，计数 0、
price 0、type '' 也都是常见真值——按「等于默认值 = 未回填」判会大面积
漏判/误判。故本脚本对每一行都算出目标值，与 resources 现值做 NULL 安全
比对（None 与 '' 严格区分），任一列不等才算未回填、才发 UPDATE。
已对齐的行不发 UPDATE，所以重跑天然幂等（第二次 updated=0）。

纪律：
- 只 UPDATE resources 的这 18 列；绝不写 docs、绝不新建 resources 行、
  不碰 deleted_at 等其余列。docs 有行而 resources 无行（缺行）只计数
  报告——建行走 scripts/backfill_resources.py / sync_doc，不在本片；
  resources 孤儿行（无 docs 对应）只计数、绝不动（未来有原生行）。
- 无主文档（user_id 为空）：sync_doc 会跳过它们（resources.user_id
  NOT NULL 建不了行）；本脚本不建行，已有 resources 行照样按 docs 对齐。
- 分批按 id 升序键集推进，每批一提交；每批打印进度与续跑点
  （--start-id N 表示只处理 id > N 的行，N 取上次日志的 last_id）。
- --dry-run 只扫描比对、报告将改行数，不落库。
- 连接走 backend/.env（config.py）：跑前务必确认指向哪个库、备份在手。
  生产执行由主对话另行把关，本脚本本身不区分环境。

用法（backend 目录下）：
    python scripts/backfill_resources_18cols.py [--batch-size 200]
        [--start-id 0] [--end-id N] [--dry-run]
退出码：跑完且无异常为 0；前置不满足/中途失败为 1（按日志续跑点重跑）。
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

COLS = (
    'type', 'slug', 'public_id', 'content', 'extracted_md', 'cover',
    'hide_annotations', 'likes_count', 'favorites_count', 'comments_count',
    'downloads_count', 'pinned_until', 'downloadable', 'price',
    'preview_only', 'format', 'attachment', 'audit_reason',
)

_UPDATE_SQL = (
    "UPDATE resources SET "
    + ', '.join('%s=%%s' % c for c in COLS)
    + " WHERE id=%s"
)


def _nn(value, default):
    return default if value is None else value


def target_values(drow):
    """docs 行 → resources 18 列的目标值。与 resource_sync._sync_one 的
    归一化逐列对应（改一处必须同步另一处，等价性测试守着）。"""
    return {
        'type': drow.get('type') or '',
        'slug': drow.get('slug') or '',
        'public_id': drow.get('public_id'),
        'content': drow.get('content') or '',
        'extracted_md': drow.get('extracted_md'),
        'cover': drow.get('cover'),
        'hide_annotations': _nn(drow.get('hide_annotations'), 0),
        'likes_count': _nn(drow.get('likes_count'), 0),
        'favorites_count': _nn(drow.get('favorites_count'), 0),
        'comments_count': _nn(drow.get('comments_count'), 0),
        'downloads_count': _nn(drow.get('downloads_count'), 0),
        'pinned_until': drow.get('pinned_until'),
        'downloadable': _nn(drow.get('downloadable'), 1),
        'price': _nn(drow.get('price'), 0),
        'preview_only': _nn(drow.get('preview_only'), 0),
        'format': drow.get('format') or 'md',
        'attachment': drow.get('attachment'),
        'audit_reason': drow.get('audit_reason'),
    }


def _scan_sql():
    dcols = ', '.join('d.%s AS d_%s' % (c, c) for c in COLS)
    rcols = ', '.join('r.%s AS r_%s' % (c, c) for c in COLS)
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
    missing = [c for c in COLS if c not in have]
    if missing:
        raise RuntimeError(
            'resources 缺列 %r：先应用迁移 '
            '20261208_resources_full_columns.sql 再回填' % (missing,))


def run_backfill(conn, batch_size=200, dry_run=False, start_id=0,
                 end_id=None, log=print):
    """执行回填，返回统计 dict。失败抛异常（已提交批次不回滚，按
    stats/日志里的 last_id 用 start_id 续跑）。"""
    stats = {
        'scanned': 0, 'updated': 0, 'need_update': 0, 'already_ok': 0,
        'missing': 0, 'orphans': 0, 'batches': 0,
        'last_id': start_id, 'dry_run': dry_run,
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
    log('[backfill18] 窗口 id>(%s) .. <=(%s)：docs 缺 resources 行 %s，'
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
        updates = []
        for row in rows:
            dvals = {c: row['d_' + c] for c in COLS}
            target = target_values(dvals)
            if any(row['r_' + c] != target[c] for c in COLS):
                updates.append(
                    tuple(target[c] for c in COLS) + (row['rid'],))
            else:
                stats['already_ok'] += 1
        stats['scanned'] += len(rows)
        stats['need_update'] += len(updates)
        last = rows[-1]['rid']
        stats['last_id'] = last
        if updates and not dry_run:
            with conn.cursor() as cur:
                cur.executemany(_UPDATE_SQL, updates)
            conn.commit()
            stats['updated'] += len(updates)
        log('[backfill18] 批次 %s：id ..%s 本批扫描 %s 回填 %s；'
            '累计扫描 %s 回填 %s 已对齐 %s；续跑点 --start-id %s'
            % (stats['batches'], last, len(rows),
               0 if dry_run else len(updates), stats['scanned'],
               stats['updated'], stats['already_ok'], last))
    if dry_run:
        conn.rollback()
    log('[backfill18] 完成%s：扫描 %s，回填 %s（待回填 %s），已对齐 %s，'
        '缺行 %s，孤儿 %s，last_id=%s'
        % ('（dry-run，未落库）' if dry_run else '', stats['scanned'],
           stats['updated'], stats['need_update'], stats['already_ok'],
           stats['missing'], stats['orphans'], stats['last_id']))
    return stats


def main():
    parser = argparse.ArgumentParser(
        description='把 docs 的 18 列回填进已有 resources 行（只更新不建行）')
    parser.add_argument('--batch-size', type=int, default=200)
    parser.add_argument('--start-id', type=int, default=0,
                        help='只处理 id 大于此值的行（断点续跑）')
    parser.add_argument('--end-id', type=int, default=None,
                        help='只处理 id 小于等于此值的行（默认不限）')
    parser.add_argument('--dry-run', action='store_true',
                        help='只报告将回填的行数，不落库')
    args = parser.parse_args()

    from db import get_conn
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES LIKE 'resources'")
            if not cur.fetchone():
                print('[拒绝] resources 表不存在：先部署含建表的代码'
                      '（init_db 建表）再回填。')
                return 1
        run_backfill(conn, batch_size=args.batch_size,
                     dry_run=args.dry_run, start_id=args.start_id,
                     end_id=args.end_id)
        return 0
    except Exception:
        import traceback
        traceback.print_exc()
        print('[失败] 已提交批次不回滚；按上方日志的续跑点 '
              '--start-id 重跑即可（幂等）。')
        return 1
    finally:
        conn.close()


if __name__ == '__main__':
    sys.exit(main())
