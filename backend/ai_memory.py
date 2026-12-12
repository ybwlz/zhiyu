# -*- coding: utf-8 -*-
"""AI 长期记忆：手动 JSON（旧）+ 自动抽取条目（新）。

旧形态：user_ai_memory 每用户一行 JSON {preferences, style, progress, facts}，
手动读写、聊天时注入，保留不动。
新形态：ai_memory_items 一条一行。聊天后自动抽取值得记的偏好/事实，
先落 pending（待确认）——不注入、不生效；用户在「AI 记忆」整页确认后
才 confirmed 并注入下次聊天，拒绝/删除后永不注入。总开关
auto_extract 存旧 JSON 的 _auto_extract 键（默认开），关了真不抽。
敏感类（密码/证件/银行卡/验证码/长数字串等）抽取与手动添加都拦下不存。
重复内容去重；同 key 不同内容标 conflict_with，确认新条时旧条 superseded。
"""
import json
import re
import threading

# 测试注入点：EXTRACTOR 为 callable(question, answer)->list[dict] 时用它，
# 否则走默认 LLM 抽取。RUN_INLINE=True 时同步抽取（测试），生产走后台线程，
# 不拖慢聊天回复。
EXTRACTOR = None
RUN_INLINE = False

CATEGORIES = ('preference', 'fact', 'progress', 'style')

_SENSITIVE_WORDS = ('密码', '口令', '身份证', '证件号', '银行卡', '信用卡',
                    '验证码', '密钥', '私钥', 'token', 'api key', 'apikey',
                    'secret', 'password', '社保', '护照号', '驾驶证')
_LONG_DIGITS = re.compile(r'\d[\d\s\-]{10,}\d')


def is_sensitive(text):
    t = str(text or '')
    low = t.lower()
    if any(w in low for w in _SENSITIVE_WORDS):
        return True
    # 12 位以上连续/带分隔数字串（证件/卡号/手机号拼接等）一律不存
    for m in _LONG_DIGITS.finditer(t):
        if len(re.sub(r'\D', '', m.group())) >= 12:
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


def list_items(conn, user_id):
    with conn.cursor() as cur:
        cur.execute(
            "SELECT * FROM ai_memory_items WHERE user_id=%s AND status IN ('pending','confirmed') "
            "ORDER BY id DESC", (user_id,))
        rows = cur.fetchall()
    return {'pending': [_shape(r) for r in rows if r['status'] == 'pending'],
            'confirmed': [_shape(r) for r in rows if r['status'] == 'confirmed']}


def confirmed_memory_text(conn, user_id):
    """已确认条目 → 聊天注入文本。待确认/拒绝/删除的一概不进。"""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT content FROM ai_memory_items WHERE user_id=%s AND status='confirmed' "
            "ORDER BY id DESC LIMIT 50", (user_id,))
        rows = cur.fetchall()
    return '\n'.join('- ' + r['content'] for r in rows)[:2000]


def _normalize(content):
    return re.sub(r'[\s，。；、,.!?！？]', '', str(content or '')).lower()


def add_item(conn, user_id, content, category='fact', key='', source='',
             status='pending'):
    """落一条记忆；敏感/重复返回 None。矛盾（同 key 已确认不同内容）标冲突。"""
    content = str(content or '').strip()[:200]
    if not content or is_sensitive(content):
        return None
    if category not in CATEGORIES:
        category = 'fact'
    key = str(key or '').strip()[:64]
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, content, mem_key, status FROM ai_memory_items "
            "WHERE user_id=%s AND status IN ('pending','confirmed','rejected')", (user_id,))
        existing = cur.fetchall()
        norm = _normalize(content)
        for r in existing:
            if _normalize(r['content']) == norm:
                return None  # 重复（含已拒绝过的）不堆垃圾、不反复打扰
        conflict_with = None
        if key:
            for r in existing:
                if r['status'] == 'confirmed' and (r.get('mem_key') or '') == key:
                    conflict_with = r['id']
                    break
        cur.execute(
            "INSERT INTO ai_memory_items (user_id, content, category, mem_key, status, source, conflict_with) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (user_id, content, category, key, status, str(source or '')[:300], conflict_with))
        new_id = cur.lastrowid
    return new_id


def confirm_item(conn, user_id, item_id):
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
    with conn.cursor() as cur:
        cur.execute("UPDATE ai_memory_items SET status='rejected' WHERE id=%s AND user_id=%s AND status='pending'",
                    (item_id, user_id))
        return cur.rowcount > 0


def delete_item(conn, user_id, item_id):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM ai_memory_items WHERE id=%s AND user_id=%s", (item_id, user_id))
        return cur.rowcount > 0


def _llm_extract(question, answer):
    """默认抽取器：小模型调用，只抽用户本人明确表达的偏好/事实/进度。
    失败/无密钥返回 []，绝不编造。"""
    try:
        import urllib.request
        from config import DEEPSEEK_API_KEY
        try:
            from config import DEEPSEEK_CHAT_URL, DEEPSEEK_VISION_MODEL
        except Exception:
            DEEPSEEK_CHAT_URL = 'https://api.deepseek.com/chat/completions'
            DEEPSEEK_VISION_MODEL = 'deepseek-chat'
        if not DEEPSEEK_API_KEY:
            return []
        prompt = (
            '从下面一轮对话里抽取值得长期记住的、用户本人明确表达的偏好/事实/学习进度。'
            '只抽用户说的，不抽助手说的；闲聊、一次性问题不抽；'
            '密码、证件、银行卡、验证码等敏感信息绝不抽。'
            '没有可记的就回 []。只回 JSON 数组，每项 '
            '{"content":"一句话","category":"preference|fact|progress|style","key":"英文小写主题词如 tone/exam，没有就空"}。\n'
            f'用户：{question[:500]}\n助手：{str(answer or "")[:500]}')
        payload = json.dumps({'model': DEEPSEEK_VISION_MODEL, 'stream': False,
                              'temperature': 0,
                              'messages': [{'role': 'user', 'content': prompt}]}).encode()
        req = urllib.request.Request(DEEPSEEK_CHAT_URL, data=payload, headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + DEEPSEEK_API_KEY})
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        text = data['choices'][0]['message']['content'].strip()
        text = re.sub(r'^```(?:json)?|```$', '', text, flags=re.M).strip()
        items = json.loads(text)
        return items if isinstance(items, list) else []
    except Exception:
        return []


def extract_and_store(conn, user_id, question, answer):
    """抽取一轮对话并落待确认条目。开关关了直接返回 []（真不抽，
    连抽取器都不调用）。"""
    if not auto_extract_enabled(conn, user_id):
        return []
    extractor = EXTRACTOR or _llm_extract
    try:
        candidates = extractor(question, answer) or []
    except Exception:
        return []
    created = []
    for c in candidates[:5]:
        if not isinstance(c, dict):
            continue
        new_id = add_item(conn, user_id, c.get('content'), c.get('category') or 'fact',
                          c.get('key') or '', source='聊天里说：' + str(question or '')[:120],
                          status='pending')
        if new_id:
            created.append(new_id)
    return created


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
