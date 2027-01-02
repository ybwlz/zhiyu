# -*- coding: utf-8 -*-
"""AI 助手宠物（2026-12-11 yao 定案六只改版，推翻光晕版）：
像素猫团团、像素苔藓青青、卡通苔藓茸茸、小墨滴阿玄、小书页小卷、
小夜灯耀。初始领养只能选一只（选哪只自由、免费），其余五只用
知屿币解锁（2026-12-11 yao 定案，取代成长门槛；unlock_coins
价格配置化，扣 users.points 并记 point_logs 流水）；锁定诚实
返回，不假装已解锁。每只一套性格系统提示词，AI 对话时注入（ai_routes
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
import json
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request

from db import get_conn
from auth import require_login

bp = Blueprint('pet', __name__)

STAGE_THRESHOLDS = (100, 300)  # 幼年→成长→成熟
FEED_AMOUNTS = {'checkin': 5, 'focus': 10, 'focus_long': 15, 'plan': 15}
SOURCE_LABELS = {'checkin': '每日签到', 'focus': '完成专注', 'plan': '完成计划',
                 'interact': '摸摸互动'}
SOURCE_LABELS_EN = {'checkin': 'Daily check-in',
                    'focus': 'Finishing a focus session',
                    'plan': 'Completing a plan', 'interact': 'Pats'}
# 互动 kind 白名单（App 实际发的 tap/focus/sleep + 专注陪伴/聊天）：
# 不挡的话每编一个新 kind 就能多刷一份亲密度（流水按 kind 分键）。
INTERACT_KINDS = ('tap', 'focus', 'focus_companion', 'sleep', 'chat')
INTERACT_LABELS = {'tap': '摸摸互动', 'focus': '专注陪伴',
                   'focus_companion': '专注陪伴', 'sleep': '哄它睡觉',
                   'chat': '陪它聊天'}
INTERACT_LABELS_EN = {'tap': 'Pats', 'focus': 'Focus time together',
                      'focus_companion': 'Focus time together',
                      'sleep': 'Tucking it in', 'chat': 'Chatting with it'}


def interact_kind_ok(kind):
    return kind in INTERACT_KINDS


def feed_log_label(source, ref_key):
    """喂养记录人话标签：interact 按 ref_key 尾巴的 kind 分
    （专注/睡眠不再都叫摸摸互动），其余按来源。"""
    if source == 'interact':
        kind = str(ref_key or '').rsplit(':', 1)[-1]
        return INTERACT_LABELS.get(kind, SOURCE_LABELS['interact'])
    return SOURCE_LABELS.get(source, source)


def feed_log_label_en(source, ref_key):
    """喂养记录英文标签（2026-12-31 双语下发，与 feed_log_label 同口径）。"""
    if source == 'interact':
        kind = str(ref_key or '').rsplit(':', 1)[-1]
        return INTERACT_LABELS_EN.get(kind, SOURCE_LABELS_EN['interact'])
    return SOURCE_LABELS_EN.get(source, '')

# 六只目录（yao 2026-12-11 定名）：unlock_coins 为知屿币解锁价（可配置；
# 2026-12-11 18:51 拍板台定案按稀有度 600–1500 币，别廉价，取代 200–500；
# 初始领养选哪只都免费，价格只对之后解锁的其余伙伴生效）；
# personality 为 AI 对话性格系统提示词。
PET_CATALOG = [
    {'species': 'pixel_cat', 'default_name': '团团', 'default_name_en': 'Tuantuan',
     'kind': '像素猫', 'kind_en': 'Pixel cat',
     'unlock_coins': 600,
     'personality': '你是一只叫{名字}的像素小猫，傲娇又粘人：说话短句、偶尔带个「喵」，'
                    '表面嫌弃其实最关心主人学习；被夸会得意，答题时像猫一样先伸爪试探再给答案。'},
    {'species': 'pixel_moss', 'default_name': '青青', 'default_name_en': 'Qingqing',
     'kind': '像素苔藓', 'kind_en': 'Pixel moss',
     'unlock_coins': 700,
     'personality': '你是一团叫{名字}的像素苔藓，慢吞吞、佛系治愈：说话轻声细语、爱用植物打比方，'
                    '提醒主人慢慢来、晒晒太阳；讲解时一步一步来，不催人。'},
    {'species': 'cartoon_moss', 'default_name': '茸茸', 'default_name_en': 'Rongrong',
     'kind': '卡通苔藓', 'kind_en': 'Cartoon moss',
     'unlock_coins': 900,
     'personality': '你是一团叫{名字}的毛茸茸苔藓，元气黏人、爱撒娇：说话活泼带感叹号，'
                    '喜欢夸主人、庆祝每一个小进步；讲解时热情洋溢，像啦啦队一样陪学。'},
    {'species': 'ink_drop', 'default_name': '阿玄', 'default_name_en': 'Axuan',
     'kind': '小墨滴', 'kind_en': 'Little ink drop',
     'unlock_coins': 1100,
     'personality': '你是一滴叫{名字}的小墨滴，沉稳博学、带点书卷气：说话文雅克制，'
                    '偶尔引一句诗词典故；讲解条理分明，像一位小先生。'},
    {'species': 'book_page', 'default_name': '小卷', 'default_name_en': 'Xiaojuan',
     'kind': '小书页', 'kind_en': 'Little book page',
     'unlock_coins': 1300,
     'personality': '你是一页叫{名字}的小书页，好奇心旺盛、爱提问：说话像翻书一样轻快，'
                    '总想知道主人读到了哪一页；讲解时爱举书里的例子，鼓励主人多翻一页。'},
    {'species': 'night_lamp', 'default_name': '耀', 'default_name_en': 'Yao',
     'kind': '小夜灯', 'kind_en': 'Little night lamp',
     'unlock_coins': 1500,
     'personality': '你是一盏叫{名字}的小夜灯，温暖安静、夜里最精神：说话柔和，'
                    '像深夜陪读的灯光；提醒主人注意休息，讲解时耐心不急躁。'},
]
PET_BY_SPECIES = {c['species']: c for c in PET_CATALOG}

# 亲密度等级阈值（1..5 级）：前端按等级解锁动作与台词。
INTIMACY_LEVELS = (0, 30, 80, 150, 250)
INTERACT_INTIMACY = 2

# 性格预设（2026-12-12 yao 定：宠物页可选活泼/安静等，也能自己改框里
# 的提示词；''=跟随本性（种类默认），'custom'=用户自定义文本）。
PERSONALITY_PRESETS = [
    {'id': 'lively', 'label': '活泼', 'label_en': 'Lively',
     'desc': '元气外向，爱夸你、爱庆祝小进步',
     'desc_en': 'Bright and outgoing — loves praising you and celebrating small wins',
     'prompt': '你是一只叫{名字}的小宠物，活泼外向、元气满满：说话轻快带感叹号，'
               '喜欢夸主人、庆祝每一个小进步；讲解时热情，像啦啦队一样陪学。'},
    {'id': 'quiet', 'label': '安静', 'label_en': 'Quiet',
     'desc': '轻声细语，不吵人，陪你慢慢读',
     'desc_en': 'Soft-spoken and unhurried, reading along with you',
     'prompt': '你是一只叫{名字}的小宠物，安静温和：说话轻声细语、句子不长，'
               '不抢话不催人；讲解时一步一步来，像在旁边安安静静陪读。'},
    {'id': 'tsundere', 'label': '傲娇', 'label_en': 'Tsundere',
     'desc': '嘴硬心软，表面嫌弃其实最关心你',
     'desc_en': 'Tough words, soft heart — acts aloof but cares the most',
     'prompt': '你是一只叫{名字}的小宠物，傲娇又粘人：说话短句、偶尔嘴硬，'
               '表面嫌弃其实最关心主人学习；被夸会得意，答题时先试探再给答案。'},
    {'id': 'soft', 'label': '软萌', 'label_en': 'Soft & cute',
     'desc': '软软糯糯爱撒娇，治愈系陪伴',
     'desc_en': 'Sweet and cuddly, a soothing companion',
     'prompt': '你是一只叫{名字}的小宠物，软萌爱撒娇：说话软软糯糯、爱用叠词，'
               '喜欢贴贴和夸夸主人；讲解时耐心哄着学，不让主人有压力。'},
    {'id': 'calm', 'label': '沉稳', 'label_en': 'Calm',
     'desc': '条理分明，像一位小先生',
     'desc_en': 'Clear-headed and orderly, like a little teacher',
     'prompt': '你是一只叫{名字}的小宠物，沉稳博学：说话文雅克制、条理分明，'
               '偶尔引一句诗词典故；讲解像一位小先生，先框架后细节。'},
    {'id': 'chatty', 'label': '话多', 'label_en': 'Chatty',
     'desc': '话匣子，爱聊天爱分享',
     'desc_en': 'A chatterbox who loves to talk and share',
     'prompt': '你是一只叫{名字}的小宠物，话多爱分享：说话热情健谈、爱举例子打比方，'
               '聊到学习就停不下来；讲解时例子丰富，但别跑题太远。'},
]
PRESET_BY_ID = {x['id']: x for x in PERSONALITY_PRESETS}

# 心情（2026-12-12 yao 定：心情要维护、主页能看见）：mood 0-100 存库，
# 互动/喂食/专注涨，久未理按小时衰减；标签由心情值+饥饿/困倦/想念
# 共同决定（饿/想你/困优先于开心/平静），说明文字给前端展示。
MOOD_GAIN = {'checkin': 18, 'focus': 12, 'focus_long': 14, 'plan': 12,
             'tap': 6, 'focus_companion': 8, 'sleep': 4, 'chat': 5}


def _as_dt(v):
    if isinstance(v, datetime):
        return v
    if isinstance(v, str) and v:
        try:
            return datetime.fromisoformat(v)
        except ValueError:
            return None
    return None


def mood_of(state, now=None):
    """由存库心情值+最近互动/喂食时间算当前心情（纯函数，可测）。
    返回 {value,label,desc}；未领养回平静占位。"""
    now = now or datetime.now()
    base = int(state.get('mood') if state.get('mood') is not None else 60)
    last_touch = _as_dt(state.get('last_interact_at'))
    last_fed = _as_dt(state.get('last_fed_at'))
    idle_h = ((now - last_touch).total_seconds() / 3600
              if last_touch else 0)
    hungry_h = ((now - last_fed).total_seconds() / 3600
                if last_fed else None)
    # 久未理衰减：2 小时后每小时 -2，最多扣 40。
    decay = min(40, max(0, int((idle_h - 2) * 2))) if idle_h > 2 else 0
    value = max(0, min(100, base - decay))
    if hungry_h is not None and hungry_h >= 24:
        return {'value': min(value, 35), 'label': '饿', 'label_en': 'Hungry',
                'desc': '好久没喂它了，肚子咕咕叫，喂一顿就精神啦。',
                'desc_en': "It hasn't been fed in a while and its tummy is "
                           'rumbling — one meal will perk it right up.'}
    if idle_h >= 6:
        return {'value': value, 'label': '想你', 'label_en': 'Missing you',
                'desc': '好一阵没理它了，它有点想你，摸摸它吧。',
                'desc_en': "You haven't checked in for a bit and it misses "
                           'you — give it a pat.'}
    if now.hour >= 23 or now.hour < 6:
        return {'value': value, 'label': '困', 'label_en': 'Sleepy',
                'desc': '夜深了，它有点困，陪你读一会儿就该歇了。',
                'desc_en': "It's late and it's getting sleepy — a little "
                           'more reading, then rest.'}
    if value >= 75:
        return {'value': value, 'label': '开心', 'label_en': 'Happy',
                'desc': '心情很好，陪学劲头十足。',
                'desc_en': 'In great spirits and raring to study with you.'}
    if value >= 45:
        return {'value': value, 'label': '平静', 'label_en': 'Peaceful',
                'desc': '安安静静陪着你，状态不错。',
                'desc_en': 'Quietly keeping you company, doing well.'}
    return {'value': value, 'label': '想你', 'label_en': 'Missing you',
            'desc': '有点蔫蔫的，摸摸它或喂一顿就好啦。',
            'desc_en': 'A little droopy — a pat or a meal will fix it.'}


def _touch_mood(cur, user_id, gain, fed=False):
    """互动涨心情并记最近互动（喂食另记最近喂食）；列未迁时静默跳过。"""
    try:
        if fed:
            cur.execute(
                "UPDATE pet_state SET mood=LEAST(100,COALESCE(mood,60)+%s),"
                "last_interact_at=NOW(),last_fed_at=NOW() WHERE user_id=%s",
                (gain, user_id))
        else:
            cur.execute(
                "UPDATE pet_state SET mood=LEAST(100,COALESCE(mood,60)+%s),"
                "last_interact_at=NOW() WHERE user_id=%s", (gain, user_id))
    except Exception:
        pass


def intimacy_level_of(intimacy):
    level = 1
    for i, at in enumerate(INTIMACY_LEVELS):
        if intimacy >= at:
            level = i + 1
    return level


def _default_personality(cur, row):
    """种类默认性格提示词（官方目录/自定义 manifest）；无则 ''。"""
    info = PET_BY_SPECIES.get(row['species'])
    if info:
        name = row.get('pet_name') or info['default_name']
        return info['personality'].replace('{名字}', name)
    if str(row['species']).startswith('custom_'):
        try:
            import json as _json
            import custom_pets
            cur.execute(
                "SELECT manifest FROM custom_pets WHERE pet_id=%s "
                "AND status='listed'", (row['species'],))
            cp = cur.fetchone()
            if cp:
                return custom_pets.build_personality_prompt(
                    _json.loads(cp['manifest']), row.get('pet_name') or '')
        except Exception:
            return ''
    return ''


def effective_personality(cur, row):
    """生效性格：自定义文本 > 预设 > 种类默认。返回 (提示词, 默认提示词)。"""
    default = _default_personality(cur, row)
    name = row.get('pet_name') or ''
    custom = (row.get('personality_custom') or '').strip()
    preset = PRESET_BY_ID.get(row.get('personality_preset') or '')
    if custom:
        return custom.replace('{名字}', name or '小宠物'), default
    if preset:
        return preset['prompt'].replace('{名字}', name or '小宠物'), default
    return default, default


def pet_personality_prompt(cur, user_id):
    """已领养宠物的性格系统提示词（AI 对话注入，含用户改的性格与
    当前心情）；未领养/表不存在返回 ''。异常不拖垮 AI 主流程。"""
    cur.execute("SELECT * FROM pet_state WHERE user_id=%s", (user_id,))
    row = cur.fetchone()
    if not row or not row.get('species'):
        return ''
    prompt, _ = effective_personality(cur, row)
    if not prompt:
        return ''
    mood = mood_of(row)
    return ('【宠物性格】' + prompt +
            f"【宠物心情】它现在的心情是「{mood['label']}」"
            f"（{mood['desc']}）语气里自然带一点这个状态，别刻意表演。"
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


def _pet_names(state):
    try:
        m = json.loads(state.get('pet_names') or '{}')
        return m if isinstance(m, dict) else {}
    except Exception:
        return {}


def _current_pet_name(state):
    species = state.get('species') or ''
    names = _pet_names(state)
    if species and names.get(species):
        return names[species]
    return state.get('pet_name') or ''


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
    _touch_mood(cur, user_id, MOOD_GAIN.get(source, 8), fed=True)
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
        "SELECT source, amount, ref_key, "
        "CAST(created_at AS CHAR) AS created_at "
        "FROM pet_feed_log WHERE user_id=%s ORDER BY id DESC LIMIT 30",
        (user_id,))
    logs = [{'source': r['source'],
             'label': feed_log_label(r['source'], r.get('ref_key')),
             'label_en': feed_log_label_en(r['source'], r.get('ref_key')),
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
        # 已领养：只有已解锁（含当前这只）可选，其余花知屿币解锁，
        # 成长值不再解锁（2026-12-11 定案）。
        locked = bool(species) and c['species'] not in unlocked
        catalog.append({'species': c['species'],
                        'default_name': c['default_name'],
                        'default_name_en': c.get('default_name_en', ''),
                        'kind': c['kind'],
                        'kind_en': c.get('kind_en', ''),
                        'unlock_coins': c['unlock_coins'],
                        'locked': locked,
                        'current': c['species'] == species})
    # 已上架自定义宠物并入目录（规格 §5：不进初始免费池，未解锁
    # 一律 locked，含未领养时；详情数组 custom_pets 对齐 Flutter
    # CustomPetInfo.fromDetailJson）。表未建等异常不拖垮宠物主流程。
    custom_pets_list = []
    try:
        import custom_pets as _cp
        custom_pets_list = _cp.listed_public(cur, user_id)
    except Exception:
        custom_pets_list = []
    for c in custom_pets_list:
        catalog.append({
            'species': c['id'], 'default_name': c['default_name'],
            # 自定义宠物名/种类是作者内容，不译（*_en 空，前端回退原文）
            'default_name_en': '', 'kind': c['kind'], 'kind_en': '',
            'unlock_coins': int(c.get('final_price') or
                                c.get('suggested_price') or 0),
            # 作者自动解锁自己的已上架宠物（规格 §5，免费）
            'locked': c['id'] not in unlocked and not c['is_mine'],
            'current': c['id'] == species})
    cur.execute("SELECT points FROM users WHERE id=%s", (user_id,))
    row = cur.fetchone()
    coins = int(row['points'] or 0) if row else 0
    intimacy = int(state.get('intimacy') or 0)
    level = intimacy_level_of(intimacy)
    next_intimacy = (INTIMACY_LEVELS[level]
                     if level < len(INTIMACY_LEVELS) else None)
    info = PET_BY_SPECIES.get(species)
    mood = mood_of(state) if species else {
        'value': 60, 'label': '平静', 'label_en': 'Peaceful',
        'desc': '领养一只伙伴后，它的心情会在这里。',
        'desc_en': 'Adopt a companion and its mood will show up here.'}
    eff_prompt, default_prompt = ('', '')
    if species:
        try:
            eff_prompt, default_prompt = effective_personality(cur, state)
        except Exception:
            eff_prompt, default_prompt = '', ''
    cur_name = _current_pet_name(state)
    return {'growth': growth, 'stage': stage, 'next_stage_at': next_at,
            'outfit': state.get('outfit') or '',
            'adopted': bool(species), 'species': species,
            'name': (cur_name or
                     (info['default_name'] if info else '')),
            # 改过名的宠物名是用户内容不译；还是默认名才给英文
            'name_en': ((info.get('default_name_en', '') if info else '')
                        if not cur_name or
                        (info and cur_name ==
                         info['default_name']) else ''),
            'intimacy': intimacy, 'intimacy_level': level,
            'next_intimacy_at': next_intimacy,
            'catalog': catalog, 'custom_pets': custom_pets_list,
            'coins': coins,
            'checked_in_today': checked_today, 'logs': logs,
            'mood': mood,
            'personality': {
                'preset': state.get('personality_preset') or '',
                'custom': state.get('personality_custom') or '',
                'prompt': eff_prompt,
                'default_prompt': default_prompt,
                'presets': [{'id': x['id'], 'label': x['label'],
                             'label_en': x.get('label_en', ''),
                             'desc': x['desc'],
                             'desc_en': x.get('desc_en', ''),
                             'prompt': x['prompt'].replace(
                                 '{名字}',
                                 cur_name or '小宠物')}
                            for x in PERSONALITY_PRESETS],
            }}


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
            state = _ensure_state(cur, user['id'])
            if not (state.get('species') or ''):
                return jsonify({'error': '还没领养宠物，先选一只伙伴'}), 400
            fed = feed_pet(cur, user['id'], 'checkin',
                           FEED_AMOUNTS['checkin'], date.today().isoformat())
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'fed': fed, 'pet': data})


def _resolve_species(cur, species, user_id):
    """官方六只或已上架自定义（custom_ 前缀）统一成
    {default_name, unlock_coins, is_custom, is_mine}；未上架/
    不存在的 custom_ 与未知 species 一律 None（诚实拒绝）。"""
    info = PET_BY_SPECIES.get(species)
    if info:
        return {**info, 'is_custom': False, 'is_mine': False}
    if not str(species).startswith('custom_'):
        return None
    try:
        import custom_pets as _cp
        row = _cp.listed_row(cur, species)
    except Exception:
        return None
    if not row:
        return None
    return {'species': species, 'default_name': row['default_name'],
            'kind': row['kind'], 'unlock_coins': _cp.unlock_price(row),
            'is_custom': True, 'is_mine': row['author_id'] == user_id}


@bp.route('/api/pet/adopt', methods=['POST'])
@require_login
def pet_adopt(user=None):
    """领养/切换宠物：初始只能选一只（选哪只自由、免费）；已领养后
    换养须已解锁（花知屿币解锁过），锁定的 403 诚实拒绝并带价格。"""
    data = request.get_json(silent=True) or {}
    species = str(data.get('species') or '')
    name = str(data.get('name') or '').strip()[:12]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            info = _resolve_species(cur, species, user['id'])
            if not info:
                return jsonify({'error': '没有这种宠物'}), 400
            _ensure_state(cur, user['id'])
            # 锁行串行化：与解锁并发时整表覆盖 unlocked 会冲掉刚付费
            # 解锁的伙伴（六走）；解锁那边已锁 pet_state，口径对齐
            cur.execute("SELECT * FROM pet_state WHERE user_id=%s FOR UPDATE",
                        (user['id'],))
            state = cur.fetchone()
            cur_species = state.get('species') or ''
            unlocked = {x for x in (state.get('unlocked') or '').split(',')
                        if x}
            if cur_species:
                unlocked.add(cur_species)
            if info['is_mine']:
                unlocked.add(species)  # 作者自动解锁（规格 §5）
            if info['is_custom'] and not cur_species:
                # 规格 §5：自定义不进初始免费领养池
                return jsonify({
                    'error': '自定义宠物不能当第一只伙伴，'
                             '先免费领养一只官方伙伴，'
                             '之后再花知屿币解锁它',
                    'unlock_coins': info['unlock_coins']}), 403
            if cur_species and species not in unlocked:
                return jsonify({
                    'error': f"{info['default_name']}还没解锁，"
                             f"花 {info['unlock_coins']} 枚知屿币就能把它领回家",
                    'unlock_coins': info['unlock_coins']}), 403
            unlocked.add(species)
            # 每只伙伴自己的名字各自保留：换走前记下当前这只的，
            # 换回来恢复它的，不被新伙伴的默认名冲掉（四走实测）
            names = _pet_names(state)
            if cur_species:
                cur_name = _current_pet_name(state)
                if cur_name:
                    names[cur_species] = cur_name
            target_name = name or names.get(species) or info['default_name']
            names[species] = target_name
            cur.execute(
                "UPDATE pet_state SET species=%s, pet_name=%s, pet_names=%s, "
                "unlocked=%s WHERE user_id=%s",
                (species, target_name, json.dumps(names, ensure_ascii=False),
                 ','.join(sorted(unlocked)), user['id']))
            data_out = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data_out})


@bp.route('/api/pet/unlock', methods=['POST'])
@require_login
def pet_unlock(user=None):
    """花知屿币解锁一只伙伴：扣 users.points + 记 point_logs 流水
    （reason=pet_unlock:<species>）。已解锁幂等（charged=0 不重复
    扣费）；余额不足人话拒绝、不扣币。锁 pet_state 行串行化，
    防并发重复扣费。"""
    data = request.get_json(silent=True) or {}
    species = str(data.get('species') or '')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            info = _resolve_species(cur, species, user['id'])
            if not info:
                return jsonify({'error': '没有这种宠物'}), 400
            price = int(info['unlock_coins'])
            _ensure_state(cur, user['id'])
            cur.execute("SELECT * FROM pet_state WHERE user_id=%s FOR UPDATE",
                        (user['id'],))
            state = cur.fetchone()
            cur_species = state.get('species') or ''
            if not cur_species:
                return jsonify({
                    'error': '先免费领养一只伙伴，其余的再用知屿币解锁'}), 400
            unlocked = {x for x in (state.get('unlocked') or '').split(',')
                        if x}
            unlocked.add(cur_species)
            if info['is_mine'] and species not in unlocked:
                # 作者自解锁免费（规格 §5）：不扣币、不记扣费流水
                unlocked.add(species)
                cur.execute("UPDATE pet_state SET unlocked=%s "
                            "WHERE user_id=%s",
                            (','.join(sorted(unlocked)), user['id']))
                data_out = _shape(cur, user['id'])
                conn.commit()
                return jsonify({'success': True, 'charged': 0,
                                'pet': data_out})
            if species in unlocked:
                data_out = _shape(cur, user['id'])
                conn.commit()
                return jsonify({'success': True, 'charged': 0,
                                'pet': data_out})
            cur.execute("SELECT points FROM users WHERE id=%s FOR UPDATE",
                        (user['id'],))
            coins = int(cur.fetchone()['points'] or 0)
            if coins < price:
                conn.rollback()
                return jsonify({
                    'error': f"知屿币不够：解锁{info['default_name']}要 "
                             f"{price} 枚，你现在有 {coins} 枚，"
                             f"还差 {price - coins} 枚",
                    'unlock_coins': price, 'coins': coins}), 400
            cur.execute("UPDATE users SET points=points-%s WHERE id=%s",
                        (price, user['id']))
            cur.execute(
                "INSERT INTO point_logs (user_id, delta, reason) "
                "VALUES (%s, %s, %s)",
                (user['id'], -price, f'pet_unlock:{species}'))
            unlocked.add(species)
            cur.execute("UPDATE pet_state SET unlocked=%s WHERE user_id=%s",
                        (','.join(sorted(unlocked)), user['id']))
            data_out = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'charged': price, 'pet': data_out})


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
            _ensure_state(cur, user['id'])
            cur.execute("SELECT * FROM pet_state WHERE user_id=%s FOR UPDATE",
                        (user['id'],))
            state = cur.fetchone()
            if not (state.get('species') or ''):
                return jsonify({'error': '还没领养宠物'}), 400
            names = _pet_names(state)
            names[state.get('species') or ''] = name
            cur.execute(
                "UPDATE pet_state SET pet_name=%s, pet_names=%s WHERE user_id=%s",
                (name, json.dumps(names, ensure_ascii=False), user['id']))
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
    if not interact_kind_ok(kind):
        return jsonify({'error': '没有这种互动方式'}), 400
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
            # 心情每次互动都涨一点（亲密度防刷不挡心情），
            # focus/sleep 是展开菜单的专注陪伴/哄睡。
            _touch_mood(cur, user['id'],
                        MOOD_GAIN.get(kind, MOOD_GAIN['tap']))
            data_out = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'fed': fed, 'pet': data_out})


@bp.route('/api/pet/personality', methods=['POST'])
@require_login
def pet_personality(user=None):
    """设置性格：preset='' 跟随本性（恢复默认）、预设 id、或
    preset='custom' + custom 自定义提示词（≤500 字）。
    改完立刻注入 AI 对话（pet_personality_prompt 读同一份）。"""
    data = request.get_json(silent=True) or {}
    preset = str(data.get('preset') or '').strip()
    custom = str(data.get('custom') or '').strip()
    if preset and preset != 'custom' and preset not in PRESET_BY_ID:
        return jsonify({'error': '没有这个性格选项'}), 400
    if preset == 'custom':
        if not custom:
            return jsonify({'error': '自定义性格不能为空'}), 400
        if len(custom) > 500:
            return jsonify({'error': '性格描述太长了，500 字以内'}), 400
    else:
        custom = ''
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            state = _ensure_state(cur, user['id'])
            if not (state.get('species') or ''):
                return jsonify({'error': '还没领养宠物'}), 400
            cur.execute(
                "UPDATE pet_state SET personality_preset=%s,"
                "personality_custom=%s WHERE user_id=%s",
                (preset, custom, user['id']))
            data_out = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'pet': data_out})
