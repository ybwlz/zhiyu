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

专注分类（2026-12-10 专注重做，yao 定性）：旧番茄绑死笔记——背单词、
看网课、看纸质书都不在笔记里发生，绑笔记的番茄没人用得上。改法：
- 专注先选分类（focus_categories，预置 背单词/网课/刷题/看书/写作业，
  可自建/改名/删），plan_id / doc_id 降为可选关联，不选也能计时落账。
- 会话落 category_id + category_name 快照：删分类只解绑 id、历史名
  保留；改名同步刷该分类全部历史快照，统计不裂成两个分类。
- /api/focus/overview 给今日 / 本周 / 全年三档（总数 + 按分类 +
  全年按天明细，供前端画 GitHub 式热力图）；/api/focus/records 给
  最近记录列表（完成与放弃都在，放弃带原因）。统计口径与
  /api/focus/stats 一致：只算 status='done'，放弃只进记录不进统计。
"""
from datetime import date, datetime, timedelta

from flask import Blueprint, request, jsonify

from db import get_conn
from utils import text_field
from resource_read import use_resources
from auth import require_login
from routes.pet_routes import FEED_AMOUNTS, feed_pet

bp = Blueprint('plans', __name__)

TARGET_TYPES = ('minutes', 'read', 'review')
# 阅读进度“一格”：一次专注推进 5 个百分点
READ_BUMP = 5


def _parse_int(value, default=0):
    # bool/小数不许截断成整数（duration_min=25.9、target_value=1.9
    # 此前被 int() 截成合法值）；整数与数字字符串照常认
    if isinstance(value, bool):
        return default
    if isinstance(value, float):
        return int(value) if value.is_integer() else default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_remind_time(value):
    """自设提醒时间：'YYYY-MM-DDTHH:MM[:SS]' 或空格版 → datetime；
    空/None → None（沿用截止日默认提醒）；格式不对返回 False（调用方 400）。
    不校验是否已过去：编辑旧计划时原样回传过期时间不该把保存拦下，
    排期侧对过期自设时间自动回落默认提醒。"""
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        return False
    text = value.strip().replace('T', ' ')
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return False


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
    """计划可关联的笔记：自己的，或公开的；否则 None。（resources 切读：纯元数据）"""
    if use_resources():
        cur.execute("SELECT id, user_id, visibility FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
    else:
        cur.execute("SELECT id, user_id, visibility FROM docs WHERE id=%s", (doc_id,))
    d = cur.fetchone()
    if not d:
        return None
    if d['user_id'] == user_id or d['visibility'] == 'public':
        return d
    return None


# 一个计划最多关联的笔记数（POST/PUT doc_ids 共用；超了 400）
MAX_PLAN_DOCS = 50


def _parse_doc_ids(raw):
    """解析 doc_ids 入参。
    返回 (ids, error)：ids 为去重保序的 int 列表，None 表示字段未传；
    error 为 None 或错误文案（格式不对 / 超上限）。0 与负数直接丢弃。"""
    if raw is None:
        return None, None
    if not isinstance(raw, list):
        return None, 'doc_ids 须为整数数组'
    ids = []
    seen = set()
    for v in raw:
        n = _parse_int(v, 0)
        if n <= 0 or n in seen:
            continue
        seen.add(n)
        ids.append(n)
    if len(ids) > MAX_PLAN_DOCS:
        return None, '一个计划最多关联 %d 篇笔记' % MAX_PLAN_DOCS
    return ids, None


def _check_doc_ids_visible(cur, doc_ids, user_id):
    """逐个校验可见性（复用 _visible_doc）；返回第一个不可见/不存在的 id，
    全部通过返回 None。"""
    for doc_id in doc_ids:
        if not _visible_doc(cur, doc_id, user_id):
            return doc_id
    return None


def _replace_plan_docs(cur, plan_id, doc_ids):
    """plan_docs 全量替换为给定集合（调用方已校验/去重）。"""
    cur.execute("DELETE FROM plan_docs WHERE plan_id=%s", (plan_id,))
    if doc_ids:
        cur.executemany(
            "INSERT INTO plan_docs (plan_id, doc_id) VALUES (%s, %s)",
            [(plan_id, d) for d in doc_ids])


def _load_plan_docs(cur, plan_ids, user_id=None):
    """一次取回多个计划的关联笔记：{plan_id: [{id, title, available}, ...]}。
    关联后笔记被删/进回收站/他人转私密 → available=False、title=None，
    明说不可见但不泄露标题（自己的私密笔记照常显示）。
    plan_docs.created_at 只有秒级精度，同秒插入的顺序以 doc_id 兜底，
    故返回顺序只保证确定性，不保证与入参顺序完全一致；
    主笔记排第一由 _main_first 另行保证。"""
    if not plan_ids:
        return {}
    fmt = ','.join(['%s'] * len(plan_ids))
    if use_resources():
        cur.execute(
            "SELECT pd.plan_id, pd.doc_id AS id, r.title, r.user_id AS owner_id, "
            "r.visibility, (r.id IS NULL) AS gone FROM plan_docs pd "
            "LEFT JOIN resources r ON r.id=pd.doc_id AND r.deleted_at IS NULL "
            "WHERE pd.plan_id IN (" + fmt + ") "
            "ORDER BY pd.plan_id, pd.created_at, pd.doc_id",
            tuple(plan_ids))
    else:
        cur.execute(
            "SELECT pd.plan_id, pd.doc_id AS id, d.title, d.user_id AS owner_id, "
            "d.visibility, (d.id IS NULL OR d.trashed_at IS NOT NULL) AS gone "
            "FROM plan_docs pd LEFT JOIN docs d ON d.id=pd.doc_id "
            "WHERE pd.plan_id IN (" + fmt + ") "
            "ORDER BY pd.plan_id, pd.created_at, pd.doc_id",
            tuple(plan_ids))
    grouped = {}
    for r in cur.fetchall():
        available = (not r['gone'] and
                     (r['owner_id'] == user_id or r['visibility'] == 'public'))
        grouped.setdefault(r['plan_id'], []).append({
            'id': r['id'],
            'title': r['title'] if available else None,
            'available': bool(available),
        })
    return grouped


def _main_first(docs, main_doc_id):
    """把主笔记（plans.doc_id，即关联第一篇）挪到 docs[0]，其余保持原顺序。"""
    if not main_doc_id or not docs:
        return docs
    for i, d in enumerate(docs):
        if d['id'] == main_doc_id:
            return [d] + docs[:i] + docs[i + 1:]
    return docs


def _attach_plan_docs(cur, rows):
    """给计划行列表挂上 docs（就地写 row['docs']，主笔记在首位），返回 rows 本身。"""
    grouped = _load_plan_docs(cur, [r['id'] for r in rows],
                              rows[0].get('user_id') if rows else None)
    for r in rows:
        r['docs'] = _main_first(grouped.get(r['id'], []), r.get('doc_id'))
    return rows


def _shape_plan(row):
    """计划行 → 返回体：进度（0-1）、倒计时天数（无截止日为 None，负数=已逾期）。
    docs 是关联笔记 [{id, title}]（主笔记在首位）；doc_id/doc_title 保留，
    恒等于第一篇，老客户端与 focus/read 进度逻辑继续走它们。"""
    target = int(row['target_value'] or 0)
    current = int(row['current_value'] or 0)
    progress = min(1.0, current / target) if target > 0 else 0.0
    deadline = row['deadline']
    if isinstance(deadline, datetime):
        deadline = deadline.date()
    days_left = (deadline - date.today()).days if deadline else None
    docs = row.get('docs') or []
    if docs:
        # 主笔记不可见（删了/他人转私密）时 doc_title 也不许漏标题
        doc_title = docs[0]['title'] if docs[0].get('available', True) else None
    else:
        doc_title = row.get('doc_title')
    return {
        'id': row['id'],
        'title': row['title'],
        'doc_id': row['doc_id'],
        'doc_title': doc_title,
        'docs': [{'id': d['id'], 'title': d['title'],
                  'available': bool(d.get('available', True))} for d in docs],
        'folder': row['folder'],
        'target_type': row['target_type'],
        'target_value': target,
        'current_value': current,
        'progress': round(progress, 2),
        'deadline': deadline.isoformat() if deadline else None,
        # 自设提醒时间（null=没设，客户端按截止日默认提醒排期；
        # 旧行/旧库没这列时 row.get 兜底 null，不崩）
        'remind_time': (row.get('remind_time').isoformat()
                        if isinstance(row.get('remind_time'), datetime)
                        else (str(row['remind_time']).replace(' ', 'T')
                              if row.get('remind_time') else None)),
        'days_left': days_left,
        'overdue': days_left is not None and days_left < 0,
        'daily_tomatoes': int(row['daily_tomatoes'] or 0),
        # 复习安排（AI 计划按掌握度排的重读/重做，确认建计划时落库；
        # 旧行没这列时兜底空串）
        'review_note': row.get('review_note') or '',
        'status': row['status'],
        'created_at': str(row['created_at']) if row.get('created_at') else None,
        'updated_at': str(row['updated_at']) if row.get('updated_at') else None,
    }


def _bump_reading(cur, user_id, doc_id):
    """阅读进度推进一格：pct +5（上限 100），到 98 即 finished；返回新 pct。"""
    # 原子自增：并发两次 finish 各推进一格，不读-改-写丢更新
    cur.execute(
        "INSERT INTO reading_progress (user_id, doc_id, pct, heading, finished) "
        "VALUES (%s, %s, %s, NULL, 0) "
        "ON DUPLICATE KEY UPDATE "
        "finished=IF(LEAST(100, pct + %s) >= 98, 1, finished), "
        "pct=LEAST(100, pct + %s)",
        (user_id, doc_id, READ_BUMP, READ_BUMP, READ_BUMP))
    cur.execute("SELECT pct FROM reading_progress WHERE user_id=%s AND doc_id=%s",
                (user_id, doc_id))
    row = cur.fetchone()
    return int(row['pct'] or 0) if row else READ_BUMP


def _advance_plan(cur, plan, actual_min, new_pct):
    """一次完成的番茄计入计划进度；达标则自动 done。返回更新后的 current_value。
    已归档/已完成的计划不推进（归档文案明说「归档后不再推进进度」）。"""
    # 锁计划行重读：并发两次 finish 各推进一次，不丢更新、
    # 也不拿旧 status 把已归档的计划推进
    cur.execute("SELECT * FROM plans WHERE id=%s FOR UPDATE", (plan['id'],))
    fresh = cur.fetchone()
    if fresh:
        plan = fresh
    if plan.get('status') not in (None, 'active'):
        return int(plan['current_value'] or 0)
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
            # 计划列表主笔记标题（resources 切读：标题在 resources）
            if use_resources():
                sql = """SELECT p.*, r.title AS doc_title FROM plans p
                LEFT JOIN resources r ON r.id=p.doc_id AND r.deleted_at IS NULL
                AND (r.user_id=p.user_id OR r.visibility='public')
                WHERE p.user_id=%s"""
            else:
                sql = """SELECT p.*, d.title AS doc_title FROM plans p
                LEFT JOIN docs d ON d.id=p.doc_id AND d.trashed_at IS NULL
                AND (d.user_id=p.user_id OR d.visibility='public')
                WHERE p.user_id=%s"""
            args = [user['id']]
            if status:
                sql += " AND p.status=%s"
                args.append(status)
            sql += (" ORDER BY CASE p.status WHEN 'active' THEN 0 WHEN 'done' THEN 1 "
                    "ELSE 2 END, p.created_at DESC")
            cur.execute(sql, args)
            rows = cur.fetchall()
            _attach_plan_docs(cur, rows)  # 一条 IN 查询取全部关联笔记，不 N+1
            plans = [_shape_plan(r) for r in rows]
    finally:
        conn.close()
    return jsonify({'plans': plans})


@bp.route('/api/plans', methods=['POST'])
@require_login
def create_plan(user=None):
    """新建计划。body: {title*, target_type*, target_value*, doc_id?, doc_ids?,
    folder?, deadline?('YYYY-MM-DD'), daily_tomatoes?}。
    doc_ids 优先于 doc_id：传了 doc_ids 就按它落库（plans.doc_id=第一篇，
    plan_docs 写全量）；没传则走现有 doc_id 逻辑（单篇也同步写 plan_docs）。"""
    data = request.get_json(silent=True) or {}
    title = text_field(data, 'title').strip()
    if not title or len(title) > 100:
        return jsonify({'error': '标题需在 1-100 字内'}), 400
    target_type = str(data.get('target_type') or '')
    if target_type not in TARGET_TYPES:
        return jsonify({'error': 'target_type 须为 minutes / read / review'}), 400
    target_value = _parse_int(data.get('target_value'), 0)
    if target_value <= 0 or target_value > 2000000000:
        return jsonify({'error': 'target_value 须为正整数'}), 400
    doc_ids, doc_err = _parse_doc_ids(data.get('doc_ids'))
    if doc_err:
        return jsonify({'error': doc_err}), 400
    if doc_ids is None:
        doc_id = _parse_int(data.get('doc_id'), 0) or None
        doc_ids = [doc_id] if doc_id else []
    else:
        doc_id = doc_ids[0] if doc_ids else None
    folder = text_field(data, 'folder').strip()[:64] or None
    deadline = _parse_date(data.get('deadline'))
    if deadline is False:
        return jsonify({'error': 'deadline 格式须为 YYYY-MM-DD'}), 400
    remind_time = _parse_remind_time(data.get('remind_time'))
    if remind_time is False:
        return jsonify({'error': '提醒时间格式不对，请重新选择提醒时间'}), 400
    daily_tomatoes = min(1000, max(0, _parse_int(data.get('daily_tomatoes'), 0)))
    review_note = str(data.get('review_note') or '').strip()[:1000] or None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            bad = _check_doc_ids_visible(cur, doc_ids, user['id'])
            if bad is not None:
                return jsonify({'error': '笔记不存在或无权关联'}), 404
            cur.execute(
                """INSERT INTO plans (user_id, title, doc_id, folder, target_type,
                    target_value, current_value, deadline, remind_time,
                    daily_tomatoes, review_note, status)
                   VALUES (%s, %s, %s, %s, %s, %s, 0, %s, %s, %s, %s, 'active')""",
                (user['id'], title, doc_id, folder, target_type, target_value,
                 deadline, remind_time, daily_tomatoes, review_note))
            plan_id = cur.lastrowid
            _replace_plan_docs(cur, plan_id, doc_ids)
            cur.execute("SELECT * FROM plans WHERE id=%s", (plan_id,))
            row = cur.fetchone()
            _attach_plan_docs(cur, [row])
            plan = _shape_plan(row)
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
            doc_ids = None  # None = 本次不动关联；列表（含空）= 替换整个集合
            if 'title' in data:
                title = text_field(data, 'title').strip()
                if not title or len(title) > 100:
                    return jsonify({'error': '标题需在 1-100 字内'}), 400
                sets.append('title=%s')
                args.append(title)
            if data.get('doc_ids') is not None:
                # doc_ids 优先于 doc_id：传了就按它替换集合，并同步 plans.doc_id
                doc_ids, doc_err = _parse_doc_ids(data.get('doc_ids'))
                if doc_err:
                    return jsonify({'error': doc_err}), 400
                bad = _check_doc_ids_visible(cur, doc_ids, user['id'])
                if bad is not None:
                    return jsonify({'error': '笔记不存在或无权关联'}), 404
                sets.append('doc_id=%s')
                args.append(doc_ids[0] if doc_ids else None)
            elif 'doc_id' in data:
                doc_id = _parse_int(data.get('doc_id'), 0) or None
                if doc_id and not _visible_doc(cur, doc_id, user['id']):
                    return jsonify({'error': '笔记不存在或无权关联'}), 404
                sets.append('doc_id=%s')
                args.append(doc_id)
                doc_ids = [doc_id] if doc_id else []
            if 'folder' in data:
                sets.append('folder=%s')
                args.append(text_field(data, 'folder').strip()[:64] or None)
            if 'target_type' in data:
                if str(data.get('target_type') or '') not in TARGET_TYPES:
                    return jsonify({'error': 'target_type 须为 minutes / read / review'}), 400
                sets.append('target_type=%s')
                args.append(data['target_type'])
            if 'target_value' in data:
                target_value = _parse_int(data.get('target_value'), 0)
                if target_value <= 0 or target_value > 2000000000:
                    return jsonify({'error': 'target_value 须为正整数'}), 400
                sets.append('target_value=%s')
                args.append(target_value)
            if 'deadline' in data:
                deadline = _parse_date(data.get('deadline'))
                if deadline is False:
                    return jsonify({'error': 'deadline 格式须为 YYYY-MM-DD'}), 400
                sets.append('deadline=%s')
                args.append(deadline)
            if 'remind_time' in data:
                # 传 null/空 = 清除自设提醒，回到截止日默认提醒
                remind_time = _parse_remind_time(data.get('remind_time'))
                if remind_time is False:
                    return jsonify(
                        {'error': '提醒时间格式不对，请重新选择提醒时间'}), 400
                sets.append('remind_time=%s')
                args.append(remind_time)
            if 'daily_tomatoes' in data:
                sets.append('daily_tomatoes=%s')
                args.append(min(1000, max(0, _parse_int(data.get('daily_tomatoes'), 0))))
            if 'review_note' in data:
                sets.append('review_note=%s')
                args.append(str(data.get('review_note') or '').strip()[:1000] or None)
            if not sets:
                return jsonify({'error': '没有可更新的字段'}), 400
            cur.execute("UPDATE plans SET " + ', '.join(sets) + " WHERE id=%s",
                        (*args, plan_id))
            if doc_ids is not None:
                _replace_plan_docs(cur, plan_id, doc_ids)
            # 更新后回读计划主笔记标题（resources 切读：标题在 resources）
            if use_resources():
                cur.execute("SELECT p.*, r.title AS doc_title FROM plans p "
                            "LEFT JOIN resources r ON r.id=p.doc_id AND r.deleted_at IS NULL "
                            "AND (r.user_id=p.user_id OR r.visibility='public') WHERE p.id=%s", (plan_id,))
            else:
                cur.execute("SELECT p.*, d.title AS doc_title FROM plans p "
                            "LEFT JOIN docs d ON d.id=p.doc_id AND d.trashed_at IS NULL "
                            "AND (d.user_id=p.user_id OR d.visibility='public') WHERE p.id=%s", (plan_id,))
            row = cur.fetchone()
            _attach_plan_docs(cur, [row])
            plan = _shape_plan(row)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'plan': plan})


@bp.route('/api/plans/<int:plan_id>/docs', methods=['GET'])
@require_login
def get_plan_docs(plan_id, user=None):
    """取一个计划关联的全部笔记 [{id, title}]（主笔记在首位）；不是自己的 404。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            plan = _own_plan(cur, plan_id, user['id'])
            if not plan:
                return jsonify({'error': 'not_found'}), 404
            docs = _load_plan_docs(cur, [plan_id], user['id']).get(plan_id, [])
            docs = _main_first(docs, plan.get('doc_id'))
    finally:
        conn.close()
    return jsonify({'docs': docs})


@bp.route('/api/plans/<int:plan_id>/docs', methods=['PUT'])
@require_login
def set_plan_docs(plan_id, user=None):
    """替换一个计划的全部关联笔记。body: {doc_ids: [...]}（空数组 = 清空关联）；
    逐个校验可见性、去重、上限 50 篇，并同步 plans.doc_id 为第一篇；
    不是自己的 404。"""
    data = request.get_json(silent=True) or {}
    if data.get('doc_ids') is None:
        return jsonify({'error': '缺少 doc_ids'}), 400
    doc_ids, doc_err = _parse_doc_ids(data.get('doc_ids'))
    if doc_err:
        return jsonify({'error': doc_err}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            plan = _own_plan(cur, plan_id, user['id'])
            if not plan:
                return jsonify({'error': 'not_found'}), 404
            bad = _check_doc_ids_visible(cur, doc_ids, user['id'])
            if bad is not None:
                return jsonify({'error': '笔记不存在或无权关联'}), 404
            _replace_plan_docs(cur, plan_id, doc_ids)
            cur.execute("UPDATE plans SET doc_id=%s WHERE id=%s",
                        (doc_ids[0] if doc_ids else None, plan_id))
            docs = _main_first(_load_plan_docs(cur, [plan_id], user['id']).get(plan_id, []),
                               doc_ids[0] if doc_ids else None)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'docs': docs})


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
            plan = _own_plan(cur, plan_id, user['id'])
            if not plan:
                return jsonify({'error': 'not_found'}), 404
            # 原子抢占：并发连点只有一笔把状态改成 done 并喂宠物
            cur.execute("UPDATE plans SET status='done' WHERE id=%s "
                        "AND status<>'done'", (plan_id,))
            if cur.rowcount:
                try:
                    feed_pet(cur, user['id'], 'plan',
                             FEED_AMOUNTS['plan'], plan_id)
                except Exception:
                    pass  # 宠物喂养失败不许拖垮计划主流程
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/plans/<int:plan_id>', methods=['DELETE'])
@require_login
def delete_plan(plan_id, user=None):
    """删除计划：清关联笔记、专注记录只解绑不删（历史统计不丢）；
    不是自己的 404。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _own_plan(cur, plan_id, user['id']):
                return jsonify({'error': 'not_found'}), 404
            cur.execute("DELETE FROM plan_docs WHERE plan_id=%s", (plan_id,))
            cur.execute("UPDATE focus_sessions SET plan_id=NULL "
                        "WHERE plan_id=%s", (plan_id,))
            cur.execute("DELETE FROM plans WHERE id=%s", (plan_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/plans/<int:plan_id>/restore', methods=['POST'])
@require_login
def restore_plan(plan_id, user=None):
    """把已完成/已归档的计划恢复进行中（误操作可挽回）；不是自己的 404。
    进度不清零，current_value 原样保留。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _own_plan(cur, plan_id, user['id']):
                return jsonify({'error': 'not_found'}), 404
            cur.execute("UPDATE plans SET status='active' WHERE id=%s",
                        (plan_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


# ── 专注分类 ─────────────────────────────────────────────────────────
# 预置五类（yao 2026-12-10 点的真实学习场景）：背单词、网课、刷题、
# 看书、写作业。首次读取分类时种下，之后与自建分类同等对待
# （可改名、可删除，没有特殊保护）。
FOCUS_PRESET_CATEGORIES = ['背单词', '网课', '刷题', '看书', '写作业']
FOCUS_CATEGORY_NAME_MAX = 16
FOCUS_CATEGORY_MAX_COUNT = 30


def _shape_category(row):
    return {'id': row['id'], 'name': row['name']}


def _own_category(cur, category_id, user_id):
    """取属于该用户的分类行；不存在或非本人返回 None（统一 404）。"""
    cur.execute("SELECT * FROM focus_categories WHERE id=%s AND user_id=%s",
                (category_id, user_id))
    return cur.fetchone()


def _list_categories(cur, user_id):
    """分类列表（按 sort_order、id）；从没种过才种预置五类，
    删空后不复活（调用方负责 commit）。"""
    cur.execute("SELECT * FROM focus_categories WHERE user_id=%s "
                "ORDER BY sort_order, id", (user_id,))
    rows = cur.fetchall()
    if rows:
        return rows
    try:
        cur.execute("SELECT focus_cats_seeded FROM users WHERE id=%s",
                    (user_id,))
        seeded = (cur.fetchone() or {}).get('focus_cats_seeded')
    except Exception:
        seeded = 0
    if seeded:
        return []
    try:
        cur.executemany(
            "INSERT INTO focus_categories (user_id, name, sort_order) "
            "VALUES (%s, %s, %s)",
            [(user_id, name, i)
             for i, name in enumerate(FOCUS_PRESET_CATEGORIES)])
    except Exception:
        # 并发首读另一笔已种下（撞唯一键/死锁）：回滚后重读，
        # 不重复种、不 500
        cur.connection.rollback()
        cur.execute("SELECT * FROM focus_categories WHERE user_id=%s "
                    "ORDER BY sort_order, id", (user_id,))
        return cur.fetchall()
    try:
        cur.execute("UPDATE users SET focus_cats_seeded=1 WHERE id=%s",
                    (user_id,))
    except Exception:
        pass
    cur.execute("SELECT * FROM focus_categories WHERE user_id=%s "
                "ORDER BY sort_order, id", (user_id,))
    return cur.fetchall()


def _parse_category_name(data):
    """分类名：去空白后 1..16 字；不合法返回 None（调用方判 400）。"""
    name = text_field(data, 'name').strip()
    if not name or len(name) > FOCUS_CATEGORY_NAME_MAX:
        return None
    return name


@bp.route('/api/focus/categories', methods=['GET'])
@require_login
def focus_categories(user=None):
    """我的专注分类列表；首次访问自动种下预置五类。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rows = _list_categories(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'categories': [_shape_category(r) for r in rows]})


@bp.route('/api/focus/categories', methods=['POST'])
@require_login
def focus_category_create(user=None):
    """新建分类。body: {name*}；重名 / 超量 400。"""
    data = request.get_json(silent=True) or {}
    name = _parse_category_name(data)
    if name is None:
        return jsonify({'error': '分类名需在 1-%d 字内' % FOCUS_CATEGORY_NAME_MAX}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rows = _list_categories(cur, user['id'])
            if any(r['name'] == name for r in rows):
                return jsonify({'error': '分类名已存在'}), 400
            if len(rows) >= FOCUS_CATEGORY_MAX_COUNT:
                return jsonify({'error': '分类太多了'}), 400
            max_sort = max([r['sort_order'] for r in rows], default=-1)
            try:
                cur.execute(
                    "INSERT INTO focus_categories (user_id, name, sort_order) "
                    "VALUES (%s, %s, %s)",
                    (user['id'], name, max_sort + 1))
            except Exception as e:
                # 并发同名新建撞唯一键：明说已存在，不 500
                if 'Duplicate entry' not in str(e):
                    raise
                conn.rollback()
                return jsonify({'error': '分类名已存在'}), 400
            category = _own_category(cur, cur.lastrowid, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'category': _shape_category(category)})


@bp.route('/api/focus/categories/<int:category_id>', methods=['PUT'])
@require_login
def focus_category_rename(category_id, user=None):
    """分类改名。body: {name*}。改名同步刷历史会话的分类名快照，
    不然统计里同一个分类会裂成新旧两个名字。不是自己的 404。"""
    data = request.get_json(silent=True) or {}
    name = _parse_category_name(data)
    if name is None:
        return jsonify({'error': '分类名需在 1-%d 字内' % FOCUS_CATEGORY_NAME_MAX}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            category = _own_category(cur, category_id, user['id'])
            if not category:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT * FROM focus_categories "
                        "WHERE user_id=%s AND name=%s", (user['id'], name))
            dup = cur.fetchone()
            if dup and dup['id'] != category_id:
                return jsonify({'error': '分类名已存在'}), 400
            try:
                cur.execute("UPDATE focus_categories SET name=%s WHERE id=%s",
                            (name, category_id))
            except Exception as e:
                if 'Duplicate entry' not in str(e):
                    raise
                conn.rollback()
                return jsonify({'error': '分类名已存在'}), 400
            cur.execute("UPDATE focus_sessions SET category_name=%s "
                        "WHERE user_id=%s AND category_id=%s",
                        (name, user['id'], category_id))
            category = _own_category(cur, category_id, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'category': _shape_category(category)})


@bp.route('/api/focus/categories/<int:category_id>', methods=['DELETE'])
@require_login
def focus_category_delete(category_id, user=None):
    """删除分类：历史会话只解绑 category_id，分类名快照保留——
    删分类不删历史，全年统计里的老分类照样显示。不是自己的 404。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _own_category(cur, category_id, user['id']):
                return jsonify({'error': 'not_found'}), 404
            cur.execute("UPDATE focus_sessions SET category_id=NULL "
                        "WHERE user_id=%s AND category_id=%s",
                        (user['id'], category_id))
            cur.execute("DELETE FROM focus_categories WHERE id=%s",
                        (category_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


def _focus_session_payload(cur, session_id):
    """进行中专注的统一回包（current/pause/resume 同口径，供 App 下一批接）：
    {id, plan_id, doc_id, category_id, category_name, duration_min, started_at,
     paused, paused_at, paused_total_sec, remaining_sec, expired}。
    剩余 = 计划秒 - (暂停时刻或现在 - 开始 - 历次暂停累计)；暂停中剩余
    冻结、expired 恒 False（暂停再久不误收尾）；未暂停过期 expired=True。"""
    cur.execute(
        "SELECT id, plan_id, doc_id, category_id, category_name, duration_min, "
        "CAST(started_at AS CHAR) AS started_at, "
        "CAST(paused_at AS CHAR) AS paused_at, "
        "COALESCE(paused_total_sec, 0) AS paused_total_sec, "
        "duration_min * 60 - (TIMESTAMPDIFF(SECOND, started_at, "
        "COALESCE(paused_at, NOW())) - COALESCE(paused_total_sec, 0)) "
        "AS remaining_sec FROM focus_sessions WHERE id=%s", (session_id,))
    row = cur.fetchone()
    if not row:
        return None
    remaining = int(row.pop('remaining_sec') or 0)
    row['paused'] = row['paused_at'] is not None
    row['paused_total_sec'] = int(row['paused_total_sec'] or 0)
    row['remaining_sec'] = max(0, remaining)
    row['expired'] = (not row['paused']) and remaining <= 0
    return row


def _focus_pause_resume(user, pause):
    """暂停/恢复共用：body {session_id*}。重复暂停/恢复幂等明说
    （already_paused / already_running），不重复累计；已结束 400；
    他人/不存在 404；已过期未暂停时暂停 400 明说到时间了。"""
    data = request.get_json(silent=True) or {}
    session_id = _parse_int(data.get('session_id'), 0)
    if not session_id:
        return jsonify({'error': '缺少 session_id'}), 400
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
            already = False
            if pause:
                if session.get('paused_at') is not None:
                    already = True
                else:
                    payload = _focus_session_payload(cur, session_id)
                    if payload['expired']:
                        return jsonify({'error': '这次专注已经到时间了，先完成或放弃它'}), 400
                    cur.execute("UPDATE focus_sessions SET paused_at=NOW() "
                                "WHERE id=%s AND paused_at IS NULL", (session_id,))
            else:
                if session.get('paused_at') is None:
                    already = True
                else:
                    cur.execute(
                        "UPDATE focus_sessions SET paused_total_sec="
                        "COALESCE(paused_total_sec, 0) + "
                        "TIMESTAMPDIFF(SECOND, paused_at, NOW()), paused_at=NULL "
                        "WHERE id=%s AND paused_at IS NOT NULL", (session_id,))
            payload = _focus_session_payload(cur, session_id)
        conn.commit()
    finally:
        conn.close()
    body = {'success': True, 'session': payload}
    if already:
        body['already_paused' if pause else 'already_running'] = True
    return jsonify(body)


@bp.route('/api/focus/pause', methods=['POST'])
@require_login
def focus_pause(user=None):
    """暂停进行中的专注：剩余冻结，杀进程/换设备重进仍是暂停态。"""
    return _focus_pause_resume(user, True)


@bp.route('/api/focus/resume', methods=['POST'])
@require_login
def focus_resume(user=None):
    """恢复暂停的专注：暂停时长累计进 paused_total_sec 后继续走。"""
    return _focus_pause_resume(user, False)


@bp.route('/api/focus/start', methods=['POST'])
@require_login
def focus_start(user=None):
    """开始一次专注。body: {category_id?, plan_id?, doc_id?, duration_min?=25}。
    三个关联全可选：只选分类就能开（背单词/网课/纸质书的真实场景）；
    只传 plan_id 时 doc 取计划关联的笔记。分类名以快照落进会话。
    开始前把我之前未结束的专注记为打断（防切后台/闪退后悬着未结的会话）。"""
    data = request.get_json(silent=True) or {}
    # 传了就必须是整数：小数/布尔不许截断或静默丢掉关联
    parsed = {}
    for key in ('plan_id', 'doc_id', 'category_id'):
        raw = data.get(key)
        val = _parse_int(raw, None) if raw is not None else None
        if raw is not None and (val is None or val <= 0):
            return jsonify({'error': '%s 不对' % key}), 400
        parsed[key] = val
    plan_id, doc_id, category_id = (parsed['plan_id'], parsed['doc_id'],
                                    parsed['category_id'])
    duration_min = _parse_int(data.get('duration_min', 25), None)
    if duration_min is None or duration_min <= 0 or duration_min > 180:
        return jsonify({'error': 'duration_min 须在 1-180 分钟内'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 锁用户行串行化开场：并发连点 start 只留一场进行中，
            # 不双开两场各记分钟/计划/币
            cur.execute("SELECT id FROM users WHERE id=%s FOR UPDATE",
                        (user['id'],))
            category = None
            if category_id:
                category = _own_category(cur, category_id, user['id'])
                if not category:
                    return jsonify({'error': '分类不存在'}), 404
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
                    actual_min=GREATEST(0, LEAST(duration_min,
                        FLOOR((TIMESTAMPDIFF(SECOND, started_at,
                               COALESCE(paused_at, NOW()))
                               - COALESCE(paused_total_sec, 0)) / 60)))
                WHERE user_id=%s AND ended_at IS NULL""", (user['id'],))
            cur.execute(
                """INSERT INTO focus_sessions (user_id, plan_id, doc_id, duration_min,
                    category_id, category_name)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (user['id'], plan_id, doc_id, duration_min,
                 category_id, category['name'] if category else None))
            session_id = cur.lastrowid
            cur.execute("SELECT id, plan_id, doc_id, duration_min, category_id, "
                        "category_name, "
                        "CAST(started_at AS CHAR) AS started_at FROM focus_sessions "
                        "WHERE id=%s", (session_id,))
            session = cur.fetchone()
        conn.commit()
    finally:
        conn.close()
    return jsonify({'session': session})


@bp.route('/api/focus/current', methods=['GET'])
@require_login
def focus_current(user=None):
    """进行中的专注（刷新/重进/杀进程恢复计时用，与 App 同口径）。

    回 {session: {..., paused, paused_total_sec, remaining_sec, expired}
    | null}：剩余由服务端算（扣历次暂停），客户端时钟不准也不漂；
    暂停中剩余冻结、expired=False，重进仍是暂停态不自动收尾；
    未暂停过期回 remaining_sec=0、expired=True，由客户端 finish(done)
    收尾（actual_min 服务端封顶计划时长）；已结束不复活（null）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM focus_sessions WHERE user_id=%s "
                "AND ended_at IS NULL ORDER BY started_at DESC LIMIT 1",
                (user['id'],))
            row = cur.fetchone()
            payload = _focus_session_payload(cur, row['id']) if row else None
    finally:
        conn.close()
    return jsonify({'session': payload})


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
    interrupt_reason = text_field(data, 'interrupt_reason').strip()[:64] or None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM focus_sessions WHERE id=%s AND user_id=%s",
                        (session_id, user['id']))
            session = cur.fetchone()
            if not session:
                return jsonify({'error': 'not_found'}), 404
            if session['ended_at'] is not None:
                # 幂等：响应丢失后按提示重试不许卡死在「已结束」，
                # 回第一次的结果，计划/喂养/赚币都不重复推进
                return jsonify({'success': True, 'already': True,
                                'actual_min': int(session['actual_min'] or 0),
                                'plan_id': session['plan_id']})
            # 实际分钟以后端时间为准（开始时间戳 - 现在）
            cur.execute("SELECT FLOOR((TIMESTAMPDIFF(SECOND, started_at, "
                        "COALESCE(paused_at, NOW())) "
                        "- COALESCE(paused_total_sec, 0)) / 60) AS mins "
                        "FROM focus_sessions WHERE id=%s", (session_id,))
            actual_min = max(0, int(cur.fetchone()['mins'] or 0))
            # 刷新/隔夜才回来结束：实际分钟封顶计划时长，不把挂机时间记成专注
            actual_min = min(actual_min, int(session['duration_min'] or actual_min))
            # 原子抢占收尾：并发 finish 只有一笔改动 ended_at 并
            # 推进计划/喂养/赚币，另一笔回 already 不重复记账
            cur.execute("""UPDATE focus_sessions
                SET status=%s, ended_at=NOW(), actual_min=%s, interrupt_reason=%s
                WHERE id=%s AND ended_at IS NULL""",
                        (status, actual_min, interrupt_reason, session_id))
            if not cur.rowcount:
                conn.rollback()
                with conn.cursor() as cur2:
                    cur2.execute("SELECT actual_min, plan_id FROM "
                                 "focus_sessions WHERE id=%s AND user_id=%s",
                                 (session_id, user['id']))
                    done_row = cur2.fetchone() or {}
                return jsonify({'success': True, 'already': True,
                                'actual_min': int(done_row.get('actual_min')
                                                  or 0),
                                'plan_id': done_row.get('plan_id')})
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
                try:
                    feed_pet(cur, user['id'], 'focus',
                             FEED_AMOUNTS['focus_long'] if actual_min >= 25
                             else FEED_AMOUNTS['focus'], session_id)
                except Exception:
                    pass  # 宠物喂养失败不许拖垮专注主流程
                # 商城赚币：专注满 25 分钟 +20，每日封顶防刷
                if actual_min >= 25:
                    from routes.mall_routes import EARN_FOCUS_25MIN, EARN_FOCUS_DAILY_CAP
                    from utils import grant_points, daily_points
                    # 锁用户行串行化每日封顶检查：两场并发收尾
                    # 不许都看「还没到顶」各发一份币
                    cur.execute("SELECT id FROM users WHERE id=%s "
                                "FOR UPDATE", (user['id'],))
                    if daily_points(conn, user['id'], 'focus_done', EARN_FOCUS_DAILY_CAP) + EARN_FOCUS_25MIN <= EARN_FOCUS_DAILY_CAP:
                        grant_points(conn, user['id'], EARN_FOCUS_25MIN, 'focus_done')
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


@bp.route('/api/focus/overview', methods=['GET'])
@require_login
def focus_overview(user=None):
    """专注总览：今日 / 本周 / 全年三档——总分钟、次数、按分类汇总，
    外加全年按天明细（1 月 1 日到今天，0 填充，前端画热力图直接用）
    与连续天数。只统计已完成（status='done'）的会话，口径与
    /api/focus/stats 一致；放弃的会话只进 /api/focus/records，不进统计。
    聚合在 Python 里做：一人一年的已完成会话最多几千条，拉回来按天 /
    按分类分桶，三档数字天然对得上（同一批行算出来的）。"""
    today = date.today()
    jan1 = date(today.year, 1, 1)
    monday = today - timedelta(days=today.weekday())
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT CAST(started_at AS CHAR) AS started_at, actual_min, "
                "category_name FROM focus_sessions "
                "WHERE user_id=%s AND status='done' AND started_at >= %s "
                "ORDER BY started_at",
                # 本周可能跨年（1 月初周一在去年 12 月）：从两者更早
                # 那天查起，本周不丢去年那几天；全年口径下面再过滤
                (user['id'], min(jan1, monday).isoformat()))
            all_rows = cur.fetchall()
            year_rows = [r for r in all_rows
                         if str(r['started_at'])[:10] >= jan1.isoformat()]
            cur.execute("""SELECT DISTINCT DATE(started_at) AS d FROM focus_sessions
                WHERE user_id=%s AND status='done' ORDER BY d DESC LIMIT 400""",
                        (user['id'],))
            day_rows = cur.fetchall()
    finally:
        conn.close()

    def _day_of(row):
        return date.fromisoformat(str(row['started_at'])[:10])

    def _bucket(rows):
        """一批会话 → (总分钟, 次数, 按分类[{name, minutes, sessions}])，
        分类按分钟降序；没分类的老记录归「未分类」。"""
        by_name = {}
        minutes = 0
        for r in rows:
            mins = int(r['actual_min'] or 0)
            minutes += mins
            name = (r['category_name'] or '').strip() or '未分类'
            b = by_name.setdefault(name, {'name': name, 'minutes': 0,
                                          'sessions': 0})
            b['minutes'] += mins
            b['sessions'] += 1
        by_category = sorted(by_name.values(),
                             key=lambda b: (-b['minutes'], b['name']))
        return minutes, len(rows), by_category

    per_day = {}
    for r in all_rows:
        b = per_day.setdefault(_day_of(r), {'minutes': 0, 'sessions': 0})
        b['minutes'] += int(r['actual_min'] or 0)
        b['sessions'] += 1

    def _days_between(first, last):
        out = []
        d = first
        while d <= last:
            b = per_day.get(d, {'minutes': 0, 'sessions': 0})
            out.append({'date': str(d), 'minutes': b['minutes'],
                        'sessions': b['sessions']})
            d += timedelta(days=1)
        return out

    year_days = _days_between(jan1, today)
    t_min, t_sess, t_cat = _bucket(
        [r for r in year_rows if _day_of(r) == today])
    w_min, w_sess, w_cat = _bucket(
        [r for r in all_rows if monday <= _day_of(r) <= today])
    y_min, y_sess, y_cat = _bucket(year_rows)

    # 连续天数：口径与 /api/focus/stats 完全一致（从今天或昨天往前数）。
    done_days = []
    for r in day_rows:
        dv = r['d']
        if isinstance(dv, datetime):
            dv = dv.date()
        elif isinstance(dv, str):
            dv = date.fromisoformat(dv[:10])
        done_days.append(dv)
    streak = 0
    if done_days:
        cursor_day = today
        if done_days[0] != today:
            cursor_day = today - timedelta(days=1)
        day_set = set(done_days)
        while cursor_day in day_set:
            streak += 1
            cursor_day -= timedelta(days=1)

    # 最佳专注时段（30 步第 29 条）：今年已完成会话按开始时刻落进
    # 12 个两小时段（0–2、2–4、…、22–24），分钟之和与全年总数同源
    # 对得上；best_hour 是分钟最多的那段（并列取更早的），
    # 今年还没完成过专注时为 None，前端摆人话空态、不编假时段。
    by_hour = [{'start_hour': h, 'minutes': 0, 'sessions': 0}
               for h in range(0, 24, 2)]
    for r in year_rows:
        try:
            hour = int(str(r['started_at'])[11:13])
        except (ValueError, IndexError):
            continue
        slot = by_hour[min(hour, 23) // 2]
        slot['minutes'] += int(r['actual_min'] or 0)
        slot['sessions'] += 1
    best = max(by_hour, key=lambda s: s['minutes'])
    best_hour = None
    if best['minutes'] > 0:
        best_hour = {'start_hour': best['start_hour'],
                     'end_hour': best['start_hour'] + 2,
                     'minutes': best['minutes'],
                     'sessions': best['sessions']}

    return jsonify({
        'today': {'minutes': t_min, 'sessions': t_sess, 'by_category': t_cat},
        'week': {'minutes': w_min, 'sessions': w_sess,
                 'by_day': _days_between(monday, today),
                 'by_category': w_cat},
        'year': {'minutes': y_min, 'sessions': y_sess,
                 'active_days': sum(1 for x in year_days if x['minutes'] > 0),
                 'by_category': y_cat, 'days': year_days},
        'streak': streak,
        'by_hour': by_hour,
        'best_hour': best_hour,
    })


@bp.route('/api/focus/records', methods=['GET'])
@require_login
def focus_records(user=None):
    """最近的专注记录（已结束的会话，倒序）：完成与放弃都在，
    放弃的带 interrupt_reason；分类名、关联计划名、关联笔记名都带上。
    ?limit 默认 50，上限 200。未结束的会话不出现。"""
    limit = _parse_int(request.args.get('limit'), 50)
    limit = min(200, max(1, limit))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT fs.id, fs.category_id, fs.category_name, fs.plan_id, "
                "p.title AS plan_title, fs.doc_id, fs.duration_min, "
                "fs.actual_min, fs.status, fs.interrupt_reason, "
                "CAST(fs.started_at AS CHAR) AS started_at, "
                "CAST(fs.ended_at AS CHAR) AS ended_at "
                "FROM focus_sessions fs "
                "LEFT JOIN plans p ON p.id=fs.plan_id "
                "WHERE fs.user_id=%s AND fs.ended_at IS NOT NULL "
                "ORDER BY fs.started_at DESC LIMIT %s",
                (user['id'], limit))
            rows = cur.fetchall()
            # 笔记标题单独查：标题在哪张表随切读开关走，与计划列表同款。
            doc_ids = sorted({r['doc_id'] for r in rows if r['doc_id']})
            titles = {}
            if doc_ids:
                fmt = ','.join(['%s'] * len(doc_ids))
                if use_resources():
                    cur.execute("SELECT id, title FROM resources WHERE id IN (" + fmt + ") "
                                "AND deleted_at IS NULL AND (user_id=%s OR visibility='public')",
                                tuple(doc_ids) + (user['id'],))
                else:
                    cur.execute("SELECT id, title FROM docs WHERE id IN (" + fmt + ") "
                                "AND trashed_at IS NULL AND (user_id=%s OR visibility='public')",
                                tuple(doc_ids) + (user['id'],))
                titles = {r['id']: r['title'] for r in cur.fetchall()}
    finally:
        conn.close()
    records = [{
        'id': r['id'],
        'category': r['category_name'],
        'category_id': r.get('category_id'),
        'plan_id': r['plan_id'],
        'plan_title': r['plan_title'],
        'doc_id': r['doc_id'],
        'doc_title': titles.get(r['doc_id']),
        'duration_min': int(r['duration_min'] or 0),
        'actual_min': r['actual_min'],
        'status': r['status'],
        'interrupt_reason': r['interrupt_reason'],
        'started_at': r['started_at'],
        'ended_at': r['ended_at'],
    } for r in rows]
    return jsonify({'records': records})


def _own_focus_record(cur, record_id, user_id):
    """取属于该用户的专注记录；不存在或非本人返回 None（统一 404）。"""
    cur.execute("SELECT * FROM focus_sessions WHERE id=%s AND user_id=%s",
                (record_id, user_id))
    return cur.fetchone()


@bp.route('/api/focus/records/<int:record_id>', methods=['DELETE'])
@require_login
def focus_record_delete(record_id, user=None):
    """手动删一条已结束的专注记录（2026-12-12 yao：列表要能管理）。

    只删自己的；别人的 / 不存在一律 404。进行中的会话不能删
    （删了计时就没了落点），409 让客户端如实提示。删后统计自然
    不再算它（统计按 focus_sessions 聚合，无缓存表要同步）。
    """
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _own_focus_record(cur, record_id, user['id'])
            if not row:
                return jsonify({'error': 'not_found'}), 404
            if row.get('ended_at') is None:
                return jsonify({'error': '进行中的专注不能删，先结束它'}), 409
            cur.execute("DELETE FROM focus_sessions WHERE id=%s AND user_id=%s",
                        (record_id, user['id']))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'deleted': True, 'id': record_id})


@bp.route('/api/focus/records/<int:record_id>', methods=['PATCH'])
@require_login
def focus_record_patch(record_id, user=None):
    """给一条专注记录改分类。body: {category_id}，null = 未分类。

    分类必须是自己的（别人的分类 404，不泄露）；分类名快照同步刷，
    统计按快照分桶、立刻跟着变。只认 category_id 这一个字段，
    没传或类型不对 400，不静默当成未分类。
    """
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or 'category_id' not in data:
        return jsonify({'error': 'category_id 必填（null 表示未分类）'}), 400
    raw = data.get('category_id')
    if raw is not None and (isinstance(raw, bool) or not isinstance(raw, int)):
        return jsonify({'error': 'category_id 须为整数或 null'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _own_focus_record(cur, record_id, user['id'])
            if not row:
                return jsonify({'error': 'not_found'}), 404
            if raw is None:
                category_id, category_name = None, None
            else:
                category = _own_category(cur, raw, user['id'])
                if not category:
                    return jsonify({'error': 'not_found'}), 404
                category_id, category_name = category['id'], category['name']
            cur.execute(
                "UPDATE focus_sessions SET category_id=%s, category_name=%s "
                "WHERE id=%s AND user_id=%s",
                (category_id, category_name, record_id, user['id']))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': record_id,
                    'category_id': category_id, 'category': category_name})
