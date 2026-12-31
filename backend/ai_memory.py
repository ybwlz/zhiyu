# -*- coding: utf-8 -*-
"""AI 长期记忆：手动 JSON（旧）+ 自动抽取条目（新）。

旧形态：user_ai_memory 每用户一行 JSON {preferences, style, progress, facts}，
手动读写、聊天时注入，保留不动。
新形态：ai_memory_items 一条一行。2026-12-15 定案改成熟方案：聊天后
自动抽取真正长期有用的偏好/事实/目标，直接 confirmed 生效注入下次
聊天，不再逐条待确认——用户最多在「AI 记忆」页查看/修改/删除。
每轮最多抽 2 条、宁缺毋滥；一句话不拆多条、换说法不重复：抽取时把
已有记忆喂给模型判 add/update/skip，落库再用相似度启发式兜底去重
合并（相近更新旧条、冲突新替旧）。一次性任务/临时请求/寒暄/问答
内容本身不记。总开关 auto_extract 存旧 JSON 的 _auto_extract 键
（默认开），关了真不抽。敏感类（密码/证件/银行卡/精确住址/健康
隐私/验证码/长数字串等）抽取与手动添加都拦下不存。
旧 pending 数据：migrate_pending 一次性去重转正（部署后跑一遍，
list_items/confirmed_memory_text 首次读取也会自动兜底处理）。
confirm/reject 接口保留兼容，新数据不再产生 pending。
status 沿用 confirmed 表示已生效（前端既有口径，不改名）。
"""
import json
import re
import threading

# 测试注入点：EXTRACTOR 为 callable(question, answer[, existing])->list[dict]
# 时用它，否则走默认 LLM 抽取。existing 是已有记忆 [{id,content,key}]，
# 模型据此判 add/update/skip。RUN_INLINE=True 时同步抽取（测试），
# 生产走后台线程，不拖慢聊天回复。
EXTRACTOR = None
RUN_INLINE = False

CATEGORIES = ('preference', 'fact', 'progress', 'style')
MAX_PER_ROUND = 2

_SENSITIVE_WORDS = ('密码', '口令', '身份证', '证件号', '银行卡', '信用卡',
                    '验证码', '密钥', '私钥', 'token', 'api key', 'apikey',
                    'secret', 'password', '社保', '护照号', '驾驶证',
                    '家庭住址', '详细地址', '住址', '门牌号', '手机号',
                    '电话号码', '病历', '诊断结果', '诊断证明', '医保卡',
                    '公积金账号', '支付宝账号', '微信号是', 'qq号是')
_LONG_DIGITS = re.compile(r'\d[\d\s\-]{10,}\d')
_PHONE = re.compile(r'(?<!\d)1[3-9]\d{9}(?!\d)')
_EMAIL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')


def is_sensitive(text):
    t = str(text or '')
    low = t.lower()
    if any(w in low for w in _SENSITIVE_WORDS):
        return True
    # 12 位以上连续/带分隔数字串（证件/卡号/手机号拼接等）一律不存
    for m in _LONG_DIGITS.finditer(t):
        if len(re.sub(r'\D', '', m.group())) >= 12:
            return True
    if _PHONE.search(t) or _EMAIL.search(t):
        return True
    return False


def get_user_memory(conn, user_id):
    """取用户的长期记忆 JSON；无记录返回 {}。"""
    with conn.cursor() as cur:
        cur.execute("SELECT memory FROM user_ai_memory WHERE user_id=%s", (user_id,))
        row = cur.fetchone()
    if not row:
        return {}
    try:
        data = json.loads(row['memory'] or '{}')
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_user_memory(conn, user_id, memory_dict):
    """upsert 用户的长期记忆（整份 JSON 覆盖写）。"""
    if not isinstance(memory_dict, dict):
        raise ValueError('memory must be a dict')
    raw = json.dumps(memory_dict, ensure_ascii=False)
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO user_ai_memory (user_id, memory)
               VALUES (%s, %s)
               ON DUPLICATE KEY UPDATE memory=VALUES(memory)""",
            (user_id, raw))


def auto_extract_enabled(conn, user_id):
    return get_user_memory(conn, user_id).get('_auto_extract', True) is not False


def set_auto_extract(conn, user_id, enabled):
    mem = get_user_memory(conn, user_id)
    mem['_auto_extract'] = bool(enabled)
    save_user_memory(conn, user_id, mem)


def _shape(row):
    return {'id': row['id'], 'content': row['content'],
            'category': row['category'], 'key': row.get('mem_key') or '',
            'status': row['status'], 'source': row.get('source') or '',
            'conflict_with': row.get('conflict_with'),
            'created_at': str(row.get('created_at') or '')}


def _normalize(content):
    return re.sub(r'[\s，。；、,.!?！？]', '', str(content or '')).lower()


# 相似度：去填充词后的中文二字组 Dice 系数。填充词（用户希望/明确表示
# 这类抽取套话）先剥掉，不然同一意思换说法时套话把相似度稀释/虚高。
_FILLER = ('用户希望', '用户明确表示', '用户表示', '用户喜欢', '用户', '希望',
           '明确表示', '表示', '相关内容', '相关', '内容', '直接', '一个',
           '一下', '一点', '一些', '这个', '那个', '可以', '就是')


def _terms(content):
    t = _normalize(content)
    for w in _FILLER:
        t = t.replace(w, '')
    grams = {t[i:i + 2] for i in range(len(t) - 1)}
    grams |= set(re.findall(r'[a-z][a-z0-9_]{2,}', t))
    return grams


def similarity(a, b):
    """0-1：同一意思换说法（含一句话被拆出的重复条）应 ≥0.32。"""
    if _normalize(a) == _normalize(b):
        return 1.0
    ta, tb = _terms(a), _terms(b)
    if not ta or not tb:
        return 0.0
    return 2 * len(ta & tb) / (len(ta) + len(tb))


_SIMILAR = 0.32


def _fetch_items(cur, user_id, statuses):
    ph = ','.join(['%s'] * len(statuses))
    cur.execute(
        f"SELECT * FROM ai_memory_items WHERE user_id=%s AND status IN ({ph}) "
        "ORDER BY id ASC", (user_id, *statuses))
    return cur.fetchall()


def migrate_pending(conn, user_id=None):
    """旧 pending 一次性清理：去重合并后自动转 confirmed 生效。

    与已生效条目重复/相近的 pending 直接删（只留一条）；pending 彼此
    相近的只留最早一条转正、其余删；同 key 与已生效冲突的 pending
    转正并把旧条 superseded（新替旧）；敏感的直接删（不存）。
    user_id=None 处理全部用户。幂等：没有 pending 时全 0。
    返回 {pending_before, activated, deduped, sensitive_dropped}。"""
    stats = {'pending_before': 0, 'activated': 0, 'deduped': 0,
             'sensitive_dropped': 0}
    with conn.cursor() as cur:
        if user_id is None:
            cur.execute("SELECT DISTINCT user_id FROM ai_memory_items "
                        "WHERE status='pending'")
            user_ids = [r['user_id'] for r in cur.fetchall()]
        else:
            user_ids = [user_id]
        for uid in user_ids:
            confirmed = _fetch_items(cur, uid, ('confirmed',))
            pending = _fetch_items(cur, uid, ('pending',))
            stats['pending_before'] += len(pending)
            kept = list(confirmed)
            for row in pending:
                if is_sensitive(row['content']):
                    cur.execute("DELETE FROM ai_memory_items WHERE id=%s",
                                (row['id'],))
                    stats['sensitive_dropped'] += 1
                    continue
                dup = any(similarity(row['content'], k['content']) >= _SIMILAR
                          for k in kept)
                if dup:
                    cur.execute("DELETE FROM ai_memory_items WHERE id=%s",
                                (row['id'],))
                    stats['deduped'] += 1
                    continue
                # 同 key 冲突：新替旧
                if row.get('mem_key'):
                    for k in list(kept):
                        if (k.get('mem_key') or '') == row['mem_key'] \
                                and k['status'] == 'confirmed':
                            cur.execute(
                                "UPDATE ai_memory_items SET status='superseded' "
                                "WHERE id=%s", (k['id'],))
                            kept.remove(k)
                cur.execute(
                    "UPDATE ai_memory_items SET status='confirmed', "
                    "conflict_with=NULL WHERE id=%s", (row['id'],))
                row = dict(row, status='confirmed')
                kept.append(row)
                stats['activated'] += 1
    return stats


def list_items(conn, user_id):
    # 首次读取兜底：旧 pending 自动去重转正，用户不再看到待确认堆积。
    # 调用方负责 commit（GET 接口已补 commit）。
    migrate_pending(conn, user_id)
    with conn.cursor() as cur:
        rows = _fetch_items(cur, user_id, ('pending', 'confirmed'))
    rows = sorted(rows, key=lambda r: -r['id'])
    return {'pending': [_shape(r) for r in rows if r['status'] == 'pending'],
            'confirmed': [_shape(r) for r in rows if r['status'] == 'confirmed']}


def confirmed_memory_text(conn, user_id):
    """已生效条目 → 聊天注入文本。拒绝/删除/被替代的一概不进。"""
    migrate_pending(conn, user_id)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT content FROM ai_memory_items WHERE user_id=%s AND status='confirmed' "
            "ORDER BY id DESC LIMIT 50", (user_id,))
        rows = cur.fetchall()
    return '\n'.join('- ' + r['content'] for r in rows)[:2000]


def _update_row(cur, row_id, content, category, key, source):
    cur.execute(
        "UPDATE ai_memory_items SET content=%s, category=%s, "
        "mem_key=CASE WHEN %s<>'' THEN %s ELSE mem_key END, "
        "status='confirmed', source=%s, conflict_with=NULL WHERE id=%s",
        (content, category, key, key, str(source or '')[:300], row_id))


def add_item(conn, user_id, content, category='fact', key='', source='',
             status='confirmed', merge=False):
    """落一条记忆；敏感/精确重复返回 None。

    merge=True（自动抽取）：与已有相近条目合并更新旧条（不新增）、
    同 key 冲突新替旧、与已拒绝相近则跳过（用户说过不用记）；
    返回生效条目的 id。merge=False（手动添加）：精确重复返回 None，
    同 key 已生效不同内容时新条生效、旧条 superseded。"""
    content = str(content or '').strip()[:200]
    if not content or is_sensitive(content):
        return None
    if category not in CATEGORIES:
        category = 'fact'
    key = str(key or '').strip()[:64]
    with conn.cursor() as cur:
        existing = _fetch_items(cur, user_id,
                                ('pending', 'confirmed', 'rejected'))
        norm = _normalize(content)
        for r in existing:
            if _normalize(r['content']) == norm:
                if merge and r['status'] != 'rejected':
                    _update_row(cur, r['id'], content, category, key, source)
                    return r['id']
                return None  # 重复（含已拒绝过的）不堆垃圾
        if merge:
            for r in existing:
                if similarity(content, r['content']) >= _SIMILAR:
                    if r['status'] == 'rejected':
                        return None
                    # 合并表述：留更完整的一版，刷新来源/时间
                    merged = content if len(content) >= len(r['content']) \
                        else r['content']
                    _update_row(cur, r['id'], merged, category, key, source)
                    return r['id']
        if key:
            for r in existing:
                if r['status'] == 'confirmed' and (r.get('mem_key') or '') == key:
                    if merge:
                        # 冲突新替旧：直接改旧条内容生效
                        _update_row(cur, r['id'], content, category, key, source)
                        return r['id']
                    cur.execute(
                        "UPDATE ai_memory_items SET status='superseded' WHERE id=%s",
                        (r['id'],))
                    break
        cur.execute(
            "INSERT INTO ai_memory_items (user_id, content, category, mem_key, status, source) "
            "VALUES (%s,%s,%s,%s,%s,%s)",
            (user_id, content, category, key, status, str(source or '')[:300]))
        return cur.lastrowid


def update_item(conn, user_id, item_id, content, category=None):
    """用户在记忆页改一条：敏感拦下、只能改自己的；改成与另一条
    已生效记忆一模一样返回 'duplicate'（不堆重复条目）。"""
    content = str(content or '').strip()[:200]
    if not content or is_sensitive(content):
        return False
    with conn.cursor() as cur:
        cur.execute("SELECT category FROM ai_memory_items WHERE id=%s AND user_id=%s",
                    (item_id, user_id))
        row = cur.fetchone()
        if not row:
            return False
        norm = _normalize(content)
        for r in _fetch_items(cur, user_id, ('pending', 'confirmed')):
            if r['id'] != item_id and _normalize(r['content']) == norm:
                return 'duplicate'
        cat = category if category in CATEGORIES else row['category']
        cur.execute(
            "UPDATE ai_memory_items SET content=%s, category=%s, "
            "status='confirmed', conflict_with=NULL WHERE id=%s AND user_id=%s",
            (content, cat, item_id, user_id))
        return cur.rowcount > 0


def confirm_item(conn, user_id, item_id):
    """兼容旧接口：待确认条目转正（新数据不再产生 pending）。"""
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM ai_memory_items WHERE id=%s AND user_id=%s", (item_id, user_id))
        row = cur.fetchone()
        if not row:
            return False
        if row.get('conflict_with'):
            cur.execute("UPDATE ai_memory_items SET status='superseded' WHERE id=%s AND user_id=%s",
                        (row['conflict_with'], user_id))
        cur.execute("UPDATE ai_memory_items SET status='confirmed', conflict_with=NULL WHERE id=%s",
                    (item_id,))
    return True


def reject_item(conn, user_id, item_id):
    """兼容旧接口：拒绝待确认条目。已生效条目请走删除。"""
    with conn.cursor() as cur:
        cur.execute("UPDATE ai_memory_items SET status='rejected' WHERE id=%s AND user_id=%s AND status='pending'",
                    (item_id, user_id))
        return cur.rowcount > 0


def delete_item(conn, user_id, item_id):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM ai_memory_items WHERE id=%s AND user_id=%s", (item_id, user_id))
        return cur.rowcount > 0


_EXTRACT_PROMPT = (
    '你是记忆抽取器。从下面一轮对话里，只抽取值得长期记住的、用户本人'
    '明确表达的偏好/事实/目标（如回答风格、备考目标、长期习惯、正在学什么）。'
    '严格规则：'
    '1) 每轮最多 2 条，宁缺毋滥，没有就回 []；'
    '2) 一句话只抽一条，禁止把同一句话拆成多条，禁止把同一意思换说法重复；'
    '3) 一次性任务、临时请求不记（如整理/移动笔记、改文件夹名、这次帮我做某事）；'
    '4) 寒暄、问答内容本身、助手说的话不记；'
    '5) 密码、证件、银行卡、精确住址、健康隐私、验证码等敏感信息绝不抽；'
    '6) 下面列了用户已有的记忆：新信息与已有某条意思相同/相近就回 '
    '{"action":"skip"} 或 {"action":"update","target_id":该条id,...}（表述更完整/情况变了才 update），'
    '与已有冲突（偏好变了）回 update 指向旧条；真正新的才回 {"action":"add",...}。'
    '只回 JSON 数组，每项 {"action":"add|update|skip","target_id":数字或null,'
    '"content":"一句话","category":"preference|fact|progress|style",'
    '"key":"英文小写主题词如 tone/exam，没有就空"}。\n'
    '已有记忆：\n{existing}\n'
    '用户：{question}\n助手：{answer}')


def _llm_extract(question, answer, existing=(), user_id=None):
    """默认抽取器：小模型调用。失败/无密钥返回 []，绝不编造。
    凭据走 resolve_ai_credential：用户自带密钥开着就用他自己的
    账抽记忆，不再绕过自带密钥花平台额度（2026-12-31 遗留三）。"""
    try:
        import urllib.request
        from ai_user_settings import resolve_ai_credential
        try:
            from config import DEEPSEEK_CHAT_URL, DEEPSEEK_VISION_MODEL
        except Exception:
            DEEPSEEK_CHAT_URL = 'https://api.deepseek.com/chat/completions'
            DEEPSEEK_VISION_MODEL = 'deepseek-chat'
        api_key = resolve_ai_credential(user_id).get('api_key') or ''
        if not api_key:
            return []
        existing_txt = '\n'.join(
            f"[{e['id']}] {e['content']}" for e in existing) or '（无）'
        # 不能用 str.format：提示词里有 JSON 花括号（{"action":...}），
        # format 必抛 KeyError 被外层吞掉，抽取从来没真调过模型
        _vals = {'existing': existing_txt,
                 'question': str(question or '')[:500],
                 'answer': str(answer or '')[:500]}
        prompt = re.sub(r'\{(existing|question|answer)\}',
                        lambda m: _vals[m.group(1)], _EXTRACT_PROMPT)
        payload = json.dumps({'model': DEEPSEEK_VISION_MODEL, 'stream': False,
                              'temperature': 0,
                              'messages': [{'role': 'user', 'content': prompt}]}).encode()
        req = urllib.request.Request(DEEPSEEK_CHAT_URL, data=payload, headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + api_key})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        text = data['choices'][0]['message']['content'].strip()
        text = re.sub(r'^```(?:json)?|```$', '', text, flags=re.M).strip()
        items = json.loads(text)
        return items if isinstance(items, list) else []
    except Exception:
        return []


def extract_and_store(conn, user_id, question, answer):
    """抽取一轮对话并自动入库生效（不再待确认）。开关关了直接返回 []
    （真不抽，连抽取器都不调用）。每轮最多落 MAX_PER_ROUND 条。"""
    if not auto_extract_enabled(conn, user_id):
        return []
    migrate_pending(conn, user_id)
    with conn.cursor() as cur:
        existing = [{'id': r['id'], 'content': r['content'],
                     'key': r.get('mem_key') or ''}
                    for r in _fetch_items(cur, user_id, ('confirmed',))]
    extractor = EXTRACTOR or _llm_extract
    try:
        import inspect
        params = inspect.signature(extractor).parameters
        if 'user_id' in params:
            candidates = extractor(question, answer, existing,
                                   user_id=user_id) or []
        elif len(params) >= 3:
            candidates = extractor(question, answer, existing) or []
        else:
            candidates = extractor(question, answer) or []
    except Exception:
        return []
    source = '聊天里说：' + str(question or '')[:120]
    done = []
    for c in candidates:
        if len(done) >= MAX_PER_ROUND:
            break
        if not isinstance(c, dict):
            continue
        action = str(c.get('action') or 'add').lower()
        if action == 'skip':
            continue
        content = str(c.get('content') or '').strip()
        if not content or is_sensitive(content):
            continue
        category = c.get('category') or 'fact'
        if category not in CATEGORIES:
            category = 'fact'
        key = str(c.get('key') or '').strip()[:64]
        target_id = c.get('target_id')
        if action == 'update' and target_id:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM ai_memory_items WHERE id=%s AND user_id=%s "
                    "AND status='confirmed'", (target_id, user_id))
                if cur.fetchone():
                    _update_row(cur, int(target_id), content[:200],
                                category, key, source)
                    done.append(int(target_id))
                    continue
            # target 不存在/不是自己的：降级走 add 的去重合并
        new_id = add_item(conn, user_id, content, category, key,
                          source=source, status='confirmed', merge=True)
        if new_id and new_id not in done:
            done.append(new_id)
    return done


def schedule_extraction(user_id, question, answer):
    """聊天收尾调用：后台线程抽取，不拖慢回复；失败静默。"""
    def _run():
        try:
            from db import get_conn
            conn = get_conn()
            try:
                extract_and_store(conn, user_id, question, answer)
                conn.commit()
            finally:
                conn.close()
        except Exception:
            pass
    if RUN_INLINE:
        _run()
    else:
        threading.Thread(target=_run, daemon=True).start()
