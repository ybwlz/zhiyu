# -*- coding: utf-8 -*-
"""管理后台接口（/api/admin/*）：仪表盘、用户、笔记、审核、评论、知屿币、兑换码、通知、管理员、AI 日志。
权限：require_perm(权限点)，admin 全权限，moderator 按勾选的 admin_perms。"""
import json
import uuid

from flask import Blueprint, request, jsonify
from datetime import datetime, timedelta

from db import get_conn
from resource_read import use_resources
from resource_sync import sync_doc, sync_user_docs_deleted
from resource_write import use_resources_write
from auth import require_perm, require_role, require_backend, user_can, ALL_PERMS
from utils import grant_points, log_admin, check_sensitive, ai_moderate, mask_email, text_field
from utils import grant_points, log_admin, check_sensitive, ai_moderate
from recycle_bin import purge_doc, release_files
from seo_static import (doc_static_keys, purge_note_static,
                        purge_series_static)
from user_purge import purge_user

bp = Blueprint('admin', __name__)


def mask_email(email):
    """管理员列表邮箱脱敏：只留首字母与域名，不回明文（安全红线）。"""
    e = (email or '').strip()
    if '@' not in e:
        return ''
    name, domain = e.split('@', 1)
    return f"{name[:1]}***@{domain}" if name else f"***@{domain}"

PERM_LABELS = {
    'audit': '内容审核', 'notes': '笔记管理', 'comments': '评论管理',
    'coins': '知屿币', 'codes': '兑换码', 'users': '用户管理',
    'notices': '通知', 'admins': '管理员管理',
}


def _page_size():
    """分页参数容错：手改 URL 传 page=abc 以前直接 ValueError 500。"""
    try:
        page = max(1, int(request.args.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        size = min(50, max(10, int(request.args.get('size') or 20)))
    except (TypeError, ValueError):
        size = 20
    return page, size


def _like(q):
    """搜索词里的 %/_ 是字面：不转义时搜 % 回全部、搜 _ 乱匹配。"""
    return '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


# ─────────────────── 仪表盘 ───────────────────
@bp.route('/api/admin/stats', methods=['GET'])
@require_backend
def admin_stats(user):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) c FROM users")
            user_total = cur.fetchone()['c']
            # 仪表盘笔记总数/公开/私密（resources 切读：计数类）
            if use_resources():
                cur.execute("SELECT COUNT(*) c FROM resources WHERE deleted_at IS NULL")
                doc_total = cur.fetchone()['c']
                cur.execute("SELECT COUNT(*) c FROM resources WHERE deleted_at IS NULL AND visibility='public'")
                doc_public = cur.fetchone()['c']
                cur.execute("SELECT COUNT(*) c FROM resources WHERE deleted_at IS NULL AND visibility='private'")
                doc_private = cur.fetchone()['c']
            else:
                cur.execute("SELECT COUNT(*) c FROM docs WHERE trashed_at IS NULL")
                doc_total = cur.fetchone()['c']
                cur.execute("SELECT COUNT(*) c FROM docs WHERE trashed_at IS NULL AND visibility='public'")
                doc_public = cur.fetchone()['c']
                cur.execute("SELECT COUNT(*) c FROM docs WHERE trashed_at IS NULL AND visibility='private'")
                doc_private = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) c FROM ai_chat_logs")
            ai_total = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) c FROM users WHERE banned=1")
            banned_total = cur.fetchone()['c']
            # 反馈待处理（表不在/查失败回 None，前端显「-」不摆假 0）
            feedback_pending = None
            try:
                cur.execute("SELECT COUNT(*) c FROM user_feedback WHERE status='new'")
                feedback_pending = cur.fetchone()['c']
            except Exception:
                feedback_pending = None
            # 待审自定义宠物：与审核队列 pending_review 同口径
            # （首审 + 已上架新版本待审），仪表盘卡与模块总数一致
            custom_pet_pending = None
            try:
                cur.execute("SELECT COUNT(*) c FROM custom_pets WHERE "
                            "status='pending_review' "
                            "OR pending_version IS NOT NULL")
                custom_pet_pending = cur.fetchone()['c']
            except Exception:
                custom_pet_pending = None
            # 仪表盘待审（resources 切读：audit_status 在 resources）
            if use_resources():
                cur.execute("SELECT COUNT(*) c FROM resources WHERE deleted_at IS NULL AND audit_status='pending'")
            else:
                cur.execute("SELECT COUNT(*) c FROM docs WHERE audit_status='pending' AND trashed_at IS NULL")
            audit_pending = cur.fetchone()['c']
            # 用户角色分布
            cur.execute("SELECT role, COUNT(*) c FROM users GROUP BY role")
            roles = {r['role']: r['c'] for r in cur.fetchall()}
            cur.execute("SELECT COUNT(*) c FROM ai_chat_logs WHERE created_at >= %s", (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            ai_7 = cur.fetchone()['c']
            cur.execute("""SELECT DATE(created_at) d, COUNT(*) c FROM ai_chat_logs
                WHERE created_at >= %s GROUP BY DATE(created_at) ORDER BY d""",
                        (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            ai_7_daily = [{'date': str(r['d']), 'count': r['c']} for r in cur.fetchall()]
            cur.execute("""SELECT DATE(created_at) d, COUNT(*) c FROM note_comments
                WHERE created_at >= %s GROUP BY DATE(created_at) ORDER BY d""",
                        (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            comments_7 = [{'date': str(r['d']), 'count': r['c']} for r in cur.fetchall()]
            cur.execute("""SELECT DATE(created_at) d, COUNT(*) c FROM note_likes
                WHERE created_at >= %s GROUP BY DATE(created_at) ORDER BY d""",
                        (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            likes_7 = [{'date': str(r['d']), 'count': r['c']} for r in cur.fetchall()]
            cur.execute("""SELECT DATE(created_at) d, COUNT(*) c FROM note_favorites
                WHERE created_at >= %s GROUP BY DATE(created_at) ORDER BY d""",
                        (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            favorites_7 = [{'date': str(r['d']), 'count': r['c']} for r in cur.fetchall()]
            # 近 7 天：每日新增用户 / 笔记 / AI 使用
            cur.execute("""SELECT DATE(created_at) d, COUNT(*) c FROM users
                WHERE created_at >= %s GROUP BY DATE(created_at) ORDER BY d""",
                        (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            users_7 = [{'date': str(r['d']), 'count': r['c']} for r in cur.fetchall()]
            # 近 7 天每日新增笔记（resources 切读：created_at 在 resources）
            if use_resources():
                cur.execute("""SELECT DATE(created_at) d, COUNT(*) c FROM resources
                    WHERE deleted_at IS NULL AND created_at >= %s GROUP BY DATE(created_at) ORDER BY d""",
                            (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            else:
                cur.execute("""SELECT DATE(created_at) d, COUNT(*) c FROM docs
                    WHERE trashed_at IS NULL AND created_at >= %s GROUP BY DATE(created_at) ORDER BY d""",
                            (datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=6),))
            docs_7 = [{'date': str(r['d']), 'count': r['c']} for r in cur.fetchall()]
        return jsonify({
            'users': user_total, 'docs': doc_total, 'docs_public': doc_public, 'docs_private': doc_private,
            'ai_usage': ai_total, 'audit_pending': audit_pending, 'ai_7': ai_7, 'ai_7_daily': ai_7_daily,
            'comments_7': comments_7, 'likes_7': likes_7, 'favorites_7': favorites_7,
            'users_roles': roles, 'banned_users': banned_total,
            'feedback_pending': feedback_pending,
            'custom_pet_pending': custom_pet_pending,
            'users_7': users_7, 'docs_7': docs_7,
        })
    finally:
        conn.close()


# ─────────────────── 用户管理 ───────────────────
@bp.route('/api/admin/users', methods=['GET'])
@require_backend
def admin_users(user):
    # 发币/发通知选人也要搜人：只有 coins/notices 权限的辅助管理员
    # 以前搜人必 403、选不了人，两个模块等于不能用。放行搜人但只回
    # id/用户名/昵称；全字段仍只有 users 权限（与用户管理同口径）。
    full = user_can(user, 'users')
    if not full and not (user_can(user, 'coins')
                         or user_can(user, 'notices')):
        return jsonify({'error': 'forbidden'}), 403
    q = (request.args.get('q') or '').strip()
    role = (request.args.get('role') or '').strip()
    banned = (request.args.get('banned') or '').strip()
    page, size = _page_size()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            where = []
            args = []
            if q:
                where.append("(u.username LIKE %s OR u.nickname LIKE %s OR u.email LIKE %s)")
                like = _like(q)
                args += [like, like, like]
            if role:
                where.append("u.role=%s")
                args.append(role)
            if banned in ('0', '1'):
                where.append("u.banned=%s")
                args.append(int(banned))
            wsql = ('WHERE ' + ' AND '.join(where)) if where else ''
            cur.execute(f"SELECT COUNT(*) c FROM users u {wsql}", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT u.id, u.username, u.nickname, u.role, u.email, u.points, u.banned, u.admin_perms,
                    CAST(u.created_at AS CHAR) created_at, u.public_id
                FROM users u {wsql} ORDER BY u.id DESC LIMIT %s OFFSET %s""",
                        args + [size, (page - 1) * size])
            rows = [dict(r) for r in cur.fetchall()]
            if not full:
                rows = [{'id': r['id'], 'username': r['username'],
                         'nickname': r['nickname']} for r in rows]
                return jsonify({'total': total, 'page': page,
                                'items': rows})
            for r in rows:
                # 他人邮箱不回明文（安全红线），管理员也只看脱敏
                r['email'] = mask_email(r.get('email'))
                r['email_masked'] = r['email']
                try:
                    r['admin_perms'] = r.get('admin_perms') or '[]'
                except Exception:
                    r['admin_perms'] = '[]'
        return jsonify({'total': total, 'page': page, 'items': rows})
    finally:
        conn.close()


@bp.route('/api/admin/users/<int:uid>/ban', methods=['POST'])
@require_perm('users')
def admin_ban_user(user, uid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, role FROM users WHERE id=%s", (uid,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '用户不存在'}), 404
            if row['id'] == user['id']:
                return jsonify({'error': '不能封禁自己'}), 400
            if row['role'] == 'admin':
                return jsonify({'error': '站长不能被封禁'}), 403
            if row['role'] == 'moderator' and user['role'] != 'admin':
                return jsonify({'error': '只有站长能封禁其他管理员'}), 403
            cur.execute("UPDATE users SET banned=1 WHERE id=%s", (uid,))
        conn.commit()
        log_admin(conn, user['id'], 'ban_user', 'user', uid)
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


@bp.route('/api/admin/users/<int:uid>/unban', methods=['POST'])
@require_perm('users')
def admin_unban_user(user, uid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, role FROM users WHERE id=%s", (uid,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '用户不存在'}), 404
            if row['role'] in ('admin', 'moderator') \
                    and user['role'] != 'admin':
                return jsonify({'error': '只有站长能解封其他管理员'}), 403
            cur.execute("UPDATE users SET banned=0 WHERE id=%s", (uid,))
        conn.commit()
        log_admin(conn, user['id'], 'unban_user', 'user', uid)
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


@bp.route('/api/admin/users/<int:uid>', methods=['DELETE'])
@require_perm('users')
def admin_delete_user(user, uid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, role FROM users WHERE id=%s", (uid,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '用户不存在'}), 404
            if row['id'] == user['id']:
                return jsonify({'error': '不能删除自己'}), 400
            if row['role'] == 'admin':
                return jsonify({'error': '站长不能被删除'}), 403
            if row['role'] == 'moderator' and user['role'] != 'admin':
                return jsonify({'error': '只有站长能删除其他管理员'}), 403
            # 硬删级联逐表清净（user_purge）：与确认文案「全部笔记/评论/
            # 数据将被清除」对齐；他人计数扣减、群聊转交、已上架宠物/
            # 每日一题匿名保留、兑换码已用不复活、审计日志保留。
            purge_user(cur, uid)
        conn.commit()
        log_admin(conn, user['id'], 'delete_user', 'user', uid)
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


# ─────────────────── 笔记管理 ───────────────────
@bp.route('/api/admin/docs', methods=['GET'])
@require_perm('notes')
def admin_docs(user):
    q = (request.args.get('q') or '').strip()
    vis = (request.args.get('vis') or '').strip()
    audit = (request.args.get('audit') or '').strip()
    page, size = _page_size()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            where = []
            args = []
            if q:
                where.append("(d.title LIKE %s OR u.username LIKE %s OR u.nickname LIKE %s)")
                like = _like(q)
                args += [like, like, like]
            if vis:
                where.append("d.visibility=%s")
                args.append(vis)
            if audit:
                where.append("d.audit_status=%s")
                args.append(audit)
            wsql = ('WHERE ' + ' AND '.join(where)) if where else ''
            # 管理后台笔记列表（resources 切读：resources JOIN docs 过渡形态；
            # type/price/audit_reason 仍取 docs，title/visibility/audit_status 取 resources）
            if use_resources():
                wsql_r = wsql.replace('d.title', 'r.title').replace('d.visibility', 'r.visibility').replace('d.audit_status', 'r.audit_status')
                wsql_r = (wsql_r + ' AND r.deleted_at IS NULL') if wsql_r else 'WHERE r.deleted_at IS NULL'
                cur.execute(f"SELECT COUNT(*) c FROM resources r LEFT JOIN users u ON u.id=r.user_id {wsql_r}", args)
                total = cur.fetchone()['c']
                cur.execute(f"""SELECT r.id, r.title, r.visibility, r.audit_status, d.audit_reason, d.type,
                    CAST(r.updated_at AS CHAR) updated_at, d.price,
                    u.username, u.nickname, u.role
                FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON u.id=r.user_id {wsql_r}
                ORDER BY r.id DESC LIMIT %s OFFSET %s""",
                            args + [size, (page - 1) * size])
            else:
                wsql_t = (wsql + ' AND d.trashed_at IS NULL') if wsql else 'WHERE d.trashed_at IS NULL'
                cur.execute(f"SELECT COUNT(*) c FROM docs d LEFT JOIN users u ON u.id=d.user_id {wsql_t}", args)
                total = cur.fetchone()['c']
                cur.execute(f"""SELECT d.id, d.title, d.visibility, d.audit_status, d.audit_reason, d.type,
                    CAST(d.updated_at AS CHAR) updated_at, d.price,
                    u.username, u.nickname, u.role
                FROM docs d LEFT JOIN users u ON u.id=d.user_id {wsql_t}
                ORDER BY d.id DESC LIMIT %s OFFSET %s""",
                            args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


def _doc_audit_state(cur, did):
    """审核/下架前核真：返回 (存在, audit_status)。resources 写模式以 resources 为准。"""
    if use_resources_write():
        cur.execute("SELECT audit_status FROM resources WHERE id=%s AND deleted_at IS NULL", (did,))
    else:
        cur.execute("SELECT audit_status FROM docs WHERE id=%s AND trashed_at IS NULL", (did,))
    row = cur.fetchone()
    return (bool(row), row['audit_status'] if row else None)


@bp.route('/api/admin/docs/<int:did>/preview', methods=['GET'])
@require_backend
def admin_preview_doc(user, did):
    """后台预览：有 notes/audit/comments 任一权限可看私密正文（审核不能盲审）；
    普通 /docs/:id 只放行作者与站长，辅助管理员以前必 403 还被误报网络问题。"""
    if not any(user_can(user, perm) for perm in ('notes', 'audit', 'comments')):
        return jsonify({'error': '你没有预览笔记的权限'}), 403
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT d.id, d.title, d.content, d.visibility,
                    d.audit_status, CAST(d.updated_at AS CHAR) updated_at,
                    u.username, u.nickname
                FROM docs d LEFT JOIN users u ON u.id=d.user_id
                WHERE d.id=%s AND d.trashed_at IS NULL""", (did,))
            row = cur.fetchone()
        if not row:
            return jsonify({'error': '这篇笔记不存在，可能已被删除'}), 404
        return jsonify(dict(row))
    finally:
        conn.close()


@bp.route('/api/admin/docs/<int:did>/unpublish', methods=['POST'])
@require_perm('notes')
def admin_unpublish_doc(user, did):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            exists, _ = _doc_audit_state(cur, did)
            if not exists:
                return jsonify({'error': '这篇笔记不存在，可能已被删除'}), 404
            _seo_keys = doc_static_keys(cur, did)
            if use_resources_write():
                cur.execute("UPDATE resources SET visibility='private', updated_at=NOW() WHERE id=%s AND deleted_at IS NULL", (did,))
            else:
                cur.execute("UPDATE docs SET visibility='private' WHERE id=%s", (did,))
                sync_doc(cur, did)  # resources 双写（失败不阻断主写）
        conn.commit()
        purge_note_static(*_seo_keys)  # 转私密立刻清 SEO 静态页，不等部署
        log_admin(conn, user['id'], 'unpublish_doc', 'doc', did)
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


@bp.route('/api/admin/docs/<int:did>', methods=['DELETE'])
@require_perm('notes')
def admin_delete_doc(user, did):
    # 管理员删除是审核移除：彻底真删，不进作者回收站
    # （进了回收站作者就能恢复，审核等于白删）。
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM docs WHERE id=%s UNION "
                "SELECT id FROM resources WHERE id=%s LIMIT 1", (did, did))
            if not cur.fetchone():
                return jsonify({'error': '这篇笔记不存在，可能已被删除'}), 404
            _seo_keys = doc_static_keys(cur, did)
            doomed = purge_doc(cur, did)
        conn.commit()
        log_admin(conn, user['id'], 'delete_doc', 'doc', did)
        conn.commit()
        release_files(doomed)
        purge_note_static(*_seo_keys)
        return jsonify({'ok': True})
    finally:
        conn.close()


# ─────────────────── 审核队列 ───────────────────
@bp.route('/api/admin/audits', methods=['GET'])
@require_perm('audit')
def admin_audits(user):
    q = (request.args.get('q') or '').strip()
    page, size = _page_size()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # q 按标题/作者真过滤（待审一多，找某一篇不能靠翻页）
            qsql_r = " AND (r.title LIKE %s OR u.username LIKE %s OR u.nickname LIKE %s)" if q else ""
            qsql_d = " AND (d.title LIKE %s OR u.username LIKE %s OR u.nickname LIKE %s)" if q else ""
            qargs = [_like(q)] * 3 if q else []
            # 审核队列总数（resources 切读：audit_status 在 resources）
            if use_resources():
                cur.execute(f"SELECT COUNT(*) c FROM resources r LEFT JOIN users u ON u.id=r.user_id WHERE r.deleted_at IS NULL AND r.audit_status='pending'{qsql_r}", qargs)
            else:
                cur.execute(f"SELECT COUNT(*) c FROM docs d LEFT JOIN users u ON u.id=d.user_id WHERE d.audit_status='pending' AND d.trashed_at IS NULL{qsql_d}", qargs)
            total = cur.fetchone()['c']
            # 审核队列列表（resources 切读：resources JOIN docs 过渡形态；content/type 仍取 docs）
            if use_resources():
                cur.execute(f"""SELECT r.id, r.title, r.visibility, d.type, d.content,
                    CAST(r.updated_at AS CHAR) updated_at, r.user_id,
                    u.username, u.nickname, u.role
                FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON u.id=r.user_id
                WHERE r.audit_status='pending' AND r.deleted_at IS NULL{qsql_r}
                ORDER BY r.id DESC LIMIT %s OFFSET %s""", qargs + [size, (page - 1) * size])
            else:
                cur.execute(f"""SELECT d.id, d.title, d.visibility, d.type, d.content,
                    CAST(d.updated_at AS CHAR) updated_at, d.user_id,
                    u.username, u.nickname, u.role
                FROM docs d LEFT JOIN users u ON u.id=d.user_id
                WHERE d.audit_status='pending' AND d.trashed_at IS NULL{qsql_d}
                ORDER BY d.id DESC LIMIT %s OFFSET %s""", qargs + [size, (page - 1) * size])
            items = []
            for r in cur.fetchall():
                item = dict(r)
                item['content'] = (item.get('content') or '')[:600]
                items.append(item)
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


@bp.route('/api/admin/audits/<int:did>/approve', methods=['POST'])
@require_perm('audit')
def admin_approve(user, did):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            exists, state = _doc_audit_state(cur, did)
            if not exists:
                return jsonify({'error': '这篇笔记不存在，可能已被删除'}), 404
            if state != 'pending':
                return jsonify({'error': '这篇笔记已经处理过了，刷新列表再看'}), 409
            if use_resources_write():
                cur.execute("UPDATE resources SET audit_status='approved', audit_reason=NULL, updated_at=NOW() WHERE id=%s AND deleted_at IS NULL", (did,))
            else:
                cur.execute("UPDATE docs SET audit_status='approved', audit_reason=NULL WHERE id=%s", (did,))
                sync_doc(cur, did)  # resources 双写（失败不阻断主写）
        conn.commit()
        log_admin(conn, user['id'], 'audit_approve', 'doc', did)
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


@bp.route('/api/admin/audits/<int:did>/reject', methods=['POST'])
@require_perm('audit')
def admin_reject(user, did):
    data = request.get_json(silent=True) or {}
    reason = text_field(data, 'reason').strip()[:255] or '违规内容'
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            exists, state = _doc_audit_state(cur, did)
            if not exists:
                return jsonify({'error': '这篇笔记不存在，可能已被删除'}), 404
            if state != 'pending':
                return jsonify({'error': '这篇笔记已经处理过了，刷新列表再看'}), 409
            _seo_keys = doc_static_keys(cur, did)
            if use_resources_write():
                cur.execute("UPDATE resources SET audit_status='blocked', audit_reason=%s, updated_at=NOW() WHERE id=%s AND deleted_at IS NULL", (reason, did))
                # 下架（转私密）
                cur.execute("UPDATE resources SET visibility='private', updated_at=NOW() WHERE id=%s AND deleted_at IS NULL", (did,))
            else:
                cur.execute("UPDATE docs SET audit_status='blocked', audit_reason=%s WHERE id=%s", (reason, did))
                # 下架（转私密）
                cur.execute("UPDATE docs SET visibility='private' WHERE id=%s", (did,))
                sync_doc(cur, did)  # resources 双写（失败不阻断主写）
        conn.commit()
        purge_note_static(*_seo_keys)  # 拒绝下架立刻清 SEO 静态页
        log_admin(conn, user['id'], 'audit_reject', 'doc', did, reason)
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


# ─────────────────── 评论管理 ───────────────────
@bp.route('/api/admin/comments', methods=['GET'])
@require_perm('comments')
def admin_comments(user):
    q = (request.args.get('q') or '').strip()
    page, size = _page_size()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # q 搜评论内容，也搜评论者（找某个人发的评论不用先猜内容）
            where = "(c.content LIKE %s OR u.username LIKE %s OR u.nickname LIKE %s)" if q else "1=1"
            args = [_like(q)] * 3 if q else []
            cur.execute(f"SELECT COUNT(*) c FROM note_comments c LEFT JOIN users u ON u.id=c.user_id {('WHERE ' + where) if q else ''}", args)
            total = cur.fetchone()['c']
            # 管理后台评论列表附带的笔记标题（resources 切读：标题在 resources）
            if use_resources():
                cur.execute(f"""SELECT c.id, c.content, c.doc_id, CAST(c.created_at AS CHAR) created_at,
                    u.username, u.nickname, r.title AS doc_title,
                    r.visibility AS doc_visibility,
                    (r.id IS NULL OR r.deleted_at IS NOT NULL) AS doc_gone
                FROM note_comments c
                LEFT JOIN users u ON u.id=c.user_id
                LEFT JOIN resources r ON r.id=c.doc_id
                WHERE {where} ORDER BY c.id DESC LIMIT %s OFFSET %s""",
                            args + [size, (page - 1) * size])
            else:
                cur.execute(f"""SELECT c.id, c.content, c.doc_id, CAST(c.created_at AS CHAR) created_at,
                    u.username, u.nickname, d.title AS doc_title,
                    d.visibility AS doc_visibility,
                    (d.id IS NULL OR d.trashed_at IS NOT NULL) AS doc_gone
                FROM note_comments c
                LEFT JOIN users u ON u.id=c.user_id
                LEFT JOIN docs d ON d.id=c.doc_id
                WHERE {where} ORDER BY c.id DESC LIMIT %s OFFSET %s""",
                            args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


@bp.route('/api/admin/comments/<int:cid>', methods=['DELETE'])
@require_perm('comments')
def admin_delete_comment(user, cid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT doc_id FROM note_comments WHERE id=%s", (cid,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '评论不存在'}), 404
            cur.execute("DELETE FROM note_comments WHERE id=%s", (cid,))
            # 评论数 -1：两表同写且不刷新 updated_at（同 utils.bump_doc_count 口径）
            cur.execute("UPDATE docs SET comments_count = GREATEST(comments_count-1, 0), updated_at = updated_at WHERE id=%s", (row['doc_id'],))
            cur.execute("UPDATE resources SET comments_count = GREATEST(comments_count-1, 0), updated_at = updated_at WHERE id=%s AND deleted_at IS NULL", (row['doc_id'],))
        conn.commit()
        log_admin(conn, user['id'], 'delete_comment', 'comment', cid)
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


# ─────────────────── 知屿币发放 ───────────────────
@bp.route('/api/admin/coins/grant', methods=['POST'])
@require_perm('coins')
def admin_grant_coins(user):
    data = request.get_json(silent=True) or {}
    uid = data.get('user_id')
    amount = data.get('amount')
    if isinstance(amount, bool) or not isinstance(amount, int):
        return jsonify({'error': '数量请填 1 到 100000 的整数'}), 400
    note = text_field(data, 'note').strip()
    if len(note) > 200:
        return jsonify({'error': '备注太长了，最多 200 字'}), 400
    if not uid or isinstance(uid, bool) \
            or not isinstance(uid, (int, str)):
        return jsonify({'error': '请先选择用户'}), 400
    if amount <= 0 or amount > 100000:
        return jsonify({'error': '数量请填 1 到 100000 的整数'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 支持 ID 或用户名
            if str(uid).isdigit():
                cur.execute("SELECT id, username, nickname FROM users WHERE id=%s", (int(uid),))
            else:
                cur.execute("SELECT id, username, nickname FROM users WHERE username=%s", (str(uid),))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '用户不存在'}), 404
            target_id = row['id']
        grant_points(conn, target_id, amount, 'admin_grant')
        # 通知用户
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO notifications (user_id, actor_id, type, extra) VALUES (%s,%s,'admin_coins',%s)",
                            (target_id, user['id'], json_dumps({'amount': amount, 'note': note})))
        except Exception:
            pass
        conn.commit()
        log_admin(conn, user['id'], 'grant_coins', 'user', target_id, f'+{amount} {note}')
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


@bp.route('/api/admin/coins/deduct', methods=['POST'])
@require_perm('coins')
def admin_deduct_coins(user):
    """管理员扣币：coins 权限、正整数、备注必填、余额不足明说不扣成负数、
    站长（admin）不可扣、流水+操作日志+通知三处留痕。"""
    data = request.get_json(silent=True) or {}
    uid = data.get('user_id')
    amount = data.get('amount')
    if isinstance(amount, bool) or not isinstance(amount, int) \
            or amount <= 0 or amount > 100000:
        return jsonify({'error': '数量请填 1 到 100000 的整数'}), 400
    note = text_field(data, 'note').strip()
    if not note:
        return jsonify({'error': '扣币备注必填，写清为什么扣，用户会收到通知'}), 400
    if len(note) > 200:
        return jsonify({'error': '备注太长了，最多 200 字'}), 400
    if not uid or isinstance(uid, bool) \
            or not isinstance(uid, (int, str)):
        return jsonify({'error': '请先选择用户'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if str(uid).isdigit():
                cur.execute("SELECT id, username, nickname, role, points FROM users WHERE id=%s FOR UPDATE",
                            (int(uid),))
            else:
                cur.execute("SELECT id, username, nickname, role, points FROM users WHERE username=%s FOR UPDATE",
                            (str(uid),))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '用户不存在'}), 404
            if row.get('role') == 'admin':
                return jsonify({'error': '站长的知屿币不能扣'}), 403
            balance = int(row['points'] or 0)
            if balance < amount:
                return jsonify({'error': f'余额不足：他现在有 {balance} 知屿币，'
                                          f'扣不了 {amount}，没有扣、余额没变'}), 400
            target_id = row['id']
            grant_points(conn, target_id, -amount, 'admin_deduct')
            try:
                cur.execute("INSERT INTO notifications (user_id, actor_id, type, extra) VALUES (%s,%s,'admin_coins',%s)",
                            (target_id, user['id'],
                             json_dumps({'amount': -amount, 'note': note, 'kind': 'deduct'})))
            except Exception:
                pass
        conn.commit()
        log_admin(conn, user['id'], 'deduct_coins', 'user', target_id, f'-{amount} {note}')
        conn.commit()
        return jsonify({'ok': True, 'balance': balance - amount})
    finally:
        conn.close()


@bp.route('/api/admin/coins/logs', methods=['GET'])
@require_perm('coins')
def admin_coins_logs(user):
    """全站知屿币流水：分页，可按用户（q 搜用户名/昵称或 user_id 精确）与
    类型（reason）筛。label 与用户账单同一口径（mall REASON_LABELS）。"""
    from routes.mall_routes import reason_label
    q = (request.args.get('q') or '').strip()
    reason = (request.args.get('reason') or '').strip()
    page, size = _page_size()
    where, args = [], []
    if q:
        where.append("(u.username LIKE %s OR u.nickname LIKE %s)")
        args += [_like(q)] * 2
    uid = (request.args.get('user_id') or '').strip()
    if uid.isdigit():
        where.append("p.user_id=%s")
        args.append(int(uid))
    if reason == 'pet_unlock':
        # 宠物解锁存 pet_unlock:<species>，按类筛走前缀
        where.append("p.reason LIKE 'pet_unlock:%%'")
    elif reason == 'mall_buy':
        # 商城购买存 mall_buy:<sku>（旧行裸 mall_buy），按类筛走前缀
        where.append("(p.reason='mall_buy' OR p.reason LIKE 'mall_buy:%%')")
    elif reason:
        where.append("p.reason=%s")
        args.append(reason[:64])
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"""SELECT COUNT(*) c FROM point_logs p LEFT JOIN users u ON u.id=p.user_id{cond}""", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT p.id, p.user_id, p.delta, p.reason, CAST(p.created_at AS CHAR) created_at, u.username, u.nickname
                FROM point_logs p LEFT JOIN users u ON u.id=p.user_id{cond}
                ORDER BY p.id DESC LIMIT %s OFFSET %s""",
                        args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        for it in items:
            it['label'] = reason_label(it['reason'])
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


# ─────────────────── 兑换码 ───────────────────
_CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

def _gen_code():
    import secrets as _s
    return ''.join(_s.choice(_CODE_ALPHABET) for _ in range(12))


@bp.route('/api/admin/codes/generate', methods=['POST'])
@require_perm('codes')
def admin_gen_codes(user):
    data = request.get_json(silent=True) or {}
    amount, count, days = data.get('amount'), data.get('count'), data.get('days')
    if any(isinstance(v, bool) or not isinstance(v, int)
           for v in (amount, count, days)):
        return jsonify({'error': '面值、数量、有效期请填整数'}), 400
    if amount <= 0 or amount > 100000:
        return jsonify({'error': '面值请填 1 到 100000 的整数'}), 400
    if count < 1 or count > 200:
        return jsonify({'error': '数量请填 1 到 200'}), 400
    if days < 0 or days > 3650:
        return jsonify({'error': '有效期天数请填 0 到 3650（0 表示永久有效）'}), 400
    conn = get_conn()
    codes = []
    try:
        with conn.cursor() as cur:
            for _ in range(count):
                code = _gen_code()
                cur.execute("INSERT INTO redeem_codes (code, amount, created_by, expires_at) VALUES (%s,%s,%s,%s)",
                            (code, amount, user['id'], datetime.now() + timedelta(days=days) if days else None))
                codes.append(code)
        conn.commit()
        log_admin(conn, user['id'], 'gen_codes', 'code', f'x{count}', f'面值{amount}')
        conn.commit()
        return jsonify({'ok': True, 'codes': codes})
    finally:
        conn.close()


@bp.route('/api/admin/codes', methods=['GET'])
@require_perm('codes')
def admin_codes(user):
    q = (request.args.get('q') or '').strip()
    status = (request.args.get('status') or '').strip()
    page, size = _page_size()
    where, args = [], []
    if q:
        where.append("(rc.code LIKE %s OR u.username LIKE %s)")
        args += [_like(q)] * 2
    if status == 'used':
        where.append("rc.used_by IS NOT NULL")
    elif status == 'unused':
        where.append("rc.used_by IS NULL AND (rc.expires_at IS NULL OR rc.expires_at > NOW())")
    elif status == 'expired':
        where.append("rc.used_by IS NULL AND rc.expires_at IS NOT NULL AND rc.expires_at <= NOW()")
    wsql = ('WHERE ' + ' AND '.join(where)) if where else ''
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) c FROM redeem_codes rc LEFT JOIN users u ON u.id=rc.used_by {wsql}", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT rc.id, rc.code, rc.amount, rc.used_by, CAST(rc.used_at AS CHAR) used_at, CAST(rc.expires_at AS CHAR) expires_at,
                    CAST(rc.created_at AS CHAR) created_at, u.username AS used_username
                FROM redeem_codes rc LEFT JOIN users u ON u.id=rc.used_by {wsql}
                ORDER BY rc.id DESC LIMIT %s OFFSET %s""", args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


@bp.route('/api/admin/codes/<int:cid>', methods=['DELETE'])
@require_perm('codes')
def admin_revoke_code(user, cid):
    """作废未使用的兑换码（泄露/发错时止损）；已使用的保留兑换记录，不删。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, code, used_by FROM redeem_codes WHERE id=%s", (cid,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '兑换码不存在'}), 404
            if row['used_by']:
                return jsonify({'error': '这张兑换码已经被人用了，不能作废'}), 400
            cur.execute("DELETE FROM redeem_codes WHERE id=%s AND used_by IS NULL", (cid,))
        conn.commit()
        log_admin(conn, user['id'], 'revoke_code', 'code', cid, row['code'])
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


# ─────────────────── 通知（指定/多选/全站） ───────────────────
@bp.route('/api/admin/notices', methods=['POST'])
@require_perm('notices')
def admin_notice(user):
    data = request.get_json(silent=True) or {}
    target = data.get('target')  # 'all' 或 [user_id...]
    content = text_field(data, 'content').strip()
    title = text_field(data, 'title').strip() or '系统通知'
    if not content:
        return jsonify({'error': '通知内容不能为空'}), 400
    if len(title) > 100:
        return jsonify({'error': '通知标题太长了，最多 100 字'}), 400
    if len(content) > 2000:
        return jsonify({'error': '通知内容太长了，最多 2000 字'}), 400
    # target 只许 'all' 或用户 id 列表：传整数以前直接 500，传字典按
    # key 发、传字符串逐字符拆（会发给个位数 id 的真用户）。
    if target != 'all' and not isinstance(target, list):
        return jsonify({'error': '收件人格式不对：全站发传 all，'
                                  '指定人传用户 id 列表'}), 400
    if isinstance(target, list) and len(target) > 5000:
        return jsonify({'error': '一次最多指定 5000 位收件人，'
                                  '全站发请用 all'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if target == 'all':
                cur.execute("SELECT id FROM users WHERE banned=0")
                uids = [r['id'] for r in cur.fetchall()]
            else:
                # 去重+只发真实存在的用户：以前重复 id 发两遍、
                # 不存在的 id 也算进 sent 人数，数字是假的
                want = list(dict.fromkeys(
                    int(x) for x in target
                    if (isinstance(x, int) and not isinstance(x, bool))
                    or (isinstance(x, str) and x.isdigit())))
                if want:
                    cur.execute(
                        "SELECT id FROM users WHERE id IN (%s)"
                        % ','.join(['%s'] * len(want)), want)
                    exist = {r['id'] for r in cur.fetchall()}
                    uids = [i for i in want if i in exist]
                else:
                    uids = []
            if not uids:
                return jsonify({'error': '请至少选择一位收件人'}), 400
            # batch 批次号：历史按 extra 聚合，同日同文案两次发送
            # 若 extra 完全相同会被并成一条（人数相加、分不清几次），
            # 每批带唯一 batch 后天然分开；用户侧只读 title/content。
            extra = json_dumps({'title': title, 'content': content,
                                'batch': uuid.uuid4().hex})
            for uid in uids:
                # 管理后台通知：不跳过自己（站长也可给自己发通知/测试）
                cur.execute("INSERT INTO notifications (user_id, actor_id, type, extra) VALUES (%s,%s,'admin_notice',%s)",
                            (uid, user['id'], extra))
        conn.commit()
        log_admin(conn, user['id'], 'notice', 'user', f'x{len(uids)}', f'{title[:20]} | {content[:60]}')
        conn.commit()
        return jsonify({'ok': True, 'sent': len(uids)})
    finally:
        conn.close()


@bp.route('/api/admin/digests', methods=['GET'])
@require_perm('notes')
def admin_digests(user):
    """AI 每日摘要历史；q 按摘要内容/日期真过滤（服务端）"""
    q = (request.args.get('q') or '').strip()
    page, size = _page_size()
    where = "WHERE summary LIKE %s OR CAST(digest_date AS CHAR) LIKE %s" if q else ""
    args = [_like(q), _like(q)] if q else []
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) c FROM daily_digests {where}", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT id, CAST(digest_date AS CHAR) digest_date, summary, CAST(created_at AS CHAR) created_at
                FROM daily_digests {where} ORDER BY digest_date DESC LIMIT %s OFFSET %s""",
                        args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


@bp.route('/api/admin/notices/history', methods=['GET'])
@require_perm('notices')
def admin_notice_history(user):
    """已发送通知的历史记录（从 notifications 聚合，含完整标题/内容/人数）"""
    q = (request.args.get('q') or '').strip()
    page, size = _page_size()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 手动通知（admin_notice）：同一批（extra 含 batch 批次号）聚合为一条；
            # 无 batch 的历史行仍按相同 extra + 同一天聚合（旧数据无从分辨）
            # q 按标题/内容过滤：extra 是 JSON 文本，直接 LIKE 够用且真过滤
            qsql = " AND extra LIKE %s" if q else ""
            qargs = [_like(q)] if q else []
            cur.execute(f"SELECT COUNT(DISTINCT CONCAT(extra, '-', DATE(created_at))) c FROM notifications WHERE type='admin_notice'{qsql}", qargs)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT MAX(id) id, extra, COUNT(*) c, MAX(created_at) mt
                FROM notifications WHERE type='admin_notice'{qsql}
                GROUP BY extra, DATE(created_at) ORDER BY mt DESC LIMIT %s OFFSET %s""",
                        qargs + [size, (page - 1) * size])
            items = []
            for r in cur.fetchall():
                try:
                    e = json.loads(r['extra'] or '{}')
                    title = e.get('title') or '系统通知'
                    content = e.get('content') or ''
                except Exception:
                    title = '系统通知'
                    content = (r['extra'] or '')[:120]
                # 内容给全文：前端点开叫「看全文」，截 120 字是假全文
                items.append({
                    'id': r['id'], 'title': title, 'content': content,
                    'sent_count': int(r['c']), 'created_at': str(r['mt']),
                })
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


# ─────────────────── 管理员管理 ───────────────────
@bp.route('/api/admin/managers', methods=['GET'])
@require_perm('admins')
def admin_managers(user):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, nickname, role, admin_perms, banned, points FROM users WHERE role IN ('admin','moderator') ORDER BY id")
            items = []
            for r in cur.fetchall():
                d = dict(r)
                try:
                    d['perms'] = json.loads(d.get('admin_perms') or '[]')
                except Exception:
                    d['perms'] = []
                items.append(d)
        return jsonify({'items': items, 'perm_labels': PERM_LABELS})
    finally:
        conn.close()


@bp.route('/api/admin/managers', methods=['POST'])
@require_perm('admins')
def admin_set_manager(user):
    data = request.get_json(silent=True) or {}
    uid = data.get('user_id')
    role = data.get('role')  # 'moderator' / 'user'（取消）
    perms = data.get('perms')
    if perms is None:
        perms = []
    if not uid or isinstance(uid, bool) \
            or not isinstance(uid, (int, str)):
        return jsonify({'error': '参数错误'}), 400
    if role not in ('moderator', 'user'):
        return jsonify({'error': '角色错误'}), 400
    # perms 只许权限名列表：传整数以前 500，传字符串静默变空权限、
    # 传字典按 key 授，都不是调用方以为的意思。
    if not isinstance(perms, list) \
            or any(not isinstance(p, str) for p in perms):
        return jsonify({'error': '权限须为权限名列表'}), 400
    valid = [p for p in perms if p in ALL_PERMS]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 支持 ID 或用户名
            if str(uid).isdigit():
                cur.execute("SELECT id, role FROM users WHERE id=%s", (int(uid),))
            else:
                cur.execute("SELECT id, role FROM users WHERE username=%s", (str(uid),))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '用户不存在'}), 404
            if row['id'] == user['id']:
                return jsonify({'error': '不能修改自己的角色'}), 400
            # 辅助管理员不能动站长、也不能把 admins 权限授给别人
            # （否则有 admins 权限的辅助管理员能降级站长/复制自己的权限）
            if row['role'] == 'admin' and user['role'] != 'admin':
                return jsonify({'error': '只有站长能调整站长的角色'}), 403
            if 'admins' in valid and user['role'] != 'admin':
                return jsonify({'error': '只有站长能授予「管理员管理」权限'}), 403
            # 站长可降级/取消其他管理员（包括其他 admin），但不能动自己
            if role == 'moderator':
                cur.execute("UPDATE users SET role='moderator', admin_perms=%s WHERE id=%s",
                            (json_dumps(valid), row['id']))
            else:
                cur.execute("UPDATE users SET role='user', admin_perms=NULL WHERE id=%s", (row['id'],))
        conn.commit()
        log_admin(conn, user['id'], 'set_manager', 'user', row['id'], f'{role} {valid}')
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


def _validate_beian(data):
    """备案格式校验：留空=不展示可以填；填了就得像备案号/链接，
    免得错字直接挂到官网页脚。返回错误文案或 None。"""
    import re as _re
    icp_no = str(data.get('icp_no') or '').strip()
    gongan_no = str(data.get('gongan_no') or '').strip()
    if icp_no and not _re.match(r'^[\u4e00-\u9fa5]ICP[备证]\d{6,}号(-\d+)?$', icp_no):
        return 'ICP 备案号格式不对，应像「粤ICP备2025000000号」（省简称+ICP备+数字+号）'
    if gongan_no and not _re.match(r'^[\u4e00-\u9fa5]公网安备\s?\d{10,}号$', gongan_no):
        return '公安备案号格式不对，应像「粤公网安备 44030000000000号」'
    for k, label in (('icp_link', 'ICP 链接'), ('gongan_link', '公安链接')):
        v = str(data.get(k) or '').strip()
        if v and not _re.match(r'^https?://[^\s]+$', v):
            return label + '格式不对，要以 http:// 或 https:// 开头（留空用默认）'
    return None


@bp.route('/api/admin/site-config', methods=['GET', 'POST'])
@require_role('admin')
def admin_site_config(user):
    """站点备案配置（站长专属）：ICP/公安备案号与链接，主页页脚展示"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if request.method == 'GET':
                cur.execute("SELECT k, v FROM site_config")
                cfg = {r['k']: r['v'] for r in cur.fetchall()}
                return jsonify(cfg)
            data = request.get_json(silent=True) or {}
            err = _validate_beian(data)
            if err:
                return jsonify({'error': err}), 400
            keys = ['icp_no', 'icp_link', 'gongan_no', 'gongan_link']
            for k in keys:
                v = str(data.get(k) or '').strip()[:255]
                if v:
                    cur.execute("INSERT INTO site_config (k, v) VALUES (%s, %s) ON DUPLICATE KEY UPDATE v=VALUES(v)", (k, v))
                else:
                    cur.execute("DELETE FROM site_config WHERE k=%s", (k,))
        conn.commit()
        log_admin(conn, user['id'], 'site_config', 'site', '', '备案配置更新')
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


# ─────────────────── AI 使用日志 ───────────────────
@bp.route('/api/admin/ai-logs', methods=['GET'])
@require_perm('notes')
def admin_ai_logs(user):
    """AI 使用日志；q 按用户/页面/问题真过滤，带问答与耗时供复盘（原只回 id/用户/页面/时间，看不出问了什么）"""
    q = (request.args.get('q') or '').strip()
    page, size = _page_size()
    where, args = '', []
    if q:
        label_pages = [k for k, v in {'editor': '编辑器', 'note-reader': '笔记阅读',
                       'docs-reader': '阅览室阅读', 'notes-square': '笔记广场',
                       'other': '其他页面'}.items() if q in v]
        conds = ["u.username LIKE %s", "u.nickname LIKE %s", "l.page LIKE %s", "l.question LIKE %s"]
        args = [_like(q)] * 4
        if label_pages:
            conds.append("l.page IN (" + ','.join(['%s'] * len(label_pages)) + ")")
            args += label_pages
        where = "WHERE (" + " OR ".join(conds) + ")"
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) c FROM ai_chat_logs l LEFT JOIN users u ON u.id=l.user_id {where}", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT l.id, l.user_id, l.page, CAST(l.created_at AS CHAR) created_at, u.username, u.nickname,
                    l.question, l.answer, l.err, l.elapsed_ms, l.tool_names, l.changed
                FROM ai_chat_logs l LEFT JOIN users u ON u.id=l.user_id {where}
                ORDER BY l.id DESC LIMIT %s OFFSET %s""", args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()

# ─────────────────── 合集管理（管理员隐藏违规合集） ───────────────────
@bp.route('/api/admin/series', methods=['GET'])
@require_perm('notes')
def admin_series(user):
    """全站合集列表（含一篇公开章节都没有的）；q 按标题/作者真过滤。"""
    q = (request.args.get('q') or '').strip()
    hidden = (request.args.get('hidden') or '').strip()
    page, size = _page_size()
    conds, args = [], []
    if q:
        conds.append("(s.title LIKE %s OR u.username LIKE %s OR u.nickname LIKE %s)")
        args = [_like(q)] * 3
    if hidden in ('0', '1'):
        conds.append("COALESCE(s.hidden,0)=%s")
        args.append(int(hidden))
    where = ('WHERE ' + ' AND '.join(conds)) if conds else ''
    if use_resources():
        pub = ("(SELECT COUNT(*) FROM note_series_items si JOIN resources r ON r.id=si.doc_id "
               "WHERE si.series_id=s.id AND r.visibility='public' AND r.deleted_at IS NULL)")
        tot = ("(SELECT COUNT(*) FROM note_series_items si JOIN resources r ON r.id=si.doc_id "
               "WHERE si.series_id=s.id AND r.deleted_at IS NULL)")
    else:
        pub = ("(SELECT COUNT(*) FROM note_series_items si JOIN docs d ON d.id=si.doc_id "
               "WHERE si.series_id=s.id AND d.visibility='public' AND d.trashed_at IS NULL)")
        tot = ("(SELECT COUNT(*) FROM note_series_items si JOIN docs d ON d.id=si.doc_id "
               "WHERE si.series_id=s.id AND d.trashed_at IS NULL)")
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) c FROM note_series s LEFT JOIN users u ON u.id=s.user_id {where}", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT s.id, s.title, s.user_id, COALESCE(s.hidden,0) AS hidden,
                    CAST(s.created_at AS CHAR) created_at, u.username, u.nickname,
                    {tot} AS chapter_count, {pub} AS public_count
                FROM note_series s LEFT JOIN users u ON u.id=s.user_id {where}
                ORDER BY s.id DESC LIMIT %s OFFSET %s""", args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


@bp.route('/api/admin/series/<int:sid>/hide', methods=['POST'])
@require_perm('notes')
def admin_series_hide(user, sid):
    """隐藏/恢复合集：隐藏后广场列表不出现、非作者详情 404，章节笔记本身不动。"""
    data = request.get_json(silent=True) or {}
    # 必须显式传布尔：传 "false" 以前反着隐藏，不传默认恢复展示，
    # 误触/漏字段就改状态。
    if not isinstance(data.get('hidden'), bool):
        return jsonify({'error': 'hidden 须为 true/false'}), 400
    hidden = 1 if data['hidden'] else 0
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM note_series WHERE id=%s", (sid,))
            if not cur.fetchone():
                return jsonify({'error': '合集不存在'}), 404
            cur.execute("UPDATE note_series SET hidden=%s WHERE id=%s", (hidden, sid))
        conn.commit()
        if hidden:
            purge_series_static(sid)  # 隐藏立刻清 SEO 静态页
        log_admin(conn, user['id'], 'hide_series' if hidden else 'unhide_series', 'series', sid)
        conn.commit()
        return jsonify({'ok': True, 'hidden': bool(hidden)})
    finally:
        conn.close()


# ─────────────────── 商城管理（商品上下架 + 订单只读） ───────────────────
@bp.route('/api/admin/mall/goods', methods=['GET'])
@require_perm('coins')
def admin_mall_goods(user):
    """全部商品（含已下架）+ 累计订单数。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT g.id, g.name, g.`desc`, g.cost, g.type, g.sku, g.active, g.sort_order,
                    (SELECT COUNT(*) FROM mall_orders o WHERE o.goods_id=g.id) AS order_count
                FROM mall_goods g ORDER BY g.sort_order, g.id""")
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': len(items), 'items': items})
    finally:
        conn.close()


@bp.route('/api/admin/mall/goods/<int:gid>/active', methods=['POST'])
@require_perm('coins')
def admin_mall_goods_active(user, gid):
    """商品上架/下架：下架后商城不再展示，已买用户的不受影响。"""
    data = request.get_json(silent=True) or {}
    if not isinstance(data.get('active'), bool):
        return jsonify({'error': 'active 须为 true/false'}), 400
    active = 1 if data['active'] else 0
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM mall_goods WHERE id=%s", (gid,))
            if not cur.fetchone():
                return jsonify({'error': '商品不存在'}), 404
            cur.execute("UPDATE mall_goods SET active=%s WHERE id=%s", (active, gid))
        conn.commit()
        log_admin(conn, user['id'], 'mall_goods_active' if active else 'mall_goods_off', 'mall_goods', gid)
        conn.commit()
        return jsonify({'ok': True, 'active': bool(active)})
    finally:
        conn.close()


@bp.route('/api/admin/mall/goods/<int:gid>/price', methods=['POST'])
@require_perm('coins')
def admin_mall_goods_price(user, gid):
    """商品改价：此前只有上下架、改价无入口（2026-12-31 真走查）。
    只改今后购买价，已买订单的 cost 是下单快照、不受影响。"""
    data = request.get_json(silent=True) or {}
    cost = data.get('cost')
    if isinstance(cost, bool) or not isinstance(cost, int) \
            or cost < 1 or cost > 100000:
        return jsonify({'error': '价格请填 1 到 100000 的整数（知屿币）'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, cost FROM mall_goods WHERE id=%s", (gid,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '商品不存在'}), 404
            cur.execute("UPDATE mall_goods SET cost=%s WHERE id=%s", (cost, gid))
        conn.commit()
        log_admin(conn, user['id'], 'mall_goods_price', 'mall_goods', gid,
                  f"{row['name']} {row['cost']}→{cost} 币")
        conn.commit()
        return jsonify({'ok': True, 'cost': cost})
    finally:
        conn.close()


@bp.route('/api/admin/mall/orders', methods=['GET'])
@require_perm('coins')
def admin_mall_orders(user):
    """订单只读列表；q 按商品名/用户名/昵称真过滤。"""
    q = (request.args.get('q') or '').strip()
    page, size = _page_size()
    where, args = '', []
    if q:
        where = "WHERE (g.name LIKE %s OR u.username LIKE %s OR u.nickname LIKE %s)"
        args = [_like(q)] * 3
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"""SELECT COUNT(*) c FROM mall_orders o
                LEFT JOIN users u ON u.id=o.user_id LEFT JOIN mall_goods g ON g.id=o.goods_id {where}""", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT o.id, o.user_id, o.goods_id, o.cost,
                    CAST(o.created_at AS CHAR) created_at,
                    u.username, u.nickname, g.name AS goods_name
                FROM mall_orders o
                LEFT JOIN users u ON u.id=o.user_id LEFT JOIN mall_goods g ON g.id=o.goods_id
                {where} ORDER BY o.id DESC LIMIT %s OFFSET %s""", args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


# ─────────────────── 操作日志（审计留痕查看） ───────────────────
@bp.route('/api/admin/logs', methods=['GET'])
@require_perm('admins')
def admin_logs(user):
    """管理员操作记录：封禁/删笔记/发币/改权限等都记在 admin_logs，
    以前只写不读、出事无处查。q 按操作人/详情/对象过滤，action 按动作过滤。"""
    q = (request.args.get('q') or '').strip()
    action = (request.args.get('action') or '').strip()
    page, size = _page_size()
    conds, args = [], []
    if q:
        conds.append("(u.username LIKE %s OR u.nickname LIKE %s OR l.detail LIKE %s OR l.target_id LIKE %s)")
        args += [_like(q)] * 4
    if action:
        conds.append("l.action=%s")
        args.append(action)
    wsql = ('WHERE ' + ' AND '.join(conds)) if conds else ''
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) c FROM admin_logs l LEFT JOIN users u ON u.id=l.admin_id {wsql}", args)
            total = cur.fetchone()['c']
            cur.execute(f"""SELECT l.id, l.admin_id, l.action, l.target_type, l.target_id, l.detail,
                    CAST(l.created_at AS CHAR) created_at,
                    u.username AS admin_username, u.nickname AS admin_nickname
                FROM admin_logs l LEFT JOIN users u ON u.id=l.admin_id {wsql}
                ORDER BY l.id DESC LIMIT %s OFFSET %s""", args + [size, (page - 1) * size])
            items = [dict(r) for r in cur.fetchall()]
        return jsonify({'total': total, 'page': page, 'items': items})
    finally:
        conn.close()


def json_dumps(obj):
    import json as _json
    return _json.dumps(obj, ensure_ascii=False)
