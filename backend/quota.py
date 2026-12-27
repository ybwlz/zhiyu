# -*- coding: utf-8 -*-
"""文件配额接线（00 §3.5 / 对账第 21 步）：files 注册表 + user_quota 读写。

模型（不改表结构，files / user_quota 两张表已在 db.py 建好）：
- files：sha256 全局去重；ref_count 计引用数；owner_user_id 为首传用户。
  同一字节内容只存一份物理文件，后传者复用已有路径、只加引用。
- user_quota.used_bytes：owner 名下仍被引用（ref_count > 0）的文件字节和。
  跨用户去重时后传者不计费（复用不产生新字节）；释放到 ref_count=0 时
  从 owner 的 used_bytes 里扣掉。
- 软删保留 30 天：ref_count 归零时不立即删盘，只用 os.utime 把文件
  mtime 打成释放时间；backend/scripts/quota_gc.py 只清 mtime 超过
  30 天的归零文件（文件 + 行一起删）。没有 deleted_at 列，这是
  不改 schema 前提下的等价做法，见 release_file。
- previews/ 是 LibreOffice 派生缓存，不计配额、不注册。

调用约定：本模块所有函数只操作传入的 cursor，不 commit、不开新连接，
由调用方（各上传路由）与主写同事务提交；失败不阻断主写时调用方自行
try/except（与 resource_sync.sync_doc 同款做法）。
"""
import hashlib
import os

from flask import jsonify

from config import UPLOAD_FOLDER

#: 软删保留天数（00 §10.2）
RETENTION_DAYS = 30
#: 默认配额 5GB，与 db.py 建表默认值一致
DEFAULT_LIMIT_BYTES = 5368709120


def _fmt_size(n):
    if n >= 1024 * 1024 * 1024:
        return '%.1f GB' % (n / 1024 / 1024 / 1024)
    if n >= 1024 * 1024:
        return '%.1f MB' % (n / 1024 / 1024)
    if n >= 1024:
        return '%.1f KB' % (n / 1024)
    return '%d B' % n


def normalize_storage_path(path):
    """把 '/uploads/images/x.png' / 'uploads/images/x.png' / 绝对路径
    统一成 files.storage_path 用的相对路径 'images/x.png'；不是
    本站 uploads 下的路径原样返回（调用方再判断）。"""
    if not path:
        return None
    p = str(path).strip().replace('\\', '/')
    if p.startswith('/uploads/'):
        p = p[len('/uploads/'):]
    elif p.startswith('uploads/'):
        p = p[len('uploads/'):]
    elif p.startswith(UPLOAD_FOLDER.replace('\\', '/')):
        p = p[len(UPLOAD_FOLDER.replace('\\', '/')):].lstrip('/')
    return p or None


def storage_path_to_url(rel_path):
    return '/uploads/' + rel_path if rel_path else None


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def ensure_quota_row(cur, user_id):
    """取（没有则建）user_quota 行，返回 (used_bytes, limit_bytes)。"""
    cur.execute("INSERT IGNORE INTO user_quota (user_id, used_bytes, limit_bytes) "
                "VALUES (%s, 0, %s)", (user_id, DEFAULT_LIMIT_BYTES))
    cur.execute("SELECT used_bytes, limit_bytes FROM user_quota WHERE user_id=%s",
                (user_id,))
    row = cur.fetchone() or {}
    return int(row.get('used_bytes') or 0), int(row.get('limit_bytes') or DEFAULT_LIMIT_BYTES)


def adjust_used_bytes(cur, user_id, delta):
    """used_bytes 增减（钳制 ≥0）；行不存在先建。"""
    if not delta:
        return
    ensure_quota_row(cur, user_id)
    cur.execute("UPDATE user_quota SET used_bytes = GREATEST(0, used_bytes + %s) "
                "WHERE user_id=%s", (delta, user_id))


def check_quota(cur, user_id, extra_bytes):
    """超额返回 (used, limit)，否则返回 None。调用方据此回 quota_exceeded。"""
    used, limit = ensure_quota_row(cur, user_id)
    if used + int(extra_bytes) > limit:
        return used, limit
    return None


def quota_exceeded_response(used, limit):
    """07 §1.6 新接口纪律：{ok:false, error:{code,message}} 信封，机器码
    quota_exceeded，HTTP 413。"""
    return jsonify({'ok': False, 'error': {
        'code': 'quota_exceeded',
        'message': '已超出存储配额（已用 %s / 上限 %s），请删除旧文件后重试'
                   % (_fmt_size(used), _fmt_size(limit)),
        'used_bytes': used,
        'limit_bytes': limit,
    }}), 413


def mime_for_ext(ext):
    """附件扩展名 → 登记用的 mime（粗粒度即可，只用于 files.mime 展示）。"""
    ext = (ext or '').lower().lstrip('.')
    return {
        'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg',
        'gif': 'image/gif', 'webp': 'image/webp',
        'pdf': 'application/pdf',
        'doc': 'application/msword',
        'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'xls': 'application/vnd.ms-excel',
        'xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'ppt': 'application/vnd.ms-powerpoint',
        'pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
        'zip': 'application/zip', 'rar': 'application/vnd.rar',
        '7z': 'application/x-7z-compressed',
        'mp3': 'audio/mpeg', 'mp4': 'video/mp4',
        'csv': 'text/csv', 'txt': 'text/plain', 'md': 'text/markdown',
    }.get(ext, 'application/octet-stream')


def find_file_by_sha256(cur, sha256):
    """按内容哈希找已登记文件行（去重前查）；没有返回 None。"""
    cur.execute("SELECT id, storage_path, ref_count, owner_user_id, size_bytes "
                "FROM files WHERE sha256=%s", (sha256,))
    return cur.fetchone()


def register_file(cur, user_id, sha256, size_bytes, mime, storage_path):
    """上传成功后登记 files 行。

    已存在同 sha256：ref_count+1，复用已有 storage_path（调用方应删掉
    刚落盘的重复文件、改用返回的路径）；若旧 ref_count 为 0（曾软删），
    把字节重新计回 owner 的 used_bytes。
    新文件：插一行 ref_count=1，owner 的 used_bytes += size。
    返回实际应使用的 storage_path（相对路径）。

    两种情况都记 file_uploaders：去重后传者也是真上传者，归属校验
    （signed_uploads.user_may_access）认它，否则复用路径设封面/读
    自己传的文件会被当成别人的拒掉。表未迁移时不阻断上传主写。"""
    row = find_file_by_sha256(cur, sha256)
    if row:
        cur.execute("UPDATE files SET ref_count = ref_count + 1 WHERE id=%s",
                    (row['id'],))
        if int(row['ref_count'] or 0) == 0:
            adjust_used_bytes(cur, row['owner_user_id'], int(row['size_bytes'] or 0))
        _record_uploader(cur, row['id'], user_id)
        return row['storage_path']
    cur.execute("INSERT INTO files (sha256, size_bytes, mime, owner_user_id, "
                "ref_count, storage_path, created_at) "
                "VALUES (%s, %s, %s, %s, 1, %s, NOW())",
                (sha256, size_bytes, mime, user_id, storage_path))
    _record_uploader(cur, cur.lastrowid, user_id)
    adjust_used_bytes(cur, user_id, size_bytes)
    return storage_path


def _record_uploader(cur, file_id, user_id):
    if not file_id or not user_id:
        return
    try:
        cur.execute("INSERT IGNORE INTO file_uploaders "
                    "(file_id, user_id, created_at) VALUES (%s, %s, NOW())",
                    (file_id, user_id))
    except Exception:
        pass


def add_reference(cur, storage_path):
    """已有文件被再次引用（文档复制/收藏副本带附件）：ref_count+1。
    行不存在（历史遗留未注册文件）时静默跳过；旧 ref_count 为 0 时
    把字节重新计回 owner 的 used_bytes。返回 True 表示行存在。"""
    rel = normalize_storage_path(storage_path)
    if not rel:
        return False
    cur.execute("SELECT id, ref_count, owner_user_id, size_bytes FROM files "
                "WHERE storage_path=%s", (rel,))
    row = cur.fetchone()
    if not row:
        return False
    cur.execute("UPDATE files SET ref_count = ref_count + 1 WHERE id=%s",
                (row['id'],))
    if int(row['ref_count'] or 0) == 0:
        adjust_used_bytes(cur, row['owner_user_id'], int(row['size_bytes'] or 0))
    return True


def release_file(cur, storage_path, upload_root=None):
    """释放一次引用：ref_count-1；归零时从 owner 的 used_bytes 扣掉，
    并把物理文件 mtime 打成释放时间（软删 30 天的计时起点，见模块说明）。
    物理文件本身不删，留给 quota_gc.py。行不存在返回 False。"""
    rel = normalize_storage_path(storage_path)
    if not rel:
        return False
    cur.execute("SELECT id, ref_count, owner_user_id, size_bytes FROM files "
                "WHERE storage_path=%s", (rel,))
    row = cur.fetchone()
    if not row:
        return False
    cur.execute("UPDATE files SET ref_count = GREATEST(0, ref_count - 1) "
                "WHERE id=%s", (row['id'],))
    if int(row['ref_count'] or 0) <= 1:
        adjust_used_bytes(cur, row['owner_user_id'], -int(row['size_bytes'] or 0))
        full = os.path.join(upload_root or UPLOAD_FOLDER, rel)
        try:
            if os.path.isfile(full):
                os.utime(full, None)  # mtime = 现在 = 释放时间
        except Exception:
            pass
    return True


def get_quota(cur, user_id):
    """读用户配额现状（行不存在返回默认值，不建行）。"""
    cur.execute("SELECT used_bytes, limit_bytes FROM user_quota WHERE user_id=%s",
                (user_id,))
    row = cur.fetchone()
    if not row:
        return 0, DEFAULT_LIMIT_BYTES
    return int(row.get('used_bytes') or 0), int(row.get('limit_bytes') or DEFAULT_LIMIT_BYTES)
