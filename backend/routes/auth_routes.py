# -*- coding: utf-8 -*-
"""认证：邮箱验证码注册 / 登录 / 改密 / 换绑 / 修改 ID / me / logout"""
from flask import Blueprint, request, jsonify
import re
import secrets
import hmac
from datetime import datetime, timedelta
import pymysql
import threading
from werkzeug.security import generate_password_hash, check_password_hash

from config import DEV_MODE, SMTP_HOST, SMTP_USER
from db import get_conn
from auth import (EMAIL_CODES, CODE_TTL, CODE_RESEND, CODE_MAX_TRIES,
                  send_email_code, issue_token, issue_token_with_info, BROWSER_COOKIE,
                  get_current_user, get_current_session,
                  current_bearer_token, require_login, client_ip)
from utils import gen_public_id, mask_email
import login_guard

bp = Blueprint('auth', __name__)

# ── 默认昵称：暖词 +“的小屿”，重名加随机数字后缀 ──
# yao 2026-12-02：QQ 邮箱注册的新用户昵称不能直接是 QQ 号（2209176400
# 杵在主页上很难看）。注册时用户没填昵称就自动生成一个友好的默认
# 昵称；只影响新注册，老用户昵称不动。
_NICK_WORDS = ['晨光', '云朵', '微风', '书香', '星野', '青禾', '晚风', '清风']


def _gen_default_nickname(cur):
    """生成一个未被占用的默认昵称：<暖词>的小屿。

    先试不带后缀的；被占了就加 4 位随机数字后缀再试（最多 20 次）。
    """
    word = secrets.choice(_NICK_WORDS)
    base = f'{word}的小屿'
    cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE nickname=%s", (base,))
    if cur.fetchone()['cnt'] == 0:
        return base
    for _ in range(20):
        cand = f'{base}{secrets.randbelow(9000) + 1000}'
        cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE nickname=%s", (cand,))
        if cur.fetchone()['cnt'] == 0:
            return cand
    return f'{base}{secrets.token_hex(3)}'

# ── 登录/注册防刷（login_guard：账号+IP 计数、图形验证码、临时锁定） ──
CODE_SEND_IP = {}  # 客户端 ip -> {'last': datetime, 'hour': [datetime]}


def _client_ip():
    # 真实 IP 口径见 auth.client_ip：不信客户端自带 XFF 首段（可伪造
    # 轮换绕过发码限流/登录防刷），只认反代写的 X-Real-IP。
    return client_ip()


def _guard_keys(account):
    ip = _client_ip()
    return f'login:{account}|{ip}', f'login-ip:{ip}'


def _captcha_gate(key, data, captcha_after=login_guard.CAPTCHA_AFTER):
    """需要验证码时校验；返回错误响应或 None。答错/没答都算一次失败。"""
    _locked, needed = login_guard.state(key, captcha_after=captcha_after)
    if not needed:
        return None
    if login_guard.verify_captcha(data.get('captcha_id'), data.get('captcha')):
        return None
    return jsonify({'error': '请输入图片里的验证码', 'captcha_required': True}), 400


def _session_payload(session, current_session_id=None):
    def fmt(v):
        return v.strftime('%Y-%m-%d %H:%M:%S') if hasattr(v, 'strftime') else v
    return {
        'session_id': session.get('session_id'),
        'device_name': session.get('device_name') or '未知设备',
        'platform': session.get('platform') or '',
        'device_category': session.get('device_category') or '',
        'ip_address': session.get('ip_address') or '',
        'created_at': fmt(session.get('created_at')),
        'last_seen_at': fmt(session.get('last_seen_at')),
        'expires_at': fmt(session.get('expires_at')),
        'is_current': bool(current_session_id and
                           session.get('session_id') == current_session_id),
    }


def _issued_session_payload(token):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT session_id, device_name, platform, ip_address, device_category,
                          created_at, last_seen_at, expires_at
                   FROM tokens WHERE token=%s""", (token,))
            session = cur.fetchone()
    finally:
        conn.close()
    if not session:
        return None
    return _session_payload(session, session.get('session_id'))


def _login_response(user):
    """登录响应：本人邮箱只脱敏显示；网页端下发浏览器 cookie 认同一浏览器。"""
    token, seat = issue_token_with_info(user['username'])
    resp = jsonify({'token': token, 'session': _issued_session_payload(token),
                    'seat': seat, 'user': {
        'id': user['id'], 'username': user['username'], 'role': user['role'],
        'nickname': user['nickname'], 'email': mask_email(user['email']),
        'email_masked': mask_email(user['email']),
        'avatar': user['avatar'], 'avatar_index': user['avatar_index'],
        'cover': user['cover'], 'public_id': user['public_id']}})
    if seat.get('device_category') == 'web' and seat.get('browser_id'):
        resp.set_cookie(BROWSER_COOKIE, seat['browser_id'],
                        max_age=365 * 24 * 3600, httponly=True,
                        samesite='Lax', path='/')
    return resp
@bp.route('/api/auth/captcha', methods=['GET'])
def auth_captcha():
    cid, image = login_guard.issue_captcha()
    return jsonify({'captcha_id': cid, 'image': image})


def _sfield(data, key):
    """取字符串字段：非字符串（数字/数组/对象）一律当空串，走各路由
    原有的格式校验回 400 人话，不在 .strip()/len() 上炸 500。"""
    v = data.get(key) if isinstance(data, dict) else None
    return v if isinstance(v, str) else ''

# 发码检查+占位须原子：并发双发同一邮箱只许一封出去，另一封 429，
# 否则后发的码覆盖先发的，用户收到两封只有一封能用。
_CODE_SEND_LOCK = threading.Lock()


def _prune_code_state(now):
    """限流/验证码字典防无界增长（轮换邮箱/IP 刷接口撑爆内存）。
    只在体积超阈值时扫一遍过期项，平时零开销。"""
    if len(CODE_SEND_IP) > 4096:
        for ip in [k for k, v in CODE_SEND_IP.items()
                   if not v.get('hour')
                   or now - max(v['hour']) >= timedelta(hours=1)]:
            CODE_SEND_IP.pop(ip, None)
    if len(EMAIL_CODES) > 4096:
        for em in [k for k, v in EMAIL_CODES.items()
                   if v.get('expires') and v['expires'] < now]:
            EMAIL_CODES.pop(em, None)


@bp.route('/api/auth/send-code', methods=['POST'])
def auth_send_code():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('email'), str):
        return jsonify({'error': '邮箱格式不正确'}), 400
    email = data['email'].strip().lower()
    if not re.match(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$', email):
        return jsonify({'error': '邮箱格式不正确'}), 400
    now = datetime.now()
    ip = _client_ip()
    with _CODE_SEND_LOCK:
        _prune_code_state(now)
        # IP 维度限流：同一 IP 5 秒内只能发一次、1 小时最多 30 次
        ip_prev = CODE_SEND_IP.get(ip) or {'last': None, 'hour': []}
        if ip_prev['last'] and now - ip_prev['last'] < timedelta(seconds=5):
            return jsonify({'error': '发送太频繁，请稍后再试'}), 429
        hour = [t for t in ip_prev.get('hour', [])
                if now - t < timedelta(hours=1)]
        if len(hour) >= 30:
            return jsonify({'error': '发送太频繁，请稍后再试'}), 429
        prev = EMAIL_CODES.get(email)
        if prev and prev['last_sent'] and now - prev['last_sent'] < CODE_RESEND:
            # 被邮箱冷却挡下的请求不吃 IP 名额（先查后记，两边都过才记）
            return jsonify({'error': '发送太频繁，请 60 秒后再试'}), 429
        hour.append(now)
        CODE_SEND_IP[ip] = {'last': now, 'hour': hour}
        code = f'{secrets.randbelow(1000000):06d}'
        EMAIL_CODES[email] = {'code': code, 'expires': now + CODE_TTL,
                              'last_sent': now}
    sent = send_email_code(email, code)
    if not sent and SMTP_HOST and SMTP_USER:
        # 生产 SMTP 发失败：撤掉占位，用户可立刻重试，不被 60 秒
        # 冷却挡在门外等一封根本没发出去的信。开发模式未配 SMTP
        # 时 sent 恒 False 且靠 dev_code 调试，保留记录。
        with _CODE_SEND_LOCK:
            cur = EMAIL_CODES.get(email)
            if cur and cur.get('code') == code:
                EMAIL_CODES.pop(email, None)
    resp = {'success': True, 'sent': sent}
    # 仅「开发模式 + 未配置 SMTP（本地发不出信）」才回显验证码；配了 SMTP（生产）即使 DEV_MODE=1 也严格不返回
    if not sent and DEV_MODE and not (SMTP_HOST and SMTP_USER):
        print(f'[DEV] 验证码 for {email}: {code}')
        resp['dev_code'] = code  # 仅开发模式返回，方便本地测试
    return jsonify(resp)

@bp.route('/api/auth/register', methods=['POST'])
def auth_register():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    email = _sfield(data, 'email').strip().lower()
    password = _sfield(data, 'password')
    code = _sfield(data, 'code').strip()
    nickname = _sfield(data, 'nickname').strip()
    if not re.match(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$', email):
        return jsonify({'error': '邮箱格式不正确'}), 400
    reg_key = f'register:{_client_ip()}'
    locked, _need = login_guard.state(
        reg_key, captcha_after=login_guard.REGISTER_CAPTCHA_AFTER)
    if locked:
        return jsonify({'error': login_guard.human_lock_message(locked),
                        'retry_after_seconds': locked}), 429
    gate = _captcha_gate(reg_key, data,
                         captcha_after=login_guard.REGISTER_CAPTCHA_AFTER)
    if gate:
        login_guard.record_fail(reg_key,
                                lock_after=login_guard.REGISTER_LOCK_AFTER,
                                lock_minutes=login_guard.REGISTER_LOCK_MINUTES)
        return gate
    login_guard.record_fail(reg_key,
                            lock_after=login_guard.REGISTER_LOCK_AFTER,
                            lock_minutes=login_guard.REGISTER_LOCK_MINUTES)
    if len(password) < 6:
        return jsonify({'error': '密码至少 6 位'}), 400
    rec = EMAIL_CODES.get(email)
    if not rec or rec['expires'] < datetime.now():
        return jsonify({'error': '验证码已过期，请重新获取'}), 400
    if not hmac.compare_digest(rec['code'], code):
        rec['tries'] = rec.get('tries', 0) + 1
        if rec['tries'] >= CODE_MAX_TRIES:
            EMAIL_CODES.pop(email, None)
            return jsonify({'error': '验证码错误次数过多，请重新获取'}), 400
        return jsonify({'error': '验证码错误'}), 400
    # username 自动生成（邮箱前缀，冲突加短随机串），内部标识用
    base = email.split('@')[0]
    username = base[:40]
    username = re.sub(r'[^A-Za-z0-9_]', '_', username) or 'user'
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM users")
            is_first = cur.fetchone()['cnt'] == 0
            role = 'admin' if is_first else 'user'
            final_user = username
            if not is_first:
                cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE username=%s", (final_user,))
                if cur.fetchone()['cnt'] > 0:
                    final_user = f'{username[:32]}_{secrets.token_hex(3)}'
            # 没填昵称就生成默认昵称（<暖词>的小屿），不再把邮箱前缀/QQ 号当昵称
            final_nick = nickname or _gen_default_nickname(cur)
            cur.execute(
                "INSERT INTO users (username, password_hash, role, nickname, email, email_verified, public_id) VALUES (%s, %s, %s, %s, %s, 1, %s)",
                (final_user, generate_password_hash(password), role, final_nick, email, gen_public_id())
            )
            new_id = cur.lastrowid
            # AI 官方账号自动关注新用户
            cur.execute("INSERT IGNORE INTO follows (follower_id, followee_id) SELECT id, %s FROM users WHERE username='ai'", (new_id,))
        conn.commit()
        EMAIL_CODES.pop(email, None)
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({'error': '该邮箱已注册'}), 409
    finally:
        conn.close()
    return jsonify({'success': True, 'role': role})

@bp.route('/api/auth/code-login', methods=['POST'])
def auth_code_login():
    """验证码登录即注册：邮箱+验证码。首次使用自动创建账号（须同意条款）；老用户直接登录"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    email = _sfield(data, 'email').strip().lower()
    code = _sfield(data, 'code').strip()
    agree = data.get('agree') is True
    if not re.match(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$', email):
        return jsonify({'error': '邮箱格式不正确'}), 400
    rec = EMAIL_CODES.get(email)
    if not rec or rec['expires'] < datetime.now():
        return jsonify({'error': '验证码已过期，请重新获取'}), 400
    if not hmac.compare_digest(rec['code'], code):
        rec['tries'] = rec.get('tries', 0) + 1
        if rec['tries'] >= CODE_MAX_TRIES:
            EMAIL_CODES.pop(email, None)
            return jsonify({'error': '验证码错误次数过多，请重新获取'}), 400
        return jsonify({'error': '验证码错误'}), 400
    # 先查用户、校验条款（此时不消费验证码，未勾选可重试）
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, password_hash, role, nickname, email, avatar, avatar_index, cover, public_id, cancelled_at FROM users WHERE email=%s",
                (email,)
            )
            user = cur.fetchone()
            if user and user.get('cancelled_at'):
                # 已注销账号：验证码登录同样拒绝（验证码只证明邮箱归属，不复活账号）
                return jsonify({'error': '该账号已注销，无法登录'}), 403
            if not user:
                # 首次使用：自动创建账号（需已同意条款）；无密码，登录后可在设置中设置密码
                if not agree:
                    return jsonify({'error': '请先阅读并同意《服务条款》和《隐私协议》'}), 400
                base = email.split('@')[0]
                username = re.sub(r'[^A-Za-z0-9_]', '_', base[:40]) or 'user'
                cur.execute("SELECT COUNT(*) AS cnt FROM users")
                is_first = cur.fetchone()['cnt'] == 0
                role = 'admin' if is_first else 'user'
                final_user = username
                if not is_first:
                    cur.execute("SELECT COUNT(*) AS cnt FROM users WHERE username=%s", (final_user,))
                    if cur.fetchone()['cnt'] > 0:
                        final_user = f'{username[:32]}_{secrets.token_hex(3)}'
                # 首次使用自动建号：昵称也走默认昵称生成，不再把邮箱前缀/QQ 号当昵称
                cur.execute(
                    "INSERT INTO users (username, password_hash, role, nickname, email, email_verified, public_id) VALUES (%s, %s, %s, %s, %s, 1, %s)",
                    (final_user, '', role, _gen_default_nickname(cur), email, gen_public_id())
                )
                new_id = cur.lastrowid
                # AI 官方账号自动关注新用户
                cur.execute("INSERT IGNORE INTO follows (follower_id, followee_id) SELECT id, %s FROM users WHERE username='ai'", (new_id,))
                conn.commit()
                cur.execute(
                    "SELECT id, username, password_hash, role, nickname, email, avatar, avatar_index, cover, public_id FROM users WHERE id=%s",
                    (new_id,)
                )
                user = cur.fetchone()
    finally:
        conn.close()
    # 登录/建号成功后才消费验证码
    EMAIL_CODES.pop(email, None)
    return _login_response(user)

@bp.route('/api/auth/login', methods=['POST'])
def auth_login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    raw = (_sfield(data, 'email') or _sfield(data, 'username')).strip()
    password = _sfield(data, 'password')
    # 邮箱不区分大小写；用户名区分大小写（修复大写用户名无法登录）
    email_part = raw.lower()
    acct_key, ip_key = _guard_keys(email_part)
    for key, ca in ((acct_key, login_guard.CAPTCHA_AFTER),
                    (ip_key, login_guard.IP_CAPTCHA_AFTER)):
        locked, _need = login_guard.state(key, captcha_after=ca)
        if locked:
            return jsonify({'error': login_guard.human_lock_message(locked),
                            'retry_after_seconds': locked,
                            'captcha_required': True}), 429
    _l1, need_acct = login_guard.state(acct_key)
    _l2, need_ip = login_guard.state(
        ip_key, captcha_after=login_guard.IP_CAPTCHA_AFTER)
    gate = None
    if (need_acct or need_ip) and not login_guard.verify_captcha(
            data.get('captcha_id'), data.get('captcha')):
        gate = (jsonify({'error': '请输入图片里的验证码',
                         'captcha_required': True}), 400)
    if gate:
        login_guard.record_fail(acct_key)
        login_guard.record_fail(ip_key, lock_after=login_guard.IP_LOCK_AFTER)
        return gate
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, username, password_hash, role, nickname, email, avatar, avatar_index, cover, public_id, cancelled_at FROM users WHERE email=%s OR username=%s",
                (email_part, raw)
            )
            user = cur.fetchone()
    finally:
        conn.close()

    if not user or not user['password_hash'] or not check_password_hash(user['password_hash'], password):
        login_guard.record_fail(acct_key)
        login_guard.record_fail(ip_key, lock_after=login_guard.IP_LOCK_AFTER)
        locked, need = login_guard.state(acct_key)
        if locked:
            return jsonify({'error': login_guard.human_lock_message(locked),
                            'retry_after_seconds': locked,
                            'captcha_required': True}), 429
        return jsonify({'error': '账号或密码错误',
                        'captcha_required': need}), 401
    # 密码无误才告知注销状态（密码错仍回通用文案，不给探测注销状态留口子）
    if user.get('cancelled_at'):
        return jsonify({'error': '该账号已注销，无法登录'}), 403
    login_guard.record_success(acct_key)
    return _login_response(user)

@bp.route('/api/auth/change-password', methods=['POST'])
@require_login
def auth_change_password(user=None):
    # 修改密码：校验旧密码后更新
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    old_pw = _sfield(data, 'old_password')
    new_pw = _sfield(data, 'new_password')
    if len(new_pw) < 6:
        return jsonify({'error': '新密码至少 6 位'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT password_hash FROM users WHERE id=%s', (user['id'],))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '账号不存在'}), 400
            # 未设置过密码（验证码注册用户）：免旧密码直接设置
            if row['password_hash'] and not check_password_hash(row['password_hash'], old_pw):
                return jsonify({'error': '旧密码不正确'}), 400
            if row['password_hash'] and new_pw == old_pw:
                return jsonify({'error': '新密码和当前密码一样，换一个不同的'}), 400
            cur.execute('UPDATE users SET password_hash=%s WHERE id=%s',
                        (generate_password_hash(new_pw), user['id']))
            # 改密后其他设备立即下线，本机保留，避免盗号者继续在线。
            cur.execute('DELETE FROM tokens WHERE user_id=%s AND token<>%s',
                        (user['id'], current_bearer_token()))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

@bp.route('/api/auth/reset-password', methods=['POST'])
def auth_reset_password():
    # 忘记密码：邮箱验证码 + 新密码（无需登录）。复用 send-code 的验证码机制。
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    email = _sfield(data, 'email').strip().lower()
    code = _sfield(data, 'code').strip()
    new_pw = _sfield(data, 'new_password')
    if not re.match(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$', email):
        return jsonify({'error': '邮箱格式不正确'}), 400
    if len(new_pw) < 6:
        return jsonify({'error': '新密码至少 6 位'}), 400
    rec = EMAIL_CODES.get(email)
    if not rec or rec['expires'] < datetime.now():
        return jsonify({'error': '验证码已过期，请重新获取'}), 400
    if not hmac.compare_digest(rec['code'], code):
        rec['tries'] = rec.get('tries', 0) + 1
        if rec['tries'] >= CODE_MAX_TRIES:
            EMAIL_CODES.pop(email, None)
            return jsonify({'error': '验证码错误次数过多，请重新获取'}), 400
        return jsonify({'error': '验证码错误'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username FROM users WHERE email=%s", (email,))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '该邮箱未注册账号'}), 400
            cur.execute('UPDATE users SET password_hash=%s WHERE id=%s',
                        (generate_password_hash(new_pw), row['id']))
            # 找回密码后旧登录全部失效，必须用新密码重新登录；
            # 外部接入（MCP）令牌同属登录凭证，一并撤销。
            cur.execute('DELETE FROM tokens WHERE user_id=%s', (row['id'],))
            try:
                cur.execute("UPDATE mcp_tokens SET revoked_at=NOW() "
                            "WHERE user_id=%s AND revoked_at IS NULL",
                            (row['id'],))
            except Exception:
                pass
        conn.commit()
        EMAIL_CODES.pop(email, None)
        # 重置成功后解除该账号的登录锁定（免得刚改完密码还被锁着）
        login_guard.clear_account(email)
        login_guard.clear_account((row['username'] or '').lower())
    finally:
        conn.close()
    return jsonify({'success': True})

@bp.route('/api/auth/update-email', methods=['POST'])
@require_login
def auth_update_email(user=None):
    """绑定/更换邮箱：校验邮箱验证码后更新（邮箱唯一）"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对'}), 400
    email = data.get('email') or ''
    code = data.get('code') or ''
    if not isinstance(email, str) or not isinstance(code, str):
        return jsonify({'error': '邮箱和验证码要是文字'}), 400
    email = email.strip().lower()
    code = code.strip()
    if not re.match(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$', email):
        return jsonify({'error': '邮箱格式不正确'}), 400
    # 换成自己现在的邮箱：先明说，不烧验证码也不假装换成功
    conn0 = get_conn()
    try:
        with conn0.cursor() as cur:
            cur.execute("SELECT email FROM users WHERE id=%s", (user['id'],))
            _me = cur.fetchone()
    finally:
        conn0.close()
    if _me and (_me.get('email') or '').strip().lower() == email:
        return jsonify({'error': '这就是你现在的邮箱，不用换'}), 400
    rec = EMAIL_CODES.get(email)
    if not rec or rec['expires'] < datetime.now():
        return jsonify({'error': '验证码已过期，请重新获取'}), 400
    if not hmac.compare_digest(rec['code'], code):
        rec['tries'] = rec.get('tries', 0) + 1
        if rec['tries'] >= CODE_MAX_TRIES:
            EMAIL_CODES.pop(email, None)
            return jsonify({'error': '验证码错误次数过多，请重新获取'}), 400
        return jsonify({'error': '验证码错误'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE email=%s AND id<>%s", (email, user['id']))
            if cur.fetchone():
                return jsonify({'error': '该邮箱已被其他账号使用'}), 409
            cur.execute("UPDATE users SET email=%s, email_verified=1 WHERE id=%s", (email, user['id']))
        conn.commit()
        EMAIL_CODES.pop(email, None)
    except pymysql.err.IntegrityError:
        # 并发下两人同绑一邮箱：唯一键兜底，明说被占用不 500
        conn.rollback()
        return jsonify({'error': '该邮箱已被其他账号使用'}), 409
    finally:
        conn.close()
    return jsonify({'success': True, 'email': mask_email(email), 'email_masked': mask_email(email)})

@bp.route('/api/auth/update-username', methods=['POST'])
@require_login
def auth_update_username(user=None):
    """修改 ID（@用户名）：字母数字下划线 3-32 位，每月仅可修改一次"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = {}
    username = _sfield(data, 'username').strip()
    if not re.match(r'^[A-Za-z0-9_]{3,32}$', username):
        return jsonify({'error': 'ID 仅限字母、数字、下划线，长度 3-32 位'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT username, username_changed_at FROM users WHERE id=%s", (user['id'],))
            row = cur.fetchone()
            if row and (row['username'] or '').lower() == username.lower():
                return jsonify({'error': '新 ID 和现在的一样，不用改，也不会占用本月次数'}), 400
            last = row['username_changed_at']
            if last:
                days = (datetime.now() - last).days
                if days < 30:
                    return jsonify({'error': f'每月只能修改一次 ID，还需 {30 - days} 天'}), 400
            cur.execute("SELECT id FROM users WHERE username=%s AND id<>%s", (username, user['id']))
            if cur.fetchone():
                return jsonify({'error': '该 ID 已被其他人使用'}), 409
            cur.execute("UPDATE users SET username=%s, username_changed_at=NOW() WHERE id=%s", (username, user['id']))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'username': username})

@bp.route('/api/auth/me', methods=['GET'])
def auth_me():
    user, session = get_current_session()
    if not user:
        if session and session.get('revoked_reason'):
            return jsonify({'error': 'session_revoked',
                            'message': session['revoked_reason']}), 401
        return jsonify({'error': 'unauthorized'}), 401
    # 本人邮箱只脱敏显示，不回明文（安全红线）
    user['email'] = mask_email(user.get('email'))
    user['email_masked'] = user['email']
    user.pop('admin_perms', None)
    # 附带是否已设置密码（验证码注册的无密码用户据此提示设置密码）
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash FROM users WHERE id=%s", (user['id'],))
            row = cur.fetchone()
            user['has_password'] = bool(row and row['password_hash'])
    finally:
        conn.close()
    user['session'] = _session_payload(session, session.get('session_id'))
    return jsonify(user)


@bp.route('/api/auth/refresh', methods=['POST'])
def auth_refresh():
    """静默续期：get_current_session 已按滑动口径延长有效期。"""
    user, session = get_current_session()
    if not user:
        return jsonify({'error': 'unauthorized'}), 401
    return jsonify({
        'success': True,
        'session': _session_payload(session, session.get('session_id')),
    })


@bp.route('/api/auth/sessions', methods=['GET'])
@require_login
def auth_sessions(user=None):
    _me, current = get_current_session()
    current_id = current.get('session_id') if current else None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT session_id, device_name, platform, ip_address, device_category,
                          created_at, last_seen_at, expires_at
                   FROM tokens
                   WHERE user_id=%s AND expires_at >= NOW()
                   ORDER BY last_seen_at DESC, created_at DESC""",
                (user['id'],))
            rows = cur.fetchall()
    finally:
        conn.close()
    return jsonify({
        'sessions': [_session_payload(r, current_id) for r in rows],
    })


@bp.route('/api/auth/sessions/<session_id>', methods=['DELETE'])
@require_login
def auth_revoke_session(session_id, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                'DELETE FROM tokens WHERE user_id=%s AND session_id=%s',
                (user['id'], session_id))
            deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if not deleted:
        return jsonify({'error': '登录设备不存在'}), 404
    return jsonify({'success': True})


@bp.route('/api/auth/sessions/revoke-others', methods=['POST'])
@require_login
def auth_revoke_other_sessions(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                'DELETE FROM tokens WHERE user_id=%s AND token<>%s',
                (user['id'], current_bearer_token()))
            deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'revoked': deleted})


@bp.route('/api/auth/logout', methods=['POST'])
def auth_logout():
    token = current_bearer_token()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tokens WHERE token=%s", (token,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})
