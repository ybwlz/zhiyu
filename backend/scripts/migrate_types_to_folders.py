# -*- coding: utf-8 -*-
"""一次性迁移：按 docs.type 的不同值建同名顶层文件夹，把笔记的 folder_id 指过去。

只在本地测试库跑（config.py 读 backend/.env；脚本会校验 DB_HOST 必须是本机，
防止误连生产）。幂等：已存在同名顶层文件夹则复用；已有 folder_id 的笔记不动；
type 列保留不删。

用法（在仓库根目录）：
    python backend/scripts/migrate_types_to_folders.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from config import DB_HOST
from db import get_conn


def main():
    if DB_HOST not in ('localhost', '127.0.0.1'):
        print(f'[拒绝] DB_HOST={DB_HOST} 不是本机，禁止运行本迁移（只允许本地测试库）。')
        sys.exit(1)
    conn = get_conn()
    folders_created = 0
    folders_reused = 0
    docs_moved = 0
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id, type, COUNT(*) AS c FROM docs "
                        "WHERE user_id IS NOT NULL AND type IS NOT NULL AND type <> '' "
                        "GROUP BY user_id, type ORDER BY user_id, type")
            groups = cur.fetchall()
            for g in groups:
                uid, type_name, count = g['user_id'], g['type'], g['c']
                # 复用已有的同名顶层文件夹（排序规则不区分大小写，同名即复用）
                cur.execute("SELECT id FROM folders WHERE user_id=%s AND parent_id IS NULL AND name=%s",
                            (uid, type_name))
                row = cur.fetchone()
                if row:
                    fid = row['id']
                    folders_reused += 1
                else:
                    cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS m FROM folders "
                                "WHERE user_id=%s AND parent_id IS NULL", (uid,))
                    sort_order = cur.fetchone()['m'] + 1
                    cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) "
                                "VALUES (%s, NULL, %s, %s)", (uid, type_name, sort_order))
                    fid = cur.lastrowid
                    folders_created += 1
                cur.execute("UPDATE docs SET folder_id=%s WHERE user_id=%s AND type=%s AND folder_id IS NULL",
                            (fid, uid, type_name))
                docs_moved += cur.rowcount
                print(f"user {uid} / type {type_name!r}: folder_id={fid}，{count} 篇笔记，"
                      f"本次移入 {cur.rowcount} 篇")
        conn.commit()
    finally:
        conn.close()
    print(f"\n完成：新建文件夹 {folders_created} 个，复用 {folders_reused} 个，移入笔记 {docs_moved} 篇。")


if __name__ == '__main__':
    main()
