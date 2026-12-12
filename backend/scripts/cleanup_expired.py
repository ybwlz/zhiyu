# -*- coding: utf-8 -*-
"""过期数据定期清理（2026-12-12 半成品收口：清理调度）。

此前只有配额孤儿回收挂了每周定时（quota_gc.py --gc，周日 04:00），
下面三类只靠用户访问时懒清理，用户不来就永远不清：
- 回收站过期笔记（进回收站超 30 天）：此前只在该用户打开回收站时真删；
- MCP 待确认记录：pending 超 7 天视为放弃，删；
- AI 工具挂起确认：pending 超 1 天删（正常 TTL 10 分钟，读到才清）。

用法（backend 目录下）：
    python scripts/cleanup_expired.py           # 只报告，不动任何东西
    python scripts/cleanup_expired.py --apply   # 真清

生产调度（部署后挂 crontab，与 quota_gc 错开）：
    10 4 * * * cd /www/wwwroot/zhiyu/app/backend && venv/bin/python \
        scripts/cleanup_expired.py --apply >> /root/backups/cleanup_expired.log 2>&1

纪律：回收站真删走 recycle_bin.purge_doc 同一口径（级联 + 两表真删），
文件引用释放走 quota.release_file（物理文件再由 quota_gc 30 天回收）；
单篇失败只记日志、不连累其余。退出码 0=跑完，1=有失败项。
"""
import argparse
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from db import get_conn  # noqa: E402
import recycle_bin  # noqa: E402

MCP_CONFIRM_DAYS = 7
AI_CONFIRM_DAYS = 1


def scan(cur, now=None):
    """只读扫描三类过期项，返回清单（不写库）。"""
    now = now or datetime.now()
    cutoff = now - timedelta(days=recycle_bin.RETENTION_DAYS)
    ids = set()
    for tbl in ('docs', 'resources'):
        cur.execute(
            f"SELECT id FROM {tbl} WHERE trashed_at IS NOT NULL "
            f"AND trashed_at < %s", (cutoff,))
        ids.update(r['id'] for r in cur.fetchall())
    cur.execute("SHOW TABLES LIKE 'mcp_confirmations'")
    mcp_old = 0
    if cur.fetchone():
        cur.execute(
            "SELECT COUNT(*) AS c FROM mcp_confirmations "
            "WHERE status='pending' AND created_at < %s",
            (now - timedelta(days=MCP_CONFIRM_DAYS),))
        mcp_old = cur.fetchone()['c']
    cur.execute("SHOW TABLES LIKE 'ai_tool_confirmations'")
    ai_old = 0
    if cur.fetchone():
        cur.execute(
            "SELECT COUNT(*) AS c FROM ai_tool_confirmations "
            "WHERE status='pending' AND created_at < %s",
            (now - timedelta(days=AI_CONFIRM_DAYS),))
        ai_old = cur.fetchone()['c']
    return {'recycle_ids': sorted(ids), 'mcp_confirmations': mcp_old,
            'ai_confirmations': ai_old}


def apply_cleanup(conn, now=None):
    """真清：返回 (真删笔记数, 删确认记录数, 失败数)。"""
    now = now or datetime.now()
    found = scan(conn.cursor(), now=now)
    purged = failed = 0
    doomed_files = []
    for doc_id in found['recycle_ids']:
        try:
            with conn.cursor() as cur:
                doomed_files += recycle_bin.purge_doc(cur, doc_id)
            conn.commit()
            purged += 1
        except Exception as e:
            conn.rollback()
            failed += 1
            print(f'[cleanup] 回收站真删失败 doc_id={doc_id}: {e}')
    deleted = 0
    with conn.cursor() as cur:
        cur.execute(
            "DELETE FROM mcp_confirmations WHERE status='pending' "
            "AND created_at < %s",
            (now - timedelta(days=MCP_CONFIRM_DAYS),))
        deleted += cur.rowcount
        cur.execute(
            "DELETE FROM ai_tool_confirmations WHERE status='pending' "
            "AND created_at < %s",
            (now - timedelta(days=AI_CONFIRM_DAYS),))
        deleted += cur.rowcount
    conn.commit()
    if doomed_files:
        recycle_bin.release_files(doomed_files)
    return purged, deleted, failed


def main(argv=None):
    ap = argparse.ArgumentParser(description='过期数据清理（默认只报告）')
    ap.add_argument('--apply', action='store_true', help='真清（默认只报告）')
    args = ap.parse_args(argv)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            found = scan(cur)
        print(f"回收站过期笔记：{len(found['recycle_ids'])} 篇"
              f"（超 {recycle_bin.RETENTION_DAYS} 天）")
        print(f"MCP 待确认过期：{found['mcp_confirmations']} 条"
              f"（pending 超 {MCP_CONFIRM_DAYS} 天）")
        print(f"AI 挂起确认过期：{found['ai_confirmations']} 条"
              f"（pending 超 {AI_CONFIRM_DAYS} 天）")
        if not args.apply:
            print('只报告模式：加 --apply 才真清')
            return 0
        purged, deleted, failed = apply_cleanup(conn)
        print(f'[cleanup] 已真删笔记 {purged} 篇、确认记录 {deleted} 条，'
              f'失败 {failed} 项')
        return 1 if failed else 0
    finally:
        conn.close()


if __name__ == '__main__':
    sys.exit(main())
