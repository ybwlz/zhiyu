# -*- coding: utf-8 -*-
"""MCP token 鉴权（P2-26）：Flask 发 token 的路由与 MCP 服务共用这一份逻辑。

设计（见 docs/research-multiformat-mcp.md 4.3）：
- 一期只做每用户 API token，不上 OAuth 2.1；token 自带 scopes。
- 权限档位保持原样（2026-12-12 yao 纠正）：只读 / 可建草稿 / 可发布，
  改已发布文章归可建草稿这一类（可修改类），新接入三档默认全开，
  用户可在 MCP 管理页逐项关；存量接入保留原选择。提交宠物是独立
  开关，默认关（要上架审核，单独把关）。
- 库里只存 token 的 SHA256，`token_prefix`（明文前 12 位）仅供展示与日志定位；
  明文只在创建时返回一次。日志里只记前 8 位。
- 改已发布直接生效（2026-12-12 yao 定），不用用户确认；改前旧版进
  doc_versions 快照可回退，调用全记审计。删除类工具（删笔记/闪卡/题）
  归可建草稿这一档，但每次都要用户在 App 里批准才真删（2026-12-12）。
"""
import hashlib
import hmac
import secrets
import time
from collections import deque

TOKEN_PREFIX = 'zhiyu_'
# 可发的 scope：只读 = notes/folders/pets read；可建草稿（可修改类，
# 含改已发布、出题等写工具）= notes:write；可发布 = notes:publish。
# pets:submit 独立默认关。
SCOPES_READ = ('notes:read', 'folders:read', 'pets:read')
SCOPES_ALL = SCOPES_READ + ('notes:write', 'notes:publish', 'pets:submit')
AUDIT_RETENTION_DAYS = 90
DEFAULT_SCOPES = 'notes:read,folders:read,pets:read,notes:write,notes:publish'
AUDIENCE = 'zhiyu-mcp'  # 预留：二期 OAuth 2.1 时绑定 audience，防 token 透传


def parse_folder_ids(raw):
    """folder_ids 存 JSON 列表；空/null/坏数据 = []（不限文件夹）。"""
    if not raw:
        return []
    if isinstance(raw, (list, tuple)):
        vals = raw
    else:
        import json
        try:
            vals = json.loads(raw)
        except Exception:
            return []
    out = []
    for v in vals if isinstance(vals, list) else []:
        try:
            iv = int(v)
        except (TypeError, ValueError):
            continue
        if iv > 0 and iv not in out:
            out.append(iv)
    return out


def hash_token(plaintext):
    return hashlib.sha256(plaintext.encode('utf-8')).hexdigest()


def new_token_plaintext():
    return TOKEN_PREFIX + secrets.token_urlsafe(32)


def normalize_scopes(scopes):
    """scopes 可以是 'a,b' 字符串或 list；返回去重后的 list（保持 SCOPES_ALL 的顺序）。"""
    if isinstance(scopes, str):
        parts = [s.strip() for s in scopes.split(',') if s.strip()]
    elif isinstance(scopes, (list, tuple)):
        parts = [s.strip() for s in scopes
                 if isinstance(s, str) and s.strip()]
    else:
        parts = []
    return [s for s in SCOPES_ALL if s in set(parts)]


def permissions_from_scopes(scopes):
    s = set(normalize_scopes(scopes))
    return {'read': 'notes:read' in s,
            'draft': 'notes:write' in s,
            'publish': 'notes:publish' in s,
            'pets_submit': 'pets:submit' in s}


def scopes_from_permissions(perms):
    out = []
    if perms.get('read'):
        out += ['notes:read', 'folders:read', 'pets:read']
    if perms.get('draft'):
        out.append('notes:write')
    if perms.get('publish'):
        out.append('notes:publish')
    if perms.get('pets_submit'):
        out.append('pets:submit')
    return out


def normalize_permissions(perms, fallback_scopes=None):
    """档位保持原样：只读 / 可建草稿 / 可发布，新接入默认全开
    （yao 2026-12-12），提交宠物默认关。传了哪项以哪项为准；
    旧字段 modify 兼容为 draft+publish 同开同关。"""
    if isinstance(perms, dict):
        # 严格解析布尔："false"/"0" 是关，不是真值（agent 传字符串
        # 以前会反着把发布权申请下来）。
        def _b(v, default):
            if isinstance(v, bool):
                return v
            if isinstance(v, int) and v in (0, 1):
                return bool(v)
            if isinstance(v, str):
                s = v.strip().lower()
                if s in ('true', '1', 'yes'):
                    return True
                if s in ('false', '0', 'no', ''):
                    return False
            return default
        out = {'read': _b(perms.get('read', True), True),
               'draft': _b(perms.get('draft', True), True),
               'publish': _b(perms.get('publish', True), True),
               'pets_submit': _b(perms.get('pets_submit', False), False)}
        if 'modify' in perms and 'draft' not in perms \
                and 'publish' not in perms:
            out['draft'] = out['publish'] = _b(perms.get('modify'), True)
        return out
    if fallback_scopes:
        return permissions_from_scopes(fallback_scopes)
    return {'read': True, 'draft': True, 'publish': True,
            'pets_submit': False}


def _folder_ids_json(folder_ids):
    fids = parse_folder_ids(folder_ids)
    if not fids:
        return None
    import json
    return json.dumps(fids)


def issue_mcp_token(conn, user_id, name, scopes=None, expires_days=None,
                    permissions=None, folder_ids=None):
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
                folder_ids, audience, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (user_id, (name or '默认')[:64], hash_token(plaintext), plaintext[:12],
             ','.join(scopes), int(perms['read']), int(perms['draft']),
             int(perms['publish']), int(perms['pets_submit']),
             _folder_ids_json(folder_ids), AUDIENCE, expires_at))
        token_id = cur.lastrowid
    conn.commit()
    return {
        'id': token_id, 'token': plaintext, 'name': (name or '默认')[:64],
        'scopes': scopes, 'permissions': perms,
        'token_prefix': plaintext[:12],
        'folder_ids': parse_folder_ids(folder_ids),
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
                      t.folder_ids,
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
    perms = {'read': bool(row.get('perm_read')),
             'draft': bool(row.get('perm_draft')),
             'publish': bool(row.get('perm_publish')),
             'pets_submit': bool(row.get('perm_pets_submit'))}
    return {
        'user': {'id': row['user_id'], 'username': row['username'],
                 'role': row['role'], 'nickname': row['nickname']},
        'token': {'id': row['token_id'], 'name': row.get('name') or '',
                  'scopes': ','.join(scopes_from_permissions(perms)),
                  'permissions': perms,
                  'token_prefix': row['token_prefix'],
                  'folder_ids': parse_folder_ids(row.get('folder_ids'))},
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


def delete_mcp_token(conn, token_id, user_id):
    """真删自己的接入记录（2026-12-12 yao：撤销了删不掉）。

    只许删已撤销或已过期的；还有效的先撤销再删，避免误删活钥匙。
    返回 'deleted' / 'not_found' / 'active'。审计记录保留（只记摘要，
    token_id 悬空无妨，90 天自动清）。
    """
    with conn.cursor() as cur:
        cur.execute("SELECT revoked_at, expires_at FROM mcp_tokens "
                    "WHERE id=%s AND user_id=%s", (token_id, user_id))
        row = cur.fetchone()
        if not row:
            return 'not_found'
        from datetime import datetime
        exp = row.get('expires_at')
        expired = exp is not None and exp <= datetime.now()
        if not row.get('revoked_at') and not expired:
            return 'active'
        cur.execute("DELETE FROM mcp_tokens WHERE id=%s AND user_id=%s",
                    (token_id, user_id))
    conn.commit()
    return 'deleted'


# ── 破坏性确认机制（2026-12-12 接调用方）──────────────────────────
# 删除类工具先建 pending 记录、等用户在 App 里批准才真执行；拒绝/过期
# 不执行。改已发布不在此列（yao 定：直接生效、旧版快照回退）。
CONFIRM_TTL_DAYS = 7


def create_confirmation(conn, token_id, action, payload, user_id=None,
                        client_name='', summary='', expires_at=None):
    """建一条待确认记录。user_id 是批准权归属；summary 给用户看。"""
    import json
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO mcp_confirmations
               (token_id, user_id, client_name, action, payload, summary,
                status, expires_at)
               VALUES (%s, %s, %s, %s, %s, %s, 'pending', %s)""",
            (token_id, user_id, (client_name or '')[:64], action,
             json.dumps(payload, ensure_ascii=False),
             (summary or '')[:255], expires_at))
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
                 'plan_id', 'card_id', 'source_note_id', 'question_id',
                 'confirmation_id') and isinstance(v, int):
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
