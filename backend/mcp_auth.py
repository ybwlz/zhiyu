# -*- coding: utf-8 -*-
"""MCP token 鉴权（P2-26）：Flask 发 token 的路由与 MCP 服务共用这一份逻辑。

设计（见 docs/research-multiformat-mcp.md 4.3）：
- 一期只做每用户 API token，不上 OAuth 2.1；token 自带 scopes。
- 权限两档（2026-12-12 yao 定）：只读 / 可修改，可修改含建草稿、改已发布
  （提修改稿待用户确认）、发布、出题等全部写工具，新接入默认开，
  用户可在 MCP 管理页关；存量接入保留原选择（旧 draft/publish 任一开
  即视为可修改）。提交宠物是独立开关，默认关（要上架审核，单独把关）。
- 库里只存 token 的 SHA256，`token_prefix`（明文前 12 位）仅供展示与日志定位；
  明文只在创建时返回一次。日志里只记前 8 位。
- 改已发布只提修改稿（doc_drafts），用户在知屿里红绿对比确认才替换，
  AI 不能自己确认；删除类工具不开。
"""
import hashlib
import hmac
import secrets
import time
from collections import deque

TOKEN_PREFIX = 'zhiyu_'
# 可发的 scope：只读档 = notes/folders/pets read；可修改档 =
# notes:write + notes:publish（写工具统一挂 notes:write，发布挂
# notes:publish，两者同开同关）。pets:submit 独立默认关。
SCOPES_READ = ('notes:read', 'folders:read', 'pets:read')
SCOPES_MODIFY = ('notes:write', 'notes:publish')
SCOPES_ALL = SCOPES_READ + SCOPES_MODIFY + ('pets:submit',)
AUDIT_RETENTION_DAYS = 90
DEFAULT_SCOPES = 'notes:read,folders:read,pets:read,notes:write,notes:publish'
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


def permissions_from_scopes(scopes):
    s = set(normalize_scopes(scopes))
    modify = bool(s & set(SCOPES_MODIFY))
    return {'read': 'notes:read' in s, 'modify': modify,
            'draft': modify, 'publish': modify,
            'pets_submit': 'pets:submit' in s}


def scopes_from_permissions(perms):
    out = []
    if perms.get('read'):
        out += ['notes:read', 'folders:read', 'pets:read']
    if perms.get('modify') or perms.get('draft') or perms.get('publish'):
        out += ['notes:write', 'notes:publish']
    if perms.get('pets_submit'):
        out.append('pets:submit')
    return out


def normalize_permissions(perms, fallback_scopes=None):
    """两档开关：只读默认开、可修改默认开（yao 2026-12-12），
    提交宠物默认关。旧客户端传 draft/publish 任一即视为可修改。"""
    if isinstance(perms, dict):
        if 'modify' in perms:
            modify = bool(perms.get('modify'))
        elif 'draft' in perms or 'publish' in perms:
            modify = bool(perms.get('draft') or perms.get('publish'))
        else:
            modify = True
        return {'read': bool(perms.get('read', True)),
                'modify': modify, 'draft': modify, 'publish': modify,
                'pets_submit': bool(perms.get('pets_submit', False))}
    if fallback_scopes:
        return permissions_from_scopes(fallback_scopes)
    return {'read': True, 'modify': True, 'draft': True, 'publish': True,
            'pets_submit': False}


def issue_mcp_token(conn, user_id, name, scopes=None, expires_days=None,
                    permissions=None):
    """发一个 token。返回 dict（含明文 token，调用方只在创建响应里展示一次）。"""
    from datetime import datetime, timedelta
    perms = normalize_permissions(permissions, scopes)
    scopes = scopes_from_permissions(perms)
    plaintext = new_token_plaintext()
    expires_at = None
    if expires_days:
        expires_at = datetime.now() + timedelta(days=int(expires_days))
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO mcp_tokens
               (user_id, name, token_hash, token_prefix, scopes,
                perm_read, perm_draft, perm_publish, perm_pets_submit,
                perm_modify,
                audience, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (user_id, (name or '默认')[:64], hash_token(plaintext), plaintext[:12],
             ','.join(scopes), int(perms['read']), int(perms['modify']),
             int(perms['modify']), int(perms['pets_submit']),
             int(perms['modify']), AUDIENCE, expires_at))
        token_id = cur.lastrowid
    conn.commit()
    return {
        'id': token_id, 'token': plaintext, 'name': (name or '默认')[:64],
        'scopes': scopes, 'permissions': perms,
        'token_prefix': plaintext[:12],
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
            """SELECT t.id AS token_id, t.user_id, t.name, t.scopes, t.token_prefix,
                      t.perm_read, t.perm_draft, t.perm_publish, t.perm_pets_submit,
                      t.perm_modify,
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
    # 权限以逐项开关为准（用户在管理页关掉后立刻生效），scopes 串只是同步副本
    modify = bool(row.get('perm_modify')) or bool(row.get('perm_draft')) \
        or bool(row.get('perm_publish'))
    perms = {'read': bool(row.get('perm_read')), 'modify': modify,
             'draft': modify, 'publish': modify,
             'pets_submit': bool(row.get('perm_pets_submit'))}
    return {
        'user': {'id': row['user_id'], 'username': row['username'],
                 'role': row['role'], 'nickname': row['nickname']},
        'token': {'id': row['token_id'], 'name': row.get('name') or '',
                  'scopes': ','.join(scopes_from_permissions(perms)),
                  'permissions': perms,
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


def summarize_args(args):
    """参数摘要：只记键名与长度/编号，绝不记标题、正文、搜索词等原文。"""
    if not isinstance(args, dict) or not args:
        return ''
    parts = []
    for k in sorted(args)[:8]:
        v = args[k]
        if k in ('folder_id', 'draft_id', 'limit', 'doc_id', 'series_id',
                 'plan_id', 'card_id', 'source_note_id') and isinstance(v, int):
            parts.append(f'{k}={v}')
        elif k == 'scope' and v in ('mixed', 'mine', 'public'):
            parts.append(f'scope={v}')
        elif isinstance(v, str):
            parts.append(f'{k}_len={len(v)}')
        elif isinstance(v, list):
            parts.append(f'{k}_n={len(v)}')
        else:
            parts.append(f'{k}=?')
    return ','.join(parts)[:255]


def record_audit(conn, user_id, token_id, client_name, tool_name,
                 success, duration_ms, args=None, error=''):
    """调用审计落库（best-effort）。保留 90 天，写入时顺手清过期行。"""
    try:
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO mcp_audit_logs
                   (user_id, token_id, client_name, tool_name, success,
                    duration_ms, args_summary, error_summary)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (user_id, token_id, (client_name or '')[:64],
                 (tool_name or '')[:64], int(bool(success)),
                 int(duration_ms or 0), summarize_args(args),
                 str(error or '')[:255]))
            cur.execute(
                "DELETE FROM mcp_audit_logs WHERE user_id=%s "
                "AND created_at < NOW() - INTERVAL %s DAY",
                (user_id, AUDIT_RETENTION_DAYS))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass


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
