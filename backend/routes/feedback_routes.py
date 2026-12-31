# -*- coding: utf-8 -*-
"""帮助与反馈（2026-12-11，yao 问客服/反馈只能走网站）：

- POST /api/feedback：提交意见反馈。登录用户带账号，游客也能交
  （崩了登不进去的人恰恰最需要反馈）；带设备/版本/可选崩溃日志。
  同一来源（账号或 IP）一小时最多 10 条，防刷。
- GET /api/feedback/contact-info：官方联系邮箱（site_config 里配了
  contact_email 就用配置的，没配回落官网现用邮箱）。
- GET /api/feedback/mine：登录用户看自己交的反馈（状态/管理员回复可见）。
- GET /api/admin/feedback：管理员看反馈列表（可按状态筛）。
- PATCH /api/admin/feedback/<id>：改处理状态（new/read/done）。
"""
from flask import Blueprint, request, jsonify

from db import get_conn
from auth import get_current_user, require_backend, require_login
from utils import log_admin

bp = Blueprint('feedback', __name__)

CATEGORIES = ('bug', 'suggestion', 'account', 'other')
STATUSES = ('new', 'read', 'done')
FALLBACK_CONTACT_EMAIL = '505340458@qq.com'
MAX_PER_HOUR = 10


def _clip(value, limit):
    return str(value or '').strip()[:limit]


@bp.route('/api/feedback/contact-info', methods=['GET'])
def feedback_contact_info():
    email = FALLBACK_CONTACT_EMAIL
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            try:
                cur.execute(
                    "SELECT v FROM site_config WHERE k='contact_email'")
                row = cur.fetchone()
                if row and (row.get('v') or '').strip():
                    email = row['v'].strip()
            except Exception:
                pass
    finally:
        conn.close()
    return jsonify({'contact_email': email})


@bp.route('/api/feedback', methods=['POST'])
def submit_feedback():
    data = request.get_json(silent=True) or {}
    content = _clip(data.get('content'), 2000)
    if len(content) < 2:
        return jsonify({'error': '把问题写清楚一点再提交吧'}), 400
    category = _clip(data.get('category'), 32)
    if category not in CATEGORIES:
        category = 'other'
    contact = _clip(data.get('contact'), 128)
    device_info = _clip(data.get('device_info'), 255)
    app_version = _clip(data.get('app_version'), 64)
    crash_log = _clip(data.get('crash_log'), 20000)
    user = get_current_user()
    user_id = user['id'] if user else None
    ip = (request.headers.get('X-Forwarded-For') or
          request.remote_addr or '').split(',')[0].strip()[:64]

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 防刷：同一账号或同一 IP 一小时内最多 10 条
            if user_id:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM user_feedback "
                    "WHERE user_id=%s AND created_at >= NOW() - INTERVAL 1 HOUR",
                    (user_id,))
            else:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM user_feedback "
                    "WHERE ip=%s AND created_at >= NOW() - INTERVAL 1 HOUR",
                    (ip,))
            if cur.fetchone()['c'] >= MAX_PER_HOUR:
                return jsonify({'error': '提交太频繁了，稍后再试'}), 429
            cur.execute(
                """INSERT INTO user_feedback
                   (user_id, category, content, contact, device_info,
                    app_version, crash_log, ip)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (user_id, category, content, contact, device_info,
                 app_version, crash_log or None, ip))
            fid = cur.lastrowid
        conn.commit()
        return jsonify({'ok': True, 'id': fid})
    finally:
        conn.close()


@bp.route('/api/feedback/mine', methods=['GET'])
@require_login
def my_feedback(user=None):
    """我的反馈（2026-12-26 遗留组）：只回本人提交的，状态与管理员
    回复可见；游客提交的没有账号归属，不在这里出现。"""
    try:
        page = max(1, int(request.args.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        limit = min(50, max(1, int(request.args.get('limit') or 20)))
    except (TypeError, ValueError):
        limit = 20
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM user_feedback "
                        "WHERE user_id=%s", (user['id'],))
            total = cur.fetchone()['c']
            cur.execute(
                """SELECT id, category, content, status, reply,
                          handled_at, created_at
                   FROM user_feedback WHERE user_id=%s
                   ORDER BY id DESC LIMIT %s OFFSET %s""",
                (user['id'], limit, (page - 1) * limit))
            rows = cur.fetchall()
    finally:
        conn.close()
    items = [{
        'id': r['id'], 'category': r['category'], 'content': r['content'],
        'status': r['status'], 'reply': r.get('reply') or '',
        'handled_at': str(r['handled_at']) if r['handled_at'] else None,
        'created_at': str(r['created_at']) if r['created_at'] else None,
    } for r in rows]
    return jsonify({'items': items, 'total': total, 'page': page,
                    'limit': limit, 'has_more': page * limit < total})


@bp.route('/api/admin/feedback', methods=['GET'])
@require_backend
def admin_feedback_list(user=None):
    status = (request.args.get('status') or '').strip()
    # 分页参数容错：手改 URL 传 page=abc 以前直接 500
    try:
        page = max(1, int(request.args.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        size = min(50, max(10, int(request.args.get('size') or 20)))
    except (TypeError, ValueError):
        size = 20
    where, args = [], []
    if status in STATUSES:
        where.append('f.status=%s')
        args.append(status)
    q = (request.args.get('q') or '').strip()[:64]
    if q:
        like = '%' + q.replace('%', '\\%').replace('_', '\\_') + '%'
        where.append('(f.content LIKE %s OR f.contact LIKE %s '
                     'OR u.username LIKE %s OR u.nickname LIKE %s)')
        args += [like, like, like, like]
    where_sql = ('WHERE ' + ' AND '.join(where)) if where else ''
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT COUNT(*) AS c FROM user_feedback f "
                f"LEFT JOIN users u ON u.id = f.user_id {where_sql}",
                args)
            total = cur.fetchone()['c']
            cur.execute(
                f"""SELECT f.id, f.user_id, u.username, u.nickname,
                           f.category, f.content, f.contact, f.device_info,
                           f.app_version, f.crash_log IS NOT NULL AS has_crash_log,
                           f.status, f.reply, f.created_at
                    FROM user_feedback f
                    LEFT JOIN users u ON u.id = f.user_id
                    {where_sql}
                    ORDER BY f.id DESC LIMIT %s OFFSET %s""",
                args + [size, (page - 1) * size])
            rows = cur.fetchall()
        items = [{
            'id': r['id'], 'user_id': r['user_id'],
            'username': r['username'], 'nickname': r['nickname'],
            'category': r['category'], 'content': r['content'],
            'contact': r['contact'], 'device_info': r['device_info'],
            'app_version': r['app_version'],
            'has_crash_log': bool(r['has_crash_log']),
            'status': r['status'], 'reply': r.get('reply') or '',
            'created_at': str(r['created_at']) if r['created_at'] else None,
        } for r in rows]
        return jsonify({'items': items, 'total': total,
                        'page': page, 'size': size})
    finally:
        conn.close()


@bp.route('/api/admin/feedback/<int:fid>', methods=['GET'])
@require_backend
def admin_feedback_detail(fid, user=None):
    """反馈详情：列表只标「有崩溃日志」，管理员点开才取全文（日志可达 2 万字）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT f.id, f.category, f.content, f.contact, "
                "f.device_info, f.app_version, f.crash_log, f.status, f.reply, "
                "f.created_at, u.username, u.nickname "
                "FROM user_feedback f "
                "LEFT JOIN users u ON u.id = f.user_id WHERE f.id=%s",
                (fid,))
            r = cur.fetchone()
        if not r:
            return jsonify({'error': '这条反馈不存在'}), 404
        return jsonify({
            'id': r['id'], 'category': r['category'],
            'content': r['content'], 'contact': r['contact'],
            'device_info': r['device_info'],
            'app_version': r['app_version'],
            'crash_log': r['crash_log'] or '',
            'status': r['status'], 'reply': r.get('reply') or '',
            'username': r['username'],
            'nickname': r['nickname'],
            'created_at': str(r['created_at']) if r['created_at'] else None,
        })
    finally:
        conn.close()


@bp.route('/api/admin/feedback/<int:fid>', methods=['PATCH'])
@require_backend
def admin_feedback_update(fid, user=None):
    data = request.get_json(silent=True) or {}
    status = _clip(data.get('status'), 16)
    if status not in STATUSES:
        return jsonify({'error': '状态不对'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 先查存在：改成与现状态相同的值时 rowcount=0，以前误报「不存在」
            cur.execute("SELECT id FROM user_feedback WHERE id=%s", (fid,))
            if not cur.fetchone():
                return jsonify({'error': '这条反馈不存在'}), 404
            if data.get('reply') is not None:
                cur.execute(
                    "UPDATE user_feedback SET status=%s, reply=%s, "
                    "handled_by=%s, handled_at=NOW() WHERE id=%s",
                    (status, _clip(data.get('reply'), 2000) or None,
                     user['id'], fid))
            else:
                cur.execute(
                    "UPDATE user_feedback SET status=%s, handled_by=%s, "
                    "handled_at=NOW() WHERE id=%s",
                    (status, user['id'], fid))
        conn.commit()
        # 处理反馈记操作日志（此前只写 handled_by，操作日志里查不到谁处理的）
        log_admin(conn, user['id'], 'feedback_update', 'feedback', fid,
                  '状态改为' + {'new': '待处理', 'read': '已读', 'done': '已处理'}[status] + ('，已回复' if data.get('reply') is not None else ''))
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()
