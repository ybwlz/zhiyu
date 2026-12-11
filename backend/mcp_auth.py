# -*- coding: utf-8 -*-
"""MCP token 鉴权（P2-26）：Flask 发 token 的路由与 MCP 服务共用这一份逻辑。

设计（见 docs/research-multiformat-mcp.md 4.3）：
- 一期只做每用户 API token，不上 OAuth 2.1；token 自带 scopes，默认只给读权限。
- 库里只存 token 的 SHA256，`token_prefix`（明文前 12 位）仅供展示与日志定位；
  明文只在创建时返回一次。日志里只记前 8 位。
- 写只开 create_note 落私有草稿箱（2026-12-11）：`notes:write` 须显式申请、
  默认不发；改/删/发布仍不开，确认机制（mcp_confirmations）留给将来的高危写。
"""
import hashlib
import hmac
import secrets
import time
from collections import deque

TOKEN_PREFIX = 'zhiyu_'
# 可发的 scope：默认只读（SCOPES_READ），notes:write 须显式申请。
SCOPES_READ = ('notes:read', 'folders:read')
SCOPES_ALL = ('notes:read', 'folders:read', 'notes:write')
DEFAULT_SCOPES = 'notes:read,folders:read'
AUDIENCE = 'zhiyu-mcp'  # 预留：二期 OAuth 2.1 时绑定 audience，防 token 透传


def hash_token(plaintext):
    return hashlib.sha256(plaintext.encode('utf-8')).hexdigest()


def new_token_plaintext():
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def normalize_scopes(scopes):
    """scopes 可以是 'a,b' 字符串或 list；返回去重后的 list（保持 SCOPES_ALL 的顺序）。"""
    if isinstance(scopes, str):
        parts = [s.strip() for s in scopes.split(',') if s.strip()]
    else:
        parts = [str(s).strip() for s in (scopes or []) if str(s).strip()]
    return [s for s in SCOPES_ALL if s in set(parts)]


def issue_mcp_token(conn, user_id, name, scopes=None, expires_days=None):
    """发一个 token。返回 dict（含明文 token，调用方只在创建响应里展示一次）。"""
    from datetime import datetime, timedelta
    scopes = normalize_scopes(scopes) or list(SCOPES_READ)
    plaintext = new_token_plaintext()
    expires_at = None
    if expires_days:
        expires_at = datetime.now() + timedelta(days=int(expires_days))
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO mcp_tokens
               (user_id, name, token_hash, token_prefix, scopes, audience, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s)""",
            (user_id, (name or '默认')[:64], hash_token(plaintext), plaintext[:12],
             ','.join(scopes), AUDIENCE, expires_at))
        token_id = cur.lastrowid
    conn.commit()
    return {
        'id': token_id, 'token': plaintext, 'name': (name or '默认')[:64],
        'scopes': scopes, 'token_prefix': plaintext[:12],
        'expires_at': expires_at.isoformat() if expires_at else None,
    }


def verify_mcp_token(conn, plaintext):
    """校验 Bearer token。返回 {'user': {...}, 'token': {...}}，无效/过期/已吊销返回 None。

    租户与用户只从 token 里解析，绝不从调用方传来的参数里取。
    """
    if not plaintext or not isinstance(plaintext, str):
        return None
    computed = hash_token(plaintext)
    with conn.cursor() as cur:
        cur.execute(
            """SELECT t.id AS token_id, t.user_id, t.scopes, t.token_prefix,
                      t.token_hash, t.expires_at, t.revoked_at,
                      u.username, u.role, u.nickname, u.banned, u.cancelled_at
               FROM mcp_tokens t JOIN users u ON u.id = t.user_id
               WHERE t.token_hash = %s""",
            (computed,))
        row = cur.fetchone()
    if not row:
        return None
    # 查库已按 hash 精确匹配；再用 compare_digest 对库里存的 hash 做一次恒时比较。
    if not hmac.compare_digest(computed, row['token_hash']):
        return None
    if row.get('revoked_at') is not None:
        return None
    # 与登录 token 同口径：封禁/已注销账号的 MCP token 一律失效
    # （此前只查吊销/过期，封禁后旧 token 还能读写）。
    if row.get('banned') or row.get('cancelled_at') is not None:
        return None
    exp = row.get('expires_at')
    if exp is not None:
        from datetime import datetime
        if isinstance(exp, str):
            try:
                exp = datetime.fromisoformat(exp)
            except ValueError:
                return None
        if exp <= datetime.now():
            return None
    return {
        'user': {'id': row['user_id'], 'username': row['username'],
                 'role': row['role'], 'nickname': row['nickname']},
        'token': {'id': row['token_id'], 'scopes': row['scopes'],
                  'token_prefix': row['token_prefix']},
    }


def touch_mcp_token(conn, token_id):
    """更新最后使用时间与调用次数（best-effort，失败不抛）。"""
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE mcp_tokens SET last_used_at = NOW(), call_count = call_count + 1 WHERE id = %s",
                (token_id,))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass


def revoke_mcp_token(conn, token_id, user_id):
    """吊销自己的 token（软吊销）。返回是否命中一行。"""
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE mcp_tokens SET revoked_at = NOW() WHERE id = %s AND user_id = %s AND revoked_at IS NULL",
            (token_id, user_id))
        hit = cur.rowcount > 0
    conn.commit()
    return hit


# ── 写操作确认机制（接口已留好，改/删/发布类写工具上线时再接） ──────
def create_confirmation(conn, token_id, action, payload):
    """建一条待确认记录（写/删/分享操作上线后，工具先建记录、等用户在站内点确认才执行）。"""
    import json
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO mcp_confirmations (token_id, action, payload, status)
               VALUES (%s, %s, %s, 'pending')""",
            (token_id, action, json.dumps(payload, ensure_ascii=False)))
        cid = cur.lastrowid
    conn.commit()
    return cid


def get_confirmation(conn, cid):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, token_id, action, payload, status, created_at, decided_at "
            "FROM mcp_confirmations WHERE id = %s", (cid,))
        return cur.fetchone()


class TokenRateLimiter:
    """每 token 每分钟 N 次（内存滑动窗口，单进程够用；多副本部署时要换共享存储）。"""

    def __init__(self, limit=60, window=60):
        self.limit = limit
        self.window = window
        self._hits = {}  # token_id -> deque[float]

    def allow(self, token_id):
        now = time.monotonic()
        q = self._hits.setdefault(token_id, deque())
        while q and q[0] <= now - self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True
