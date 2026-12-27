# -*- coding: utf-8 -*-
"""崩溃报告（2026-12-28 可见性核真）。

旧实现（app.py 内联，zhiyu-android 时代）：只认写死口令、原文落盘
backend/crash/*.txt、无大小上限（吃满全局 50MB）、无限流、空内容也收、
敏感明文原样存、管理员后台完全看不到——报了等于没报。
现口径：
- POST /api/crash-report：旧口令 X-Crash-Token 或已登录二选一（兼容旧
  手机版，现 Flutter 未接此接口）；空内容 400、超 256KB 413、同 IP
  一小时最多 10 条 429；入库前脱敏（邮箱/手机号/Bearer/口令类赋值），
  只保留最新 500 条防刷爆。
- GET /api/admin/crash-reports：仅站长（admin）看列表（不带全文，
  崩溃日志可能含敏感信息，辅助管理员不给）；可按标题搜、分页。
- GET /api/admin/crash-reports/<id>：站长看全文。
- DELETE /api/admin/crash-reports/<id>：站长删除，记操作日志。
"""
import re

from flask import Blueprint, request, jsonify

from db import get_conn
from auth import get_current_user, require_role
from utils import log_admin

bp = Blueprint('crash', __name__)

# 旧手机版写死的口令，保留兼容；新客户端应带登录态上报。
LEGACY_CRASH_TOKEN = 'zhiyu-crash-2026'
MAX_BYTES = 256 * 1024
MAX_PER_HOUR = 10
MAX_KEEP = 500

_SCRUBS = [
    (re.compile(r'[\w.+-]+@[\w-]+(\.[\w-]+)+'), '***@***'),
    (re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)'), '***'),
    (re.compile(r'(?i)(bearer\s+)[A-Za-z0-9._\-+/=]+'), r'\1***'),
    (re.compile(r'(?i)((?:password|passwd|pwd|token|secret|'
                r'api[_-]?key|authorization)\s*[:=]\s*)\S+'), r'\1***'),
]


def scrub_crash_text(text):
    for pat, repl in _SCRUBS:
        text = pat.sub(repl, text)
    return text


def _client_ip():
    return (request.headers.get('X-Forwarded-For') or
            request.remote_addr or '').split(',')[0].strip()[:64]


@bp.route('/api/crash-report', methods=['POST'])
def crash_report():
    user = get_current_user()
    if request.headers.get('X-Crash-Token', '') != LEGACY_CRASH_TOKEN \
            and not user:
        return jsonify({'ok': False, 'error': 'bad token'}), 403
    raw = request.get_data(cache=False) or b''
    if len(raw) > MAX_BYTES:
        return jsonify({'ok': False,
                        'error': '崩溃日志太大了，没收下'}), 413
    text = raw.decode('utf-8', 'replace').replace('\x00', '').strip()
    if not text:
        return jsonify({'ok': False, 'error': '崩溃日志是空的'}), 400
    text = scrub_crash_text(text)
    title = next((ln.strip() for ln in text.splitlines() if ln.strip()),
                 '')[:255]
    ip = _client_ip()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS c FROM crash_reports "
                "WHERE ip=%s AND created_at >= NOW() - INTERVAL 1 HOUR",
                (ip,))
            if cur.fetchone()['c'] >= MAX_PER_HOUR:
                return jsonify({'ok': False,
                                'error': '上报太频繁了，稍后再试'}), 429
            cur.execute(
                """INSERT INTO crash_reports
                   (user_id, title, body, ip, user_agent, byte_size)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (user['id'] if user else None, title, text, ip,
                 (request.headers.get('User-Agent') or '')[:255],
                 len(raw)))
            rid = cur.lastrowid
            # 只留最新 MAX_KEEP 条，老的自动清掉防刷爆
            cur.execute(
                """DELETE FROM crash_reports WHERE id NOT IN (
                       SELECT id FROM (
                           SELECT id FROM crash_reports
                           ORDER BY id DESC LIMIT %s) AS keep_ids)""",
                (MAX_KEEP,))
        conn.commit()
        return jsonify({'ok': True, 'id': rid})
    finally:
        conn.close()


@bp.route('/api/admin/crash-reports', methods=['GET'])
@require_role('admin')
def admin_crash_list(user=None):
    try:
        page = max(1, int(request.args.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        size = min(50, max(10, int(request.args.get('size') or 20)))
    except (TypeError, ValueError):
        size = 20
    q = (request.args.get('q') or '').strip()[:64]
    where, args = '', []
    if q:
        like = '%' + q.replace('%', '\\%').replace('_', '\\_') + '%'
        where = 'WHERE c.title LIKE %s'
        args = [like]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT COUNT(*) AS c FROM crash_reports c {where}",
                        args)
            total = cur.fetchone()['c']
            cur.execute(
                f"""SELECT c.id, c.user_id, u.username, u.nickname,
                           c.title, c.ip, c.user_agent, c.byte_size,
                           c.created_at
                    FROM crash_reports c
                    LEFT JOIN users u ON u.id = c.user_id
                    {where}
                    ORDER BY c.id DESC LIMIT %s OFFSET %s""",
                args + [size, (page - 1) * size])
            rows = cur.fetchall()
        return jsonify({
            'items': [{
                'id': r['id'], 'user_id': r['user_id'],
                'username': r['username'], 'nickname': r['nickname'],
                'title': r['title'], 'ip': r['ip'],
                'user_agent': r['user_agent'],
                'byte_size': r['byte_size'],
                'created_at': str(r['created_at']) if r['created_at'] else None,
            } for r in rows],
            'total': total, 'page': page, 'size': size})
    finally:
        conn.close()


@bp.route('/api/admin/crash-reports/<int:rid>', methods=['GET'])
@require_role('admin')
def admin_crash_detail(rid, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT c.id, c.user_id, u.username, u.nickname, c.title,
                          c.body, c.ip, c.user_agent, c.byte_size, c.created_at
                   FROM crash_reports c
                   LEFT JOIN users u ON u.id = c.user_id WHERE c.id=%s""",
                (rid,))
            r = cur.fetchone()
        if not r:
            return jsonify({'error': '这条崩溃报告不存在'}), 404
        return jsonify({
            'id': r['id'], 'user_id': r['user_id'],
            'username': r['username'], 'nickname': r['nickname'],
            'title': r['title'], 'body': r['body'] or '',
            'ip': r['ip'], 'user_agent': r['user_agent'],
            'byte_size': r['byte_size'],
            'created_at': str(r['created_at']) if r['created_at'] else None})
    finally:
        conn.close()


@bp.route('/api/admin/crash-reports/<int:rid>', methods=['DELETE'])
@require_role('admin')
def admin_crash_delete(rid, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT title FROM crash_reports WHERE id=%s", (rid,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '这条崩溃报告不存在'}), 404
            cur.execute("DELETE FROM crash_reports WHERE id=%s", (rid,))
        log_admin(conn, user['id'], 'delete_crash_report',
                  'crash_report', str(rid), (row['title'] or '')[:120])
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()
