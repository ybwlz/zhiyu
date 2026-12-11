# -*- coding: utf-8 -*-
"""认证与会话：邮箱验证码、token 签发/校验、登录装饰器。"""
import re
import secrets
import json
import smtplib
import uuid
from email.mime.text import MIMEText
from datetime import datetime, timedelta
from functools import wraps
from flask import request, jsonify

from config import SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, SMTP_FROM
from db import get_conn

# 登录态维护口径（2026-12-11）：活跃会话滑动续期 30 天，
# 但从首次登录起最多 90 天必须重新登录，避免令牌被盗后无限续命。
SESSION_TTL = timedelta(days=30)
SESSION_ABSOLUTE_TTL = timedelta(days=90)
SESSION_RENEW_WINDOW = timedelta(days=7)
SESSION_TOUCH_INTERVAL = timedelta(hours=1)

# ── 邮箱验证码 ─────────────────────────────
# EMAIL_CODES[email] = {'code': '123456', 'expires': datetime, 'last_sent': datetime}
EMAIL_CODES = {}
CODE_TTL = timedelta(minutes=10)
CODE_RESEND = timedelta(seconds=60)
CODE_MAX_TRIES = 5  # 验证码最多尝试次数，防爆破

def send_email_code(to_email, code):
    """发送验证码邮件；未配置 SMTP 时返回 False（由调用方落到控制台/dev_code）"""
    if not SMTP_HOST or not SMTP_USER:
        return False
    subject = '【知屿】邮箱验证码'
    body = f'你的知屿注册验证码是：{code}（10 分钟内有效）。如果不是你本人操作，请忽略本邮件。'
    msg = MIMEText(body, 'plain', 'utf-8')
    msg['Subject'] = subject
    msg['From'] = SMTP_FROM
    msg['To'] = to_email
    try:
        server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=10)
        server.login(SMTP_USER, SMTP_PASS)
        server.sendmail(SMTP_FROM, [to_email], msg.as_string())
        server.quit()
        return True
    except Exception as e:
        print('[send_email_code] 失败:', e)
        return False

def _clean_meta(value, limit):
    value = str(value or '').strip()
    return value[:limit] or None


def _request_device_meta():
    """从登录请求里取设备信息；老网页端没传时用 UA/IP 兜底。"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):  # 如 MCP 批量 JSON-RPC 的数组 body
        data = {}
    ua = _clean_meta(request.headers.get('User-Agent'), 255)
    platform = _clean_meta(
        data.get('platform') or request.headers.get('X-Platform'), 32)
    device_name = _clean_meta(
        data.get('device_name') or request.headers.get('X-Device-Name'), 80)
    if not platform and ua:
        low = ua.lower()
        if 'android' in low:
            platform = 'android'
        elif 'iphone' in low or 'ipad' in low:
            platform = 'ios'
        elif 'windows' in low:
            platform = 'windows'
        elif 'macintosh' in low or 'mac os' in low:
            platform = 'macos'
        elif 'linux' in low:
            platform = 'linux'
        else:
            platform = 'web'
    if not device_name:
        device_name = {
            'android': 'Android 设备',
            'ios': 'iPhone / iPad',
            'windows': 'Windows 电脑',
            'macos': 'Mac 电脑',
            'linux': 'Linux 设备',
            'web': '网页浏览器',
        }.get(platform or '', '未知设备')
    forwarded = request.headers.get('X-Forwarded-For', '')
    ip = forwarded.split(',')[0].strip() if forwarded else request.remote_addr
    return {
        'device_name': device_name,
        'platform': platform,
        'user_agent': ua,
        'ip_address': _clean_meta(ip, 64),
    }


def issue_token(username):
    """签发登录 token：写入数据库（服务重启仍有效）。

    每个 token 对应一台登录设备；session_id 是可公开给前端管理
    设备用的编号，真正的 token 永不出现在设备列表里。
    """
    token = secrets.token_hex(24)
    meta = _request_device_meta()
    now = datetime.now()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username=%s", (username,))
            r = cur.fetchone()
            if not r:
                return token
            cur.execute(
                """INSERT INTO tokens
                   (token, session_id, user_id, device_name, platform,
                    user_agent, ip_address, last_seen_at, expires_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (token, str(uuid.uuid4()), r['id'], meta['device_name'],
                 meta['platform'], meta['user_agent'], meta['ip_address'],
                 now, now + SESSION_TTL))
            # 顺带清理过期 token，防止表无限增长
            cur.execute("DELETE FROM tokens WHERE expires_at < NOW()")
        conn.commit()
    finally:
        conn.close()
    return token


def current_bearer_token():
    auth = request.headers.get('Authorization', '')
    return auth[7:] if auth.startswith('Bearer ') else auth


def get_current_session():
    """校验当前 token，并做滑动续期；返回 (user, session)。"""
    token = current_bearer_token()
    if not token:
        return None, None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT u.id, u.username, u.role, u.nickname, u.email,
                    u.avatar, u.avatar_index, u.cover, u.public_id,
                    u.likes_public, u.favorites_public, u.admin_perms,
                    u.banned, u.cancelled_at,
                    t.session_id, t.device_name, t.platform, t.ip_address,
                    t.created_at AS session_created_at,
                    t.last_seen_at, t.expires_at
                FROM tokens t JOIN users u ON u.id = t.user_id
                WHERE t.token=%s""", (token,))
            row = cur.fetchone()
            if not row:
                return None, None
            now = datetime.now()
            created_at = row.get('session_created_at') or now
            absolute_expires = created_at + SESSION_ABSOLUTE_TTL
            expires_at = row.get('expires_at')
            if row.get('cancelled_at') or not expires_at or expires_at < now \
                    or absolute_expires < now:
                cur.execute("DELETE FROM tokens WHERE token=%s", (token,))
                conn.commit()
                return None, None

            # 活跃用户静默续期：离过期不到 7 天时延到未来 30 天，
            # 但不越过首次登录后 90 天的绝对上限。last_seen 最多
            # 每小时写一次，避免每个请求都写库。
            new_expires = expires_at
            if expires_at - now <= SESSION_RENEW_WINDOW:
                new_expires = min(now + SESSION_TTL, absolute_expires)
            last_seen = row.get('last_seen_at')
            should_touch = (
                new_expires != expires_at or not last_seen
                or now - last_seen >= SESSION_TOUCH_INTERVAL)
            if should_touch:
                meta = _request_device_meta()
                cur.execute(
                    """UPDATE tokens
                       SET expires_at=%s, last_seen_at=%s,
                           device_name=COALESCE(device_name, %s),
                           platform=COALESCE(platform, %s),
                           user_agent=COALESCE(user_agent, %s),
                           ip_address=%s,
                           session_id=COALESCE(session_id, %s)
                       WHERE token=%s""",
                    (new_expires, now, meta['device_name'], meta['platform'],
                     meta['user_agent'], meta['ip_address'],
                     str(uuid.uuid4()), token))
                conn.commit()
                row['expires_at'] = new_expires
                row['last_seen_at'] = now

            session = {
                'session_id': row.pop('session_id', None),
                'device_name': row.pop('device_name', None),
                'platform': row.pop('platform', None),
                'ip_address': row.pop('ip_address', None),
                'created_at': row.pop('session_created_at', None),
                'last_seen_at': row.pop('last_seen_at', None),
                'expires_at': row.pop('expires_at', None),
                'absolute_expires_at': absolute_expires,
            }
            return row, session
    finally:
        conn.close()


def get_current_user():
    user, _session = get_current_session()
    return user


def require_login(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({'error': 'unauthorized'}), 401
        if user.get('banned'):
            return jsonify({'error': '账号已被封禁，如有疑问请联系站长'}), 403
        return f(user=user, *args, **kwargs)
    return wrapper

# ── 角色与权限（管理后台） ──
# 角色：user（普通）/ moderator（辅助管理员，按 admin_perms 勾选权限）/ admin（站长，全权限）
ALL_PERMS = ['audit', 'notes', 'comments', 'coins', 'codes', 'users', 'notices', 'admins']

def user_can(user, perm):
    """按角色+权限点判断：admin 全权限；moderator 按 users.admin_perms（JSON 数组）"""
    if not user:
        return False
    if user['role'] == 'admin':
        return True
    if user['role'] == 'moderator':
        try:
            perms = json.loads(user.get('admin_perms') or '[]')
            return perm in perms
        except Exception:
            return False
    return False

def require_role(*roles):
    """仅指定角色可访问（同时校验封禁）"""
    def deco(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({'error': 'unauthorized'}), 401
            if user.get('banned'):
                return jsonify({'error': '账号已被封禁，如有疑问请联系站长'}), 403
            if user['role'] not in roles:
                return jsonify({'error': 'forbidden'}), 403
            return f(user=user, *args, **kwargs)
        return wrapper
    return deco

def require_backend(f):
    """后台通用装饰器：admin 或 moderator（不限权限点，用于仪表盘等基础页面）"""
    @wraps(f)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({'error': 'unauthorized'}), 401
        if user.get('banned'):
            return jsonify({'error': '账号已被封禁，如有疑问请联系站长'}), 403
        if user['role'] not in ('admin', 'moderator'):
            return jsonify({'error': 'forbidden'}), 403
        return f(user=user, *args, **kwargs)
    return wrapper

def require_perm(perm):
    """角色为 admin/moderator 且拥有指定权限点"""
    def deco(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return jsonify({'error': 'unauthorized'}), 401
            if user.get('banned'):
                return jsonify({'error': '账号已被封禁，如有疑问请联系站长'}), 403
            if user['role'] not in ('admin', 'moderator') or not user_can(user, perm):
                return jsonify({'error': 'forbidden'}), 403
            return f(user=user, *args, **kwargs)
        return wrapper
    return deco
