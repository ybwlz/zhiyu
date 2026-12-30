# -*- coding: utf-8 -*-
"""成长体系引擎（P2-27）：成就徽章结算 + 本周/上周对比。

口径说明（只复用现有数据，不另起统计表）：
- 连续学习：read_logs 有阅读记录的天数（东八区日期），从今天（或昨天）往前连数。
- 读完笔记：reading_progress.finished = 1 的篇数。
- 写笔记：docs 表本人篇数。收藏：note_favorites 篇数。
- 获赞：note_likes 连 docs 统计本人笔记被点赞的总数。
- 每日一问：开放题没有标准对错，“连续答对”无法衡量；按连续回答天数结算
  （按题目 qdate 计），文案写“连续答题”不写“答对”。
- 日期一律按东八区算：服务器是 UTC，created_at 存的是 UTC 墙钟时间，
  SQL 里用 CONVERT_TZ(created_at,'+00:00','+08:00') 转（纯数字偏移，
  不依赖时区表，MySQL/MariaDB 都可用）。
- 结算方式：惰性结算——用户打开“我的”/统计页调 GET /api/achievements 时算，
  不用定时任务；INSERT IGNORE 保证同一档位只发一次。
"""
from datetime import datetime, timedelta, timezone
from resource_read import use_resources
from utils import grant_points

CHINA_TZ = timezone(timedelta(hours=8))
TIER_LABELS = {1: '铜', 2: '银', 3: '金'}
TIER_LABELS_EN = {1: 'Bronze', 2: 'Silver', 3: 'Gold'}
# 每档知屿币奖励（铜/银/金）：yao 2026-12-11 18:51 拍板台定案两档——
# 普通（铜）50 币、稀有/难（银/金）200 币，另发对应档位徽章
# （user_achievements 铜/银/金徽章）；达成只建 pending，领取时才真记账。
REWARD_COINS = {1: 50, 2: 200, 3: 200}
# 联动预留：宠物/商城未合入前只报 reserved，不假装生效（见 grant_linkage_rewards）。
LINKAGE = {
    'pet': {'status': 'reserved', 'note': '宠物亲密联动待宠物合入后接线',
            'note_en': 'Pet intimacy linkage lands once pets are wired in'},
    'shop': {'status': 'reserved', 'note': '商城徽章/头像框待商城合入后接线',
             'note_en': 'Shop badges/avatar frames land once the shop is wired in'},
}

# 徽章目录（唯一事实来源；db.py 的 achievements 表是它的入库镜像）
ACHIEVEMENTS = [
    {'key': 'streak', 'name': '坚持学习', 'description': '连续有阅读记录',
     'icon': 'flame', 'unit': '天',
     'name_en': 'Steady Learner', 'description_en': 'Reading days in a row', 'unit_en': ' days', 'tiers': [7, 30, 100], 'category': 'reading'},
    {'key': 'reader', 'name': '博览群书', 'description': '读完笔记',
     'icon': 'book-open', 'unit': '篇',
     'name_en': 'Wide Reader', 'description_en': 'Notes finished', 'unit_en': ' notes', 'tiers': [10, 50, 100], 'category': 'reading'},
    {'key': 'writer', 'name': '笔耕不辍', 'description': '写下笔记',
     'icon': 'pen', 'unit': '篇',
     'name_en': 'Tireless Writer', 'description_en': 'Notes written', 'unit_en': ' notes', 'tiers': [20, 50, 100], 'category': 'writing'},
    {'key': 'quiz', 'name': '勤思善问', 'description': '连续回答每日一问',
     'icon': 'help', 'unit': '天',
     'name_en': 'Curious Mind', 'description_en': 'Daily questions answered in a row', 'unit_en': ' days', 'tiers': [7, 30, 100], 'category': 'focus'},
    {'key': 'collector', 'name': '收藏家', 'description': '收藏笔记',
     'icon': 'star', 'unit': '篇',
     'name_en': 'Collector', 'description_en': 'Notes saved', 'unit_en': ' notes', 'tiers': [20, 50, 100], 'category': 'social'},
    {'key': 'liked', 'name': '深受喜爱', 'description': '笔记获得点赞',
     'icon': 'heart', 'unit': '个',
     'name_en': 'Well Loved', 'description_en': 'Likes on your notes', 'unit_en': '', 'tiers': [50, 200, 500], 'category': 'social'},
    {'key': 'focus', 'name': '专注达人', 'description': '累计专注时长',
     'icon': 'timer', 'unit': '分钟',
     'name_en': 'Focus Master', 'description_en': 'Total focus time', 'unit_en': ' min', 'tiers': [300, 1500, 6000], 'category': 'focus'},
    {'key': 'reading_time', 'name': '沉浸阅读', 'description': '累计阅读时长',
     'icon': 'clock', 'unit': '分钟',
     'name_en': 'Immersed Reader', 'description_en': 'Total reading time', 'unit_en': ' min', 'tiers': [300, 1500, 6000], 'category': 'reading'},
    {'key': 'series_reader', 'name': '合集读者', 'description': '读完合集内的篇章',
     'icon': 'library', 'unit': '篇',
     'name_en': 'Series Reader', 'description_en': 'Series chapters finished', 'unit_en': ' chapters', 'tiers': [5, 20, 50], 'category': 'series'},
    {'key': 'series_author', 'name': '合集作者', 'description': '创建自己的合集',
     'icon': 'book-copy', 'unit': '个',
     'name_en': 'Series Author', 'description_en': 'Series created', 'unit_en': '', 'tiers': [1, 3, 10], 'category': 'series'},
    {'key': 'commenter', 'name': '热心评论', 'description': '发表评论',
     'icon': 'message-circle', 'unit': '条',
     'name_en': 'Active Commenter', 'description_en': 'Comments posted', 'unit_en': ' comments', 'tiers': [10, 50, 200], 'category': 'social'},
    {'key': 'social', 'name': '结识同好', 'description': '关注其他用户',
     'icon': 'users', 'unit': '人',
     'name_en': 'Making Friends', 'description_en': 'People followed', 'unit_en': ' people', 'tiers': [5, 20, 50], 'category': 'social'},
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


def _metric_focus(cur, uid):
    # 只算已完成专注（与 /api/focus/stats 同口径）；actual_min 缺失时退 duration_min
    cur.execute("""SELECT COALESCE(SUM(COALESCE(actual_min, duration_min)), 0) AS c
                   FROM focus_sessions WHERE user_id=%s AND status='done'""", (uid,))
    return int(cur.fetchone()['c'] or 0)


def _metric_reading_time(cur, uid):
    cur.execute("SELECT COALESCE(SUM(seconds), 0) AS c FROM read_logs WHERE user_id=%s",
                (uid,))
    return int(cur.fetchone()['c'] or 0) // 60


def _metric_series_reader(cur, uid):
    cur.execute("""SELECT COUNT(DISTINCT rp.doc_id) AS c FROM reading_progress rp
                   JOIN note_series_items i ON i.doc_id = rp.doc_id
                   WHERE rp.user_id=%s AND rp.finished=1""", (uid,))
    return int(cur.fetchone()['c'] or 0)


def _metric_series_author(cur, uid):
    cur.execute("SELECT COUNT(*) AS c FROM note_series WHERE user_id=%s", (uid,))
    return int(cur.fetchone()['c'] or 0)


def _metric_commenter(cur, uid):
    cur.execute("SELECT COUNT(*) AS c FROM note_comments WHERE user_id=%s", (uid,))
    return int(cur.fetchone()['c'] or 0)


def _metric_social(cur, uid):
    cur.execute("SELECT COUNT(*) AS c FROM follows WHERE follower_id=%s", (uid,))
    return int(cur.fetchone()['c'] or 0)


METRICS = {
    'streak': _metric_streak,
    'reader': _metric_reader,
    'writer': _metric_writer,
    'quiz': _metric_quiz,
    'collector': _metric_collector,
    'liked': _metric_liked,
    'focus': _metric_focus,
    'reading_time': _metric_reading_time,
    'series_reader': _metric_series_reader,
    'series_author': _metric_series_author,
    'commenter': _metric_commenter,
    'social': _metric_social,
}


def ensure_rewards_table(cur):
    """奖励账本表（db.init_db 与迁移文件同定义；这里幂等兜底，
    保证旧库未跑迁移时结算/领取也不至于整页 500）。"""
    cur.execute("""
        CREATE TABLE IF NOT EXISTS achievement_rewards (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            achievement_key VARCHAR(32) NOT NULL,
            tier TINYINT NOT NULL,
            coins INT NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            claimed_at DATETIME NULL,
            UNIQUE KEY uq_ach_reward (user_id, achievement_key, tier),
            INDEX idx_ar_user (user_id, status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)


def grant_linkage_rewards(uid, key, tier):
    """成就联动预留钩子：领取成功时调用，当前 no-op 返回 reserved。

    TODO(宠物): feat/pet-assistant 合入后在此给宠物加亲密度/经验，
        按 tier 区分幅度，失败不许回滚已发的知屿币。
    TODO(商城): 商城合入后在此发成就徽章/头像框（走商城的发放接口），
        同样失败不回滚知屿币，补发靠 achievement_rewards 流水对账。
    """
    return {'pet': dict(LINKAGE['pet']), 'shop': dict(LINKAGE['shop'])}


def coin_state(conn, uid):
    """(coin_balance, claimable_total)：余额读 users.points，
    待领总额读 achievement_rewards 的 pending 行。"""
    with conn.cursor() as cur:
        ensure_rewards_table(cur)
        cur.execute("SELECT points FROM users WHERE id=%s", (uid,))
        row = cur.fetchone()
        balance = int(row['points'] or 0) if row else 0
        cur.execute("""SELECT COALESCE(SUM(coins), 0) AS c FROM achievement_rewards
                       WHERE user_id=%s AND status='pending'""", (uid,))
        claimable = int(cur.fetchone()['c'] or 0)
    return balance, claimable


def settle_achievements(conn, uid):
    """惰性结算。返回 (items, newly)：items 是全部徽章的完整状态（含
    category / 每档 reward_coins / reward_state），newly 是本次调用新达成的
    档位（只含本次 INSERT 成功的行，供前端弹一次提示，带 reward_coins）。
    每个已达成档位（含历史已达成）都 INSERT IGNORE 一行 pending 奖励，
    领取才真发币；已 claimed 的行不被覆盖。"""
    items = []
    newly = []
    with conn.cursor() as cur:
        ensure_rewards_table(cur)
        cur.execute("""SELECT achievement_key, tier, CAST(achieved_at AS CHAR) AS achieved_at
                       FROM user_achievements WHERE user_id=%s""", (uid,))
        earned = {(r['achievement_key'], r['tier']): r['achieved_at']
                  for r in cur.fetchall()}
        cur.execute("""SELECT achievement_key, tier, status FROM achievement_rewards
                       WHERE user_id=%s""", (uid,))
        reward_status = {(r['achievement_key'], r['tier']): r['status']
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
                        newly.append({'key': a['key'], 'name': a['name'],
                                      'name_en': a.get('name_en', ''), 'tier': tier,
                                      'label': TIER_LABELS[tier],
                                      'label_en': TIER_LABELS_EN[tier],
                                      'threshold': threshold,
                                      'reward_coins': REWARD_COINS[tier],
                                      'category': a['category']})
                    else:
                        got = True  # 并发下别人先插了，仍算已达成
                if got:
                    cur_tier = tier
                    # 达成即建 pending（含历史已达成补建）；UNIQUE 防重复建行
                    cur.execute("""INSERT IGNORE INTO achievement_rewards
                                   (user_id, achievement_key, tier, coins, status)
                                   VALUES (%s, %s, %s, %s, 'pending')""",
                                (uid, a['key'], tier, REWARD_COINS[tier]))
                    if cur.rowcount == 1:
                        reward_status[(a['key'], tier)] = 'pending'
                status = reward_status.get((a['key'], tier))
                reward_state = ('none' if not got else
                                'claimed' if status == 'claimed' else 'claimable')
                tiers.append({'tier': tier, 'label': TIER_LABELS[tier],
                              'label_en': TIER_LABELS_EN[tier],
                              'threshold': threshold, 'earned': got,
                              'achieved_at': earned.get((a['key'], tier)),
                              'reward_coins': REWARD_COINS[tier],
                              'reward_state': reward_state})
            nxt = None
            for t in tiers:
                if not t['earned']:
                    nxt = {'tier': t['tier'], 'label': t['label'],
                           'label_en': t.get('label_en', ''),
                           'threshold': t['threshold'],
                           'remaining': t['threshold'] - metric}
                    break
            states = [t['reward_state'] for t in tiers]
            item_state = ('claimable' if 'claimable' in states else
                          'claimed' if 'claimed' in states else 'none')
            items.append({'key': a['key'], 'name': a['name'],
                          'name_en': a.get('name_en', ''),
                          'description': a['description'],
                          'description_en': a.get('description_en', ''),
                          'icon': a['icon'],
                          'unit': a['unit'], 'unit_en': a.get('unit_en', ''),
                          'category': a['category'],
                          'metric': metric, 'tier': cur_tier,
                          'reward_state': item_state,
                          'tiers': tiers, 'next': nxt})
    conn.commit()
    return items, newly


def claim_reward(conn, uid, key, tier):
    """领取一档成就奖励。原子 pending->claimed 防重复发币：
    UPDATE ... WHERE status='pending' 抢到才 grant_points 记账，
    抢不到且已有 claimed 行返回 already_claimed=True、余额不变。
    key/tier 非法抛 ValueError，未达成抛 LookupError。"""
    catalog = {a['key']: a for a in ACHIEVEMENTS}
    if key not in catalog or tier not in REWARD_COINS:
        raise ValueError('invalid achievement key/tier')
    settle_achievements(conn, uid)  # 先结算：刚达成/历史达成先补 pending
    coins = REWARD_COINS[tier]
    try:
        with conn.cursor() as cur:
            ensure_rewards_table(cur)
            cur.execute("""UPDATE achievement_rewards
                           SET status='claimed', claimed_at=NOW()
                           WHERE user_id=%s AND achievement_key=%s AND tier=%s
                             AND status='pending'""", (uid, key, tier))
            if cur.rowcount == 1:
                grant_points(conn, uid, coins, 'achievement')
                cur.execute("SELECT points FROM users WHERE id=%s", (uid,))
                balance = int(cur.fetchone()['points'] or 0)
                conn.commit()
                return {'ok': True, 'coins': coins, 'balance': balance,
                        'already_claimed': False,
                        'linkage': grant_linkage_rewards(uid, key, tier)}
            cur.execute("""SELECT coins, status FROM achievement_rewards
                           WHERE user_id=%s AND achievement_key=%s AND tier=%s""",
                        (uid, key, tier))
            row = cur.fetchone()
            if row and row['status'] == 'claimed':
                cur.execute("SELECT points FROM users WHERE id=%s", (uid,))
                balance = int(cur.fetchone()['points'] or 0)
                conn.commit()
                return {'ok': True, 'coins': int(row['coins']), 'balance': balance,
                        'already_claimed': True,
                        'linkage': grant_linkage_rewards(uid, key, tier)}
        conn.rollback()
    except Exception:
        conn.rollback()
        raise
    raise LookupError('not_earned')


def list_rewards(conn, uid, limit=100):
    """本人奖励流水（先结算补 pending，pending/claimed 都列，最新在前）。"""
    settle_achievements(conn, uid)
    names = {a['key']: a['name'] for a in ACHIEVEMENTS}
    names_en = {a['key']: a.get('name_en', '') for a in ACHIEVEMENTS}
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) AS c FROM achievement_rewards "
                    "WHERE user_id=%s", (uid,))
        total = int(cur.fetchone()['c'] or 0)
        cur.execute("""SELECT id, achievement_key, tier, coins, status,
                              CAST(created_at AS CHAR) AS created_at,
                              CAST(claimed_at AS CHAR) AS claimed_at
                       FROM achievement_rewards WHERE user_id=%s
                       ORDER BY id DESC LIMIT %s""", (uid, int(limit)))
        rows = cur.fetchall()
    rewards = [{'id': r['id'], 'key': r['achievement_key'],
                'achievement_key': r['achievement_key'], 'tier': r['tier'],
                'name': names.get(r['achievement_key'], '成就'),
                'name_en': names_en.get(r['achievement_key'], 'Achievement'),
                'label': TIER_LABELS.get(r['tier'], ''),
                'label_en': TIER_LABELS_EN.get(r['tier'], ''),
                'coins': int(r['coins']), 'status': r['status'],
                'created_at': r['created_at'], 'claimed_at': r['claimed_at']}
               for r in rows]
    balance, claimable = coin_state(conn, uid)
    return {'rewards': rewards, 'total': total, 'coin_balance': balance,
            'claimable_total': claimable}


def reading_footprint(conn, uid, days=182):
    """阅读足迹：heatmap（近 days 天含 0 天）+ timeline（近 30 天按东八区
    日分组、每天至多 20 篇）+ series（读过的合集进度）+ summary。
    时长只认 read_logs；标题按 resources/docs 切读口径；空数据诚实空数组。"""
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 182
    days = max(1, min(365, days))
    today = datetime.now(CHINA_TZ).date()
    start = today - timedelta(days=days - 1)
    title_join = ("LEFT JOIN resources t ON t.id = rl.doc_id AND t.deleted_at IS NULL"
                  if use_resources() else
                  "LEFT JOIN docs t ON t.id = rl.doc_id")
    with conn.cursor() as cur:
        # heatmap + summary 共用窗口聚合
        cur.execute("""SELECT DATE(CONVERT_TZ(created_at,'+00:00','+08:00')) AS d,
                              COALESCE(SUM(seconds), 0) AS secs,
                              COUNT(DISTINCT CASE WHEN seconds > 0 THEN doc_id END) AS docs
                       FROM read_logs WHERE user_id=%s
                         AND DATE(CONVERT_TZ(created_at,'+00:00','+08:00')) BETWEEN %s AND %s
                       GROUP BY d""", (uid, str(start), str(today)))
        by_day = {str(r['d']): r for r in cur.fetchall()}
        heatmap = []
        for i in range(days):
            d = start + timedelta(days=i)
            r = by_day.get(str(d))
            heatmap.append({'date': str(d),
                            'seconds': int(r['secs'] or 0) if r else 0,
                            'docs': int(r['docs'] or 0) if r else 0})
        cur.execute("""SELECT COUNT(DISTINCT rl.doc_id) AS total_docs,
                              COALESCE(SUM(rl.seconds), 0) AS secs,
                              COUNT(DISTINCT CASE WHEN rl.seconds > 0
                                    THEN DATE(CONVERT_TZ(rl.created_at,'+00:00','+08:00')) END) AS active_days,
                              COUNT(DISTINCT CASE WHEN rp.finished = 1 THEN rl.doc_id END) AS finished_docs
                       FROM read_logs rl
                       LEFT JOIN reading_progress rp
                         ON rp.user_id = rl.user_id AND rp.doc_id = rl.doc_id
                       WHERE rl.user_id=%s
                         AND DATE(CONVERT_TZ(rl.created_at,'+00:00','+08:00')) BETWEEN %s AND %s""",
                    (uid, str(start), str(today)))
        agg = cur.fetchone()
        summary = {'total_docs': int(agg['total_docs'] or 0),
                   'finished_docs': int(agg['finished_docs'] or 0),
                   'total_minutes': int(agg['secs'] or 0) // 60,
                   'active_days': int(agg['active_days'] or 0)}
        # timeline：近 min(30, days) 天
        tl_start = today - timedelta(days=min(30, days) - 1)
        cur.execute(f"""SELECT DATE(CONVERT_TZ(rl.created_at,'+00:00','+08:00')) AS d,
                               rl.doc_id AS doc_id,
                               COALESCE(t.title, '') AS title,
                               COALESCE(SUM(rl.seconds), 0) AS secs,
                               CAST(MAX(CONVERT_TZ(rl.created_at,'+00:00','+08:00')) AS CHAR) AS last_read_at,
                               COALESCE(rp.pct, 0) AS pct,
                               COALESCE(rp.finished, 0) AS finished,
                               pd.public_id AS public_id
                        FROM read_logs rl
                        {title_join}
                        LEFT JOIN docs pd ON pd.id = rl.doc_id
                        LEFT JOIN reading_progress rp
                          ON rp.user_id = rl.user_id AND rp.doc_id = rl.doc_id
                        WHERE rl.user_id=%s AND rl.seconds > 0
                          AND DATE(CONVERT_TZ(rl.created_at,'+00:00','+08:00')) BETWEEN %s AND %s
                        GROUP BY d, rl.doc_id, t.title, rp.pct, rp.finished, pd.public_id
                        ORDER BY d DESC, last_read_at DESC""",
                    (uid, str(tl_start), str(today)))
        timeline = []
        for r in cur.fetchall():
            date_str = str(r['d'])
            if not timeline or timeline[-1]['date'] != date_str:
                timeline.append({'date': date_str, 'items': []})
            if len(timeline[-1]['items']) >= 20:
                continue
            timeline[-1]['items'].append({
                'doc_id': r['doc_id'], 'title': r['title'],
                'pct': int(r['pct'] or 0), 'finished': bool(r['finished']),
                'seconds': int(r['secs'] or 0),
                'public_id': r.get('public_id'),
                'last_read_at': r['last_read_at']})
        # series：读过（有进度或阅读记录）的合集
        cur.execute("""SELECT s.id AS series_id, s.title AS title,
                              COUNT(DISTINCT i.doc_id) AS total,
                              COUNT(DISTINCT CASE WHEN rp.doc_id IS NOT NULL
                                    OR rl.doc_id IS NOT NULL THEN i.doc_id END) AS read_docs,
                              COUNT(DISTINCT CASE WHEN rp.finished = 1
                                    THEN i.doc_id END) AS finished_docs,
                              CAST(MAX(CONVERT_TZ(rl.last_at,'+00:00','+08:00')) AS CHAR) AS last_read_at,
                              CAST(MAX(rp.updated_at) AS CHAR) AS progress_at
                       FROM note_series s
                       JOIN note_series_items i ON i.series_id = s.id
                       LEFT JOIN reading_progress rp
                         ON rp.user_id=%s AND rp.doc_id = i.doc_id
                       LEFT JOIN (SELECT doc_id, MAX(created_at) AS last_at
                                  FROM read_logs WHERE user_id=%s GROUP BY doc_id) rl
                         ON rl.doc_id = i.doc_id
                       GROUP BY s.id, s.title
                       HAVING read_docs > 0""", (uid, uid))
        series = []
        for r in cur.fetchall():
            total = int(r['total'] or 0)
            finished = int(r['finished_docs'] or 0)
            series.append({
                'series_id': r['series_id'], 'title': r['title'],
                'total': total, 'read': int(r['read_docs'] or 0),
                'finished': finished,
                'progress_pct': int(round(finished * 100 / total)) if total else 0,
                'last_read_at': r['last_read_at'] or r['progress_at']})
        series.sort(key=lambda x: x['last_read_at'] or '', reverse=True)
    return {'timeline': timeline, 'heatmap': heatmap,
            'heatmap_note': '按阅读记录时长统计，早期阅读可能没有记录',
            'series': series, 'summary': summary}


def week_compare(conn, uid):
    """本周 vs 上周（自然周，周一开头，东八区）。
    指标：阅读篇数（read_logs 去重 doc）、阅读分钟、新增笔记、复习完成数。
    has_compare 为 False 时前端显示“暂无对比”，不编差值。"""
    now_cn = datetime.now(CHINA_TZ).replace(tzinfo=None)
    today = now_cn.date()
    monday = today - timedelta(days=today.weekday())
    this_start = datetime(monday.year, monday.month, monday.day)
    last_start = this_start - timedelta(days=7)

    def _window(cur, start, end):
        s = start.strftime('%Y-%m-%d %H:%M:%S')
        e = end.strftime('%Y-%m-%d %H:%M:%S')
        cur.execute("""SELECT COUNT(DISTINCT doc_id) AS docs,
                       COALESCE(SUM(CASE WHEN seconds > 0 THEN seconds ELSE 0 END), 0) AS secs
                       FROM read_logs WHERE user_id=%s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') >= %s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') < %s""",
                    (uid, s, e))
        r = cur.fetchone()
        # 周对比新增笔记：与成就 writer 同口径（书房里的篇数，含论文/
        # 文件），但回收站里的不算——删了还涨数是假的
        if use_resources():
            cur.execute("""SELECT COUNT(*) AS c FROM resources WHERE user_id=%s
                       AND deleted_at IS NULL AND trashed_at IS NULL
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') >= %s
                       AND CONVERT_TZ(created_at,'+00:00','+08:00') < %s""",
                        (uid, s, e))
        else:
            cur.execute("""SELECT COUNT(*) AS c FROM docs WHERE user_id=%s
                       AND trashed_at IS NULL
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
        # 本周窗只到现在：未来时间行（时钟偏差/导入）不提前算进本周
        this_week = _window(cur, this_start,
                            min(this_start + timedelta(days=7),
                                now_cn + timedelta(seconds=1)))
        last_week = _window(cur, last_start, this_start)
    return {'this_week': this_week, 'last_week': last_week,
            'has_compare': any(v > 0 for v in last_week.values()),
            'week_start': str(monday)}
