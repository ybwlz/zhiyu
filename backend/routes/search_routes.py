# -*- coding: utf-8 -*-
"""全文搜索接口（P2-24）：GET /api/search?q=关键词&scope=mixed|mine|public&type=&folder_id=&limit=&offset=
实现在 search.py（方言抽象：生产 MySQL 走 FULLTEXT+ngram，本地 MariaDB 走 LIKE 兜底）。
分页（2026-12-26）：offset 从第几条开始（默认 0），limit 一页几条
（默认 20、最多 50）；响应带 total（只数当前用户可见的）/has_more，
翻过头回空页不报错。不带 offset 时与旧版一致；合集卡只在第一页给，
翻页追加时不会重复。非法 offset/limit 回 400 说人话。
合集区独立分页（2026-12-28）：series_offset/series_limit（默认 0/10，
与旧封顶一致），响应带 series_total/series_has_more 明说共几本；
显式带 series_offset 时与笔记 offset 独立，合集翻页不靠笔记翻页。
"""
from flask import Blueprint, request, jsonify

from db import get_conn
from auth import get_current_user
from search import run_search, MAX_Q_LEN, DEFAULT_LIMIT, MAX_LIMIT
from routes.series_routes import search_series_page
from signed_uploads import sign_doc_row

bp = Blueprint('search', __name__)


@bp.route('/api/search/hot', methods=['GET'])
def search_hot():
    """热门搜索词（2026-12-27 遗留组四）：服务端全量统计，不再由
    网页拿当前页笔记拼（信息流服务端分页后当前页口径是假的）。
    口径与广场信息流一致：公开、未进回收站、未编进合集（章节不
    散列）的笔记；科目（type）与标签按覆盖篇数合并排名，同名取
    篇数多的一边。没数据回空列表，不编假词。limit 默认 10、最多 50。"""
    try:
        limit = int(request.args.get('limit', 10))
    except (TypeError, ValueError):
        return jsonify({'error': '条数不对，应该是 1 到 50 的整数'}), 400
    if limit < 1:
        return jsonify({'error': '条数不对，应该是 1 到 50 的整数'}), 400
    limit = min(50, limit)
    feed_where = ("d.visibility='public' AND d.trashed_at IS NULL "
                  "AND NOT EXISTS (SELECT 1 FROM note_series_items si "
                  "WHERE si.doc_id = d.id)")
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT d.type AS term, COUNT(*) AS n FROM docs d "
                "WHERE " + feed_where + " AND d.type IS NOT NULL "
                "AND TRIM(d.type) <> '' GROUP BY d.type")
            counts = {}
            for r in cur.fetchall():
                term = (r['term'] or '').strip()
                if term:
                    counts[term] = max(counts.get(term, 0), int(r['n']))
            cur.execute(
                "SELECT t.name AS term, COUNT(DISTINCT d.id) AS n "
                "FROM note_tags nt JOIN tags t ON t.id = nt.tag_id "
                "JOIN docs d ON d.id = nt.note_id "
                "WHERE " + feed_where + " GROUP BY t.name")
            for r in cur.fetchall():
                term = (r['term'] or '').strip()
                if term:
                    counts[term] = max(counts.get(term, 0), int(r['n']))
    finally:
        conn.close()
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return jsonify({'items': [{'term': t, 'count': n}
                               for t, n in ranked[:limit]]})


@bp.route('/api/search/tags', methods=['GET'])
def search_tags():
    """标签搜索（2026-12-29 网页搜索复走）：按标签名找标签，
    只数公开、未进回收站的笔记篇数——只有私密篇的标签不露出来，
    免得靠标签名猜别人私密笔记。分页 limit/offset，total/has_more
    明说共几个；通配符按字面。游客可搜（只露公开口径）。"""
    q = (request.args.get('q') or '').strip()
    if not q:
        return jsonify({'error': '请输入关键词'}), 400
    if len(q) > MAX_Q_LEN:
        return jsonify({'error': '关键词太长，最多 100 字'}), 400
    try:
        limit = int(request.args.get('limit', 10))
        offset = int(request.args.get('offset', 0))
    except (TypeError, ValueError):
        return jsonify({'error': '分页参数不对，应该是整数'}), 400
    if limit < 1:
        return jsonify({'error': '一页条数不对，应该是 1 到 50 的整数'}), 400
    if offset < 0:
        return jsonify({'error': '分页位置不对，应该是 0 或更大的整数'}), 400
    limit = min(50, limit)
    esc = q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    like = '%' + esc + '%'
    # 篇数不数合集章节：点标签进公开笔记搜索章节不散列，
    # 含章节会写「29 篇」点开 0 篇（与热门词同一口径）
    where = ("t.name LIKE %s AND d.visibility='public' "
             "AND d.trashed_at IS NULL "
             "AND NOT EXISTS (SELECT 1 FROM note_series_items si "
             "WHERE si.doc_id = d.id)")
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS n FROM (SELECT t.name FROM tags t "
                "JOIN note_tags nt ON nt.tag_id=t.id "
                "JOIN docs d ON d.id=nt.note_id WHERE " + where +
                " GROUP BY t.name) x", (like,))
            total = cur.fetchone()['n']
            cur.execute(
                "SELECT t.name AS name, COUNT(DISTINCT d.id) AS count "
                "FROM tags t JOIN note_tags nt ON nt.tag_id=t.id "
                "JOIN docs d ON d.id=nt.note_id WHERE " + where +
                " GROUP BY t.name ORDER BY (t.name=%s) DESC, count DESC, "
                "t.name ASC LIMIT %s OFFSET %s",
                (like, q, limit, offset))
            rows = cur.fetchall()
    finally:
        conn.close()
    return jsonify({'items': rows, 'total': total, 'offset': offset,
                    'limit': limit,
                    'has_more': offset + len(rows) < total})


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
        try:
            series_offset = int(request.args.get('series_offset', 0))
            series_limit = int(request.args.get('series_limit', 10))
        except (TypeError, ValueError):
            return jsonify({'error': '合集分页不对，应该是整数'}), 400
        if series_offset < 0:
            return jsonify(
                {'error': '合集分页位置不对，应该是 0 或更大的整数'}), 400
        if series_limit < 1:
            return jsonify(
                {'error': '合集一页条数不对，应该是 1 到 50 的整数'}), 400
        series_limit = min(50, series_limit)
        series_explicit = 'series_offset' in request.args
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
            series_total = 0
            if not folder_filter and (offset == 0 or series_explicit):
                try:
                    with conn.cursor() as cur:
                        series_results, series_total = search_series_page(
                            cur, q, scope=scope, user=user,
                            type_filter=type_filter,
                            limit=series_limit, offset=series_offset)
                except Exception as e:
                    print('[search series]', e)
            elif not folder_filter:
                # 笔记翻页不重复给合集卡，但总数照给，界面能明说共几本
                try:
                    with conn.cursor() as cur:
                        _rows, series_total = search_series_page(
                            cur, q, scope=scope, user=user,
                            type_filter=type_filter, limit=1, offset=0)
                except Exception as e:
                    print('[search series]', e)
        finally:
            conn.close()
        for r in rows:
            sign_doc_row(r)
        return jsonify({'results': rows, 'series_results': series_results,
                        'series_total': series_total,
                        'series_offset': series_offset,
                        'series_limit': series_limit,
                        'series_has_more': bool(
                            series_results) and
                        series_offset + len(series_results) < series_total,
                        'total': total, 'engine': engine, 'terms': terms,
                        'offset': offset, 'limit': limit,
                        'has_more': offset + len(rows) < total})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500
