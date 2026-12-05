# -*- coding: utf-8 -*-
"""存量回填：把现有 docs 全部同步进 resources（00 §3.6 迁移第 1-2 步之间）。

幂等可重跑：逐篇走 resource_sync.sync_doc 的 upsert（resources.id=docs.id），
已同步的行刷新为 docs 当前状态，不产生重复行。只处理 docs 中现存的行；
resources 里 docs 已不存在的存活行（孤儿）只报告、不自动软删——未来 resources
会有原生行（kind='file' 等），自动清理会误删，处置须人工确认。

前置：resources 表须已存在（部署含建表的代码、init_db 跑过之后再跑本脚本）。
连接走 backend/.env（config.py），在服务器上即生产库；跑前先确认备份在手。

用法（backend 目录下）：
    python scripts/backfill_resources.py
退出码：全部成功且核对一致为 0；有双写失败或核对不一致为 1。
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from db import get_conn
from resource_sync import sync_doc

BATCH = 200


def main():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES LIKE 'resources'")
            if not cur.fetchone():
                print('[拒绝] resources 表不存在：先部署含建表的代码（init_db 建表）再回填。')
                return 1
            cur.execute("SELECT id FROM docs ORDER BY id")
            doc_ids = [r['id'] for r in cur.fetchall()]
        print(f'docs 现存 {len(doc_ids)} 篇，开始回填 resources ...')
        ok = fail = 0
        with conn.cursor() as cur:
            for i, doc_id in enumerate(doc_ids, 1):
                if sync_doc(cur, doc_id):
                    ok += 1
                else:
                    fail += 1
                if i % BATCH == 0:
                    conn.commit()
                    print(f'  已处理 {i}/{len(doc_ids)}')
        conn.commit()
        print(f'回填完成：成功 {ok}，失败 {fail}')

        # ── 核对 ──
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM docs")
            docs_total = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) AS c FROM resources WHERE deleted_at IS NULL")
            res_alive = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) AS c FROM resources WHERE deleted_at IS NOT NULL")
            res_deleted = cur.fetchone()['c']
            cur.execute("""SELECT COUNT(*) AS c FROM docs d
                           LEFT JOIN resources r ON r.id=d.id AND r.deleted_at IS NULL
                           WHERE r.id IS NULL""")
            missing = cur.fetchone()['c']
            cur.execute("""SELECT COUNT(*) AS c FROM resources r
                           LEFT JOIN docs d ON d.id=r.id
                           WHERE r.deleted_at IS NULL AND d.id IS NULL""")
            orphans = cur.fetchone()['c']
            # 关键字段一致性：映射键/owner/标题/可见性/文件夹/版本/来源/时间戳
            cur.execute("""SELECT COUNT(*) AS c FROM docs d
                           JOIN resources r ON r.id=d.id AND r.deleted_at IS NULL
                           WHERE r.user_id<>d.user_id OR r.title<>d.title
                              OR r.visibility<>d.visibility
                              OR NOT (r.folder_id<=>d.folder_id)
                              OR r.version<>d.version
                              OR NOT (r.origin_resource_id<=>d.origin_id)
                              OR NOT (r.created_at<=>d.created_at)
                              OR NOT (r.updated_at<=>d.updated_at)""")
            mismatch = cur.fetchone()['c']
            cur.execute("""SELECT r.kind, COUNT(*) AS c FROM resources r
                           WHERE r.deleted_at IS NULL GROUP BY r.kind""")
            kinds = {r['kind']: r['c'] for r in cur.fetchall()}
            cur.execute("SELECT format, COUNT(*) AS c FROM docs GROUP BY format")
            formats = {r['format']: r['c'] for r in cur.fetchall()}
        print(f'核对：docs={docs_total} resources存活={res_alive} resources软删={res_deleted}')
        print(f'      docs缺resources行={missing} resources孤儿存活行={orphans} 关键字段不一致={mismatch}')
        print(f'      docs.format 分布={formats} resources.kind 分布={kinds}')
        good = (fail == 0 and missing == 0 and mismatch == 0 and res_alive == docs_total)
        print('核对结果：' + ('一致 ✓' if good else '不一致 ✗（见上，孤儿行需人工确认处置）'))
        return 0 if good else 1
    finally:
        conn.close()


if __name__ == '__main__':
    sys.exit(main())
