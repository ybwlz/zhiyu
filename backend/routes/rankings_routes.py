# -*- coding: utf-8 -*-
"""站内排行榜：公开笔记按点赞 / 收藏 / 热度排名（总榜）。

公开接口，不用登录（和 /api/feed 一样；游客模式能看榜单）。
v1 只做总榜：period 传 total 以外的值返回 400（参数位先留好，
以后单周全站互动事件数 >= 50 时再开 period=week）。
无新表、无迁移、无缓存。
"""
from flask import Blueprint, request, jsonify
from datetime import datetime

from db import get_conn
from auth import get_current_user
from resource_read import use_resources

bp = Blueprint('rankings', __name__)

_RANK_TYPES = ('likes', 'favorites', 'heat')


def _fmt_ts(v):
    if v is None:
        return None
    if hasattr(v, 'strftime'):
        return v.strftime('%Y-%m-%dT%H:%M:%S')
    return str(v)


@bp.route('/api/rankings')
def rankings():
    rtype = request.args.get('type', '')
    if rtype not in _RANK_TYPES:
        return jsonify({'success': False, 'error': 'invalid type'}), 400
    period = request.args.get('period', 'total')
    if period != 'total':
        return jsonify({'success': False, 'error': 'period not supported yet'}), 400
    try:
        limit = int(request.args.get('limit', 20))
    except (TypeError, ValueError):
        limit = 20
    limit = max(1, min(50, limit))

    if rtype == 'likes':
        where = "d.visibility = 'public' AND d.likes_count > 0"
        order = "d.likes_count DESC, d.updated_at DESC"
    elif rtype == 'favorites':
        where = "d.visibility = 'public' AND d.favorites_count > 0"
        order = "d.favorites_count DESC, d.updated_at DESC"
    else:  # heat：热度分 = 点赞×2 ＋ 收藏×3 ＋ 评论（与广场热门排序同一个公式）
        where = ("d.visibility = 'public' AND "
                 "(d.likes_count > 0 OR d.favorites_count > 0 OR d.comments_count > 0)")
        order = ("(d.likes_count * 2 + d.favorites_count * 3 + d.comments_count) DESC, "
                 "d.updated_at DESC")
    # 合集章节不散列进榜（与广场信息流/分类同口径，2026-12-29 复走）：
    # 一整套几十章能把榜刷满，合集靠合集入口被发现；移出合集自动回榜。
    where += (" AND NOT EXISTS (SELECT 1 FROM note_series_items si "
              "WHERE si.doc_id = d.id)")
    # 被封禁作者不进榜（本人/站长仍可看，与笔记详情同口径）
    _viewer = get_current_user()
    if not (_viewer and _viewer.get('role') == 'admin'):
        if _viewer:
            where += (" AND (COALESCE(u.banned,0) = 0 OR u.id = %d)"
                      % int(_viewer['id']))
        else:
            where += " AND COALESCE(u.banned,0) = 0"

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 排行榜（resources 切读：resources JOIN docs 过渡形态；
            # 排序/可见性以 resources 为准，计数类/type/cover/public_id 仍取 docs）
            if use_resources():
                where_r = where.replace('d.visibility', 'r.visibility')
                order_r = order.replace('d.updated_at', 'r.updated_at')
                cur.execute(
                    """SELECT r.id, d.public_id, r.title, d.type, d.cover,
                              d.likes_count, d.favorites_count, d.comments_count,
                              (d.likes_count * 2 + d.favorites_count * 3 + d.comments_count) AS heat,
                              r.updated_at,
                              u.id AS author_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS author_nickname, u.avatar AS author_avatar,
                              u.avatar_index AS author_avatar_index
                       FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON u.id = r.user_id
                       WHERE """ + where_r + """ AND r.deleted_at IS NULL
                       ORDER BY """ + order_r + """
                       LIMIT %s""", (limit,))
            else:
                cur.execute(
                    """SELECT d.id, d.public_id, d.title, d.type, d.cover,
                              d.likes_count, d.favorites_count, d.comments_count,
                              (d.likes_count * 2 + d.favorites_count * 3 + d.comments_count) AS heat,
                              d.updated_at,
                              u.id AS author_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS author_nickname, u.avatar AS author_avatar,
                              u.avatar_index AS author_avatar_index
                       FROM docs d LEFT JOIN users u ON u.id = d.user_id
                       WHERE """ + where + """ AND d.trashed_at IS NULL
                       ORDER BY """ + order + """
                       LIMIT %s""", (limit,))
            rows = cur.fetchall()
    except Exception as e:
        print('[rankings] 查询失败：', e)
        return jsonify({'success': False, 'error': 'internal error'}), 500
    finally:
        conn.close()

    out = []
    for i, r in enumerate(rows, start=1):
        out.append({
            'rank': i,
            'doc_id': r['id'],
            'public_id': r.get('public_id'),
            'title': r.get('title') or '无标题',
            'type': r.get('type') or '笔记',
            'cover': r.get('cover'),
            'author_id': r.get('author_id'),
            'author_nickname': r.get('author_nickname') or '',
            'author_avatar': r.get('author_avatar'),
            'author_avatar_index': r.get('author_avatar_index'),
            'likes_count': r.get('likes_count') or 0,
            'favorites_count': r.get('favorites_count') or 0,
            'comments_count': r.get('comments_count') or 0,
            'heat': r.get('heat') or 0,
            'updated_at': _fmt_ts(r.get('updated_at')),
        })
    return jsonify({
        'success': True,
        'type': rtype,
        'period': 'total',
        'generated_at': datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        'rankings': out,
    })
