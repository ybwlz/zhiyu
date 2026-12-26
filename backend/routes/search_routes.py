# -*- coding: utf-8 -*-
"""全文搜索接口（P2-24）：GET /api/search?q=关键词&scope=mixed|mine|public&type=&folder_id=&limit=&offset=
实现在 search.py（方言抽象：生产 MySQL 走 FULLTEXT+ngram，本地 MariaDB 走 LIKE 兜底）。
分页（2026-12-26）：offset 从第几条开始（默认 0），limit 一页几条
（默认 20、最多 50）；响应带 total（只数当前用户可见的）/has_more，
翻过头回空页不报错。不带 offset 时与旧版一致；合集卡只在第一页给，
翻页追加时不会重复。非法 offset/limit 回 400 说人话。
"""
from flask import Blueprint, request, jsonify

from db import get_conn
from auth import get_current_user
from search import run_search, MAX_Q_LEN, DEFAULT_LIMIT, MAX_LIMIT
from routes.series_routes import search_series
from signed_uploads import sign_doc_row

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
            return jsonify({'error': '一页条数不对，应该是 1 到 50 的整数'}), 400
        if limit < 1:
            return jsonify({'error': '一页条数不对，应该是 1 到 50 的整数'}), 400
        limit = min(MAX_LIMIT, limit)
        try:
            offset = int(request.args.get('offset', 0))
        except (TypeError, ValueError):
            return jsonify({'error': '分页位置不对，应该是 0 或更大的整数'}), 400
        if offset < 0:
            return jsonify({'error': '分页位置不对，应该是 0 或更大的整数'}), 400
        conn = get_conn()
        try:
            rows, engine, terms, total = run_search(
                conn, q, scope=scope, user=user,
                type_filter=type_filter, folder_filter=folder_filter,
                limit=limit, offset=offset)
            # 合集优先（2026-12-10）：命中的系列单独成卡排在单篇前面，
            # 搜「智能小车」先看到整本，不是一堆散章。系列搜索失败
            # 不拖垮笔记搜索。只在第一页给，翻页追加不重复。
            series_results = []
            if not folder_filter and offset == 0:
                try:
                    with conn.cursor() as cur:
                        series_results = search_series(
                            cur, q, scope=scope, user=user,
                            type_filter=type_filter)
                except Exception as e:
                    print('[search series]', e)
        finally:
            conn.close()
        for r in rows:
            sign_doc_row(r)
        return jsonify({'results': rows, 'series_results': series_results,
                        'total': total, 'engine': engine, 'terms': terms,
                        'offset': offset, 'limit': limit,
                        'has_more': offset + len(rows) < total})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500
