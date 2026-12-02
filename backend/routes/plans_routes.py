# -*- coding: utf-8 -*-
"""计划 / 番茄钟（v2.2 计划功能）：学习目标管理 + 专注计时 + 专注统计。

数据表 plans / focus_sessions 由 db.init_db() 幂等创建。全部要求登录，
只能操作自己的计划与专注记录（别人的 id 一律 404，不泄露）。

进度口径（与 docs/plans-design.md 一致，前端按此实现）：
- target_type=minutes：目标是累计专注分钟，current_value += 本次实际分钟。
- target_type=read：目标是读完关联笔记，target_value 一般为 100，
  current_value 直接取该笔记的阅读进度 pct（0-100）。
- target_type=review：目标是复习篇数，完成一次番茄计 1 篇。
- current_value 达到 target_value 时计划自动变为 done。
- 完成番茄且关联了 doc_id 时，阅读进度推进一格（pct +5，上限 100，
  到 98 即 finished），复用 reading_progress 表（misc_routes 的
  /api/reading-progress 同一张表），不另起一套。
- 计时以后端 started_at 为准：actual_min 由服务端按
  TIMESTAMPDIFF(MINUTE, started_at, NOW()) 算，不信任客户端上报；
  切后台/锁屏回来时间依然对得上。
"""
from datetime import date, datetime, timedelta

from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login

bp = Blueprint('plans', __name__)

TARGET_TYPES = ('minutes', 'read', 'review')
# 阅读进度“一格”：一次专注推进 5 个百分点
READ_BUMP = 5


def _parse_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_date(value):
    """'YYYY-MM-DD' 或空 → date/None；格式不对返回 False（调用方判 400）。"""
    if value is None or value == '':
        return None
    try:
        return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()
    except ValueError:
        return False


def _own_plan(cur, plan_id, user_id):
    """取属于该用户的计划行；不存在或非本人返回 None（统一 404）。"""
    cur.execute("SELECT * FROM plans WHERE id=%s AND user_id=%s", (plan_id, user_id))
    return cur.fetchone()


def _visible_doc(cur, doc_id, user_id):
    """计划可关联的笔记：自己的，或公开的；否则 None。"""
    cur.execute("SELECT id, user_id, visibility FROM docs WHERE id=%s", (doc_id,))
    d = cur.fetchone()
    if not d:
        return None
    if d['user_id'] == user_id or d['visibility'] == 'public':
        return d
    return None


def _shape_plan(row):
    """计划行 → 返回体：进度（0-1）、倒计时天数（无截止日为 None，负数=已逾期）。"""
    target = int(row['target_value'] or 0)
    current = int(row['current_value'] or 0)
    progress = min(1.0, current / target) if target > 0 else 0.0
    deadline = row['deadline']
    if isinstance(deadline, datetime):
        deadline = deadline.date()
    days_left = (deadline - date.today()).days if deadline else None
    return {
        'id': row['id'],
        'title': row['title'],
        'doc_id': row['doc_id'],
        'doc_title': row.get('doc_title'),
        'folder': row['folder'],
        'target_type': row['target_type'],
        'target_value': target,
        'current_value': current,
        'progress': round(progress, 2),
        'deadline': deadline.isoformat() if deadline else None,
        'days_left': days_left,
        'overdue': days_left is not None and days_left < 0,
        'daily_tomatoes': int(row['daily_tomatoes'] or 0),
        'status': row['status'],
        'created_at': str(row['created_at']) if row.get('created_at') else None,
        'updated_at': str(row['updated_at']) if row.get('updated_at') else None,
    }


def _bump_reading(cur, user_id, doc_id):
    """阅读进度推进一格：pct +5（上限 100），到 98 即 finished；返回新 pct。"""
    cur.execute("SELECT pct FROM reading_progress WHERE user_id=%s AND doc_id=%s",
                (user_id, doc_id))
    row = cur.fetchone()
    new_pct = min(100, int(row['pct'] or 0) + READ_BUMP) if row else READ_BUMP
    cur.execute(
        "INSERT INTO reading_progress (user_id, doc_id, pct, heading, finished) "
        "VALUES (%s, %s, %s, NULL, %s) "
        "ON DUPLICATE KEY UPDATE pct=VALUES(pct), finished=VALUES(finished)",
        (user_id, doc_id, new_pct, 1 if new_pct >= 98 else 0))
    return new_pct


def _advance_plan(cur, plan, actual_min, new_pct):
    """一次完成的番茄计入计划进度；达标则自动 done。返回更新后的 current_value。"""
    target_type = plan['target_type']
    if target_type == 'minutes':
        current = int(plan['current_value'] or 0) + int(actual_min or 0)
    elif target_type == 'read':
        # read 型计划的 current_value 就是关联笔记的阅读 pct
        current = new_pct if new_pct is not None else int(plan['current_value'] or 0)
    else:  # review：完成一次番茄计 1 篇
        current = int(plan['current_value'] or 0) + 1
    status = plan['status']
    if int(plan['target_value'] or 0) > 0 and current >= int(plan['target_value']):
        status = 'done'
    cur.execute("UPDATE plans SET current_value=%s, status=%s WHERE id=%s",
                (current, status, plan['id']))
    return current


@bp.route('/api/plans', methods=['GET'])
@require_login
def list_plans(user=None):
    """我的计划列表。?status=active|done|archived，不传则全部；
    进行中在前、已完成/已归档在后，同状态按创建时间倒序。"""
    status = (request.args.get('status') or '').strip()
    if status == 'all':
        status = ''
    if status and status not in ('active', 'done', 'archived'):
        return jsonify({'error': 'status 须为 active / done / archived'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            sql = """SELECT p.*, d.title AS doc_title FROM plans p
                LEFT JOIN docs d ON d.id=p.doc_id
                WHERE p.user_id=%s"""
            args = [user['id']]
            if status:
                sql += " AND p.status=%s"
                args.append(status)
            sql += (" ORDER BY CASE p.status WHEN 'active' THEN 0 WHEN 'done' THEN 1 "
                    "ELSE 2 END, p.created_at DESC")
            cur.execute(sql, args)
            plans = [_shape_plan(r) for r in cur.fetchall()]
    finally:
        conn.close()
    return jsonify({'plans': plans})


@bp.route('/api/plans', methods=['POST'])
@require_login
def create_plan(user=None):
    """新建计划。body: {title*, target_type*, target_value*, doc_id?, folder?,
    deadline?('YYYY-MM-DD'), daily_tomatoes?}"""
    data = request.get_json(silent=True) or {}
    title = (data.get('title') or '').strip()
    if not title or len(title) > 100:
        return jsonify({'error': '标题需在 1-100 字内'}), 400
    target_type = str(data.get('target_type') or '')
    if target_type not in TARGET_TYPES:
        return jsonify({'error': 'target_type 须为 minutes / read / review'}), 400
    target_value = _parse_int(data.get('target_value'), 0)
    if target_value <= 0:
        return jsonify({'error': 'target_value 须为正整数'}), 400
    doc_id = _parse_int(data.get('doc_id'), 0) or None
    folder = (data.get('folder') or '').strip()[:64] or None
    deadline = _parse_date(data.get('deadline'))
    if deadline is False:
        return jsonify({'error': 'deadline 格式须为 YYYY-MM-DD'}), 400
    daily_tomatoes = max(0, _parse_int(data.get('daily_tomatoes'), 0))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if doc_id and not _visible_doc(cur, doc_id, user['id']):
                return jsonify({'error': '笔记不存在或无权关联'}), 404
            cur.execute(
                """INSERT INTO plans (user_id, title, doc_id, folder, target_type,
                    target_value, current_value, deadline, daily_tomatoes, status)
                   VALUES (%s, %s, %s, %s, %s, %s, 0, %s, %s, 'active')""",
                (user['id'], title, doc_id, folder, target_type, target_value,
                 deadline, daily_tomatoes))
            plan_id = cur.lastrowid
            cur.execute("SELECT * FROM plans WHERE id=%s", (plan_id,))
            plan = _shape_plan(cur.fetchone())
        conn.commit()
    finally:
        conn.close()
    return jsonify({'plan': plan})


@bp.route('/api/plans/<int:plan_id>', methods=['PUT'])
@require_login
def update_plan(plan_id, user=None):
    """编辑计划：只更新 body 里传了的字段；改目标后进度不重置，
    current_value 超过新 target 时下次完成番茄即自动 done。不是自己的 404。"""
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            plan = _own_plan(cur, plan_id, user['id'])
            if not plan:
                return jsonify({'error': 'not_found'}), 404
            sets, args = [], []
            if 'title' in data:
                title = (data.get('title') or '').strip()
                if not title or len(title) > 100:
                    return jsonify({'error': '标题需在 1-100 字内'}), 400
                sets.append('title=%s')
                args.append(title)
            if 'doc_id' in data:
                doc_id = _parse_int(data.get('doc_id'), 0) or None
                if doc_id and not _visible_doc(cur, doc_id, user['id']):
                    return jsonify({'error': '笔记不存在或无权关联'}), 404
                sets.append('doc_id=%s')
                args.append(doc_id)
            if 'folder' in data:
                sets.append('folder=%s')
                args.append((data.get('folder') or '').strip()[:64] or None)
            if 'target_type' in data:
                if str(data.get('target_type') or '') not in TARGET_TYPES:
                    return jsonify({'error': 'target_type 须为 minutes / read / review'}), 400
                sets.append('target_type=%s')
                args.append(data['target_type'])
            if 'target_value' in data:
                target_value = _parse_int(data.get('target_value'), 0)
                if target_value <= 0:
                    return jsonify({'error': 'target_value 须为正整数'}), 400
                sets.append('target_value=%s')
                args.append(target_value)
            if 'deadline' in data:
                deadline = _parse_date(data.get('deadline'))
                if deadline is False:
                    return jsonify({'error': 'deadline 格式须为 YYYY-MM-DD'}), 400
                sets.append('deadline=%s')
                args.append(deadline)
            if 'daily_tomatoes' in data:
                sets.append('daily_tomatoes=%s')
                args.append(max(0, _parse_int(data.get('daily_tomatoes'), 0)))
            if not sets:
                return jsonify({'error': '没有可更新的字段'}), 400
            cur.execute("UPDATE plans SET " + ', '.join(sets) + " WHERE id=%s",
                        (*args, plan_id))
            cur.execute("SELECT p.*, d.title AS doc_title FROM plans p "
                        "LEFT JOIN docs d ON d.id=p.doc_id WHERE p.id=%s", (plan_id,))
            plan = _shape_plan(cur.fetchone())
        conn.commit()
    finally:
        conn.close()
    return jsonify({'plan': plan})


@bp.route('/api/plans/<int:plan_id>/archive', methods=['POST'])
@require_login
def archive_plan(plan_id, user=None):
    """归档计划（status=archived）；不是自己的 404。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _own_plan(cur, plan_id, user['id']):
                return jsonify({'error': 'not_found'}), 404
            cur.execute("UPDATE plans SET status='archived' WHERE id=%s", (plan_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/plans/<int:plan_id>/done', methods=['POST'])
@require_login
def done_plan(plan_id, user=None):
    """手动把计划标为已完成（status=done）；不是自己的 404。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _own_plan(cur, plan_id, user['id']):
                return jsonify({'error': 'not_found'}), 404
            cur.execute("UPDATE plans SET status='done' WHERE id=%s", (plan_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/focus/start', methods=['POST'])
@require_login
def focus_start(user=None):
    """开始一次专注。body: {plan_id?, doc_id?, duration_min?=25}。
    plan_id/doc_id 任选：只传 plan_id 时 doc 取计划关联的笔记。
    开始前把我之前未结束的专注记为打断（防切后台/闪退后悬着未结的会话）。"""
    data = request.get_json(silent=True) or {}
    plan_id = _parse_int(data.get('plan_id'), 0) or None
    doc_id = _parse_int(data.get('doc_id'), 0) or None
    duration_min = _parse_int(data.get('duration_min'), 25)
    if duration_min <= 0 or duration_min > 180:
        return jsonify({'error': 'duration_min 须在 1-180 分钟内'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            plan = None
            if plan_id:
                plan = _own_plan(cur, plan_id, user['id'])
                if not plan:
                    return jsonify({'error': 'not_found'}), 404
                if plan['status'] != 'active':
                    return jsonify({'error': '计划已完成或已归档'}), 400
                if not doc_id:
                    doc_id = plan['doc_id']
            if doc_id and not _visible_doc(cur, doc_id, user['id']):
                return jsonify({'error': '笔记不存在或无权关联'}), 404
            # 悬着的旧会话记为打断（actual_min 按已过分钟算）
            cur.execute("""UPDATE focus_sessions
                SET status='interrupted', ended_at=NOW(),
                    actual_min=TIMESTAMPDIFF(MINUTE, started_at, NOW())
                WHERE user_id=%s AND ended_at IS NULL""", (user['id'],))
            cur.execute(
                """INSERT INTO focus_sessions (user_id, plan_id, doc_id, duration_min)
                   VALUES (%s, %s, %s, %s)""",
                (user['id'], plan_id, doc_id, duration_min))
            session_id = cur.lastrowid
            cur.execute("SELECT id, plan_id, doc_id, duration_min, "
                        "CAST(started_at AS CHAR) AS started_at FROM focus_sessions "
                        "WHERE id=%s", (session_id,))
            session = cur.fetchone()
        conn.commit()
    finally:
        conn.close()
    return jsonify({'session': session})


@bp.route('/api/focus/finish', methods=['POST'])
@require_login
def focus_finish(user=None):
    """结束一次专注。body: {session_id*, status: done|interrupted,
    interrupt_reason?}。actual_min 由服务端按 started_at 算；
    status=done 时计入计划进度，关联了 doc_id 则阅读进度推进一格。"""
    data = request.get_json(silent=True) or {}
    session_id = _parse_int(data.get('session_id'), 0)
    status = str(data.get('status') or '')
    if not session_id:
        return jsonify({'error': '缺少 session_id'}), 400
    if status not in ('done', 'interrupted'):
        return jsonify({'error': 'status 须为 done / interrupted'}), 400
    interrupt_reason = (data.get('interrupt_reason') or '').strip()[:64] or None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM focus_sessions WHERE id=%s AND user_id=%s",
                        (session_id, user['id']))
            session = cur.fetchone()
            if not session:
                return jsonify({'error': 'not_found'}), 404
            if session['ended_at'] is not None:
                return jsonify({'error': '该专注已结束'}), 400
            # 实际分钟以后端时间为准（开始时间戳 - 现在）
            cur.execute("SELECT TIMESTAMPDIFF(MINUTE, started_at, NOW()) AS mins "
                        "FROM focus_sessions WHERE id=%s", (session_id,))
            actual_min = int(cur.fetchone()['mins'] or 0)
            cur.execute("""UPDATE focus_sessions
                SET status=%s, ended_at=NOW(), actual_min=%s, interrupt_reason=%s
                WHERE id=%s""",
                        (status, actual_min, interrupt_reason, session_id))
            plan = None
            if status == 'done':
                # 关联笔记：会话自己的 doc_id 优先，否则取计划关联的
                doc_id = session['doc_id']
                if session['plan_id']:
                    plan = _own_plan(cur, session['plan_id'], user['id'])
                    if plan and not doc_id:
                        doc_id = plan['doc_id']
                new_pct = None
                if doc_id:
                    new_pct = _bump_reading(cur, user['id'], doc_id)
                if plan:
                    _advance_plan(cur, plan, actual_min, new_pct)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'actual_min': actual_min,
                    'plan_id': plan['id'] if plan else None})


@bp.route('/api/focus/stats', methods=['GET'])
@require_login
def focus_stats(user=None):
    """专注统计：今日 + 本周（分钟/番茄数/次数/按天）+ 连续专注天数。
    只统计已完成（status='done'）的会话；本周按自然周（周一至今天）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT
                    COALESCE(SUM(CASE WHEN DATE(started_at)=CURDATE() THEN actual_min ELSE 0 END), 0) AS today_minutes,
                    COALESCE(SUM(CASE WHEN DATE(started_at)=CURDATE() THEN 1 ELSE 0 END), 0) AS today_sessions,
                    COALESCE(SUM(CASE WHEN YEARWEEK(started_at, 1)=YEARWEEK(CURDATE(), 1) THEN actual_min ELSE 0 END), 0) AS week_minutes,
                    COALESCE(SUM(CASE WHEN YEARWEEK(started_at, 1)=YEARWEEK(CURDATE(), 1) THEN 1 ELSE 0 END), 0) AS week_sessions
                FROM focus_sessions
                WHERE user_id=%s AND status='done'""", (user['id'],))
            agg = cur.fetchone()
            # 本周按天（周一到今天，含 0 的天也返回，前端画柱状图直接用）
            cur.execute("""SELECT DATE(started_at) AS d,
                    COALESCE(SUM(actual_min), 0) AS minutes, COUNT(*) AS sessions
                FROM focus_sessions
                WHERE user_id=%s AND status='done'
                    AND YEARWEEK(started_at, 1)=YEARWEEK(CURDATE(), 1)
                GROUP BY DATE(started_at) ORDER BY d ASC""", (user['id'],))
            by_day_rows = {str(r['d']): {'date': str(r['d']), 'minutes': int(r['minutes']),
                                      'sessions': int(r['sessions'])}
                           for r in cur.fetchall()}
            # 连续天数：从今天（或昨天）往前数，哪天有已完成专注就 +1
            cur.execute("""SELECT DISTINCT DATE(started_at) AS d FROM focus_sessions
                WHERE user_id=%s AND status='done' ORDER BY d DESC LIMIT 400""",
                        (user['id'],))
            days = [r['d'] for r in cur.fetchall()]
    finally:
        conn.close()

    today = date.today()
    monday = today - timedelta(days=today.weekday())
    by_day = []
    for i in range(7):
        d = monday + timedelta(days=i)
        if d > today:
            break
        by_day.append(by_day_rows.get(str(d), {'date': str(d), 'minutes': 0, 'sessions': 0}))

    streak = 0
    if days:
        cursor_day = today
        if days[0] != today:
            cursor_day = today - timedelta(days=1)
        day_set = set(days)
        while cursor_day in day_set:
            streak += 1
            cursor_day -= timedelta(days=1)

    return jsonify({
        'today': {'minutes': int(agg['today_minutes'] or 0),
                  'sessions': int(agg['today_sessions'] or 0)},
        'week': {'minutes': int(agg['week_minutes'] or 0),
                 'sessions': int(agg['week_sessions'] or 0),
                 'by_day': by_day},
        'streak': streak,
    })
