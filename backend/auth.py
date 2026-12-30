# -*- coding: utf-8 -*-
"""认证与会话：邮箱验证码、token 签发/校验、登录装饰器。"""
import re
import secrets
import json
import smtplib
import uuid
import hashlib
import ipaddress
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
    explicit_platform = _clean_meta(
        data.get('platform') or request.headers.get('X-Platform'), 32)
    platform = explicit_platform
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
    ip = client_ip()
    browser_id = _clean_meta(
        data.get('browser_id') or request.headers.get('X-Browser-Id')
        or request.cookies.get(BROWSER_COOKIE), 64)
    return {
        'device_name': device_name,
        'platform': platform,
        'user_agent': ua,
        'ip_address': _clean_meta(ip, 64),
        # 席位只认显式上报的平台；UA 推断的 platform 不能把网页误判成电脑
        'device_category': classify_device_category(
            data.get('device_type') or data.get('device_category')
            or request.headers.get('X-Device-Type'),
            explicit_platform, ua, device_name),
        'browser_id': browser_id,
    }


def client_ip():
    """真实客户端 IP（限流/防刷用，不许被伪造头绕过）。

    生产 nginx（DEPLOY.md）只设 X-Real-IP=$remote_addr、不设
    X-Forwarded-For——客户端自带的 XFF 会原样透传到 Flask，旧实现
    取 XFF 首段等于让攻击者自己填 IP，轮换即可绕过发码限流与登录
    防刷的 IP 维度。故：仅当直连对端是本机/内网（反代同机或同
    LAN）时才信 X-Real-IP，其次取 XFF 末段（反代追加的那一跳）；
    公网直连一律用 remote_addr，伪造头不认。"""
    remote = (request.remote_addr or '').strip()
    try:
        peer = ipaddress.ip_address(remote)
        trusted_peer = peer.is_loopback or peer.is_private
    except ValueError:
        trusted_peer = False
    if trusted_peer:
        real = (request.headers.get('X-Real-IP') or '').strip()
        if real:
            return real[:64]
        parts = [p.strip() for p in
                 (request.headers.get('X-Forwarded-For') or '').split(',')
                 if p.strip()]
        if parts:
            return parts[-1][:64]
    return remote[:64]

# ── 设备席位（安全红线 2026-12-11）：手机/平板/电脑/网页每类只许 1 个 ──
BROWSER_COOKIE = 'zhiyu_browser_id'
DEVICE_CATEGORIES = ('phone', 'tablet', 'desktop', 'web')
_CATEGORY_LABEL = {'phone': '手机', 'tablet': '平板', 'desktop': '电脑', 'web': '网页'}


def classify_device_category(hint, platform, ua, device_name):
    """把登录归到四类席位之一。hint 为客户端显式上报优先；
    无平台上报且 UA 是浏览器 => 网页（同浏览器靠 cookie 认）；
    原生端按平台分手机/平板/电脑。"""
    h = str(hint or '').strip().lower()
    if h in DEVICE_CATEGORIES:
        return h
    if h in ('mobile', 'android_phone', 'iphone'):
        return 'phone'
    if h in ('pad', 'ipad'):
        return 'tablet'
    if h in ('pc', 'windows', 'macos', 'linux', 'mac'):
        return 'desktop'
    if h in ('browser',):
        return 'web'
    plat = str(platform or '').strip().lower()
    text = f"{ua or ''} {device_name or ''}".lower()
    is_tablet = any(k in text for k in ('ipad', 'tablet', '平板', ' pad', 'pad '))
    if plat in ('web', 'browser'):
        return 'web'
    if plat in ('android', 'ios'):
        return 'tablet' if is_tablet else 'phone'
    if plat in ('windows', 'macos', 'linux', 'mac'):
        return 'desktop'
    # 没上报平台：浏览器 UA 一律算网页席位（网页在手机/平板/电脑上都算网页）
    if 'mozilla' in text or 'applewebkit' in text:
        return 'web'
    if is_tablet:
        return 'tablet'
    if 'android' in text or 'iphone' in text:
        return 'phone'
    if any(k in text for k in ('windows', 'macintosh', 'linux')):
        return 'desktop'
    return 'web'


def _token_hash(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


def issue_token_with_info(username):
    """签发 token 并执行设备席位：同类旧登录踢下线（网页同浏览器
    cookie 视为同一浏览器、直接替换不算踢人），被踢的留墓碑，
    旧设备下次请求会收到明确的下线提醒。返回 (token, info)。"""
    token = secrets.token_hex(24)
    meta = _request_device_meta()
    # 网页端没带浏览器标识时现场生成一个，靠响应 cookie 续认同一浏览器
    if meta['device_category'] == 'web' and not meta.get('browser_id'):
        meta['browser_id'] = secrets.token_hex(16)
    now = datetime.now()
    info = {'device_category': meta['device_category'],
            'browser_id': meta.get('browser_id'),
            'kicked': 0, 'notice': None}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE username=%s", (username,))
            r = cur.fetchone()
            if not r:
                return token, info
            uid = r['id']
            # 同类旧会话：老数据无 category 时按 platform/UA 现场归类兜底
            cur.execute(
                """SELECT token, device_category, platform, user_agent,
                          device_name, browser_id
                   FROM tokens WHERE user_id=%s AND expires_at >= NOW()""",
                (uid,))
            for old in cur.fetchall():
                cat = old.get('device_category') or classify_device_category(
                    None, old.get('platform'), old.get('user_agent'),
                    old.get('device_name'))
                if cat != meta['device_category']:
                    continue
                same_browser = (
                    cat == 'web' and meta.get('browser_id')
                    and old.get('browser_id') == meta['browser_id'])
                if not same_browser:
                    try:
                        cur.execute(
                            """INSERT INTO revoked_tokens
                               (token_hash, user_id, reason, expires_at)
                               VALUES (%s,%s,%s,%s)
                               ON DUPLICATE KEY UPDATE reason=VALUES(reason),
                                   expires_at=VALUES(expires_at)""",
                            (_token_hash(old['token']), uid,
                             f"账号已在另一{_CATEGORY_LABEL[cat]}登录，此设备已下线",
                             now + timedelta(days=30)))
                    except Exception:
                        pass
                    info['kicked'] += 1
                cur.execute("DELETE FROM tokens WHERE token=%s", (old['token'],))
            if info['kicked']:
                info['notice'] = (
                    f"检测到同类设备已有登录，旧{_CATEGORY_LABEL[meta['device_category']]}"
                    "已被下线（每类设备只许一台在线）")
            cur.execute(
                """INSERT INTO tokens
                   (token, session_id, user_id, device_name, platform,
                    user_agent, ip_address, last_seen_at, expires_at,
                    device_category, browser_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (token, str(uuid.uuid4()), uid, meta['device_name'],
                 meta['platform'], meta['user_agent'], meta['ip_address'],
                 now, now + SESSION_TTL, meta['device_category'],
                 meta.get('browser_id')))
            cur.execute("DELETE FROM tokens WHERE expires_at < NOW()")
            try:
                cur.execute("DELETE FROM revoked_tokens WHERE expires_at < NOW()")
            except Exception:
                pass
        conn.commit()
    finally:
        conn.close()
    return token, info


def issue_token(username):
    token, _info = issue_token_with_info(username)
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
                    u.avatar, u.avatar_index, u.cover, u.public_id, u.home_signature,
                    u.likes_public, u.favorites_public, u.search_visible, u.online_visible,
                    u.read_receipts, u.annotations_public, u.profile_visible,
                    u.following_public, u.dm_permission, u.admin_perms,
                    u.banned, u.cancelled_at,
                    t.session_id, t.device_name, t.platform, t.ip_address, t.device_category,
                    t.created_at AS session_created_at,
                    t.last_seen_at, t.expires_at
                FROM tokens t JOIN users u ON u.id = t.user_id
                WHERE t.token=%s""", (token,))
            row = cur.fetchone()
            if not row:
                # 被同类新登录踢下线的设备：给明确提醒，不装普通未登录
                try:
                    cur.execute(
                        "SELECT reason FROM revoked_tokens "
                        "WHERE token_hash=%s AND expires_at >= NOW()",
                        (_token_hash(token),))
                    rev = cur.fetchone()
                except Exception:
                    rev = None
                if rev:
                    return None, {'revoked_reason': rev['reason']}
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
                'device_category': row.pop('device_category', None),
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
    # 可选登录态口径：封禁账号按游客对待（私密内容/签名文件/搜索
    # 都不给），封禁提示由 require_login 走 get_current_session 给。
    user, _session = get_current_session()
    if user and user.get('banned'):
        return None
    return user


def get_current_viewer(author_id=None):
    """公开内容查看者：与 get_current_user 同口径（封禁账号按游客），
    唯一例外是看自己的公开内容时本人仍算本人（封禁隐藏口径：
    本人/站长仍可看）。author_id 为空时封禁账号一律游客。"""
    user, _session = get_current_session()
    if not user:
        return None
    if user.get('banned') and user['id'] != author_id:
        return None
    return user


def require_login(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        user, session = get_current_session()
        if not user:
            if session and session.get('revoked_reason'):
                return jsonify({'error': 'session_revoked',
                                'message': session['revoked_reason']}), 401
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
            user, session = get_current_session()
            if not user:
                if session and session.get('revoked_reason'):
                    return jsonify({'error': 'session_revoked',
                                    'message': session['revoked_reason']}), 401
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
        user, session = get_current_session()
        if not user:
            if session and session.get('revoked_reason'):
                return jsonify({'error': 'session_revoked',
                                'message': session['revoked_reason']}), 401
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
            user, session = get_current_session()
            if not user:
                if session and session.get('revoked_reason'):
                    return jsonify({'error': 'session_revoked',
                                    'message': session['revoked_reason']}), 401
                return jsonify({'error': 'unauthorized'}), 401
            if user.get('banned'):
                return jsonify({'error': '账号已被封禁，如有疑问请联系站长'}), 403
            if user['role'] not in ('admin', 'moderator') or not user_can(user, perm):
                return jsonify({'error': 'forbidden'}), 403
            return f(user=user, *args, **kwargs)
        return wrapper
    return deco
