# -*- coding: utf-8 -*-
"""配额孤儿扫描与回收（00 §10.2 / 对账第 21 步）。

用法（backend 目录下手动跑；连接走 backend/.env 的开发库，不要在生产库上跑）：
    python scripts/quota_gc.py              # 只报告，不动任何东西
    python scripts/quota_gc.py --gc         # 回收：删 ref_count=0 且释放超 30 天的文件+行
    python scripts/quota_gc.py --fix-quota  # 按 files 表重算各用户 used_bytes
    python scripts/quota_gc.py --audit-refs # 交叉核对：ref_count>0 却无处引用的行

口径：
- 软删：release_file 把 ref_count 归零时用 os.utime 把文件 mtime 打成释放
  时间；--gc 只清 mtime 距今 >30 天的归零文件（文件 + files 行一起删）。
- 未登记的物理文件（历史遗留上传）只报告，绝不自动删。
- previews/ 是 LibreOffice 派生缓存，不计配额，扫描时跳过。
- 退出码：0=无异常；1=有需要人工处理的问题（孤儿/缺失/泄漏）或执行出错。
"""
import argparse
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn  # noqa: E402
from quota import RETENTION_DAYS, normalize_storage_path  # noqa: E402

# 派生缓存目录：不计配额，扫描时跳过
SKIP_DIRS = {'previews'}
IMG_IN_CONTENT_RE = re.compile(r'/uploads/([A-Za-z0-9_.\-/]+?\.(?:png|jpe?g|gif|webp))', re.I)


def collect_referenced_paths(cur):
    """全库收集仍被引用的文件相对路径（docs 附件/正文图片、头像/封面/
    封面历史、聊天附件、批注贴图）。"""
    refs = set()

    def _add(p):
        rel = normalize_storage_path(p)
        if rel:
            refs.add(rel)

    cur.execute("SELECT attachment FROM docs WHERE attachment IS NOT NULL AND attachment != ''")
    for r in cur.fetchall():
        _add(r['attachment'])
    cur.execute("SELECT content FROM docs WHERE content LIKE '%/uploads/%'")
    for r in cur.fetchall():
        for m in IMG_IN_CONTENT_RE.finditer(r['content'] or ''):
            _add(m.group(1))
    cur.execute("SELECT avatar FROM users WHERE avatar IS NOT NULL AND avatar != ''")
    for r in cur.fetchall():
        _add(r['avatar'])
    cur.execute("SELECT cover FROM users WHERE cover IS NOT NULL AND cover != ''")
    for r in cur.fetchall():
        _add(r['cover'])
    cur.execute("SELECT cover FROM user_covers")
    for r in cur.fetchall():
        _add(r['cover'])
    for tbl in ('messages', 'group_messages'):
        try:
            cur.execute(f"SELECT attachment FROM {tbl} WHERE kind='file' AND attachment IS NOT NULL")
        except Exception:
            continue
        for r in cur.fetchall():
            try:
                obj = json.loads(r['attachment']) if isinstance(r['attachment'], str) else r['attachment']
            except Exception:
                continue
            if isinstance(obj, dict) and obj.get('url'):
                _add(obj['url'])
    cur.execute("SELECT img_path FROM note_annotations WHERE img_path IS NOT NULL AND img_path != ''")
    for r in cur.fetchall():
        _add(r['img_path'])
    return refs


def list_physical_files(upload_root):
    """uploads/ 下全部物理文件（相对路径 → 绝对路径），跳过 previews/。"""
    out = {}
    for dirpath, dirnames, filenames in os.walk(upload_root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, upload_root).replace('\\', '/')
            out[rel] = full
    return out


def scan(cur, upload_root):
    """只读扫描，返回四类清单（均不写库、不删文件）。"""
    now = time.time()
    cutoff = now - RETENTION_DAYS * 86400
    cur.execute("SELECT id, sha256, size_bytes, owner_user_id, ref_count, "
                "storage_path FROM files ORDER BY id")
    rows = cur.fetchall()
    physical = list_physical_files(upload_root)
    gc_candidates, young_zero_ref, missing_files = [], [], []
    for r in rows:
        full = physical.get(r['storage_path'])
        if full is None:
            missing_files.append(r)
            continue
        if int(r['ref_count'] or 0) == 0:
            if os.path.getmtime(full) < cutoff:
                gc_candidates.append(r)
            else:
                young_zero_ref.append(r)
    registered = {r['storage_path'] for r in rows}
    unregistered = sorted(p for p in physical if p not in registered)
    return {
        'rows': rows,
        'gc_candidates': gc_candidates,
        'young_zero_ref': young_zero_ref,
        'missing_files': missing_files,
        'unregistered': unregistered,
        'physical': physical,
    }


def run_gc(cur, upload_root, candidates):
    """执行回收：删物理文件 + files 行。返回 (删掉的文件数, 删掉的行数)。"""
    gone_files = gone_rows = 0
    for r in candidates:
        full = os.path.join(upload_root, r['storage_path'])
        try:
            if os.path.isfile(full):
                os.remove(full)
                gone_files += 1
        except Exception as e:
            print(f"[gc] 删文件失败 {r['storage_path']}: {e}")
            continue
        cur.execute("DELETE FROM files WHERE id=%s", (r['id'],))
        gone_rows += 1
    return gone_files, gone_rows


def fix_quota(cur):
    """按 files 表重算各用户 used_bytes（owner 名下 ref_count>0 的文件字节和）。
    返回 [(user_id, 旧值, 新值)]（仅变化的行）。"""
    cur.execute("SELECT owner_user_id AS uid, COALESCE(SUM(size_bytes), 0) AS total "
                "FROM files WHERE ref_count > 0 GROUP BY owner_user_id")
    totals = {r['uid']: int(r['total']) for r in cur.fetchall()}
    changed = []
    for uid, total in totals.items():
        cur.execute("SELECT used_bytes FROM user_quota WHERE user_id=%s", (uid,))
        row = cur.fetchone()
        old = int(row['used_bytes']) if row else 0
        if row is None:
            cur.execute("INSERT INTO user_quota (user_id, used_bytes, limit_bytes) "
                        "VALUES (%s, %s, 5368709120)", (uid, total))
        elif old != total:
            cur.execute("UPDATE user_quota SET used_bytes=%s WHERE user_id=%s",
                        (total, uid))
        if old != total:
            changed.append((uid, old, total))
    return changed


def audit_refs(cur):
    """ref_count>0 但全库无处引用的 files 行（引用泄漏，须人工确认再处理）。"""
    refs = collect_referenced_paths(cur)
    cur.execute("SELECT id, storage_path, ref_count, owner_user_id, size_bytes "
                "FROM files WHERE ref_count > 0 ORDER BY id")
    return [r for r in cur.fetchall() if r['storage_path'] not in refs]


def main(argv=None):
    ap = argparse.ArgumentParser(description='配额孤儿扫描与回收（默认只报告）')
    ap.add_argument('--gc', action='store_true', help='回收 ref_count=0 且释放超 30 天的文件+行')
    ap.add_argument('--fix-quota', action='store_true', help='按 files 表重算 used_bytes')
    ap.add_argument('--audit-refs', action='store_true', help='核对 ref_count>0 却无处引用的行')
    args = ap.parse_args(argv)

    conn = get_conn()
    problems = 0
    try:
        with conn.cursor() as cur:
            cur.execute("SHOW TABLES LIKE 'files'")
            if not cur.fetchone():
                print('[拒绝] files 表不存在：先部署含建表的代码（init_db 建表）再跑。')
                return 1
            res = scan(cur, UPLOAD_FOLDER)
        print(f"files 行：{len(res['rows'])}，磁盘文件：{len(res['physical'])}（不含 previews/）")
        print(f"可回收（ref=0 且释放超 {RETENTION_DAYS} 天）：{len(res['gc_candidates'])}")
        for r in res['gc_candidates']:
            print(f"  GC {r['storage_path']}（{r['size_bytes']}B，owner={r['owner_user_id']}）")
        print(f"软删保留期内（ref=0，未满 {RETENTION_DAYS} 天）：{len(res['young_zero_ref'])}")
        print(f"有行无文件（登记了但磁盘没了）：{len(res['missing_files'])}")
        for r in res['missing_files']:
            print(f"  MISSING {r['storage_path']}（id={r['id']}，ref={r['ref_count']}）")
        print(f"有文件无行（历史遗留未登记，只报告不删）：{len(res['unregistered'])}")
        for p in res['unregistered'][:50]:
            print(f"  UNREGISTERED {p}")
        if len(res['unregistered']) > 50:
            print(f"  ... 另有 {len(res['unregistered']) - 50} 个未列出")
        problems += len(res['missing_files']) + len(res['unregistered'])

        if args.gc and res['gc_candidates']:
            with conn.cursor() as cur:
                gf, gr = run_gc(cur, UPLOAD_FOLDER, res['gc_candidates'])
            conn.commit()
            print(f"[gc] 已删文件 {gf} 个、files 行 {gr} 行")
        elif args.gc:
            print('[gc] 无可回收项')

        if args.fix_quota:
            with conn.cursor() as cur:
                changed = fix_quota(cur)
            conn.commit()
            print(f"[fix-quota] 重算完成，变化 {len(changed)} 人")
            for uid, old, new in changed:
                print(f"  user {uid}: {old} -> {new}")

        if args.audit_refs:
            with conn.cursor() as cur:
                leaked = audit_refs(cur)
            print(f"[audit-refs] ref>0 但无处引用：{len(leaked)} 行（只报告，不自动改）")
            for r in leaked:
                print(f"  LEAK {r['storage_path']}（id={r['id']}，ref={r['ref_count']}，owner={r['owner_user_id']}）")
            problems += len(leaked)
    finally:
        conn.close()
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
