# -*- coding: utf-8 -*-
"""成长体系引擎（P2-27）：成就徽章结算 + 本周/上周对比。

口径说明（只复用现有数据，不另起统计表）：
- 连续学习：read_logs 有阅读记录的天数（东八区日期），从今天（或昨天）往前连数。
- 读完笔记：reading_progress.finished = 1 的篇数。
- 写笔记：docs 表本人篇数。收藏：note_favorites 篇数。
- 获赞：note_likes 连 docs 统计本人笔记被点赞的总数。
- 每日一问：开放题没有标准对错（quiz_history_routes.py 注释），“连续答对”
  无法衡量；按连续回答天数结算（与 /api/daily/streak 同口径，按题目 qdate 计），
  文案写“连续答题”不写“答对”。
- 日期一律按东八区算：服务器是 UTC，created_at 存的是 UTC 墙钟时间，
  SQL 里用 CONVERT_TZ(created_at,'+00:00','+08:00') 转（纯数字偏移，
  不依赖时区表，MySQL/MariaDB 都可用）。
- 结算方式：惰性结算——用户打开“我的”/统计页调 GET /api/achievements 时算，
  不用定时任务；INSERT IGNORE 保证同一档位只发一次。
"""
from datetime import datetime, timedelta, timezone
from resource_read import use_resources

CHINA_TZ = timezone(timedelta(hours=8))
TIER_LABELS = {1: '铜', 2: '银', 3: '金'}

# 徽章目录（唯一事实来源；db.py 的 achievements 表是它的入库镜像）
ACHIEVEMENTS = [
    {'key': 'streak', 'name': '坚持学习', 'description': '连续有阅读记录',
     'icon': 'flame', 'unit': '天', 'tiers': [7, 30, 100]},
    {'key': 'reader', 'name': '博览群书', 'description': '读完笔记',
     'icon': 'book-open', 'unit': '篇', 'tiers': [10, 50, 100]},
    {'key': 'writer', 'name': '笔耕不辍', 'description': '写下笔记',
     'icon': 'pen', 'unit': '篇', 'tiers': [20, 50, 100]},
    {'key': 'quiz', 'name': '勤思善问', 'description': '连续回答每日一问',
     'icon': 'help', 'unit': '天', 'tiers': [7, 30, 100]},
    {'key': 'collector', 'name': '收藏家', 'description': '收藏笔记',
     'icon': 'star', 'unit': '篇', 'tiers': [20, 50, 100]},
    {'key': 'liked', 'name': '深受喜爱', 'description': '笔记获得点赞',
     'icon': 'heart', 'unit': '个', 'tiers': [50, 200, 500]},
]


def _streak_from_dates(dates, today):
    """从 today（或昨天）往前连数 dates 里的连续天数。"""
    day_set = set(dates)
    cursor = today
    if cursor not in day_set:
        cursor = today - timedelta(days=1)
    n = 0
    while cursor in day_set:
        n += 1
        cursor -= timedelta(days=1)
    return n


def _metric_streak(cur, uid):
    cur.execute("""SELECT DISTINCT DATE(CONVERT_TZ(created_at,'+00:00','+08:00')) AS d
                   FROM read_logs WHERE user_id=%s AND seconds > 0""", (uid,))
    return _streak_from_dates([r['d'] for r in cur.fetchall()],
                              datetime.now(CHINA_TZ).date())


def _metric_reader(cur, uid):
    cur.execute("SELECT COUNT(*) AS c FROM reading_progress WHERE user_id=%s AND finished=1",
                (uid,))
    return int(cur.fetchone()['c'] or 0)


def _metric_writer(cur, uid):
    # 写笔记数（resources 切读：计数类）
    if use_resources():
        cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL", (uid,))
    else:
        cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s", (uid,))
    return int(cur.fetchone()['c'] or 0)


def _metric_quiz(cur, uid):
    cur.execute("""SELECT DISTINCT q.qdate FROM question_answers a
                   JOIN daily_questions q ON q.id = a.question_id
                   WHERE a.user_id=%s""", (uid,))
    return _streak_from_dates([r['qdate'] for r in cur.fetchall()],
                              datetime.now(CHINA_TZ).date())


def _metric_collector(cur, uid):
    cur.execute("SELECT COUNT(*) AS c FROM note_favorites WHERE user_id=%s", (uid,))
    return int(cur.fetchone()['c'] or 0)


def _metric_liked(cur, uid):
    # 获赞数（resources 切读：join resources 定归属）
    if use_resources():
        cur.execute("""SELECT COUNT(*) AS c FROM note_likes nl
                   JOIN resources r ON r.id = nl.doc_id WHERE r.user_id=%s AND r.deleted_at IS NULL""", (uid,))
    else:
        cur.execute("""SELECT COUNT(*) AS c FROM note_likes nl
                   JOIN docs d ON d.id = nl.doc_id WHERE d.user_id=%s""", (uid,))
    return int(cur.fetchone()['c'] or 0)


METRICS = {
    'streak': _metric_streak,
    'reader': _metric_reader,
    'writer': _metric_writer,
    'quiz': _metric_quiz,
    'collector': _metric_collector,
    'liked': _metric_liked,
}


def settle_achievements(conn, uid):
    """惰性结算。返回 (items, newly)：items 是全部 6 个徽章的完整状态，
    newly 是本次调用新达成的档位（只含本次 INSERT 成功的行，供前端弹一次提示）。"""
    items = []
    newly = []
    with conn.cursor() as cur:
        cur.execute("""SELECT achievement_key, tier, CAST(achieved_at AS CHAR) AS achieved_at
                       FROM user_achievements WHERE user_id=%s""", (uid,))
        earned = {(r['achievement_key'], r['tier']): r['achieved_at']
                  for r in cur.fetchall()}
        for a in ACHIEVEMENTS:
            metric = METRICS[a['key']](cur, uid)
            tiers = []
            cur_tier = 0
            for i, threshold in enumerate(a['tiers']):
                tier = i + 1
                got = (a['key'], tier) in earned
                if metric >= threshold and not got:
                    cur.execute("""INSERT IGNORE INTO user_achievements
                                   (user_id, achievement_key, tier) VALUES (%s, %s, %s)""",
                                (uid, a['key'], tier))
                    if cur.rowcount == 1:
                        got = True
                        earned[(a['key'], tier)] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                        newly.append({'key': a['key'], 'name': a['name'], 'tier': tier,
                                      'label': TIER_LABELS[tier], 'threshold': threshold})
                if got:
                    cur_tier = tier
                tiers.append({'tier': tier, 'label': TIER_LABELS[tier],
                              'threshold': threshold, 'earned': got,
                              'achieved_at': earned.get((a['key'], tier))})
            nxt = None
            for t in tiers:
                if not t['earned']:
                    nxt = {'tier': t['tier'], 'label': t['label'],
                           'threshold': t['threshold'],
                           'remaining': t['threshold'] - metric}
                    break
            items.append({'key': a['key'], 'name': a['name'],
                          'description': a['description'], 'icon': a['icon'],
                          'unit': a['unit'], 'metric': metric, 'tier': cur_tier,
                          'tiers': tiers, 'next': nxt})
    conn.commit()
    return items, newly


def week_compare(conn, uid):
    """本周 vs 上周（自然周，周一开头，东八区）。
    指标：阅读篇数（read_logs 去重 doc）、阅读分钟、新增笔记、复习完成数。
    has_compare 为 False 时前端显示“暂无对比”，不编差值。"""
    today = datetime.now(CHINA_TZ).date()
    monday = today - timedelta(days=today.weekday())
    this_start = datetime(monday.year, monday.month, monday.day)
    last_start = this_start - timedelta(days=7)

    def _window(cur, start, end):
        s = start.strftime('%Y-%m-%d %H:%M:%S')
        e = end.strftime('%Y-%m-%d %H:%M:%S')
        cur.execute("""SELECT COUNT(DISTINCT doc_id) AS docs, COALESCE(SUM(seconds), 0) AS secs
                       FROM read_logs WHERE user_id=%s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') >= %s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') < %s""",
                    (uid, s, e))
        r = cur.fetchone()
        # 周对比新增笔记（resources 切读：created_at 在 resources）
        if use_resources():
            cur.execute("""SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') >= %s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') < %s""",
                        (uid, s, e))
        else:
            cur.execute("""SELECT COUNT(*) AS c FROM docs WHERE user_id=%s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') >= %s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') < %s""",
                        (uid, s, e))
        notes = cur.fetchone()['c']
        cur.execute("""SELECT COUNT(*) AS c FROM review_schedule WHERE user_id=%s
                       AND last_reviewed_at IS NOT NULL
                       AND CONVERT_TZ(last_reviewed_at,'+00:00','+08:00') >= %s
                       AND CONVERT_TZ(last_reviewed_at,'+00:00','+08:00') < %s""",
                    (uid, s, e))
        reviews = cur.fetchone()['c']
        return {'read_docs': int(r['docs'] or 0),
                'read_minutes': int(round((r['secs'] or 0) / 60)),
                'new_notes': int(notes or 0),
                'reviews_done': int(reviews or 0)}

    with conn.cursor() as cur:
        this_week = _window(cur, this_start, this_start + timedelta(days=7))
        last_week = _window(cur, last_start, this_start)
    return {'this_week': this_week, 'last_week': last_week,
            'has_compare': any(v > 0 for v in last_week.values()),
            'week_start': str(monday)}
