# -*- coding: utf-8 -*-
"""配额孤儿扫描与回收（00 §10.2 / 对账第 21 步；2026-12-27 核真补齐）。

用法（backend 目录下；生产由 crontab 每周日 04:00 跑 --gc）：
    python scripts/quota_gc.py              # 干跑：只列清单，不动任何东西
    python scripts/quota_gc.py --gc         # 回收（见下口径）
    python scripts/quota_gc.py --fix-quota  # 按 files 表重算各用户 used_bytes
    python scripts/quota_gc.py --audit-refs # 交叉核对：ref_count>0 却无处引用的行

口径（绝不删被引用文件）：
- 已登记 ref=0：release_file 归零时把 mtime 打成释放时间；mtime 超
  宽限期（RETENTION_DAYS）且全库无引用才删文件+行。ref=0 但仍被引用
  （引用计数算错）只报告、绝不删。
- 未登记物理文件（配额接线前的历史头像/封面等）：被引用/年轻的保留；
  无引用且 mtime 超宽限期的先标记（uploads/.quota_gc_marks.json 记
  首次发现时间），标记满宽限期后仍无引用才删——宽限从「发现成孤儿」
  起算，不拿上传时间冒充（换头像/删用户后旧文件 mtime 可能是几年前）。
- 泄漏行 ref>0 但全库无引用（旧删用户没释放头像/封面、正文图片删笔记
  不释放等）：同未登记口径，标记满宽限期后删文件+行，并把 owner 的
  used_bytes 扣回。
- previews/（派生缓存）、presets/（系统预设背景）、custom_pets/
  （宠物包自有生命周期）不扫不删。
- 干跑（无 --gc）不写标记、不删任何东西，只列四类清单。
- 退出码：0=无异常；1=有行无文件/ref=0 仍被引用等需人工关注项或出错。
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
from quota import RETENTION_DAYS, adjust_used_bytes, normalize_storage_path  # noqa: E402

# 不计配额、自有生命周期的目录：扫描时跳过，绝不删
SKIP_DIRS = {'previews', 'presets', 'custom_pets'}
MARKS_NAME = '.quota_gc_marks.json'
ANY_IN_CONTENT_RE = re.compile(r'/uploads/([A-Za-z0-9_.\-/]+)', re.I)

# 直接存 /uploads 路径的列（表, 列, 附加条件）：引用盘点须与上传入口对齐，
# 漏一处就会把活文件误判成孤儿——新增存文件路径的列时同步加到这里。
_PATH_COLUMNS = (
    ('docs', 'attachment', ''),
    ('docs', 'cover', ''),
    ('resources', 'attachment', ''),
    ('resources', 'cover', ''),
    ('doc_drafts', 'cover', ''),
    ('note_drafts', 'cover', ''),
    ('users', 'avatar', ''),
    ('users', 'cover', ''),
    ('user_covers', 'cover', ''),
    ('user_avatars', 'value', "kind='url'"),
    ('note_series', 'cover', ''),
    ('chat_groups', 'avatar', ''),
    ('mall_goods', 'image', ''),
    ('note_annotations', 'img_path', ''),
)
# 正文类文本里内嵌 /uploads/... 的列
_CONTENT_COLUMNS = (
    ('docs', 'content'),
    ('resources', 'content'),
    ('doc_drafts', 'content'),
    ('note_drafts', 'content'),
    ('doc_versions', 'content'),
    ('messages', 'content'),
    ('group_messages', 'content'),
)


def collect_referenced_paths(cur):
    """全库收集仍被引用的文件相对路径。表/列不存在（旧库）时跳过该项。"""
    refs = set()

    def _add(p):
        rel = normalize_storage_path(p)
        if rel:
            refs.add(rel.split('?')[0])

    for tbl, col, cond in _PATH_COLUMNS:
        where = f"{col} IS NOT NULL AND {col} != ''"
        if cond:
            where += f" AND {cond}"
        try:
            cur.execute(f"SELECT {col} AS v FROM {tbl} WHERE {where}")
        except Exception:
            continue
        for r in cur.fetchall():
            _add(r['v'])
    for tbl, col in _CONTENT_COLUMNS:
        try:
            cur.execute(f"SELECT {col} AS v FROM {tbl} WHERE {col} LIKE '%/uploads/%'")
        except Exception:
            continue
        for r in cur.fetchall():
            for m in ANY_IN_CONTENT_RE.finditer(r['v'] or ''):
                _add(m.group(1).rstrip(').,;'))
    try:
        cur.execute("SELECT f.storage_path AS v FROM resources r "
                    "JOIN files f ON f.id = r.cover_file_id "
                    "WHERE r.cover_file_id IS NOT NULL")
        for r in cur.fetchall():
            _add(r['v'])
    except Exception:
        pass
    for tbl in ('messages', 'group_messages'):
        try:
            cur.execute(f"SELECT attachment FROM {tbl} "
                        "WHERE attachment IS NOT NULL AND attachment != ''")
        except Exception:
            continue
        for r in cur.fetchall():
            att = r['attachment']
            try:
                obj = json.loads(att) if isinstance(att, str) else att
            except Exception:
                obj = None
            if isinstance(obj, dict) and obj.get('url'):
                _add(obj['url'])
            elif isinstance(att, str):
                _add(att)
    return refs


def list_physical_files(upload_root):
    """uploads/ 下全部物理文件（相对路径 → 绝对路径），跳过 SKIP_DIRS。"""
    out = {}
    for dirpath, dirnames, filenames in os.walk(upload_root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            if fn == MARKS_NAME:
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, upload_root).replace('\\', '/')
            out[rel] = full
    return out


def load_marks(upload_root):
    try:
        with open(os.path.join(upload_root, MARKS_NAME)) as f:
            marks = json.load(f)
        return marks if isinstance(marks, dict) else {}
    except Exception:
        return {}


def save_marks(upload_root, marks):
    tmp = os.path.join(upload_root, MARKS_NAME + '.tmp')
    with open(tmp, 'w') as f:
        json.dump(marks, f)
    os.replace(tmp, os.path.join(upload_root, MARKS_NAME))


def scan(cur, upload_root, now=None, marks=None):
    """只读扫描，返回分类清单（不写库、不删文件、不写标记）。"""
    now = time.time() if now is None else now
    cutoff = now - RETENTION_DAYS * 86400
    if marks is None:
        marks = load_marks(upload_root)
    cur.execute("SELECT id, sha256, size_bytes, owner_user_id, ref_count, "
                "storage_path FROM files ORDER BY id")
    rows = cur.fetchall()
    physical = list_physical_files(upload_root)
    referenced = collect_referenced_paths(cur)

    gc_candidates, protected_zero_ref, young_zero_ref = [], [], []
    leak_pending, leak_deletable, missing_files = [], [], []
    for r in rows:
        rel = r['storage_path']
        full = physical.get(rel)
        if full is None:
            missing_files.append(r)
            continue
        ref = int(r['ref_count'] or 0)
        if ref == 0:
            if rel in referenced:
                protected_zero_ref.append(r)
            elif os.path.getmtime(full) < cutoff:
                gc_candidates.append(r)
            else:
                young_zero_ref.append(r)
        elif rel not in referenced:
            seen = marks.get(rel)
            if seen is not None and float(seen) < cutoff:
                leak_deletable.append(r)
            else:
                leak_pending.append(r)
    registered = {r['storage_path'] for r in rows}
    unregistered = sorted(p for p in physical if p not in registered)
    unreg_referenced, unreg_pending, unreg_deletable, unreg_young = [], [], [], []
    for rel in unregistered:
        if rel in referenced:
            unreg_referenced.append(rel)
        elif os.path.getmtime(physical[rel]) >= cutoff:
            unreg_young.append(rel)
        else:
            seen = marks.get(rel)
            if seen is not None and float(seen) < cutoff:
                unreg_deletable.append(rel)
            else:
                unreg_pending.append(rel)
    return {
        'rows': rows,
        'gc_candidates': gc_candidates,
        'protected_zero_ref': protected_zero_ref,
        'young_zero_ref': young_zero_ref,
        'missing_files': missing_files,
        'unregistered': unregistered,
        'unregistered_referenced': unreg_referenced,
        'unregistered_pending': unreg_pending,
        'unregistered_deletable': unreg_deletable,
        'unregistered_young': unreg_young,
        'leak_pending': leak_pending,
        'leak_deletable': leak_deletable,
        'referenced': referenced,
        'physical': physical,
        'marks': marks,
        'now': now,
    }


def _remove_file(upload_root, rel):
    full = os.path.join(upload_root, rel)
    try:
        if os.path.isfile(full):
            os.remove(full)
            return True
    except Exception as e:
        print(f"[gc] 删文件失败 {rel}: {e}")
    return False


def run_gc(cur, upload_root, candidates):
    """兼容旧调用：删给定的 ref=0 候选文件+行。返回 (删文件数, 删行数)。"""
    gone_files = gone_rows = 0
    for r in candidates:
        if _remove_file(upload_root, r['storage_path']):
            gone_files += 1
        cur.execute("DELETE FROM files WHERE id=%s", (r['id'],))
        gone_rows += 1
    return gone_files, gone_rows


def apply_gc(cur, upload_root, res):
    """执行回收：删可删三类、给待标记的打标记、清失效标记。调用方 commit。"""
    now = res.get('now') or time.time()
    referenced = res['referenced']
    marks = dict(res.get('marks') or {})
    out = {'deleted_registered': 0, 'deleted_unregistered': 0,
           'deleted_leak': 0, 'marked': 0, 'skipped_referenced': 0}

    for r in res['gc_candidates']:
        if r['storage_path'] in referenced:
            out['skipped_referenced'] += 1
            continue
        _remove_file(upload_root, r['storage_path'])
        cur.execute("DELETE FROM files WHERE id=%s", (r['id'],))
        marks.pop(r['storage_path'], None)
        out['deleted_registered'] += 1

    for rel in res['unregistered_deletable']:
        if rel in referenced:
            out['skipped_referenced'] += 1
            marks.pop(rel, None)
            continue
        if _remove_file(upload_root, rel):
            out['deleted_unregistered'] += 1
        marks.pop(rel, None)

    for r in res['leak_deletable']:
        rel = r['storage_path']
        if rel in referenced:
            out['skipped_referenced'] += 1
            marks.pop(rel, None)
            continue
        _remove_file(upload_root, rel)
        cur.execute("DELETE FROM files WHERE id=%s", (r['id'],))
        owner = int(r['owner_user_id'] or 0)
        if owner > 0:
            adjust_used_bytes(cur, owner, -int(r['size_bytes'] or 0))
        marks.pop(rel, None)
        out['deleted_leak'] += 1

    pending = list(res['unregistered_pending']) + \
        [r['storage_path'] for r in res['leak_pending']]
    for rel in pending:
        if rel not in marks:
            marks[rel] = now
            out['marked'] += 1
    for rel in list(marks):
        if rel in referenced or rel not in res['physical']:
            marks.pop(rel, None)
    save_marks(upload_root, marks)
    return out


def fix_quota(cur):
    """按 files 表重算各用户 used_bytes（owner 名下 ref_count>0 的字节和）。"""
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
    """ref_count>0 但全库无处引用的 files 行（引用泄漏）。"""
    refs = collect_referenced_paths(cur)
    cur.execute("SELECT id, storage_path, ref_count, owner_user_id, size_bytes "
                "FROM files WHERE ref_count > 0 ORDER BY id")
    return [r for r in cur.fetchall() if r['storage_path'] not in refs]


def main(argv=None):
    ap = argparse.ArgumentParser(description='配额孤儿扫描与回收（默认干跑只列清单）')
    ap.add_argument('--gc', action='store_true',
                    help='回收：ref=0 过宽限无引用 + 标记满宽限的未登记孤儿/泄漏行')
    ap.add_argument('--fix-quota', action='store_true', help='按 files 表重算 used_bytes')
    ap.add_argument('--audit-refs', action='store_true', help='核对 ref>0 却无处引用的行')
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
        print(f"files 行：{len(res['rows'])}，磁盘文件：{len(res['physical'])}"
              f"（不含 {'/'.join(sorted(SKIP_DIRS))}/）")
        print(f"可回收（ref=0、释放超 {RETENTION_DAYS} 天、无引用）：{len(res['gc_candidates'])}")
        for r in res['gc_candidates']:
            print(f"  GC {r['storage_path']}（{r['size_bytes']}B，owner={r['owner_user_id']}）")
        print(f"ref=0 但仍被引用（绝不删，查引用计数）：{len(res['protected_zero_ref'])}")
        for r in res['protected_zero_ref']:
            print(f"  PROTECTED {r['storage_path']}（id={r['id']}）")
        print(f"软删保留期内（ref=0，未满 {RETENTION_DAYS} 天）：{len(res['young_zero_ref'])}")
        print(f"有行无文件（登记了但磁盘没了）：{len(res['missing_files'])}")
        for r in res['missing_files']:
            print(f"  MISSING {r['storage_path']}（id={r['id']}，ref={r['ref_count']}）")
        print(f"未登记但被引用（历史遗留活文件，保留）：{len(res['unregistered_referenced'])}")
        print(f"未登记孤儿待标记（无引用、旧、首次发现）：{len(res['unregistered_pending'])}")
        for p in res['unregistered_pending'][:50]:
            print(f"  ORPHAN-PENDING {p}")
        print(f"未登记孤儿可删（标记满 {RETENTION_DAYS} 天仍无引用）：{len(res['unregistered_deletable'])}")
        for p in res['unregistered_deletable'][:50]:
            print(f"  ORPHAN-DELETE {p}")
        print(f"泄漏行待标记（ref>0 无引用）：{len(res['leak_pending'])}")
        for r in res['leak_pending'][:50]:
            print(f"  LEAK-PENDING {r['storage_path']}（ref={r['ref_count']}，owner={r['owner_user_id']}）")
        print(f"泄漏行可删（标记满 {RETENTION_DAYS} 天仍无引用）：{len(res['leak_deletable'])}")
        for r in res['leak_deletable'][:50]:
            print(f"  LEAK-DELETE {r['storage_path']}（ref={r['ref_count']}，owner={r['owner_user_id']}）")
        problems += len(res['missing_files']) + len(res['protected_zero_ref'])

        if args.gc:
            with conn.cursor() as cur:
                out = apply_gc(cur, UPLOAD_FOLDER, res)
            conn.commit()
            print(f"[gc] 删已登记 {out['deleted_registered']}、未登记孤儿 "
                  f"{out['deleted_unregistered']}、泄漏行 {out['deleted_leak']}，"
                  f"新标记 {out['marked']}，被引用跳过 {out['skipped_referenced']}")
        else:
            print('[干跑] 未删任何文件、未写标记；加 --gc 才执行回收与标记。')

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
            print(f"[audit-refs] ref>0 但无处引用：{len(leaked)} 行（--gc 标记满宽限期后自动回收）")
            for r in leaked:
                print(f"  LEAK {r['storage_path']}（id={r['id']}，ref={r['ref_count']}，owner={r['owner_user_id']}）")
            problems += len(leaked)
    finally:
        conn.close()
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
