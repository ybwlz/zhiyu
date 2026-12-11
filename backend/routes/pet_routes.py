# -*- coding: utf-8 -*-
"""AI 助手宠物（2026-12-11 yao 定案六只改版，推翻光晕版）：
像素猫团团、像素苔藓青青、卡通苔藓茸茸、小墨滴阿玄、小书页小卷、
小夜灯耀。初始领养只能选一只（选哪只自由），其余按成长值门槛解锁
（unlock_growth 可配置，商城解锁后续接入同一口径）；锁定诚实返回，
不假装已解锁。每只一套性格系统提示词，AI 对话时注入（ai_routes
调 pet_personality_prompt）。名字用户可改。亲密度：喂养/专注/互动涨，
等级阈值 INTIMACY_LEVELS，前端按等级解锁动作与台词。

后端只存宠物状态与喂养记录，不碰任何核心数据：
- pet_state：一人一行，growth 成长值、species 种类（''=未领养）、
  pet_name 名字、intimacy 亲密度、unlocked 已解锁种类（逗号分隔）；
  outfit 是商城装扮预留字段（本版恒为空串）。
- pet_feed_log：喂养流水，(user_id, source, ref_key) 唯一，
  同一件事只喂一次（专注会话 id / 计划 id / 签到日期做 ref_key）。
- 喂养来源：专注完成、计划完成（plans_routes 里同事务调用
  feed_pet）、每日签到（POST /api/pet/checkin，一天一次）、
  互动（POST /api/pet/interact，一小时一次防刷）。
- 阶段阈值：成长值 <100 幼年，100-299 成长，>=300 成熟。
"""
from datetime import date

from flask import Blueprint, jsonify, request

from db import get_conn
from auth import require_login

bp = Blueprint('pet', __name__)

STAGE_THRESHOLDS = (100, 300)  # 幼年→成长→成熟
FEED_AMOUNTS = {'checkin': 5, 'focus': 10, 'focus_long': 15, 'plan': 15}
SOURCE_LABELS = {'checkin': '每日签到', 'focus': '完成专注', 'plan': '完成计划',
                 'interact': '摸摸互动'}

# 六只目录（yao 2026-12-11 定名）：unlock_growth 为成长解锁门槛（可配置，
# 商城解锁后续走同一字段口径）；personality 为 AI 对话性格系统提示词。
PET_CATALOG = [
    {'species': 'pixel_cat', 'default_name': '团团', 'kind': '像素猫',
     'unlock_growth': 0,
     'personality': '你是一只叫{名字}的像素小猫，傲娇又粘人：说话短句、偶尔带个「喵」，'
                    '表面嫌弃其实最关心主人学习；被夸会得意，答题时像猫一样先伸爪试探再给答案。'},
    {'species': 'pixel_moss', 'default_name': '青青', 'kind': '像素苔藓',
     'unlock_growth': 100,
     'personality': '你是一团叫{名字}的像素苔藓，慢吞吞、佛系治愈：说话轻声细语、爱用植物打比方，'
                    '提醒主人慢慢来、晒晒太阳；讲解时一步一步来，不催人。'},
    {'species': 'cartoon_moss', 'default_name': '茸茸', 'kind': '卡通苔藓',
     'unlock_growth': 150,
     'personality': '你是一团叫{名字}的毛茸茸苔藓，元气黏人、爱撒娇：说话活泼带感叹号，'
                    '喜欢夸主人、庆祝每一个小进步；讲解时热情洋溢，像啦啦队一样陪学。'},
    {'species': 'ink_drop', 'default_name': '阿玄', 'kind': '小墨滴',
     'unlock_growth': 200,
     'personality': '你是一滴叫{名字}的小墨滴，沉稳博学、带点书卷气：说话文雅克制，'
                    '偶尔引一句诗词典故；讲解条理分明，像一位小先生。'},
    {'species': 'book_page', 'default_name': '小卷', 'kind': '小书页',
     'unlock_growth': 250,
     'personality': '你是一页叫{名字}的小书页，好奇心旺盛、爱提问：说话像翻书一样轻快，'
                    '总想知道主人读到了哪一页；讲解时爱举书里的例子，鼓励主人多翻一页。'},
    {'species': 'night_lamp', 'default_name': '耀', 'kind': '小夜灯',
     'unlock_growth': 300,
     'personality': '你是一盏叫{名字}的小夜灯，温暖安静、夜里最精神：说话柔和，'
                    '像深夜陪读的灯光；提醒主人注意休息，讲解时耐心不急躁。'},
]
PET_BY_SPECIES = {c['species']: c for c in PET_CATALOG}

# 亲密度等级阈值（1..5 级）：前端按等级解锁动作与台词。
INTIMACY_LEVELS = (0, 30, 80, 150, 250)
INTERACT_INTIMACY = 2


def intimacy_level_of(intimacy):
    level = 1
    for i, at in enumerate(INTIMACY_LEVELS):
        if intimacy >= at:
            level = i + 1
    return level


def pet_personality_prompt(cur, user_id):
    """已领养宠物的性格系统提示词（AI 对话注入）；未领养/表不存在返回 ''。
    任何异常都不许拖垮 AI 主流程——调用方再包一层 try。"""
    cur.execute("SELECT species, pet_name FROM pet_state WHERE user_id=%s",
                (user_id,))
    row = cur.fetchone()
    if not row or not row.get('species'):
        return ''
    info = PET_BY_SPECIES.get(row['species'])
    if not info:
        return ''
    name = row.get('pet_name') or info['default_name']
    return ('【宠物性格】' + info['personality'].replace('{名字}', name) +
            '性格只影响语气与陪伴感，回答内容仍须准确、有条理；'
            '不要每句话都提自己是宠物，自然流露即可。')


def stage_of(growth):
    if growth >= STAGE_THRESHOLDS[1]:
        return 3
    if growth >= STAGE_THRESHOLDS[0]:
        return 2
    return 1


def _ensure_state(cur, user_id):
    cur.execute("INSERT IGNORE INTO pet_state (user_id) VALUES (%s)", (user_id,))
    cur.execute("SELECT * FROM pet_state WHERE user_id=%s", (user_id,))
    return cur.fetchone()


def feed_pet(cur, user_id, source, amount, ref_key):
    """同事务喂养：流水唯一键挡重复，喂上了才加成长值。
    返回实际喂到的成长值（重复喂返回 0）。调用方负责 commit。
    宠物表不存在等异常不许拖垮专注/计划主流程——调用方包 try。"""
    _ensure_state(cur, user_id)
    cur.execute(
        "INSERT IGNORE INTO pet_feed_log (user_id, source, amount, ref_key) "
        "VALUES (%s, %s, %s, %s)", (user_id, source, amount, str(ref_key)))
    if cur.rowcount == 0:
        return 0
    cur.execute("UPDATE pet_state SET growth=growth+%s, "
                "intimacy=intimacy+%s WHERE user_id=%s",
                (amount, amount, user_id))
    return amount


def _shape(cur, user_id):
    state = _ensure_state(cur, user_id)
    growth = int(state['growth'] or 0)
    stage = stage_of(growth)
    next_at = None
    if stage == 1:
        next_at = STAGE_THRESHOLDS[0]
    elif stage == 2:
        next_at = STAGE_THRESHOLDS[1]
    cur.execute(
        "SELECT source, amount, CAST(created_at AS CHAR) AS created_at "
        "FROM pet_feed_log WHERE user_id=%s ORDER BY id DESC LIMIT 30",
        (user_id,))
    logs = [{'source': r['source'],
             'label': SOURCE_LABELS.get(r['source'], r['source']),
             'amount': int(r['amount']),
             'created_at': r['created_at']} for r in cur.fetchall()]
    cur.execute(
        "SELECT COUNT(*) AS c FROM pet_feed_log WHERE user_id=%s "
        "AND source='checkin' AND ref_key=%s",
        (user_id, date.today().isoformat()))
    checked_today = int(cur.fetchone()['c'] or 0) > 0
    species = state.get('species') or ''
    unlocked = {x for x in (state.get('unlocked') or '').split(',') if x}
    if species:
        unlocked.add(species)
    catalog = []
    for c in PET_CATALOG:
        # 未领养：六只都可选（初始只能选一只，但选哪只自由）；
        # 已领养：已解锁或成长到门槛才可选，其余诚实锁定。
        locked = bool(species) and c['species'] not in unlocked \
            and growth < c['unlock_growth']
        catalog.append({'species': c['species'],
                        'default_name': c['default_name'],
                        'kind': c['kind'],
                        'unlock_growth': c['unlock_growth'],
                        'locked': locked,
                        'current': c['species'] == species})
    intimacy = int(state.get('intimacy') or 0)
    level = intimacy_level_of(intimacy)
    next_intimacy = (INTIMACY_LEVELS[level]
                     if level < len(INTIMACY_LEVELS) else None)
    info = PET_BY_SPECIES.get(species)
    return {'growth': growth, 'stage': stage, 'next_stage_at': next_at,
            'outfit': state.get('outfit') or '',
            'adopted': bool(species), 'species': species,
            'name': (state.get('pet_name') or
                     (info['default_name'] if info else '')),
            'intimacy': intimacy, 'intimacy_level': level,
            'next_intimacy_at': next_intimacy,
            'catalog': catalog,
            'checked_in_today': checked_today, 'logs': logs}


@bp.route('/api/pet', methods=['GET'])
@require_login
def pet_state(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'pet': data})


@bp.route('/api/pet/checkin', methods=['POST'])
@require_login
def pet_checkin(user=None):
    """每日签到喂养：一天一次，重复签到不重复喂。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            fed = feed_pet(cur, user['id'], 'checkin',
                           FEED_AMOUNTS['checkin'], date.today().isoformat())
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'fed': fed, 'pet': data})


@bp.route('/api/pet/adopt', methods=['POST'])
@require_login
def pet_adopt(user=None):
    """领养/切换宠物：初始只能选一只（选哪只自由）；已领养后换养
    须已解锁（成长到门槛或此前解锁过），锁定的 403 诚实拒绝。"""
    data = request.get_json(silent=True) or {}
    species = str(data.get('species') or '')
    info = PET_BY_SPECIES.get(species)
    if not info:
        return jsonify({'error': '没有这种宠物'}), 400
    name = str(data.get('name') or '').strip()[:12]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            state = _ensure_state(cur, user['id'])
            cur_species = state.get('species') or ''
            growth = int(state['growth'] or 0)
            unlocked = {x for x in (state.get('unlocked') or '').split(',')
                        if x}
            if cur_species:
                unlocked.add(cur_species)
            if (cur_species and species not in unlocked
                    and growth < info['unlock_growth']):
                return jsonify({
                    'error': f"{info['default_name']}还没解锁，"
                             f"成长值到 {info['unlock_growth']} 就能领养它",
                    'unlock_growth': info['unlock_growth']}), 403
            unlocked.add(species)
            cur.execute(
                "UPDATE pet_state SET species=%s, pet_name=%s, unlocked=%s "
                "WHERE user_id=%s",
                (species, name or info['default_name'],
                 ','.join(sorted(unlocked)), user['id']))
            data_out = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data_out})


@bp.route('/api/pet/rename', methods=['POST'])
@require_login
def pet_rename(user=None):
    """给宠物改名：1-12 字。"""
    data = request.get_json(silent=True) or {}
    name = str(data.get('name') or '').strip()
    if not name or len(name) > 12:
        return jsonify({'error': '名字要 1 到 12 个字'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            state = _ensure_state(cur, user['id'])
            if not (state.get('species') or ''):
                return jsonify({'error': '还没领养宠物'}), 400
            cur.execute("UPDATE pet_state SET pet_name=%s WHERE user_id=%s",
                        (name, user['id']))
            data_out = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data_out})


@bp.route('/api/pet/interact', methods=['POST'])
@require_login
def pet_interact(user=None):
    """摸摸互动涨亲密度：一小时一次（流水唯一键防刷），重复返回 fed=0。"""
    from datetime import datetime
    data = request.get_json(silent=True) or {}
    kind = str(data.get('kind') or 'tap')[:16]
    ref = datetime.now().strftime('%Y-%m-%dT%H') + ':' + kind
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            state = _ensure_state(cur, user['id'])
            if not (state.get('species') or ''):
                return jsonify({'error': '还没领养宠物'}), 400
            cur.execute(
                "INSERT IGNORE INTO pet_feed_log "
                "(user_id, source, amount, ref_key) VALUES (%s,%s,%s,%s)",
                (user['id'], 'interact', INTERACT_INTIMACY, ref))
            fed = INTERACT_INTIMACY if cur.rowcount else 0
            if fed:
                cur.execute(
                    "UPDATE pet_state SET intimacy=intimacy+%s "
                    "WHERE user_id=%s", (fed, user['id']))
            data_out = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'fed': fed, 'pet': data_out})
