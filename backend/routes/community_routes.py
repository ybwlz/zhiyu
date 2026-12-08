# -*- coding: utf-8 -*-
"""知屿话题：/api/topics/*"""

from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login
from utils import grant_points, daily_points

bp = Blueprint('community', __name__)

# 首评有奖（日限，防刷）
FIRST_COMMENT_COIN = 1
FIRST_COMMENT_DAILY_LIMIT = 5


# ═══════════ 知屿话题 ═══════════

@bp.route('/api/topics', methods=['GET'])
def topics_list():
    page = max(1, int(request.args.get('page', 1)))
    size = min(50, max(1, int(request.args.get('size', 20))))
    tag = (request.args.get('tag') or '').strip()
    conn = get_conn()
    try:
        where = ''
        args = []
        if tag:
            where = 'WHERE p.tag=%s'
            args.append(tag)
        with conn.cursor() as cur:
            cur.execute(f"""SELECT p.id, p.title, p.content, p.tag, p.likes_count, p.comments_count,
                                   CAST(p.created_at AS CHAR) AS created_at,
                                   u.id AS user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar, u.avatar_index AS author_avatar_index, u.public_id
                            FROM topic_posts p
                            LEFT JOIN users u ON u.id = p.user_id
                            {where}
                            ORDER BY p.created_at DESC
                            LIMIT %s OFFSET %s""",
                        (*args, size, (page - 1) * size))
            items = cur.fetchall()
            cur.execute("SELECT DISTINCT tag FROM topic_posts WHERE tag<>'' ORDER BY tag LIMIT 30")
            tags = [r['tag'] for r in cur.fetchall()]
            return jsonify({'items': items, 'tags': tags})
    finally:
        conn.close()


@bp.route('/api/topics', methods=['POST'])
@require_login
def topics_create(user):
    data = request.get_json(silent=True) or {}
    title = (data.get('title') or '').strip()
    content = (data.get('content') or '').strip()
    tag = (data.get('tag') or '').strip()[:32]
    if not title:
        return jsonify({'error': 'title_required'}), 400
    if len(title) > 80:
        return jsonify({'error': 'title_too_long'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO topic_posts (user_id, title, content, tag)
                           VALUES (%s, %s, %s, %s)""", (user['id'], title, content, tag))
            pid = cur.lastrowid
        conn.commit()
        return jsonify({'id': pid, 'ok': True})
    finally:
        conn.close()


@bp.route('/api/topics/<int:pid>', methods=['GET'])
def topics_detail(pid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT p.id, p.title, p.content, p.tag, p.likes_count, p.comments_count,
                                  CAST(p.created_at AS CHAR) AS created_at,
                                  u.id AS user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar, u.avatar_index AS author_avatar_index, u.public_id
                           FROM topic_posts p LEFT JOIN users u ON u.id=p.user_id
                           WHERE p.id=%s""", (pid,))
            post = cur.fetchone()
            if not post:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("""SELECT c.id, c.content, CAST(c.created_at AS CHAR) AS created_at,
                                  u.id AS user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar, u.avatar_index AS author_avatar_index, u.public_id
                           FROM topic_comments c LEFT JOIN users u ON u.id=c.user_id
                           WHERE c.post_id=%s ORDER BY c.created_at ASC LIMIT 200""", (pid,))
            post['comments'] = cur.fetchall()
            return jsonify({'post': post})
    finally:
        conn.close()


@bp.route('/api/topics/<int:pid>/comments', methods=['POST'])
@require_login
def topics_comment(user, pid):
    data = request.get_json(silent=True) or {}
    content = (data.get('content') or '').strip()
    if not content:
        return jsonify({'error': 'content_required'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id, comments_count FROM topic_posts WHERE id=%s", (pid,))
            post = cur.fetchone()
            if not post:
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            cur.execute("INSERT INTO topic_comments (post_id, user_id, content) VALUES (%s,%s,%s)",
                        (pid, user['id'], content))
            cid = cur.lastrowid
            cur.execute("UPDATE topic_posts SET comments_count=comments_count+1 WHERE id=%s", (pid,))
            # 首评有奖：该帖第 1～3 条评论，且不是作者本人
            if post['comments_count'] < 3 and post['user_id'] != user['id']:
                if daily_points(conn, user['id'], 'first_comment', FIRST_COMMENT_DAILY_LIMIT) < FIRST_COMMENT_DAILY_LIMIT:
                    grant_points(conn, user['id'], FIRST_COMMENT_COIN, 'first_comment')
        conn.commit()
        return jsonify({'id': cid, 'ok': True})
    finally:
        conn.close()


@bp.route('/api/topics/<int:pid>/like', methods=['POST'])
@require_login
def topics_like(user, pid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM topic_posts WHERE id=%s", (pid,))
            if not cur.fetchone():
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT 1 FROM topic_likes WHERE post_id=%s AND user_id=%s", (pid, user['id']))
            if cur.fetchone():
                cur.execute("DELETE FROM topic_likes WHERE post_id=%s AND user_id=%s", (pid, user['id']))
                cur.execute("UPDATE topic_posts SET likes_count=GREATEST(likes_count-1,0) WHERE id=%s", (pid,))
                conn.commit()
                return jsonify({'liked': False})
            cur.execute("INSERT INTO topic_likes (post_id, user_id) VALUES (%s,%s)", (pid, user['id']))
            cur.execute("UPDATE topic_posts SET likes_count=likes_count+1 WHERE id=%s", (pid,))
        conn.commit()
        return jsonify({'liked': True})
    finally:
        conn.close()
