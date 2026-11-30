# -*- coding: utf-8 -*-
"""MCP token 管理接口（P2-26）：登录用户发 token / 查自己的 token / 吊销。
明文 token 只在 POST 创建成功时返回一次，GET 列表里只有 token_prefix。
写 scope（notes:write）本期发不出来——写工具未上线，见 docs/mcp.md。
"""
from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login
from mcp_auth import (
    issue_mcp_token, revoke_mcp_token, normalize_scopes,
    SCOPES_READ, SCOPES_ALL,
)

bp = Blueprint('mcp', __name__)

MAX_TOKENS_PER_USER = 10


def _public_token_row(row):
    return {
        'id': row['id'], 'name': row['name'], 'scopes': row['scopes'],
        'token_prefix': row['token_prefix'],
        'expires_at': str(row['expires_at']) if row.get('expires_at') else None,
        'revoked_at': str(row['revoked_at']) if row.get('revoked_at') else None,
        'call_count': row['call_count'],
        'last_used_at': str(row['last_used_at']) if row.get('last_used_at') else None,
        'created_at': str(row['created_at']),
    }


@bp.route('/api/mcp/tokens', methods=['POST'])
@require_login
def create_mcp_token(user=None):
    try:
        data = request.get_json(silent=True) or {}
        name = (data.get('name') or '默认').strip() or '默认'
        scopes = normalize_scopes(data.get('scopes'))
        if not scopes:
            scopes = list(SCOPES_READ)
        # 写权限本期未开放：任何包含 notes:write 的请求都拒绝，不静默降级。
        if 'notes:write' in (data.get('scopes') or []):
            return jsonify({'error': '写权限本期未开放（写工具需人工确认机制，见 docs/mcp.md）'}), 400
        unknown = [s for s in (data.get('scopes') or []) if s not in SCOPES_ALL]
        if unknown:
            return jsonify({'error': '未知的 scope：' + ','.join(unknown)}), 400
        expires_days = data.get('expires_days')
        if expires_days is not None:
            try:
                expires_days = int(expires_days)
            except (TypeError, ValueError):
                return jsonify({'error': 'expires_days 须为整数天数'}), 400
            if not 1 <= expires_days <= 365:
                return jsonify({'error': 'expires_days 须在 1~365 天之间'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM mcp_tokens WHERE user_id=%s AND revoked_at IS NULL",
                    (user['id'],))
                if (cur.fetchone() or {}).get('c', 0) >= MAX_TOKENS_PER_USER:
                    return jsonify({'error': '每人最多 10 个有效 token，先吊销旧的再建'}), 400
            result = issue_mcp_token(conn, user['id'], name, scopes, expires_days)
        finally:
            conn.close()
        return jsonify({'success': True, **result}), 201
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/mcp/tokens', methods=['GET'])
@require_login
def list_mcp_tokens(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, name, scopes, token_prefix, expires_at, revoked_at,
                          call_count, last_used_at, created_at
                   FROM mcp_tokens WHERE user_id=%s ORDER BY created_at DESC""",
                (user['id'],))
            rows = [_public_token_row(r) for r in cur.fetchall()]
    finally:
        conn.close()
    return jsonify({'tokens': rows})


@bp.route('/api/mcp/tokens/<int:tid>', methods=['DELETE'])
@require_login
def delete_mcp_token(tid, user=None):
    conn = get_conn()
    try:
        hit = revoke_mcp_token(conn, tid, user['id'])
    finally:
        conn.close()
    if not hit:
        return jsonify({'error': 'token 不存在或已吊销'}), 404
    return jsonify({'success': True})


@bp.route('/api/mcp/status', methods=['GET'])
def mcp_status():
    return jsonify({
        'enabled': True,
        'endpoint': 'http://127.0.0.1:5100/mcp',
        'transport': 'Streamable HTTP (stateless)',
        'tools': ['search_notes', 'get_note', 'list_folders', 'get_daily_question', 'get_review_stats'],
        'write_enabled': False,
    })
