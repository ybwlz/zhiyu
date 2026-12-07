# -*- coding: utf-8 -*-
"""每日一问补充接口（P1-13）：往期详情、连续答题天数、参考答案。
- GET /api/daily/<qid>：单题详情（题目 + 参考答案 + 全部回答 + 我的回答）
- GET /api/daily/streak：当前登录用户的连续答题天数（按题目 qdate 计）
- POST /api/daily/<qid>/reference：管理员设置/清空参考答案
注意：每日一问是开放题，没有标准对错；reference_answer 是管理员给的参考答案/解析，
没有时前端诚实显示“暂无参考答案”，并展示最受认可的回答作为参考，绝不编造。
"""
from datetime import datetime, timedelta, timezone

from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login, get_current_user, require_backend

bp = Blueprint('quiz_history', __name__)

# 产品面向中国用户，qdate 是中国日期；服务器是 UTC 时区，所以“今天”按东八区算，
# 否则北京时间凌晨 0–8 点之间 date.today() 会差一天，连胜算错。
CHINA_TZ = timezone(timedelta(hours=8))


def _china_today():
    return datetime.now(CHINA_TZ).date()


def _question_detail(cur, qid, user_id=None):
    cur.execute("""SELECT id, qdate, title, body, reference_answer
                   FROM daily_questions WHERE id=%s""", (qid,))
    q = cur.fetchone()
    if not q:
        return None
    q['qdate'] = str(q['qdate'])
    cur.execute("""SELECT a.id, a.content, a.likes_count,
                          CAST(a.created_at AS CHAR) AS created_at,
                          (SELECT COUNT(*) FROM question_replies r WHERE r.answer_id=a.id) AS reply_count,
                          u.id AS user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar, u.avatar_index AS author_avatar_index, u.public_id
                   FROM question_answers a
                   LEFT JOIN users u ON u.id = a.user_id
                   WHERE a.question_id=%s
                   ORDER BY a.likes_count DESC, a.created_at ASC
                   LIMIT 50""", (q['id'],))
    q['answers'] = cur.fetchall()
    q['answer_count'] = len(q['answers'])
    q['my_answers'] = []
    if user_id:
        cur.execute("""SELECT id, content, likes_count, CAST(created_at AS CHAR) AS created_at
                       FROM question_answers WHERE question_id=%s AND user_id=%s
                       ORDER BY created_at ASC""", (q['id'], user_id))
        q['my_answers'] = cur.fetchall()
    return q


@bp.route('/api/daily/<int:qid>', methods=['GET'])
def daily_detail(qid):
    user = get_current_user()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            q = _question_detail(cur, qid, user['id'] if user else None)
            if not q:
                return jsonify({'error': 'not_found'}), 404
            return jsonify({'question': q})
    finally:
        conn.close()


@bp.route('/api/daily/streak', methods=['GET'])
@require_login
def daily_streak(user):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT DISTINCT q.qdate FROM question_answers a
                           JOIN daily_questions q ON q.id = a.question_id
                           WHERE a.user_id=%s ORDER BY q.qdate DESC""", (user['id'],))
            dates = {row['qdate'] for row in cur.fetchall()}
        today = _china_today()
        streak = 0
        cursor = today
        if cursor not in dates:
            cursor = today - timedelta(days=1)
        while cursor in dates:
            streak += 1
            cursor -= timedelta(days=1)
        return jsonify({
            'streak': streak,
            'total_days': len(dates),
            'answered_today': today in dates,
            'answered_dates': sorted(str(d) for d in dates),
        })
    finally:
        conn.close()


@bp.route('/api/daily/<int:qid>/reference', methods=['POST'])
@require_backend
def daily_reference(user, qid):
    """管理员/辅助管理员设置/清空参考答案（P2-29：从仅 admin 放宽到 admin+moderator，与管理后台每日一问模块一致）。"""
    data = request.get_json(silent=True) or {}
    ref = (data.get('reference_answer') or '').strip()
    if len(ref) > 2000:
        return jsonify({'error': 'too_long'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM daily_questions WHERE id=%s", (qid,))
            if not cur.fetchone():
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            cur.execute("UPDATE daily_questions SET reference_answer=%s WHERE id=%s",
                        (ref or None, qid))
        conn.commit()
        return jsonify({'ok': True})
    finally:
        conn.close()
