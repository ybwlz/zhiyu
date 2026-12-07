# -*- coding: utf-8 -*-
"""每日一问 + 知屿话题：/api/daily/*  /api/topics/*"""
from datetime import date, datetime, timedelta

from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login, require_backend
from utils import grant_points, daily_points

bp = Blueprint('community', __name__)

# 首答/首评有奖（日限，防刷）
ANSWER_COIN = 2
ANSWER_COIN_DAILY_LIMIT = 6
FIRST_COMMENT_COIN = 1
FIRST_COMMENT_DAILY_LIMIT = 5


def _user_brief(cur, uid):
    cur.execute("""SELECT id, username, CASE WHEN cancelled_at IS NOT NULL THEN '已注销用户' ELSE nickname END AS nickname, avatar, avatar_index, public_id, role
                   FROM users WHERE id=%s""", (uid,))
    return cur.fetchone()


# ═══════════ 每日一问 ═══════════

@bp.route('/api/daily/today', methods=['GET'])
def daily_today():
    """今日一问；没有则用最近一条，再没有返回空。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, qdate, title, body FROM daily_questions
                           ORDER BY qdate DESC LIMIT 1""")
            q = cur.fetchone()
            if not q:
                return jsonify({'question': None})
            q['qdate'] = str(q['qdate'])
            answers = []
            cur.execute("""SELECT a.id, a.content, a.likes_count,
                                  CAST(a.created_at AS CHAR) AS created_at,
                                  (SELECT COUNT(*) FROM question_replies r WHERE r.answer_id=a.id) AS reply_count,
                                  u.id AS user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar, u.avatar_index AS author_avatar_index, u.public_id
                           FROM question_answers a
                           LEFT JOIN users u ON u.id = a.user_id
                           WHERE a.question_id=%s
                           ORDER BY a.likes_count DESC, a.created_at ASC
                           LIMIT 50""", (q['id'],))
            for row in cur.fetchall():
                answers.append(row)
            q['answers'] = answers
            q['answer_count'] = len(answers)
            return jsonify({'question': q})
    finally:
        conn.close()


@bp.route('/api/daily/history', methods=['GET'])
def daily_history():
    page = max(1, int(request.args.get('page', 1)))
    size = min(50, max(1, int(request.args.get('size', 20))))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT q.id, q.qdate, q.title,
                                  (SELECT COUNT(*) FROM question_answers a WHERE a.question_id=q.id) AS answer_count
                           FROM daily_questions q
                           ORDER BY q.qdate DESC LIMIT %s OFFSET %s""",
                        (size, (page - 1) * size))
            items = cur.fetchall()
            for it in items:
                it['qdate'] = str(it['qdate'])
            return jsonify({'items': items})
    finally:
        conn.close()


@bp.route('/api/daily/answer', methods=['POST'])
@require_login
def daily_answer(user):
    data = request.get_json(silent=True) or {}
    content = (data.get('content') or '').strip()
    qid = data.get('question_id')
    if not content or not qid:
        return jsonify({'error': 'content_required'}), 400
    if len(content) > 2000:
        return jsonify({'error': 'too_long'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM daily_questions WHERE id=%s", (qid,))
            if not cur.fetchone():
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            # 同一人同一题最多 3 条，防止刷屏
            cur.execute("SELECT COUNT(*) AS c FROM question_answers WHERE question_id=%s AND user_id=%s",
                        (qid, user['id']))
            if cur.fetchone()['c'] >= 3:
                conn.rollback()
                return jsonify({'error': '今天的回答够多了（最多 3 条）'}), 400
            cur.execute("""INSERT INTO question_answers (question_id, user_id, content)
                           VALUES (%s, %s, %s)""", (qid, user['id'], content))
            aid = cur.lastrowid
            if daily_points(conn, user['id'], 'daily_answer', ANSWER_COIN_DAILY_LIMIT) < ANSWER_COIN_DAILY_LIMIT:
                grant_points(conn, user['id'], ANSWER_COIN, 'daily_answer')
        conn.commit()
        return jsonify({'id': aid, 'ok': True})
    finally:
        conn.close()


@bp.route('/api/daily/answers/<int:aid>/like', methods=['POST'])
@require_login
def daily_like_answer(user, aid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id FROM question_answers WHERE id=%s", (aid,))
            ans = cur.fetchone()
            if not ans:
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT 1 FROM question_answer_likes WHERE answer_id=%s AND user_id=%s",
                        (aid, user['id']))
            if cur.fetchone():
                cur.execute("DELETE FROM question_answer_likes WHERE answer_id=%s AND user_id=%s",
                            (aid, user['id']))
                cur.execute("UPDATE question_answers SET likes_count=GREATEST(likes_count-1,0) WHERE id=%s", (aid,))
                conn.commit()
                return jsonify({'liked': False})
            cur.execute("INSERT INTO question_answer_likes (answer_id, user_id) VALUES (%s,%s)",
                        (aid, user['id']))
            cur.execute("UPDATE question_answers SET likes_count=likes_count+1 WHERE id=%s", (aid,))
        conn.commit()
        return jsonify({'liked': True})
    finally:
        conn.close()


@bp.route('/api/admin/daily', methods=['POST'])
@require_login
def admin_create_daily(user):
    if user.get('role') != 'admin':
        return jsonify({'error': 'forbidden'}), 403
    data = request.get_json(silent=True) or {}
    title = (data.get('title') or '').strip()
    body = (data.get('body') or '').strip()
    if not title:
        return jsonify({'error': 'title_required'}), 400
    qd = data.get('qdate') or str(date.today())
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO daily_questions (qdate, title, body, created_by)
                           VALUES (%s, %s, %s, %s)
                           ON DUPLICATE KEY UPDATE title=VALUES(title), body=VALUES(body)""",
                        (qd, title, body, user['id']))
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


@bp.route('/api/admin/daily', methods=['GET'])
@require_backend
def admin_list_daily(user):
    """管理后台·每日一问列表（P2-29）：日期、题目、参考答案有无、回答数。"""
    page = max(1, int(request.args.get('page', 1)))
    size = min(50, max(1, int(request.args.get('size', 20))))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM daily_questions")
            total = cur.fetchone()['c']
            cur.execute("""SELECT q.id, q.qdate, q.title,
                                  (q.reference_answer IS NOT NULL AND q.reference_answer <> '') AS has_reference,
                                  (SELECT COUNT(*) FROM question_answers a WHERE a.question_id=q.id) AS answer_count
                           FROM daily_questions q
                           ORDER BY q.qdate DESC LIMIT %s OFFSET %s""",
                        (size, (page - 1) * size))
            items = cur.fetchall()
            for it in items:
                it['qdate'] = str(it['qdate'])
                it['has_reference'] = bool(it['has_reference'])
            return jsonify({'items': items, 'total': total})
    finally:
        conn.close()


# ═══════════ 回答的回复（thread，一层） ═══════════

@bp.route('/api/daily/answers/<int:aid>/replies', methods=['GET'])
def daily_answer_replies(aid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM question_answers WHERE id=%s", (aid,))
            if not cur.fetchone():
                return jsonify({'error': 'not_found'}), 404
            cur.execute("""SELECT r.id, r.content, CAST(r.created_at AS CHAR) AS created_at,
                                  u.id AS user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar, u.avatar_index AS author_avatar_index, u.public_id
                           FROM question_replies r
                           LEFT JOIN users u ON u.id = r.user_id
                           WHERE r.answer_id=%s
                           ORDER BY r.created_at ASC LIMIT 100""", (aid,))
            return jsonify({'items': cur.fetchall()})
    finally:
        conn.close()


@bp.route('/api/daily/answers/<int:aid>/replies', methods=['POST'])
@require_login
def daily_answer_reply(user, aid):
    data = request.get_json(silent=True) or {}
    content = (data.get('content') or '').strip()
    if not content:
        return jsonify({'error': 'content_required'}), 400
    if len(content) > 1000:
        return jsonify({'error': 'too_long'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM question_answers WHERE id=%s", (aid,))
            if not cur.fetchone():
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            cur.execute("INSERT INTO question_replies (answer_id, user_id, content) VALUES (%s,%s,%s)",
                        (aid, user['id'], content))
            rid = cur.lastrowid
        conn.commit()
        return jsonify({'id': rid, 'ok': True})
    finally:
        conn.close()


@bp.route('/api/daily/replies/<int:rid>', methods=['DELETE'])
@require_login
def daily_reply_delete(user, rid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id FROM question_replies WHERE id=%s", (rid,))
            row = cur.fetchone()
            if not row:
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            if row['user_id'] != user['id'] and user.get('role') not in ('admin', 'moderator'):
                conn.rollback()
                return jsonify({'error': 'forbidden'}), 403
            cur.execute("DELETE FROM question_replies WHERE id=%s", (rid,))
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()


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
