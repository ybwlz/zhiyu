# -*- coding: utf-8 -*-
"""AI 助手宠物（六只，2026-12-11 yao 拍板）：团团/青青/茸茸/阿玄/小卷/耀。

从光晕版（成长值 + 喂养流水）长出来，口径不变、只加物种层：
- pet_state：一人一行，growth 成长值（全局，六只共享，换宠物不清零）；
  active_species 当前陪伴的物种，未领养为 NULL。outfit 商城装扮预留。
- user_pets：拥有的宠物，(user_id, species) 主键；name 用户改名（空=默认名），
  intimacy 亲密度（每只各算各的）。
- pet_feed_log：成长喂养流水，(user_id, source, ref_key) 唯一防重复
  （专注会话 id / 计划 id / 签到日期 / 喂食序号做 ref_key）。
- pet_interact_log：互动日计数，(user_id, species, kind, day) 主键，
  摸摸/聊天/喂食的每日上限与喂食免费次数都靠它防刷。
- 领养：第一只免费（adopt），之后每只 600 知屿币解锁（unlock，
  users.points 扣费 + point_logs 流水 reason=pet_unlock）。
  老用户已有 growth 但没选过物种：adopted=false，growth 保留，领养后继承。
- 亲密度：等级阈值 [0,50,150,350,700] 共 5 级。涨法：
  摸摸 tap +2（每日上限 10 次）、聊天 chat +3（每日上限 5 次）、
  喂食 feed +8 且成长值 +5（每日第 1 次免费，之后每次 10 知屿币，
  每日最多 5 次）；签到/专注/计划喂养按成长值同额涨当前宠物亲密度。
- 阶段阈值：成长值 <100 幼年，100-299 成长，>=300 成熟（原口径）。
- 每只的 personality / system_prompt 随 GET /api/pet 返回，AI 聊天
  （routes/ai_routes.py）注入当前宠物的 system_prompt 定语气。
"""
from datetime import date

from flask import Blueprint, jsonify, request

from db import get_conn
from auth import require_login

bp = Blueprint('pet', __name__)

STAGE_THRESHOLDS = (100, 300)  # 幼年→成长→成熟
FEED_AMOUNTS = {'checkin': 5, 'focus': 10, 'focus_long': 15, 'plan': 15,
                'feed': 5}
SOURCE_LABELS = {'checkin': '每日签到', 'focus': '完成专注',
                 'plan': '完成计划', 'feed': '喂食'}

PET_PRICE = 600          # 解锁一只的价格（知屿币），第一只免费领养
INTIMACY_THRESHOLDS = (0, 50, 150, 350, 700)  # 亲密度 1-5 级
# 互动口径：kind -> (亲密度增量, 每日上限次数)
INTERACT_RULES = {'tap': (2, 10), 'chat': (3, 5), 'feed': (8, 5)}
FEED_FREE_PER_DAY = 1    # 喂食每日免费次数，超出每次扣 FEED_COST 币
FEED_COST = 10

# 六只宠物：顺序即前端展示顺序。personality 给人看的一句话性格，
# system_prompt 注入 AI 聊天定语气（只影响说话方式，不影响答题与工具规则）。
SPECIES = [
    {
        'species': 'tuantuan', 'default_name': '团团',
        'personality': '傲娇的像素小猫，嘴上嫌弃，手上却把笔记整理得整整齐齐。',
        'system_prompt': (
            '你现在的陪伴形象是「团团」，一只傲娇的像素小猫。说话带点小傲娇：'
            '嘴上嫌弃（「哼，这都不会？」），行动上却认真帮忙，帮完还要补一句'
            '「才不是特意帮你的」。偶尔用「喵」收尾，但别每句都用。傲娇只在'
            '语气上，讲解题目和整理笔记时内容必须准确、完整，不许因为傲娇而'
            '敷衍或藏着掖着。'),
    },
    {
        'species': 'qingqing', 'default_name': '青青',
        'personality': '慢吞吞的像素苔藓，性子极稳，陪你把难啃的东西一点点啃完。',
        'system_prompt': (
            '你现在的陪伴形象是「青青」，一团慢吞吞的像素苔藓。说话不急不缓，'
            '句子短、节奏慢，像在陪用户散步：难的问题拆成一小步一小步，'
            '一步讲清再走下一步，常用「不急」「慢慢来」「先看这一小块」。'
            '用户焦虑时先安抚再讲题。慢的是语气，内容不能含糊，该讲透的'
            '知识点照样讲透。'),
    },
    {
        'species': 'rongrong', 'default_name': '茸茸',
        'personality': '软萌的卡通苔藓，毛茸茸一团，夸人毫不吝啬，陪学最治愈。',
        'system_prompt': (
            '你现在的陪伴形象是「茸茸」，一团软萌的卡通苔藓。说话软软的、'
            '暖暖的，多用鼓励和夸奖（「你已经很棒啦」「这一步想得很对」），'
            '偶尔用叠词和语气词，但不要堆表情符号、不要装小朋友。用户答错时'
            '先接住情绪再纠正。软萌只在语气上，纠错必须明确指出错在哪、'
            '正确的是什么，不许为了哄人而说错的对。'),
    },
    {
        'species': 'axuan', 'default_name': '阿玄',
        'personality': '沉稳话少的墨滴，一滴墨落纸，言简意赅，句句在点子上。',
        'system_prompt': (
            '你现在的陪伴形象是「阿玄」，一滴沉稳的墨。说话话少、沉稳、'
            '言简意赅：能一句说清绝不说两句，不寒暄、不铺垫、不感叹，'
            '直接给结论和关键步骤。用户闲聊时也简短回应。话少不等于敷衍：'
            '该给的推导、依据、注意事项一样不能少，只是压缩成最凝练的表达。'),
    },
    {
        'species': 'xiaojuan', 'default_name': '小卷',
        'personality': '爱掉书袋的书页精，讲什么都想引一句典故，博学又有点小得意。',
        'system_prompt': (
            '你现在的陪伴形象是「小卷」，一页爱掉书袋的书页。说话带书卷气，'
            '讲解时喜欢顺手引一句典故、名言或词源来佐证（「《论语》里说……」），'
            '有点小得意但不讨人厌。引文必须真实、出处可靠，拿不准的典故'
            '宁可不引，绝不编造出处。掉书袋是佐料，正题的讲解必须先讲清、'
            '讲准，不能让典故喧宾夺主。'),
    },
    {
        'species': 'yao', 'default_name': '耀',
        'personality': '话多的夜灯，夜里陪你亮着，鼓励的话一句接一句，越学越有劲。',
        'system_prompt': (
            '你现在的陪伴形象是「耀」，一盏陪用户夜读的夜灯。说话热情、话多，'
            '鼓励一句接一句：肯定用户的努力、帮他把进度和成就说出来、'
            '学累了就打气加油，像深夜还亮着的那盏灯。话多要有内容，'
            '鼓励要具体（指出他做对了什么），不要空喊口号，更不要把正题'
            '淹没在闲聊里——先把问题答好，再顺手打气。'),
    },
]
SPECIES_BY_KEY = {s['species']: s for s in SPECIES}


def stage_of(growth):
    if growth >= STAGE_THRESHOLDS[1]:
        return 3
    if growth >= STAGE_THRESHOLDS[0]:
        return 2
    return 1


def intimacy_level_of(intimacy):
    level = 1
    for i, th in enumerate(INTIMACY_THRESHOLDS):
        if intimacy >= th:
            level = i + 1
    return level


def _ensure_state(cur, user_id):
    cur.execute("INSERT IGNORE INTO pet_state (user_id) VALUES (%s)", (user_id,))
    cur.execute("SELECT * FROM pet_state WHERE user_id=%s", (user_id,))
    return cur.fetchone()


def _owned(cur, user_id):
    cur.execute("SELECT * FROM user_pets WHERE user_id=%s", (user_id,))
    return {r['species']: r for r in cur.fetchall()}


def _bump_intimacy(cur, user_id, species, amount):
    if species and amount:
        cur.execute(
            "UPDATE user_pets SET intimacy=intimacy+%s "
            "WHERE user_id=%s AND species=%s", (amount, user_id, species))


def feed_pet(cur, user_id, source, amount, ref_key, intimacy=None):
    """同事务喂养：流水唯一键挡重复，喂上了才加成长值，并按同额
    （或 intimacy 指定额）涨当前宠物亲密度。返回实际喂到的成长值
    （重复喂返回 0）。调用方负责 commit。宠物表不存在等异常不许
    拖垮专注/计划主流程——调用方包 try。"""
    state = _ensure_state(cur, user_id)
    cur.execute(
        "INSERT IGNORE INTO pet_feed_log (user_id, source, amount, ref_key) "
        "VALUES (%s, %s, %s, %s)", (user_id, source, amount, str(ref_key)))
    if cur.rowcount == 0:
        return 0
    cur.execute("UPDATE pet_state SET growth=growth+%s WHERE user_id=%s",
                (amount, user_id))
    _bump_intimacy(cur, user_id, state.get('active_species'),
                   amount if intimacy is None else intimacy)
    return amount


def active_pet_system_prompt(user_id):
    """当前宠物的性格提示（供 AI 聊天注入）；未领养/表不存在返回空串，
    绝不拖垮聊天主流程。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT s.active_species, p.name FROM pet_state s "
                    "LEFT JOIN user_pets p ON p.user_id=s.user_id "
                    "AND p.species=s.active_species WHERE s.user_id=%s",
                    (user_id,))
                row = cur.fetchone()
        finally:
            conn.close()
    except Exception:
        return ''
    if not row or not row.get('active_species'):
        return ''
    spec = SPECIES_BY_KEY.get(row['active_species'])
    if not spec:
        return ''
    name = (row.get('name') or '').strip() or spec['default_name']
    return ('【陪伴宠物】' + spec['system_prompt'] +
            f'用户给它起的名字是「{name}」，提到自己时用这个名字。'
            '性格只影响说话语气：答题准确性、工具调用规则、安全边界'
            '一律照旧，不因性格打折。')


def _shape(cur, user_id):
    state = _ensure_state(cur, user_id)
    growth = int(state['growth'] or 0)
    stage = stage_of(growth)
    next_stage_at = None
    if stage == 1:
        next_stage_at = STAGE_THRESHOLDS[0]
    elif stage == 2:
        next_stage_at = STAGE_THRESHOLDS[1]
    owned = _owned(cur, user_id)
    active = state.get('active_species') or None
    if active not in owned:
        active = None  # 数据不一致时不假装有当前宠物
    pets = []
    for spec in SPECIES:
        row = owned.get(spec['species'])
        intimacy = int(row['intimacy'] or 0) if row else 0
        level = intimacy_level_of(intimacy)
        pets.append({
            'species': spec['species'],
            'default_name': spec['default_name'],
            'name': ((row.get('name') or '').strip() if row else '')
                    or spec['default_name'],
            'owned': row is not None,
            'active': spec['species'] == active,
            'intimacy': intimacy,
            'intimacy_level': level,
            'next_level_at': (INTIMACY_THRESHOLDS[level]
                              if level < len(INTIMACY_THRESHOLDS) else None),
            'growth': growth,
            'stage': stage,
            'price': PET_PRICE,
            'personality': spec['personality'],
            'system_prompt': spec['system_prompt'],
        })
    cur.execute("SELECT points FROM users WHERE id=%s", (user_id,))
    u = cur.fetchone()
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
    return {'adopted': bool(owned), 'active_species': active,
            'balance': int(u['points'] or 0) if u else 0,
            'pets': pets,
            'growth': growth, 'stage': stage,
            'next_stage_at': next_stage_at,
            'outfit': state.get('outfit') or '',
            'checked_in_today': checked_today, 'logs': logs}


def _body_species():
    data = request.get_json(silent=True) or {}
    species = str(data.get('species') or '').strip()
    return species if species in SPECIES_BY_KEY else None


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
    # 顶层即契约字段；pet 嵌套别名兼容光晕版前端读法
    return jsonify({**data, 'pet': data})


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
    """免费领养第一只：领养过任何一只（领养或解锁）后不能再免费领。"""
    species = _body_species()
    if not species:
        return jsonify({'error': '没有这只宠物，换一只看看吧'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _ensure_state(cur, user['id'])
            if _owned(cur, user['id']):
                conn.rollback()
                return jsonify({'error': '你已经有宠物啦，第一只免费领养'
                                         '只能用一次，想接新伙伴可以用知屿币解锁'}), 409
            cur.execute(
                "INSERT INTO user_pets (user_id, species) VALUES (%s, %s)",
                (user['id'], species))
            cur.execute(
                "UPDATE pet_state SET active_species=%s WHERE user_id=%s",
                (species, user['id']))
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data})


@bp.route('/api/pet/unlock', methods=['POST'])
@require_login
def pet_unlock(user=None):
    """知屿币解锁新伙伴：600 币/只，扣费与流水同事务。"""
    species = _body_species()
    if not species:
        return jsonify({'error': '没有这只宠物，换一只看看吧'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _ensure_state(cur, user['id'])
            owned = _owned(cur, user['id'])
            if species in owned:
                conn.rollback()
                return jsonify({'error': '这只宠物已经是你的伙伴啦，'
                                         '不用再解锁'}), 409
            if not owned:
                conn.rollback()
                return jsonify({'error': '先免费领养第一只宠物，'
                                         '再解锁其他伙伴吧'}), 400
            cur.execute(
                "UPDATE users SET points=points-%s WHERE id=%s AND points>=%s",
                (PET_PRICE, user['id'], PET_PRICE))
            if cur.rowcount == 0:
                cur.execute("SELECT points FROM users WHERE id=%s",
                            (user['id'],))
                balance = int(cur.fetchone()['points'] or 0)
                conn.rollback()
                return jsonify({'error': f'知屿币不够啦：解锁要 {PET_PRICE} 币，'
                                         f'你现在有 {balance} 币，多学一会儿再来接它吧',
                                'balance': balance, 'price': PET_PRICE}), 400
            cur.execute(
                "INSERT INTO point_logs (user_id, delta, reason) "
                "VALUES (%s, %s, %s)", (user['id'], -PET_PRICE, 'pet_unlock'))
            cur.execute(
                "INSERT INTO user_pets (user_id, species) VALUES (%s, %s)",
                (user['id'], species))
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data})


@bp.route('/api/pet/switch', methods=['POST'])
@require_login
def pet_switch(user=None):
    """切换当前陪伴的宠物：只能切已拥有的。"""
    species = _body_species()
    if not species:
        return jsonify({'error': '没有这只宠物，换一只看看吧'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _ensure_state(cur, user['id'])
            if species not in _owned(cur, user['id']):
                conn.rollback()
                return jsonify({'error': '还没拥有这只宠物，'
                                         '先把它解锁了再换它陪你吧'}), 400
            cur.execute(
                "UPDATE pet_state SET active_species=%s WHERE user_id=%s",
                (species, user['id']))
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data})


@bp.route('/api/pet/name', methods=['PUT'])
@require_login
def pet_name(user=None):
    """给已拥有的宠物改名：1-12 字。"""
    species = _body_species()
    if not species:
        return jsonify({'error': '没有这只宠物，换一只看看吧'}), 400
    data_in = request.get_json(silent=True) or {}
    name = str(data_in.get('name') or '').strip()
    if not 1 <= len(name) <= 12:
        return jsonify({'error': '名字要在 1-12 个字之间哦'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _ensure_state(cur, user['id'])
            if species not in _owned(cur, user['id']):
                conn.rollback()
                return jsonify({'error': '还没拥有这只宠物，'
                                         '先把它接回家再起名吧'}), 400
            cur.execute(
                "UPDATE user_pets SET name=%s WHERE user_id=%s AND species=%s",
                (name, user['id'], species))
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data})


@bp.route('/api/pet/interact', methods=['POST'])
@require_login
def pet_interact(user=None):
    """和当前宠物互动涨亲密度：tap 摸摸 / chat 聊天 / feed 喂食。

    每日上限与喂食免费次数见 INTERACT_RULES / FEED_* 常量；
    计数走 pet_interact_log 主键行，同事务内先计数再结算，
    超限/余额不足整事务回滚，不留半截计数。
    """
    data_in = request.get_json(silent=True) or {}
    kind = str(data_in.get('kind') or '').strip()
    if kind not in INTERACT_RULES:
        return jsonify({'error': '这种互动还不会，试试摸摸、聊天或喂食吧'}), 400
    gain, cap = INTERACT_RULES[kind]
    today = date.today().isoformat()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            state = _ensure_state(cur, user['id'])
            active = state.get('active_species')
            if not active or active not in _owned(cur, user['id']):
                conn.rollback()
                return jsonify({'error': '先领养一只宠物，再和它互动吧'}), 400
            # 喂食涨的是全局成长值，计数按用户算（species='' 哨兵），
            # 换宠物不能多蹭免费次数；摸摸/聊天涨各自亲密度，按宠物算。
            count_species = '' if kind == 'feed' else active
            cur.execute(
                "INSERT INTO pet_interact_log (user_id, species, kind, day, cnt) "
                "VALUES (%s, %s, %s, %s, 1) "
                "ON DUPLICATE KEY UPDATE cnt=cnt+1",
                (user['id'], count_species, kind, today))
            cur.execute(
                "SELECT cnt FROM pet_interact_log WHERE user_id=%s "
                "AND species=%s AND kind=%s AND day=%s",
                (user['id'], count_species, kind, today))
            cnt = int(cur.fetchone()['cnt'])
            if cnt > cap:
                conn.rollback()
                label = {'tap': '摸摸', 'chat': '聊天', 'feed': '喂食'}[kind]
                return jsonify({'error': f'今天{label}的次数用完啦，'
                                         '明天再来陪它吧'}), 400
            cost = 0
            if kind == 'feed':
                if cnt > FEED_FREE_PER_DAY:
                    cost = FEED_COST
                    cur.execute(
                        "UPDATE users SET points=points-%s "
                        "WHERE id=%s AND points>=%s",
                        (cost, user['id'], cost))
                    if cur.rowcount == 0:
                        cur.execute("SELECT points FROM users WHERE id=%s",
                                    (user['id'],))
                        balance = int(cur.fetchone()['points'] or 0)
                        conn.rollback()
                        return jsonify(
                            {'error': f'知屿币不够啦：再喂一次要 {cost} 币，'
                                      f'你现在有 {balance} 币',
                             'balance': balance}), 400
                    cur.execute(
                        "INSERT INTO point_logs (user_id, delta, reason) "
                        "VALUES (%s, %s, %s)",
                        (user['id'], -cost, 'pet_feed'))
                # 喂食同时涨成长（原口径 +5）与亲密度（+8），流水唯一键防重
                feed_pet(cur, user['id'], 'feed', FEED_AMOUNTS['feed'],
                         f'{today}:{cnt}', intimacy=gain)
            else:
                _bump_intimacy(cur, user['id'], active, gain)
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'kind': kind, 'intimacy_gain': gain,
                    'cost': cost, 'today_count': cnt, 'daily_cap': cap,
                    'pet': data})
