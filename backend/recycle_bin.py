# -*- coding: utf-8 -*-
"""回收站（2026-12-11）：删笔记改为软删除，保留 30 天可恢复。

状态标记：docs.trashed_at / resources.trashed_at（新列，迁移
20261211_recycle_bin.sql）。不用 resources.deleted_at 当回收站标记——
那列是 resources 迁移期的归档软删，老的真删行 deleted_at 非空但
trashed_at 为空，不该在回收站里复活。进回收站时两表 trashed_at
同写、resources.deleted_at 一并写（resources 切读的全部可见性过滤
都看 deleted_at，这样切读模式下自动隐藏）；恢复时三处同清。

两态（docs/resources）口径：
- docs 模式（默认）：笔记本体在 docs，resources 是双写镜像；
- 写重定向模式：新笔记只落 resources，docs 可能没有对应行。
所以软删/恢复/彻底删都对两表各做一遍（行不存在的 UPDATE/DELETE
自然是空操作），不看开关、不依赖双写同步时机。
关联数据（点赞/评论/批注/合集目录行/阅读记录…）软删时一律不动，
恢复即原样；彻底删才按现有真删口径级联清理，并从合集移除。
"""
import math
from datetime import datetime, timedelta

RETENTION_DAYS = 30

# 彻底删级联表：与原 DELETE /api/docs/<id> 真删口径一致，
# 外加 note_series_items（彻底删才从合集移除，软删时目录行保留、
# 靠 trashed_at 过滤隐藏，恢复后原位回来）。
_PURGE_TABLES = ('doc_drafts', 'doc_versions', 'note_likes',
                 'note_favorites', 'note_shares', 'note_comments',
                 'note_annotations', 'reading_list', 'handwriting_pages',
                 'note_series_items')


def fetch_note(cur, doc_id):
    """合并两表取一篇笔记的归属/标题/回收站状态。两表都没有返回 None。

    返回 dict: id/user_id/title/attachment/trashed_at。
    user_id/title 以 docs 为准、缺行时取 resources（写重定向新笔记）。
    trashed_at 取两表非空者（正常同写同清，取严防单边漂移）。
    """
    cur.execute("SELECT id, user_id, title, attachment, trashed_at "
                "FROM docs WHERE id=%s", (doc_id,))
    d = cur.fetchone()
    cur.execute("SELECT id, user_id, title, attachment, trashed_at, "
                "deleted_at FROM resources WHERE id=%s", (doc_id,))
    r = cur.fetchone()
    if not d and not r:
        return None
    base = d or r
    trashed = (d or {}).get('trashed_at') or (r or {}).get('trashed_at')
    return {
        'id': doc_id,
        'user_id': base.get('user_id'),
        'title': base.get('title'),
        'attachment': base.get('attachment') or (r or {}).get('attachment'),
        'trashed_at': trashed,
        'in_docs': d is not None,
        'in_resources': r is not None,
    }


def trash_doc(cur, doc_id, now=None):
    """软删除进回收站：两表 trashed_at 同写，resources.deleted_at
    一并写（切读可见性过滤看它）。已在回收站的行不刷新时间
    （重复删除不续期）。返回实际写入的 trashed_at。"""
    now = now or datetime.now()
    cur.execute("UPDATE docs SET trashed_at=%s "
                "WHERE id=%s AND trashed_at IS NULL", (now, doc_id))
    cur.execute("UPDATE resources SET trashed_at=%s, deleted_at=%s "
                "WHERE id=%s AND trashed_at IS NULL", (now, now, doc_id))
    return now


def restore_doc(cur, doc_id):
    """恢复：三处标记同清，笔记回到删除前的样子（关联数据没动过）。"""
    cur.execute("UPDATE docs SET trashed_at=NULL WHERE id=%s", (doc_id,))
    cur.execute("UPDATE resources SET trashed_at=NULL, deleted_at=NULL "
                "WHERE id=%s", (doc_id,))


def purge_doc(cur, doc_id):
    """彻底删除：级联清理关联数据 + 两表本体行真删。
    返回要释放配额引用的文件路径列表（附件 + 批注贴图），
    调用方在主事务提交后走 quota.release_file（同原真删口径）。"""
    note = fetch_note(cur, doc_id)
    doomed_files = []
    if note and note.get('attachment'):
        doomed_files.append(note['attachment'])
    # 封面同口径释放（2026-12-27 GC 核真：原只释放附件/贴图，
    # 封面 ref 永远泄漏）；fetch_note 不带 cover，两表各查一次去重。
    for tbl in ('docs', 'resources'):
        try:
            cur.execute(f"SELECT cover FROM {tbl} WHERE id=%s", (doc_id,))
            row = cur.fetchone()
        except Exception:
            row = None
        if row and row.get('cover') and row['cover'] not in doomed_files:
            doomed_files.append(row['cover'])
    cur.execute("SELECT img_path FROM note_annotations WHERE doc_id=%s "
                "AND img_path IS NOT NULL AND img_path != ''", (doc_id,))
    doomed_files += [r['img_path'] for r in cur.fetchall()]
    for tbl in _PURGE_TABLES:
        cur.execute(f"DELETE FROM {tbl} WHERE doc_id=%s", (doc_id,))
    cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
    cur.execute("DELETE FROM resources WHERE id=%s", (doc_id,))
    return doomed_files


def list_trashed(cur, user_id):
    """某用户回收站列表（删除时间倒序）。两表合并去重：
    docs 行优先（标题以 docs 为准），resources 独有行（写重定向
    新笔记）补进来。只认 trashed_at，老归档软删行不进回收站。"""
    cur.execute("SELECT id, title, trashed_at FROM docs "
                "WHERE user_id=%s AND trashed_at IS NOT NULL",
                (user_id,))
    by_id = {r['id']: r for r in cur.fetchall()}
    cur.execute("SELECT id, title, trashed_at FROM resources "
                "WHERE user_id=%s AND trashed_at IS NOT NULL",
                (user_id,))
    for r in cur.fetchall():
        by_id.setdefault(r['id'], r)
    rows = sorted(by_id.values(), key=lambda r: (r['trashed_at'], r['id']),
                  reverse=True)
    return rows


def expired_ids(cur, user_id, now=None):
    """该用户已过期（进回收站超过保留期）的笔记 id。"""
    cutoff = (now or datetime.now()) - timedelta(days=RETENTION_DAYS)
    ids = set()
    cur.execute("SELECT id FROM docs WHERE user_id=%s "
                "AND trashed_at IS NOT NULL AND trashed_at < %s",
                (user_id, cutoff))
    ids.update(r['id'] for r in cur.fetchall())
    cur.execute("SELECT id FROM resources WHERE user_id=%s "
                "AND trashed_at IS NOT NULL AND trashed_at < %s",
                (user_id, cutoff))
    ids.update(r['id'] for r in cur.fetchall())
    return sorted(ids)


def purge_expired(cur, user_id, now=None):
    """懒清理：把该用户过期的回收站笔记真删。返回 (真删 id 列表,
    待释放配额文件列表)。调用方负责 commit 与释放文件引用。"""
    ids = expired_ids(cur, user_id, now=now)
    doomed_files = []
    for doc_id in ids:
        doomed_files += purge_doc(cur, doc_id)
    return ids, doomed_files


def release_files(doomed_files):
    """主事务提交后释放配额文件引用（失败只记日志，不翻删除结果；
    物理文件走 quota 30 天软删回收，同原真删口径）。"""
    if not doomed_files:
        return
    from db import get_conn
    from quota import release_file
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for p in doomed_files:
                    try:
                        release_file(cur, p)
                    except Exception:
                        pass
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print('[quota] release on recycle purge failed:', e)


def item_payload(row, now=None):
    """回收站列表项：{id,title,deleted_at,expires_at,days_left}。
    时间为本地时间 ISO 字符串（与站内其它接口的 strftime 口径一致）。"""
    now = now or datetime.now()
    deleted_at = row['trashed_at']
    expires_at = deleted_at + timedelta(days=RETENTION_DAYS)
    seconds_left = (expires_at - now).total_seconds()
    days_left = max(0, math.ceil(seconds_left / 86400))
    fmt = '%Y-%m-%dT%H:%M:%S'
    return {
        'id': row['id'],
        'title': row['title'],
        'deleted_at': deleted_at.strftime(fmt),
        'expires_at': expires_at.strftime(fmt),
        'days_left': days_left,
    }
