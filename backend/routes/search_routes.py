# -*- coding: utf-8 -*-
"""全文搜索接口（P2-24）：GET /api/search?q=关键词&scope=mixed|mine|public&type=&folder_id=&limit=
实现在 search.py（方言抽象：生产 MySQL 走 FULLTEXT+ngram，本地 MariaDB 走 LIKE 兜底）。
"""
from flask import Blueprint, request, jsonify

from db import get_conn
from auth import get_current_user
from search import run_search, MAX_Q_LEN, DEFAULT_LIMIT, MAX_LIMIT

bp = Blueprint('search', __name__)


@bp.route('/api/search', methods=['GET'])
def search_notes():
    try:
        user = get_current_user()
        q = request.args.get('q', '')
        if not q.strip():
            return jsonify({'error': '请输入关键词'}), 400
        if len(q) > MAX_Q_LEN:
            return jsonify({'error': '关键词太长，最多 100 字'}), 400
        scope = request.args.get('scope', 'mixed').strip()
        if scope not in ('mixed', 'mine', 'public'):
            scope = 'mixed'
        type_filter = request.args.get('type', '').strip()
        folder_filter = request.args.get('folder_id', '').strip()
        try:
            limit = int(request.args.get('limit', DEFAULT_LIMIT))
        except (TypeError, ValueError):
            limit = DEFAULT_LIMIT
        limit = max(1, min(MAX_LIMIT, limit))
        conn = get_conn()
        try:
            rows, engine, terms, total = run_search(
                conn, q, scope=scope, user=user,
                type_filter=type_filter, folder_filter=folder_filter, limit=limit)
        finally:
            conn.close()
        return jsonify({'results': rows, 'total': total, 'engine': engine, 'terms': terms})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500
