# -*- coding: utf-8 -*-
"""复习队列（间隔重复）：/api/review/*

- 数据表 review_schedule 由 db.init_db() 幂等创建
- 候选来源（用户零额外操作）：read_logs 读过的 / note_favorites 收藏的 /
  note_annotations 有批注的 / 用户手动加入的
- 算法：简化 SM-2（见 docs/移动端与官网分层设计.md §3.3）
"""
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify

from db import get_conn
from resource_read import use_resources
from auth import require_login

bp = Blueprint('review', __name__)

# 每日队列上限（避免一次性堆太多把人压垮）
DAILY_LIMIT = 20
# 自动入队时最多从历史里补种多少条
SEED_LIMIT = 20
# 摘要长度
EXCERPT_LEN = 80


def _excerpt(content):
    """把 markdown 正文压成一句话摘要，用于复习卡片。"""
    if not content:
        return ''
    txt = str(content)
    # 去掉常见 markdown 记号，只留可读文字
    for ch in ('#', '*', '`', '>', '[', ']', '(', ')', '!', '|', '-', '='):
        txt = txt.replace(ch, ' ')
    txt = ' '.join(txt.split())
    return txt[:EXCERPT_LEN] + ('…' if len(txt) > EXCERPT_LEN else '')


def _seed_candidates(cur, uid, exclude_ids):
    """从阅读记录 / 收藏 / 批注里挑候选补种进 review_schedule，返回补种条数。

    补种条件：用户自己的笔记（私密也算自己的），或公开的。
    已存在的（含被排除的）不重复补种。
    """
    seeded = 0
    # 候选来源：最近读过的 20 篇 + 收藏的（resources 切读：归属/可见性在 resources）
    if use_resources():
        cur.execute("""
            SELECT r.id FROM read_logs rl JOIN resources r ON r.id = rl.doc_id
            WHERE rl.user_id = %s AND (r.user_id = %s OR r.visibility = 'public') AND r.deleted_at IS NULL
            GROUP BY r.id ORDER BY MAX(rl.created_at) DESC LIMIT %s
        """, (uid, uid, SEED_LIMIT))
    else:
        cur.execute("""
            SELECT d.id FROM read_logs r JOIN docs d ON d.id = r.doc_id
            WHERE r.user_id = %s AND (d.user_id = %s OR d.visibility = 'public')
            GROUP BY d.id ORDER BY MAX(r.created_at) DESC LIMIT %s
        """, (uid, uid, SEED_LIMIT))
    cand = [r['id'] for r in cur.fetchall()]

    cur.execute("SELECT doc_id FROM note_favorites WHERE user_id=%s ORDER BY created_at DESC LIMIT %s",
                (uid, SEED_LIMIT))
    cand += [r['doc_id'] for r in cur.fetchall()]

    # 批注来源（resources 切读：归属/可见性在 resources）
    if use_resources():
        cur.execute("""
            SELECT DISTINCT r.id FROM note_annotations a JOIN resources r ON r.id = a.doc_id
            WHERE a.user_id = %s AND (r.user_id = %s OR r.visibility = 'public') AND r.deleted_at IS NULL LIMIT %s
        """, (uid, uid, SEED_LIMIT))
    else:
        cur.execute("""
            SELECT DISTINCT d.id FROM note_annotations a JOIN docs d ON d.id = a.doc_id
            WHERE a.user_id = %s AND (d.user_id = %s OR d.visibility = 'public') LIMIT %s
        """, (uid, uid, SEED_LIMIT))
    cand += [r['id'] for r in cur.fetchall()]

    seen = set(exclude_ids)
    now = datetime.now()
    for did in cand:
        if did in seen:
            continue
        seen.add(did)
        try:
            cur.execute("""INSERT IGNORE INTO review_schedule
                (user_id, doc_id, next_review_at, interval_days, ease, reps, lapses)
                VALUES (%s, %s, %s, 1, 2.5, 0, 0)""", (uid, did, now))
            seeded += cur.rowcount or 0
        except Exception:
            pass
    return seeded


def _next_hard_interval(interval):
    """'模糊' 后的下次间隔天数，与 review_grade 的 hard 分支同一公式。

    1 → 3 → 7，上限 30。/api/review/due 返回 next_hard_days 供前端按钮
    文案（P1'-2）使用，不再写死“3 天后”。
    """
    interval = int(interval or 1)
    return 3 if interval < 3 else min(30, int(interval * 1.2) or 3)


@bp.route('/api/review/due', methods=['GET'])
@require_login
def review_due(user=None):
    """今日待复习列表。首次进入时从阅读/收藏/批注自动补种。"""
    uid = user['id']
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 已排期且到期的
            cur.execute("""SELECT doc_id FROM review_schedule
                WHERE user_id=%s AND next_review_at <= NOW() LIMIT %s""", (uid, DAILY_LIMIT))
            due_ids = [r['doc_id'] for r in cur.fetchall()]

            # 不足则从历史补种，再取一次
            if len(due_ids) < DAILY_LIMIT:
                _seed_candidates(cur, uid, set(due_ids))
                conn.commit()
                cur.execute("""SELECT doc_id FROM review_schedule
                    WHERE user_id=%s AND next_review_at <= NOW()
                    ORDER BY next_review_at ASC LIMIT %s""", (uid, DAILY_LIMIT))
                due_ids = [r['doc_id'] for r in cur.fetchall()]

            if not due_ids:
                return jsonify({'success': True, 'list': [], 'total': 0})

            fmt = ','.join(['%s'] * len(due_ids))
            # 待复习列表（resources 切读：resources JOIN docs 过渡形态；
            # public_id/type/content/format 仍取 docs）
            if use_resources():
                cur.execute(f"""SELECT r.id, d.public_id, r.title, d.type, d.content, d.format,
                    s.interval_days, s.reps, s.ease, s.last_reviewed_at,
                    (SELECT COUNT(*) FROM note_annotations a WHERE a.doc_id=r.id AND a.user_id=%s) AS ann_count
                FROM resources r JOIN docs d ON d.id=r.id JOIN review_schedule s ON s.doc_id = r.id
                WHERE s.user_id=%s AND r.id IN ({fmt}) AND r.deleted_at IS NULL
                ORDER BY s.next_review_at ASC""", (uid, uid, *due_ids))
            else:
                cur.execute(f"""SELECT d.id, d.public_id, d.title, d.type, d.content, d.format,
                    s.interval_days, s.reps, s.ease, s.last_reviewed_at,
                    (SELECT COUNT(*) FROM note_annotations a WHERE a.doc_id=d.id AND a.user_id=%s) AS ann_count
                FROM docs d JOIN review_schedule s ON s.doc_id = d.id
                WHERE s.user_id=%s AND d.id IN ({fmt})
                ORDER BY s.next_review_at ASC""", (uid, uid, *due_ids))
            rows = cur.fetchall()
    finally:
        conn.close()

    items = []
    for r in rows:
        items.append({
            'doc_id': r['id'],
            'public_id': r['public_id'],
            'title': r['title'],
            'type': r['type'],
            'format': r['format'],
            'excerpt': _excerpt(r['content']),
            # 全文也返回：复习改小节制需要全文切小节，前端直接读这个字段，不再逐篇拉正文
            'content': r['content'],
            'interval_days': r['interval_days'],
            'next_hard_days': _next_hard_interval(r['interval_days']),
            'reps': r['reps'],
            'ann_count': r['ann_count'],
            'last_reviewed_at': r['last_reviewed_at'].strftime('%Y-%m-%d') if r['last_reviewed_at'] else None,
        })
    return jsonify({'success': True, 'list': items, 'total': len(items)})


@bp.route('/api/review/<int:doc_id>/grade', methods=['POST'])
@require_login
def review_grade(doc_id, user=None):
    """提交复习反馈：forgot / hard / good → 计算下次复习时间。"""
    uid = user['id']
    data = request.get_json(silent=True) or {}
    grade = (data.get('grade') or '').strip()
    if grade not in ('forgot', 'hard', 'good'):
        return jsonify({'error': 'grade 必须是 forgot / hard / good'}), 400

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT interval_days, ease, reps, lapses FROM review_schedule
                WHERE user_id=%s AND doc_id=%s""", (uid, doc_id))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '该笔记不在复习队列中'}), 404

            interval = int(row['interval_days'] or 1)
            ease = float(row['ease'] or 2.5)
            reps = int(row['reps'] or 0)
            lapses = int(row['lapses'] or 0)

            if grade == 'forgot':
                interval = 1
                reps = 0
                lapses += 1
                ease = max(1.3, ease - 0.2)
            elif grade == 'hard':
                interval = _next_hard_interval(interval)
                reps += 1
                ease = max(1.3, ease - 0.15)
            else:  # good
                # 1 → 3 → 7 → 15 → 30，上限 180
                interval = 3 if interval < 3 else min(180, int(interval * ease))
                reps += 1

            cur.execute("""UPDATE review_schedule
                SET next_review_at = DATE_ADD(NOW(), INTERVAL %s DAY),
                    interval_days = %s, ease = %s, reps = %s, lapses = %s,
                    last_reviewed_at = NOW()
                WHERE user_id=%s AND doc_id=%s""",
                (interval, interval, ease, reps, lapses, uid, doc_id))
        conn.commit()
    finally:
        conn.close()

    return jsonify({'success': True, 'grade': grade,
                    'interval_days': interval, 'reps': reps})


@bp.route('/api/review/<int:doc_id>/add', methods=['POST'])
@require_login
def review_add(doc_id, user=None):
    """手动把一篇笔记加入复习队列（已在队列则重置为今天到期）。"""
    uid = user['id']
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 复习加入存在性（resources 切读：纯元数据）
            if use_resources():
                cur.execute("SELECT id FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
            else:
                cur.execute("SELECT id FROM docs WHERE id=%s", (doc_id,))
            if not cur.fetchone():
                return jsonify({'error': '笔记不存在'}), 404
            cur.execute("""INSERT INTO review_schedule
                (user_id, doc_id, next_review_at, interval_days, ease, reps, lapses)
                VALUES (%s, %s, NOW(), 1, 2.5, 0, 0)
                ON DUPLICATE KEY UPDATE next_review_at = NOW()""", (uid, doc_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/review/<int:doc_id>', methods=['DELETE'])
@require_login
def review_remove(doc_id, user=None):
    """把一篇笔记移出复习队列。"""
    uid = user['id']
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM review_schedule WHERE user_id=%s AND doc_id=%s", (uid, doc_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/review/stats', methods=['GET'])
@require_login
def review_stats(user=None):
    """待复习数 / 今日已复习 / 连续天数 / 累计复习次数。"""
    uid = user['id']
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 与 /api/review/due 同口径：统计前先从阅读/收藏/批注补种，
            # 否则新用户首次打开复习页前待复习数恒为 0（P0'-1）
            cur.execute("""SELECT doc_id FROM review_schedule
                WHERE user_id=%s AND next_review_at <= NOW() LIMIT %s""", (uid, DAILY_LIMIT))
            due_ids = [r['doc_id'] for r in cur.fetchall()]
            if len(due_ids) < DAILY_LIMIT:
                _seed_candidates(cur, uid, set(due_ids))
                conn.commit()
            cur.execute("""SELECT COUNT(*) AS c FROM review_schedule
                WHERE user_id=%s AND next_review_at <= NOW()""", (uid,))
            due = cur.fetchone()['c']

            cur.execute("""SELECT COUNT(*) AS c FROM review_schedule
                WHERE user_id=%s AND DATE(last_reviewed_at) = CURDATE()""", (uid,))
            done_today = cur.fetchone()['c']

            cur.execute("""SELECT COUNT(*) AS c FROM review_schedule
                WHERE user_id=%s AND last_reviewed_at IS NOT NULL""", (uid,))
            reviewed_total = cur.fetchone()['c']

            # 连续天数：从今天（或昨天）往前数，哪天有复习记录就 +1
            cur.execute("""SELECT DISTINCT DATE(last_reviewed_at) AS d FROM review_schedule
                WHERE user_id=%s AND last_reviewed_at IS NOT NULL
                ORDER BY d DESC LIMIT 400""", (uid,))
            days = [r['d'] for r in cur.fetchall()]
    finally:
        conn.close()

    streak = 0
    if days:
        today = datetime.now().date()
        cursor_day = today
        # 今天还没复习则从昨天起算，避免"今天没开始"就把连续打断
        if days[0] != today:
            cursor_day = today - timedelta(days=1)
        day_set = set(days)
        while cursor_day in day_set:
            streak += 1
            cursor_day -= timedelta(days=1)

    return jsonify({'success': True, 'due': due, 'done_today': done_today,
                    'streak': streak, 'reviewed_total': reviewed_total,
                    'daily_limit': DAILY_LIMIT})
