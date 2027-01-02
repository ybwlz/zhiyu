# -*- coding: utf-8 -*-
"""阅览室 / 收费购买 / 首页动态流 / 更新日志聚合 / 积分商城"""
import json
from flask import Blueprint, request, jsonify
from datetime import datetime

from db import get_conn
from resource_read import use_resources
from resource_write import use_resources_write
from auth import require_login, get_current_viewer
from utils import DOC_SELECT, RES_DOC_SELECT, grant_points, text_field
from signed_uploads import sign_doc_row
from privacy import can_view_profile

bp = Blueprint('misc', __name__)

@bp.route('/api/reading-list', methods=['GET'])
@require_login
def reading_list(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 继续阅读按最近阅读时间排（reading_progress.updated_at），
            # 没读过的按加入时间兜底——此前按加入时间排，刚读完的
            # 老书被新加入没读的顶掉（2027-01-01 学习遗留四）
            # （resources 切读：resources JOIN docs 过渡形态）
            if use_resources():
                cur.execute(RES_DOC_SELECT + """, LEFT(d.content, 200) AS excerpt, rp.pct AS progress_pct, rp.heading AS progress_heading, rp.finished AS progress_finished, rp.updated_at AS progress_updated_at, rl.source AS rl_source
                FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON r.user_id=u.id
                JOIN reading_list rl ON rl.doc_id = r.id
                LEFT JOIN reading_progress rp ON rp.user_id=%s AND rp.doc_id=r.id
                WHERE rl.user_id=%s AND r.deleted_at IS NULL
                ORDER BY COALESCE(rp.updated_at, rl.created_at) DESC, rl.id DESC""", (user['id'], user['id']))
            else:
                cur.execute(DOC_SELECT + """, LEFT(d.content, 200) AS excerpt, rp.pct AS progress_pct, rp.heading AS progress_heading, rp.finished AS progress_finished, rp.updated_at AS progress_updated_at, rl.source AS rl_source
                FROM docs d LEFT JOIN users u ON d.user_id=u.id
                JOIN reading_list rl ON rl.doc_id = d.id
                LEFT JOIN reading_progress rp ON rp.user_id=%s AND rp.doc_id=d.id
                WHERE rl.user_id=%s AND d.trashed_at IS NULL
                ORDER BY COALESCE(rp.updated_at, rl.created_at) DESC, rl.id DESC""", (user['id'], user['id']))
            rows = cur.fetchall()
            for r in rows:
                r['in_room'] = True
                sign_doc_row(r)
            _annotate_series(cur, rows)
    finally:
        conn.close()
    return jsonify(rows)

def _annotate_series(cur, rows):
    """整本收藏（source='series'）的行标注所属合集，阅览室据此把
    章节收成一本合集书，不逐篇铺开（yao 2026-12-11 真机反馈）。
    存量行没有 series_id 列，靠 note_series_items 反查——已铺开的
    存量数据自动收拢，不用迁移。一篇同时在多个合集里时，归到
    「本次整本收藏章节重合最多」的那个合集。"""
    series_doc_ids = [r['id'] for r in rows if r.get('rl_source') == 'series']
    if not series_doc_ids:
        return
    ph = ','.join(['%s'] * len(series_doc_ids))
    try:
        cur.execute(
            "SELECT nsi.doc_id, nsi.series_id, nsi.sort_order, "
            "ns.title AS series_title, ns.cover AS series_cover "
            "FROM note_series_items nsi "
            "JOIN note_series ns ON ns.id = nsi.series_id "
            "WHERE nsi.doc_id IN (" + ph + ")", series_doc_ids)
        memberships = cur.fetchall()
    except Exception:
        return  # 合集表还没建（旧库）：不标注，退回逐篇形态
    if not memberships:
        return
    # 每个合集在这批行里占几篇：篇数多的才是整本收藏的那个。
    overlap = {}
    for m in memberships:
        overlap[m['series_id']] = overlap.get(m['series_id'], 0) + 1
    # 合集公开章节总数（卡片「共 N 篇」）。
    series_ids = list(overlap)
    ph2 = ','.join(['%s'] * len(series_ids))
    counts = {}
    try:
        cur.execute(
            "SELECT nsi.series_id, COUNT(*) AS n FROM note_series_items nsi "
            "JOIN docs d ON d.id = nsi.doc_id "
            "WHERE nsi.series_id IN (" + ph2 + ") "
            "AND d.visibility = 'public' GROUP BY nsi.series_id", series_ids)
        counts = {r['series_id']: r['n'] for r in cur.fetchall()}
    except Exception:
        counts = {}
    best = {}
    for m in memberships:
        cur_best = best.get(m['doc_id'])
        if cur_best is None or (overlap[m['series_id']], m['series_id']) > \
                (overlap[cur_best['series_id']], cur_best['series_id']):
            best[m['doc_id']] = m
    for r in rows:
        m = best.get(r['id'])
        if m is None or r.get('rl_source') != 'series':
            continue
        r['series_id'] = m['series_id']
        r['series_title'] = m['series_title']
        r['series_cover'] = m['series_cover']
        r['series_sort_order'] = m['sort_order']
        r['series_chapter_count'] = counts.get(m['series_id'], overlap[m['series_id']])

# ── 阅读进度（云端）：按篇存 pct / 读到哪章 / 是否读完，换设备也带走 ──
@bp.route('/api/reading-progress', methods=['GET'])
@require_login
def reading_progress_get(user=None):
    doc_id = request.args.get('doc_id', type=int)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if doc_id:
                cur.execute("SELECT doc_id, pct, heading, finished, updated_at FROM reading_progress WHERE user_id=%s AND doc_id=%s",
                            (user['id'], doc_id))
                row = cur.fetchone()
                return jsonify(row or {})
            cur.execute("SELECT doc_id, pct, heading, finished, updated_at FROM reading_progress WHERE user_id=%s ORDER BY updated_at DESC",
                        (user['id'],))
            return jsonify(cur.fetchall())
    finally:
        conn.close()

@bp.route('/api/reading-progress', methods=['POST'])
@require_login
def reading_progress_save(user=None):
    data = request.get_json(silent=True) or {}
    # 类型严格认（六走）：布尔/小数此前被截断成别的篇/别的进度，
    # finished 传字符串 "false" 还会被当真值标读完
    doc_id = data.get('doc_id')
    pct = data.get('pct')
    if isinstance(doc_id, str) and doc_id.isdigit():
        doc_id = int(doc_id)
    if isinstance(doc_id, bool) or not isinstance(doc_id, int) or doc_id <= 0:
        return jsonify({'error': '缺少笔记'}), 400
    if isinstance(pct, bool) or not isinstance(pct, int):
        return jsonify({'error': '阅读进度不对'}), 400
    pct = max(0, min(100, pct))
    if data.get('finished') is not None and not isinstance(data.get('finished'), bool):
        return jsonify({'error': '阅读进度不对'}), 400
    heading = text_field(data, 'heading')[:255] or None
    finished = 1 if data.get('finished') else (1 if pct >= 98 else 0)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 只能给自己能看的篇存进度（六走）：他人私密/回收站/
            # 封禁作者的篇此前也能存，继续阅读里还会冒出来
            if use_resources():
                cur.execute("SELECT r.id, r.visibility, r.user_id,"
                            " COALESCE(u.banned,0) AS author_banned"
                            " FROM resources r LEFT JOIN users u"
                            " ON u.id=r.user_id"
                            " WHERE r.id=%s AND r.deleted_at IS NULL",
                            (doc_id,))
            else:
                cur.execute("SELECT d.id, d.visibility, d.user_id,"
                            " COALESCE(u.banned,0) AS author_banned"
                            " FROM docs d LEFT JOIN users u"
                            " ON u.id=d.user_id"
                            " WHERE d.id=%s AND d.trashed_at IS NULL",
                            (doc_id,))
            _d = cur.fetchone()
            if not _d:
                return jsonify({'error': '笔记不存在'}), 404
            _mine = _d.get('user_id') == user['id']
            if user.get('role') != 'admin' and not _mine and (
                    _d.get('visibility') != 'public'
                    or _d.get('author_banned')):
                return jsonify({'error': '笔记不存在'}), 404
            cur.execute(
                "INSERT INTO reading_progress (user_id, doc_id, pct, heading, finished) VALUES (%s, %s, %s, %s, %s) "
                "ON DUPLICATE KEY UPDATE pct=VALUES(pct), heading=VALUES(heading), finished=VALUES(finished)",
                (user['id'], doc_id, pct, heading, finished))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pct': pct, 'finished': finished})

@bp.route('/api/reading-progress/batch', methods=['POST'])
@require_login
def reading_progress_batch(user=None):
    """合集目录批量进度（2026-12-27 遗留组四）：一次传多个章节 id，
    回 {items: {doc_id: {pct, heading, finished, updated_at}}}。
    上限 500 章（300 章合集一次拿完，不再逐章发请求）；只查当前
    用户自己的行，他人进度不泄露；没读过的章节不在 items 里，
    客户端按未读处理，不编造。"""
    data = request.get_json(silent=True) or {}
    doc_ids = data.get('doc_ids')
    if not isinstance(doc_ids, list):
        return jsonify({'error': '请把要查的章节编号放成一个列表传过来'}), 400
    if len(doc_ids) > 500:
        return jsonify({'error': '一次最多查 500 章的进度，分几次查吧'}), 400
    ids = []
    seen = set()
    for v in doc_ids:
        # bool 是 int 子类，True 不算章节编号
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            return jsonify({'error': '章节编号不对，应该是正整数'}), 400
        if v not in seen:
            seen.add(v)
            ids.append(v)
    if not ids:
        return jsonify({'items': {}})
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ph = ','.join(['%s'] * len(ids))
            cur.execute(
                "SELECT doc_id, pct, heading, finished, "
                "CAST(updated_at AS CHAR) AS updated_at FROM reading_progress "
                "WHERE user_id=%s AND doc_id IN (" + ph + ")",
                [user['id']] + ids)
            rows = cur.fetchall()
    finally:
        conn.close()
    items = {}
    for r in rows:
        items[str(r['doc_id'])] = {
            'pct': int(r.get('pct') or 0),
            'heading': r.get('heading'),
            'finished': bool(r.get('finished')),
            'updated_at': r.get('updated_at'),
        }
    return jsonify({'items': items})

@bp.route('/api/reading-list', methods=['POST'])
@require_login
def reading_list_add(user=None):
    data = request.get_json(silent=True) or {}
    try:
        doc_id = int(data.get('doc_id') or 0)
    except (TypeError, ValueError):
        doc_id = 0
    source = data.get('source')
    source = source[:16] if isinstance(source, str) and source else 'square'
    if not doc_id:
        return jsonify({'error': '缺少笔记'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 书单存在性与可见性（resources 切读：纯元数据）
            if use_resources():
                cur.execute("SELECT id, visibility, user_id FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
            else:
                cur.execute("SELECT id, visibility, user_id FROM docs WHERE id=%s", (doc_id,))
            d = cur.fetchone()
            if not d:
                return jsonify({'error': '笔记不存在'}), 404
            if not (d['visibility'] == 'public' or user['role'] == 'admin' or d['user_id'] == user['id']):
                return jsonify({'error': '无权添加'}), 403
            cur.execute("INSERT INTO reading_list (user_id, doc_id, source) VALUES (%s, %s, %s) ON DUPLICATE KEY UPDATE source=VALUES(source)",
                        (user['id'], doc_id, source))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

@bp.route('/api/reading-list/<int:doc_id>', methods=['DELETE'])
@require_login
def reading_list_remove(doc_id, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM reading_list WHERE user_id=%s AND doc_id=%s", (user['id'], doc_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

@bp.route('/api/feed')
def api_feed():
    """首页动态流：新笔记/点赞/评论/收藏/新用户（?user_id=X 过滤指定用户）"""
    rows = []
    uid_f = request.args.get('user_id', type=int)
    # 首页动态流（resources 切读：行集/可见性以 resources 为准，public_id 仍取 docs）
    if use_resources():
        _doc_from = "resources r JOIN docs d ON d.id=r.id JOIN users u ON u.id = r.user_id"
        _doc_cols = "r.id, d.public_id, r.title, r.created_at AS ts"
        _vis = "r.visibility"
        _uid_col = "r.user_id"
        _ts_col = "r.created_at"
        _join = "resources r ON r.id = {alias}.doc_id"
        _title = "r.title"
        _alive = " AND r.deleted_at IS NULL"
    else:
        _doc_from = "docs d JOIN users u ON u.id = d.user_id"
        _doc_cols = "d.id, d.public_id, d.title, d.created_at AS ts"
        _vis = "d.visibility"
        _uid_col = "d.user_id"
        _ts_col = "d.created_at"
        _join = "docs d ON d.id = {alias}.doc_id"
        _title = "d.title"
        _alive = " AND d.trashed_at IS NULL"
    uid_where = f" AND {_uid_col} = %s" if uid_f else ""
    uid_args = (uid_f,) if uid_f else ()
    # 被封禁作者的公开内容不进动态流（本人/站长仍可看，同详情口径）：
    # 动作人被封禁、或动作指向被封禁作者的笔记，都隐藏。
    _viewer = get_current_viewer(uid_f)
    _see_banned = bool(_viewer) and (_viewer.get('role') == 'admin'
                                     or _viewer['id'] == uid_f)
    _ban_actor = "" if _see_banned else " AND COALESCE(u.banned,0) = 0"
    _ban_author = ("" if _see_banned else
                   f" AND NOT EXISTS (SELECT 1 FROM users bu WHERE bu.id={_uid_col} AND bu.banned=1)")
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 指定用户动态=主页动态 tab：主页不公开时对外隐藏
            # （本人仍可看；不带 user_id 的广场动态流不受影响）
            if uid_f and not can_view_profile(
                    cur, _viewer['id'] if _viewer else None, uid_f):
                return jsonify([])
            # 已注销用户的动态对外隐藏（主页只回注销状态，六走）
            if uid_f and not (_viewer and _viewer['id'] == uid_f):
                cur.execute("SELECT cancelled_at FROM users WHERE id=%s",
                            (uid_f,))
                _c = cur.fetchone()
                if _c and _c['cancelled_at']:
                    return jsonify([])
            cur.execute(f"""SELECT {_doc_cols}, 'doc' AS act, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index
                           FROM {_doc_from}
                           WHERE {_vis} = 'public'{_alive}{_ban_actor}""" + uid_where + f" ORDER BY {_ts_col} DESC LIMIT 5", uid_args)
            for r in cur.fetchall():
                rows.append((r['ts'], {'type': 'doc', 'doc_id': r['id'], 'doc_public_id': r['public_id'], 'doc_title': r['title'],
                                       'username': r['username'], 'nickname': r['nickname'], 'author_avatar_index': r.get('author_avatar_index')}))
            like_where = " AND nl.user_id = %s" if uid_f else ""
            cur.execute(f"""SELECT nl.doc_id, {_title}, nl.created_at AS ts, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index
                           FROM note_likes nl JOIN {_join.format(alias='nl')} JOIN users u ON u.id = nl.user_id
                           WHERE {_vis} = 'public'{_alive}{_ban_actor}{_ban_author}""" + like_where + " ORDER BY nl.created_at DESC LIMIT 5", uid_args)
            for r in cur.fetchall():
                rows.append((r['ts'], {'type': 'like', 'doc_id': r['doc_id'], 'doc_title': r['title'],
                                       'username': r['username'], 'nickname': r['nickname'], 'author_avatar_index': r.get('author_avatar_index')}))
            com_where = " AND nc.user_id = %s" if uid_f else ""
            cur.execute(f"""SELECT nc.doc_id, {_title}, nc.created_at AS ts, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, nc.content
                           FROM note_comments nc JOIN {_join.format(alias='nc')} JOIN users u ON u.id = nc.user_id
                           WHERE {_vis} = 'public'{_alive}{_ban_actor}{_ban_author}""" + com_where + " ORDER BY nc.created_at DESC LIMIT 5", uid_args)
            for r in cur.fetchall():
                rows.append((r['ts'], {'type': 'comment', 'doc_id': r['doc_id'], 'doc_title': r['title'],
                                       'username': r['username'], 'nickname': r['nickname'], 'author_avatar_index': r.get('author_avatar_index'),
                                       'snippet': (r['content'] or '')[:30]}))
            fav_where = " AND nf.user_id = %s" if uid_f else ""
            cur.execute(f"""SELECT nf.doc_id, {_title}, nf.created_at AS ts, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index
                           FROM note_favorites nf JOIN {_join.format(alias='nf')} JOIN users u ON u.id = nf.user_id
                           WHERE {_vis} = 'public'{_alive}{_ban_actor}{_ban_author}""" + fav_where + " ORDER BY nf.created_at DESC LIMIT 5", uid_args)
            for r in cur.fetchall():
                rows.append((r['ts'], {'type': 'favorite', 'doc_id': r['doc_id'], 'doc_title': r['title'],
                                       'username': r['username'], 'nickname': r['nickname'], 'author_avatar_index': r.get('author_avatar_index')}))
            if uid_f:
                cur.execute("SELECT CASE WHEN cancelled_at IS NOT NULL THEN '' ELSE username END AS username, CASE WHEN cancelled_at IS NOT NULL THEN '已注销用户' ELSE nickname END AS nickname, CASE WHEN cancelled_at IS NOT NULL THEN NULL ELSE avatar_index END AS author_avatar_index, created_at AS ts FROM users WHERE id=%s" + ("" if _see_banned else " AND COALESCE(banned,0)=0"), (uid_f,))
            else:
                cur.execute("SELECT CASE WHEN cancelled_at IS NOT NULL THEN '' ELSE username END AS username, CASE WHEN cancelled_at IS NOT NULL THEN '已注销用户' ELSE nickname END AS nickname, CASE WHEN cancelled_at IS NOT NULL THEN NULL ELSE avatar_index END AS author_avatar_index, created_at AS ts FROM users" + ("" if _see_banned else " WHERE COALESCE(banned,0)=0") + " ORDER BY id DESC LIMIT 3")
            for r in cur.fetchall():
                rows.append((r['ts'], {'type': 'user', 'doc_id': None, 'doc_title': None,
                                       'username': r['username'], 'nickname': r['nickname'], 'author_avatar_index': r.get('author_avatar_index')}))
    finally:
        conn.close()
    rows.sort(key=lambda x: x[0] or '', reverse=True)
    out = []
    for ts, r in rows[:12]:
        if hasattr(ts, 'strftime'):
            ts = ts.strftime('%Y-%m-%d %H:%M')
        out.append({**r, 'ts': ts})
    return jsonify(out)


@bp.route('/api/changelog', methods=['GET'])
def changelog_digest():
    """聚合最近 N 天的社区动态（文档更新/评论/新用户/互动统计），供更新日志页展示"""
    try:
        days = min(int(request.args.get('days', 7)), 30)
    except (TypeError, ValueError):
        days = 7
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 更新日志文档动态（resources 切读：resources JOIN docs 过渡形态）
            if use_resources():
                cur.execute("""SELECT r.title, d.type, r.id, d.public_id, CAST(r.updated_at AS CHAR) AS ts,
                r.user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index
                FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON r.user_id=u.id
                WHERE r.updated_at >= NOW() - INTERVAL %s DAY AND r.visibility='public' AND r.deleted_at IS NULL
                ORDER BY r.updated_at DESC LIMIT 20""", (days,))
            else:
                cur.execute("""SELECT d.title, d.type, d.id, d.public_id, CAST(d.updated_at AS CHAR) AS ts,
                d.user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index
                FROM docs d LEFT JOIN users u ON d.user_id=u.id
                WHERE d.updated_at >= NOW() - INTERVAL %s DAY AND d.visibility='public' AND d.trashed_at IS NULL
                ORDER BY d.updated_at DESC LIMIT 20""", (days,))
            doc_updates = cur.fetchall()
            # 评论附带的笔记标题（resources 切读：标题在 resources）
            if use_resources():
                cur.execute("""SELECT c.content, CAST(c.created_at AS CHAR) AS ts,
                c.user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, r.title AS doc_title, c.doc_id
                FROM note_comments c
                LEFT JOIN users u ON c.user_id=u.id
                JOIN resources r ON c.doc_id=r.id AND r.deleted_at IS NULL
                    AND r.trashed_at IS NULL AND r.visibility='public'
                WHERE c.created_at >= NOW() - INTERVAL %s DAY
                ORDER BY c.created_at DESC LIMIT 20""", (days,))
            else:
                cur.execute("""SELECT c.content, CAST(c.created_at AS CHAR) AS ts,
                c.user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, d.title AS doc_title, c.doc_id
                FROM note_comments c
                LEFT JOIN users u ON c.user_id=u.id
                JOIN docs d ON c.doc_id=d.id AND d.trashed_at IS NULL
                    AND d.visibility='public'
                WHERE c.created_at >= NOW() - INTERVAL %s DAY
                ORDER BY c.created_at DESC LIMIT 20""", (days,))
            comments = cur.fetchall()
            cur.execute("""SELECT username, CASE WHEN cancelled_at IS NOT NULL THEN '已注销用户' ELSE nickname END AS nickname, avatar_index AS author_avatar_index, CAST(created_at AS CHAR) AS ts FROM users
                WHERE created_at >= NOW() - INTERVAL %s DAY ORDER BY created_at DESC LIMIT 10""", (days,))
            new_users = cur.fetchall()
            cur.execute("SELECT COUNT(*) AS c FROM note_likes WHERE created_at >= NOW() - INTERVAL %s DAY", (days,))
            likes = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) AS c FROM note_favorites WHERE created_at >= NOW() - INTERVAL %s DAY", (days,))
            favorites = cur.fetchone()['c']
            # AI Agent 最新每日摘要
            cur.execute("SELECT digest_date, summary, CAST(created_at AS CHAR) AS created_at FROM daily_digests ORDER BY digest_date DESC LIMIT 1")
            digest = cur.fetchone()
    finally:
        conn.close()
    return jsonify({'days': days, 'doc_updates': doc_updates, 'comments': comments,
                    'new_users': new_users, 'likes': likes, 'favorites': favorites, 'digest': digest})
# ═══════════════ 积分商城兑换 ═══════════════
MALL_GOODS = {
    1: {'name': 'AI 助手额度 ×5', 'cost': 100, 'type': 'ai_quota', 'value': 5},
    2: {'name': '笔记广场置顶 24h', 'cost': 200, 'type': 'pin', 'value': 1},
    3: {'name': '专属徽章·学霸', 'cost': 500, 'type': 'badge', 'value': 1},
}

@bp.route('/api/site-config', methods=['GET'])
def site_config():
    """公开：站点备案配置（主页页脚展示 ICP/公安备案号）"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 公开接口只回备案白名单，site_config 里其它键（联系邮箱等
            # 内部配置）不跟着全表泄露
            cur.execute("SELECT k, v FROM site_config WHERE k IN "
                        "('icp_no','icp_link','gongan_no','gongan_link')")
            return jsonify({r['k']: r['v'] for r in cur.fetchall()})
    finally:
        conn.close()


@bp.route('/api/mall/redeem', methods=['POST'])
@require_login
def mall_redeem(user=None):
    """用户兑换兑换码（管理员在后台生成，面值知屿币）"""
    data = request.get_json(silent=True) or {}
    raw_code = data.get('code')
    if not isinstance(raw_code, str) or not raw_code.strip():
        return jsonify({'error': '请输入兑换码'}), 400
    code = raw_code.strip().upper()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, amount, expires_at, used_by FROM redeem_codes WHERE code=%s", (code,))
            rc = cur.fetchone()
            if not rc:
                return jsonify({'error': '兑换码不存在'}), 404
            if rc['used_by']:
                return jsonify({'error': '兑换码已被使用'}), 400
            if rc['expires_at'] and rc['expires_at'] < datetime.now():
                return jsonify({'error': '兑换码已过期'}), 400
            # 先条件抢占再发币：并发同码只有一个能抢到，防双发
            cur.execute("UPDATE redeem_codes SET used_by=%s, used_at=NOW() "
                        "WHERE id=%s AND used_by IS NULL", (user['id'], rc['id']))
            if cur.rowcount != 1:
                conn.rollback()
                return jsonify({'error': '兑换码已被使用'}), 400
            grant_points(conn, user['id'], rc['amount'], 'redeem_code')
            cur.execute("SELECT points FROM users WHERE id=%s", (user['id'],))
            balance = int(cur.fetchone()['points'] or 0)
            cur.execute("INSERT INTO notifications (user_id, actor_id, type, extra) VALUES (%s,%s,'redeem',%s)",
                        (user['id'], user['id'], json.dumps({'amount': rc['amount']}, ensure_ascii=False)))
        conn.commit()
        return jsonify({'ok': True, 'amount': rc['amount'], 'balance': balance})
    finally:
        conn.close()


@bp.route('/api/mall/exchange', methods=['POST'])
@require_login
def mall_exchange(user=None):
    data = request.get_json(silent=True) or {}
    try:
        goods_id = int(data.get('goods_id') or 0)
    except (TypeError, ValueError):
        goods_id = 0
    goods = MALL_GOODS.get(goods_id)
    if not goods:
        return jsonify({'error': '商品不存在'}), 404
    if goods['type'] == 'pin':
        doc_id = 0
        try:
            doc_id = int(data.get('doc_id') or 0)
        except (TypeError, ValueError):
            doc_id = 0
        if not doc_id:
            return jsonify({'error': '请选择要置顶的笔记'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT points, badge FROM users WHERE id=%s FOR UPDATE",
                        (user['id'],))
            me = cur.fetchone()
            points = me['points']
            if goods['type'] == 'badge' and me.get('badge'):
                return jsonify({'error': '已经拥有了，不用重复买'}), 400
            if points < goods['cost']:
                return jsonify({'error': '知屿币不够'}), 400
            if goods['type'] == 'badge':
                cur.execute("UPDATE users SET badge='scholar' WHERE id=%s", (user['id'],))
                cur.execute("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s, %s, %s)",
                            (user['id'], -goods['cost'], 'exchange_badge'))
            elif goods['type'] == 'pin':
                # 置顶归属与可见性（resources 切读：纯元数据）
                # 遗留缺口修复（片 4 ⑥）：两分支 SELECT 补 pinned_until——此前
                # 两边都没查该列，下方「已在置顶中」守卫恒读到 None、从未生效，
                # 可重复扣费续置顶；补列后双模式行为一致（守卫开始真正拦截）。
                if use_resources():
                    cur.execute("SELECT id, user_id, visibility, pinned_until FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
                else:
                    cur.execute("SELECT id, user_id, visibility, pinned_until FROM docs WHERE id=%s", (doc_id,))
                doc = cur.fetchone()
                if not doc:
                    return jsonify({'error': '笔记不存在'}), 404
                if doc['user_id'] != user['id']:
                    return jsonify({'error': '只能置顶自己的笔记'}), 403
                if doc['visibility'] != 'public':
                    return jsonify({'error': '只能置顶公开笔记'}), 400
                if doc.get('pinned_until') and datetime.strptime(str(doc['pinned_until'])[:19], '%Y-%m-%d %H:%M:%S') > datetime.now():
                    return jsonify({'error': '该笔记已在置顶中'}), 400
                if use_resources_write():
                    cur.execute("UPDATE resources SET pinned_until = NOW() + INTERVAL 24 HOUR WHERE id=%s AND deleted_at IS NULL", (doc_id,))
                else:
                    cur.execute("UPDATE docs SET pinned_until = NOW() + INTERVAL 24 HOUR WHERE id=%s", (doc_id,))
                cur.execute("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s, %s, %s)",
                            (user['id'], -goods['cost'], 'exchange_pin'))
            else:
                cur.execute("UPDATE users SET ai_quota_bonus = ai_quota_bonus + %s WHERE id=%s", (goods['value'], user['id']))
                cur.execute("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s, %s, %s)",
                            (user['id'], -goods['cost'], 'exchange_ai_quota'))
            cur.execute("UPDATE users SET points = points - %s WHERE id=%s", (goods['cost'], user['id']))
        conn.commit()
    finally:
        conn.close()
    resp = {'success': True, 'points_left': points - goods['cost']}
    if goods['type'] == 'ai_quota':
        resp['bonus'] = goods['value']
    elif goods['type'] == 'badge':
        resp['badge'] = 'scholar'
    return jsonify(resp)
