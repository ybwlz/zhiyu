# -*- coding: utf-8 -*-
"""复习队列（间隔重复）：/api/review/*

- 数据表 review_schedule 由 db.init_db() 幂等创建
- 候选来源（2026-12-10 收口）：**只有用户手动加入的**（/add）。
  老路「读过/收藏过/批注过就自动补种」已被 yao 否定下线——他不想
  复习的笔记不该自己跑进队列。存量排期行不删、进度（reps/间隔/
  上次复习时间）原样保留，只是不再新增自动补种；存量行 origin=
  'auto'、手动加入的 origin='manual'（db.init_db 补列，存量默认
  'auto'）。
- 算法：简化 SM-2（见 docs/移动端与官网分层设计.md §3.3）
"""
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify

from db import get_conn
from resource_read import use_resources
from auth import require_login
from utils import client_request_id

bp = Blueprint('review', __name__)

# 每日队列上限（避免一次性堆太多把人压垮）
DAILY_LIMIT = 20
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


def _next_hard_interval(interval):
    """'模糊' 后的下次间隔天数，与 review_grade 的 hard 分支同一公式。

    1 → 3 → 7，上限 30。/api/review/due 返回 next_hard_days 供前端按钮
    文案（P1'-2）使用，不再写死“3 天后”。
    """
    interval = int(interval or 1)
    return 3 if interval < 3 else min(30, int(interval * 1.2) or 3)


def _visible_due_from():
    """到期且看得见的排期 FROM/JOIN 片段（resources/docs 两口径）。

    可见性必须在 LIMIT 之前过滤：旧实现先按排期取 20 条再过滤
    不可见/已删，队列超 20 条或混着不可见笔记时，做完这一批就
    误报「今日复习完成」，后面的到期笔记永远轮不到（2026-12-31
    学习遗留二）。total/stats.due 与列表共用这一口径。"""
    if use_resources():
        return ("FROM review_schedule s "
                "JOIN resources r ON r.id = s.doc_id "
                "JOIN docs d ON d.id = r.id "
                "WHERE s.user_id=%s AND s.next_review_at <= NOW() "
                "AND r.deleted_at IS NULL AND d.trashed_at IS NULL "
                "AND (r.visibility='public' OR r.user_id=%s)")
    return ("FROM review_schedule s "
            "JOIN docs d ON d.id = s.doc_id "
            "WHERE s.user_id=%s AND s.next_review_at <= NOW() "
            "AND d.trashed_at IS NULL "
            "AND (d.visibility='public' OR d.user_id=%s)")


def _ensure_review_log(cur):
    """review_log 兜底建表（init_db/迁移同定义，防部署顺序差）。"""
    cur.execute("""CREATE TABLE IF NOT EXISTS review_log (
        id BIGINT PRIMARY KEY AUTO_INCREMENT,
        user_id BIGINT NOT NULL,
        doc_id BIGINT NOT NULL,
        grade VARCHAR(16) NOT NULL DEFAULT '',
        reviewed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY idx_user_time (user_id, reviewed_at),
        KEY idx_user_doc (user_id, doc_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS "
                "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='review_log' "
                "AND COLUMN_NAME='client_request_id'")
    if (cur.fetchone() or {}).get('c', 0) == 0:
        cur.execute("ALTER TABLE review_log ADD COLUMN "
                    "client_request_id VARCHAR(64) NULL")
        cur.execute("ALTER TABLE review_log ADD UNIQUE KEY "
                    "uq_review_client_req (user_id, client_request_id)")


def compute_review_stats(cur, uid):
    """待复习数 / 今日已复习 / 连续天数 / 累计复习（/stats 与 MCP
    get_review_stats 同口径，只写这一份）。

    due 只数看得见的到期排期；done_today/streak/reviewed_total 以
    review_log 历史为准，存量 last_reviewed_at 单字段作兜底并入
    （同一篇跨天复习不再互相覆盖）。"""
    cur.execute("SELECT COUNT(*) AS c " + _visible_due_from(), (uid, uid))
    due = cur.fetchone()['c']
    _ensure_review_log(cur)
    # 今日已复习：日志与存量单字段按 doc 去重合并
    cur.execute("""SELECT COUNT(*) AS c FROM (
            SELECT doc_id FROM review_log
             WHERE user_id=%s AND DATE(reviewed_at) = CURDATE()
            UNION
            SELECT doc_id FROM review_schedule
             WHERE user_id=%s AND DATE(last_reviewed_at) = CURDATE()
        ) t""", (uid, uid))
    done_today = cur.fetchone()['c']
    cur.execute("""SELECT COUNT(*) AS c FROM (
            SELECT doc_id FROM review_log WHERE user_id=%s
            UNION
            SELECT doc_id FROM review_schedule
             WHERE user_id=%s AND last_reviewed_at IS NOT NULL
        ) t""", (uid, uid))
    reviewed_total = cur.fetchone()['c']
    # 连续天数：日志日期 ∪ 存量单字段日期，从今天（或昨天）往前数
    cur.execute("""SELECT DISTINCT d FROM (
            SELECT DATE(reviewed_at) AS d FROM review_log WHERE user_id=%s
            UNION
            SELECT DATE(last_reviewed_at) AS d FROM review_schedule
             WHERE user_id=%s AND last_reviewed_at IS NOT NULL
        ) t ORDER BY d DESC LIMIT 400""", (uid, uid))
    days = [r['d'] for r in cur.fetchall() if r['d']]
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
    return {'due': due, 'done_today': done_today, 'streak': streak,
            'reviewed_total': reviewed_total}


@bp.route('/api/review/due', methods=['GET'])
@require_login
def review_due(user=None):
    """今日待复习列表。2026-12-10 收口后只含手动入队的排期，
    不再从阅读/收藏/批注自动补种；存量排期照常返回。"""
    uid = user['id']
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 真总数：可见到期全量（前端据此知道还有下一批，
            # 做完 20 条不误报完成）；列表单批仍限 DAILY_LIMIT。
            cur.execute("SELECT COUNT(*) AS c " + _visible_due_from(),
                        (uid, uid))
            total = cur.fetchone()['c']
            if not total:
                return jsonify({'success': True, 'list': [], 'total': 0})
            if use_resources():
                cur.execute(f"""SELECT r.id, d.public_id, r.title, d.type, d.content, d.format,
                    s.interval_days, s.reps, s.ease, s.last_reviewed_at, s.origin,
                    (SELECT COUNT(*) FROM note_annotations a WHERE a.doc_id=r.id AND a.user_id=%s) AS ann_count
                {_visible_due_from()}
                ORDER BY s.next_review_at ASC, s.doc_id ASC LIMIT %s""",
                    (uid, uid, uid, DAILY_LIMIT))
            else:
                cur.execute(f"""SELECT d.id, d.public_id, d.title, d.type, d.content, d.format,
                    s.interval_days, s.reps, s.ease, s.last_reviewed_at, s.origin,
                    (SELECT COUNT(*) FROM note_annotations a WHERE a.doc_id=d.id AND a.user_id=%s) AS ann_count
                {_visible_due_from()}
                ORDER BY s.next_review_at ASC, s.doc_id ASC LIMIT %s""",
                    (uid, uid, uid, DAILY_LIMIT))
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
            # 来源标记：存量自动补种 'auto' / 手动加入 'manual'
            'origin': r.get('origin') or 'auto',
            'ann_count': r['ann_count'],
            'last_reviewed_at': r['last_reviewed_at'].strftime('%Y-%m-%d') if r['last_reviewed_at'] else None,
        })
    return jsonify({'success': True, 'list': items, 'total': total})


@bp.route('/api/review/<int:doc_id>/grade', methods=['POST'])
@require_login
def review_grade(doc_id, user=None):
    """提交复习反馈：forgot / hard / good → 计算下次复习时间。"""
    uid = user['id']
    data = request.get_json(silent=True) or {}
    grade = data.get('grade')
    grade = grade.strip() if isinstance(grade, str) else ''
    if grade not in ('forgot', 'hard', 'good'):
        return jsonify({'error': 'grade 必须是 forgot / hard / good'}), 400
    req_id, req_err = client_request_id(data)
    if req_err:
        return jsonify({'error': req_err}), 400

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT interval_days, ease, reps, lapses FROM review_schedule
                WHERE user_id=%s AND doc_id=%s""", (uid, doc_id))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '该笔记不在复习队列中'}), 404
            if req_id:
                # 超时重试认重：同键已记过就回现状不重复推进排程、
                # 不重复记日志；同键异篇/异档明说冲突（学习遗留四）
                _ensure_review_log(cur)
                cur.execute("SELECT doc_id, grade FROM review_log "
                            "WHERE user_id=%s AND client_request_id=%s",
                            (uid, req_id))
                prev = cur.fetchone()
                if prev:
                    if prev['doc_id'] != doc_id or prev['grade'] != grade:
                        return jsonify({'error': '这次打分标识已经用在'
                                        '别处了，换一个再打'}), 409
                    return jsonify({'success': True, 'grade': grade,
                                    'interval_days':
                                        int(row['interval_days'] or 1),
                                    'reps': int(row['reps'] or 0),
                                    'idempotent_replay': True})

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
            _ensure_review_log(cur)
            cur.execute("""INSERT INTO review_log
                (user_id, doc_id, grade, client_request_id)
                VALUES (%s, %s, %s, %s)""", (uid, doc_id, grade, req_id))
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
            # 复习加入存在性+可见性（resources 切读：纯元数据）。
            # 他人私密一律当不存在：曾只查存在性，可把他人私密笔记加进
            # 自己队列再借 /due 读到全文（2026-12-29 盲区四核真）。
            if use_resources():
                cur.execute("SELECT id, visibility, user_id FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
            else:
                cur.execute("SELECT id, visibility, user_id FROM docs WHERE id=%s AND trashed_at IS NULL", (doc_id,))
            doc = cur.fetchone()
            if not doc or not (doc['visibility'] == 'public' or doc['user_id'] == uid):
                return jsonify({'error': '笔记不存在'}), 404
            cur.execute("""INSERT INTO review_schedule
                (user_id, doc_id, next_review_at, interval_days, ease, reps, lapses, origin)
                VALUES (%s, %s, NOW(), 1, 2.5, 0, 0, 'manual')
                ON DUPLICATE KEY UPDATE next_review_at = NOW(), origin = 'manual'""", (uid, doc_id))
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
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            stats = compute_review_stats(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, **stats, 'daily_limit': DAILY_LIMIT})
