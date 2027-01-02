# -*- coding: utf-8 -*-
"""AI 账号侧接口：长期记忆 / 历史会话服务端存 / 存为真笔记。

与 ai_routes.py（聊天入口）分离，避免多人同时改同一文件。
鉴权照抄 ai_routes.py：@require_login，处理函数签名 (user=None)。
"""
import json
import re
import threading
from flask import Blueprint, request, jsonify

from db import get_conn
from resource_sync import sync_doc
from resource_write import use_resources_write, insert_resource
from resource_read import use_resources
from auth import require_login
from ai_memory import (get_user_memory, save_user_memory, list_items,
                       auto_extract_enabled, set_auto_extract, add_item,
                       confirm_item, reject_item, delete_item, update_item,
                       is_sensitive)
from utils import gen_public_id, make_slug, ensure_unique_slug, text_field

bp = Blueprint('ai_account', __name__)

MEMORY_DEFAULT = {'preferences': {}, 'style': '', 'progress': {}, 'facts': []}

# 同一用户的记忆增删改 / 存为笔记串行化（六走 C）：连点或双开页面时，
# 「先查重复再插入」两请求会双双通过、落两条一样的；存笔记同理。
_USER_LOCKS = {}
_USER_LOCKS_GUARD = threading.Lock()


def _user_lock(user_id):
    with _USER_LOCKS_GUARD:
        return _USER_LOCKS.setdefault(user_id, threading.Lock())


def _normalize_memory(data):
    """记忆 JSON 归一化：只保留约定字段，缺失补默认。"""
    if not isinstance(data, dict):
        return None
    out = dict(MEMORY_DEFAULT)
    for k in MEMORY_DEFAULT:
        if k in data:
            out[k] = data[k]
    # 额外字段也保留（向前兼容），不丢数据
    for k, v in data.items():
        if k not in out:
            out[k] = v
    return out


# ═══════════════ 长期记忆 ═══════════════

@bp.route('/api/ai/memory', methods=['GET'])
@require_login
def get_memory(user=None):
    conn = get_conn()
    try:
        memory = get_user_memory(conn, user['id'])
    finally:
        conn.close()
    return jsonify(_normalize_memory(memory))


@bp.route('/api/ai/memory', methods=['POST'])
@require_login
def post_memory(user=None):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '记忆需为 JSON 对象'}), 400
    # 兼容两种 body：直接是记忆 JSON，或包一层 {"memory": {...}}
    if isinstance(data.get('memory'), dict) and len(data) == 1:
        data = data['memory']
    memory = _normalize_memory(data)
    if memory is None:
        return jsonify({'error': '记忆需为 JSON 对象'}), 400
    conn = get_conn()
    try:
        if '_auto_extract' not in memory:
            memory['_auto_extract'] = auto_extract_enabled(conn, user['id'])
        save_user_memory(conn, user['id'], memory)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'ok': True, 'memory': memory})


# ═══════════════ 自动记忆条目（自动生效，查看/改/删） ═══════════════
# 2026-12-15 起自动抽取直接生效、不再待确认；pending 键保留兼容，
# 旧 pending 首次读取时自动去重转正。confirm/reject 保留兼容旧前端。

@bp.route('/api/ai/memory/items', methods=['GET'])
@require_login
def get_memory_items(user=None):
    conn = get_conn()
    try:
        data = list_items(conn, user['id'])
        data['auto_extract'] = auto_extract_enabled(conn, user['id'])
        conn.commit()  # list_items 会把旧 pending 去重转正，须落盘
    finally:
        conn.close()
    return jsonify(data)


@bp.route('/api/ai/memory/settings', methods=['PUT'])
@require_login
def put_memory_settings(user=None):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) or 'auto_extract' not in data:
        return jsonify({'error': '请说明要不要自动记住'}), 400
    if not isinstance(data['auto_extract'], bool):
        # 字符串 'false' 用 bool() 会变 True（关变开，假成功），只认真布尔
        return jsonify({'error': '请说明要不要自动记住'}), 400
    conn = get_conn()
    try:
        set_auto_extract(conn, user['id'], bool(data['auto_extract']))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'ok': True, 'auto_extract': bool(data['auto_extract'])})


@bp.route('/api/ai/memory/items', methods=['POST'])
@require_login
def post_memory_item(user=None):
    """手动加一条：直接已确认。敏感类拦下。"""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    content = str(data.get('content') or '').strip()
    if not content:
        return jsonify({'error': '请写下要记住的内容'}), 400
    if is_sensitive(content):
        return jsonify({'error': '这类敏感信息不能存进 AI 记忆'}), 400
    with _user_lock(user['id']):
        conn = get_conn()
        try:
            new_id = add_item(conn, user['id'], content, data.get('category') or 'fact',
                              data.get('key') or '', source='手动添加', status='confirmed')
            conn.commit()
        finally:
            conn.close()
    if not new_id:
        return jsonify({'error': '这条已经记过了'}), 400
    return jsonify({'ok': True, 'id': new_id})


@bp.route('/api/ai/memory/items/<int:item_id>/confirm', methods=['POST'])
@require_login
def confirm_memory_item(item_id, user=None):
    conn = get_conn()
    try:
        ok = confirm_item(conn, user['id'], item_id)
        conn.commit()
    finally:
        conn.close()
    if not ok:
        return jsonify({'error': '没找到这条记忆'}), 404
    return jsonify({'ok': True})


@bp.route('/api/ai/memory/items/<int:item_id>/reject', methods=['POST'])
@require_login
def reject_memory_item(item_id, user=None):
    conn = get_conn()
    try:
        ok = reject_item(conn, user['id'], item_id)
        conn.commit()
    finally:
        conn.close()
    if not ok:
        return jsonify({'error': '没找到这条记忆'}), 404
    return jsonify({'ok': True})


@bp.route('/api/ai/memory/items/<int:item_id>', methods=['PUT'])
@require_login
def put_memory_item(item_id, user=None):
    """改一条已生效记忆（记忆页查看/修改）。敏感类拦下。"""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    content = str(data.get('content') or '').strip()
    if not content:
        return jsonify({'error': '请写下要记住的内容'}), 400
    if is_sensitive(content):
        return jsonify({'error': '这类敏感信息不能存进 AI 记忆'}), 400
    with _user_lock(user['id']):
        conn = get_conn()
        try:
            ok = update_item(conn, user['id'], item_id, content,
                             data.get('category'))
            if ok == 'duplicate':
                conn.rollback()
                return jsonify({'error': '这条已经记过了，不用重复记'}), 400
            if not ok:
                # 内容没改时 UPDATE 影响 0 行，update_item 回 False；
                # 条目明明在却报「没找到」是假失败——查存在性区分。
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM ai_memory_items "
                                "WHERE id=%s AND user_id=%s",
                                (item_id, user['id']))
                    ok = cur.fetchone() is not None
            conn.commit()
        finally:
            conn.close()
    if not ok:
        return jsonify({'error': '没找到这条记忆'}), 404
    return jsonify({'ok': True})


@bp.route('/api/ai/memory/items/<int:item_id>', methods=['DELETE'])
@require_login
def delete_memory_item(item_id, user=None):
    conn = get_conn()
    try:
        ok = delete_item(conn, user['id'], item_id)
        conn.commit()
    finally:
        conn.close()
    if not ok:
        return jsonify({'error': '没找到这条记忆'}), 404
    return jsonify({'ok': True})


# ═══════════════ 历史会话 ═══════════════

def _clean_messages(messages):
    """校验并清洗消息列表；非法返回 None。"""
    if messages is None:
        return []
    if not isinstance(messages, list) or len(messages) > 500:
        return None
    cleaned = []
    for m in messages:
        if not isinstance(m, dict):
            return None
        role = m.get('role')
        if role not in ('user', 'assistant'):
            return None
        content = m.get('content')
        if not isinstance(content, str):
            return None
        reasoning = m.get('reasoning')
        if reasoning is not None and not isinstance(reasoning, str):
            return None
        cleaned.append({
            'role': role,
            'content': content[:200000],
            'reasoning': (reasoning or '')[:200000] or None,
            # 依据引用只挂 assistant 回答；用户消息带了也不收
            'citations': _clean_citations(m.get('citations'))
            if role == 'assistant' else [],
            # 草稿卡只挂 assistant 回答；用户消息带了也不收
            'draft': _clean_draft(m.get('draft'))
            if role == 'assistant' else None,
        })
    return cleaned


def _clean_draft(raw):
    """草稿卡形状清洗：只收 {title, content}，正文为空整卡丢弃。"""
    if not isinstance(raw, dict):
        return None
    content = raw.get('content')
    if not isinstance(content, str) or not content.strip():
        return None
    return {'title': str(raw.get('title') or '')[:255],
            'content': content[:200000]}


def _clean_citations(raw):
    """引用形状清洗（只收 assistant 消息的，调用方保证）：非法条目丢弃，
    最多 3 条。真伪/可见性不在这里判——保存与读取时 _validate_citations
    对着库核，客户端说什么都不算。"""
    if not isinstance(raw, list):
        return []
    out = []
    for e in raw:
        if not isinstance(e, dict):
            continue
        key = str(e.get('doc_key') or '').strip()[:64]
        if not key:
            continue
        out.append({
            'doc_key': key,
            'title': str(e.get('title') or '')[:255],
            'quote': str(e.get('quote') or '')[:300],
            'heading': str(e.get('heading') or '')[:255],
            'is_private': bool(e.get('is_private')),
        })
        if len(out) >= 3:
            break
    return out


def _norm_text(t):
    return re.sub(r'\s+', '', re.sub(r'[*_`>#|~-]+', '', str(t or '')))


def _validate_citations(cur, user_id, citations):
    """对着库核引用：原文须对本人可见（公开或自己的），别人私密/
    已删/转私密一律丢；篇名与 is_private 以库为准（不采信客户端）；
    摘句须真在原文里（去标记压空白后子串），伪造摘句整条丢；
    小节名不在原文里就清空。保存、读取两处都走这里。"""
    out = []
    for c in citations or []:
        key = c['doc_key']
        if use_resources():
            cur.execute(
                "SELECT r.title, d.content, d.public_id, r.visibility "
                "FROM resources r JOIN docs d ON d.id=r.id "
                "WHERE (d.public_id=%s OR CAST(r.id AS CHAR)=%s) "
                "AND (r.visibility='public' OR r.user_id=%s) "
                "AND r.deleted_at IS NULL LIMIT 1", (key, key, user_id))
        else:
            cur.execute(
                "SELECT title, content, public_id, visibility FROM docs "
                "WHERE (public_id=%s OR CAST(id AS CHAR)=%s) "
                "AND trashed_at IS NULL "
                "AND (visibility='public' OR user_id=%s) LIMIT 1",
                (key, key, user_id))
        row = cur.fetchone()
        if not row:
            continue
        quote = c['quote'].strip()
        body = _norm_text(row.get('content'))
        if not quote or _norm_text(quote.rstrip('…')) not in body:
            continue
        heading = c['heading'].strip()
        if heading and _norm_text(heading) not in body:
            heading = ''
        out.append({
            'doc_key': str(row.get('public_id') or key),
            'title': row.get('title') or '未命名笔记',
            'quote': quote,
            'heading': heading,
            'is_private': row.get('visibility') != 'public',
        })
    return out


def _default_title(messages):
    for m in (messages or []):
        if m.get('role') == 'user' and (m.get('content') or '').strip():
            return (m['content'].strip().replace('\n', ' '))[:30]
    return '新会话'


@bp.route('/api/ai/sessions', methods=['GET'])
@require_login
def list_sessions(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT s.id, s.title,
                CAST(s.updated_at AS CHAR) AS updated_at,
                (SELECT COUNT(*) FROM ai_session_messages m WHERE m.session_id=s.id) AS message_count
                FROM ai_sessions s WHERE s.user_id=%s
                ORDER BY s.updated_at DESC, s.id DESC""", (user['id'],))
            rows = cur.fetchall()
    finally:
        conn.close()
    return jsonify({'sessions': rows})


@bp.route('/api/ai/sessions/<int:session_id>', methods=['GET'])
@require_login
def get_session(session_id, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title FROM ai_sessions WHERE id=%s AND user_id=%s",
                        (session_id, user['id']))
            sess = cur.fetchone()
            if not sess:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("""SELECT role, content, reasoning, citations, draft,
                CAST(created_at AS CHAR) AS created_at
                FROM ai_session_messages WHERE session_id=%s ORDER BY id ASC""", (session_id,))
            messages = cur.fetchall()
            for m in messages:
                raw = m.pop('citations', None)
                cites = []
                if raw:
                    try:
                        cites = _clean_citations(json.loads(raw))
                    except Exception:
                        cites = []
                # 读取时再核可见性：原文转私密/删除后旧引用不复现、不漏
                m['citations'] = _validate_citations(cur, user['id'], cites) \
                    if cites else []
                raw_draft = m.pop('draft', None)
                m['draft'] = None
                if raw_draft:
                    try:
                        m['draft'] = _clean_draft(json.loads(raw_draft))
                    except Exception:
                        m['draft'] = None
    finally:
        conn.close()
    return jsonify({'id': sess['id'], 'title': sess['title'], 'messages': messages})


@bp.route('/api/ai/sessions', methods=['POST'])
@require_login
def create_session(user=None):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    messages = _clean_messages(data.get('messages'))
    if messages is None:
        return jsonify({'error': 'messages 非法'}), 400
    title = text_field(data, 'title').strip()
    if not title:
        title = _default_title(messages)
    title = title[:255]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO ai_sessions (user_id, title) VALUES (%s, %s)",
                        (user['id'], title))
            sid = cur.lastrowid
            for m in messages:
                cites = _validate_citations(cur, user['id'], m['citations'])
                cur.execute("INSERT INTO ai_session_messages (session_id, role, content, reasoning, citations, draft) VALUES (%s, %s, %s, %s, %s, %s)",
                            (sid, m['role'], m['content'], m['reasoning'],
                             json.dumps(cites, ensure_ascii=False) if cites else None,
                             json.dumps(m['draft'], ensure_ascii=False) if m.get('draft') else None))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'id': sid})


@bp.route('/api/ai/sessions/<int:session_id>', methods=['PUT'])
@require_login
def update_session(session_id, user=None):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    # 没带 messages = 只改标题（重命名没点开过的会话时本地是空数组，
    # 全量替换会把服务端消息冲掉）；带了才全量替换，空数组=清空对话。
    has_messages = 'messages' in data
    messages = _clean_messages(data.get('messages')) if has_messages else []
    if messages is None:
        return jsonify({'error': 'messages 非法'}), 400
    title = data.get('title')
    if title is not None:
        title = str(title).strip()[:255]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM ai_sessions WHERE id=%s AND user_id=%s",
                        (session_id, user['id']))
            if not cur.fetchone():
                return jsonify({'error': 'not_found'}), 404
            if has_messages:
                # 全量替换消息
                cur.execute("DELETE FROM ai_session_messages WHERE session_id=%s", (session_id,))
            for m in messages:
                cites = _validate_citations(cur, user['id'], m['citations'])
                cur.execute("INSERT INTO ai_session_messages (session_id, role, content, reasoning, citations, draft) VALUES (%s, %s, %s, %s, %s, %s)",
                            (session_id, m['role'], m['content'], m['reasoning'],
                             json.dumps(cites, ensure_ascii=False) if cites else None,
                             json.dumps(m['draft'], ensure_ascii=False) if m.get('draft') else None))
            if title:
                cur.execute("UPDATE ai_sessions SET title=%s, updated_at=NOW() WHERE id=%s",
                            (title, session_id))
            else:
                cur.execute("UPDATE ai_sessions SET updated_at=NOW() WHERE id=%s", (session_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'ok': True})


@bp.route('/api/ai/sessions/<int:session_id>', methods=['DELETE'])
@require_login
def delete_session(session_id, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM ai_sessions WHERE id=%s AND user_id=%s",
                        (session_id, user['id']))
            if not cur.fetchone():
                return jsonify({'error': 'not_found'}), 404
            cur.execute("DELETE FROM ai_session_messages WHERE session_id=%s", (session_id,))
            cur.execute("DELETE FROM ai_sessions WHERE id=%s", (session_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'ok': True})


# ═══════════════ 存为真笔记 ═══════════════

@bp.route('/api/ai/save-note', methods=['POST'])
@require_login
def save_note(user=None):
    """把 AI 回答存成 docs 表里真正的笔记（private）。
    复用 POST /api/docs 的建笔记逻辑：type='AI 笔记'、slug/public_id 生成、
    folder 归属校验；私密笔记不走公开审核。
    tags（可选）：AI 建议的标签名数组，沿用标签系统的口径落库
    （不存在自动建、去重、单个 ≤20 字、最多 10 个；非数组 400）。"""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    title = text_field(data, 'title').strip()
    content = data.get('content') or ''
    if not title:
        return jsonify({'error': '标题不能为空'}), 400
    if not isinstance(content, str):
        return jsonify({'error': 'content 非法'}), 400
    folder_id = None
    if data.get('folder_id') is not None:
        try:
            folder_id = int(data.get('folder_id'))
        except (TypeError, ValueError):
            return jsonify({'error': 'folder_id 非法'}), 400
    tag_names = []
    if data.get('tags') is not None:
        try:
            from routes.tags_routes import _get_or_create_tag, _normalize_names
        except ImportError:  # 顶层模块方式加载时
            from tags_routes import _get_or_create_tag, _normalize_names
        tag_names = _normalize_names(data.get('tags'))
        if tag_names is None:
            return jsonify({'error': 'tags 须为数组'}), 400
    with _user_lock(user['id']):
        return _save_note_locked(user, title, content, folder_id, tag_names)


def _save_note_locked(user, title, content, folder_id, tag_names):
    if tag_names:
        try:
            from routes.tags_routes import _get_or_create_tag
        except ImportError:
            from tags_routes import _get_or_create_tag
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 连点/响应丢失重试去重（六走 C）：2 分钟内同标题同正文同文件夹
            # 已存过就认回那篇，不再建第二篇（前端存为笔记按钮无忙碌守卫）。
            if use_resources_write():
                cur.execute(
                    "SELECT id, public_id FROM resources WHERE user_id=%s "
                    "AND type='AI 笔记' AND title=%s AND content=%s "
                    "AND folder_id <=> %s AND deleted_at IS NULL "
                    "AND created_at >= NOW() - INTERVAL 120 SECOND "
                    "ORDER BY id DESC LIMIT 1",
                    (user['id'], title[:255], content, folder_id))
            else:
                cur.execute(
                    "SELECT id, public_id FROM docs WHERE user_id=%s "
                    "AND type='AI 笔记' AND title=%s AND content=%s "
                    "AND folder_id <=> %s AND trashed_at IS NULL "
                    "AND created_at >= NOW() - INTERVAL 120 SECOND "
                    "ORDER BY id DESC LIMIT 1",
                    (user['id'], title[:255], content, folder_id))
            dup = cur.fetchone()
            if dup:
                for name in tag_names:
                    tag_id = _get_or_create_tag(cur, user['id'], name)
                    cur.execute(
                        "INSERT IGNORE INTO note_tags (note_id, tag_id) "
                        "VALUES (%s, %s)", (dup['id'], tag_id))
                conn.commit()
                return jsonify({'ok': True, 'id': dup['id'],
                                'public_id': dup.get('public_id'),
                                'title': title[:255],
                                'chars': len(content), 'truncated': False,
                                'task_id': None, 'duplicate': True})
            if folder_id is not None:
                cur.execute("SELECT id FROM folders WHERE id=%s AND user_id=%s",
                            (folder_id, user['id']))
                if not cur.fetchone():
                    return jsonify({'error': '目标文件夹不存在'}), 400
            slug_val = ensure_unique_slug(conn, make_slug(title), table='resources') if use_resources_write() else ensure_unique_slug(conn, make_slug(title))
            pid_val = gen_public_id()
            if use_resources_write():
                # audit_status 显式写 ''（台账拍板默认：新建口径收敛，不走 resources 列默认 'pass'）
                new_id = insert_resource(
                    cur, user_id=user['id'], type='AI 笔记', title=title[:255],
                    slug=slug_val, public_id=pid_val, content=content,
                    visibility='private', audit_status='', format='md',
                    folder_id=folder_id)
            else:
                cur.execute(
                    """INSERT INTO docs (type, title, slug, public_id, content, user_id,
                        visibility, format, folder_id)
                       VALUES ('AI 笔记', %s, %s, %s, %s, %s, 'private', 'md', %s)""",
                    (title[:255], slug_val, pid_val, content, user['id'], folder_id))
                new_id = cur.lastrowid
                sync_doc(cur, new_id)  # resources 双写（失败不阻断主写）
            for name in tag_names:
                tag_id = _get_or_create_tag(cur, user['id'], name)
                cur.execute(
                    "INSERT IGNORE INTO note_tags (note_id, tag_id) VALUES (%s, %s)",
                    (new_id, tag_id))
        conn.commit()
    finally:
        conn.close()
    # 聊天存为笔记也建导入任务（2026-12-31）：任务中心对账，
    # result 带字数/截断/标题；建任务失败不挡已存的笔记。
    task_id = None
    try:
        import import_tasks as _it
        task_id = _it.create_task(user['id'], 'AI 聊天',
                                  title=title[:255], mode='text')
        _it.finish_task(task_id, user['id'], {
            'id': new_id, 'title': title[:255], 'kind': 'text',
            'chars': len(content), 'truncated': False,
            'source': 'ai-chat'})
    except Exception as e:
        print('[ai-save-note] 建导入任务失败：', e, flush=True)
    return jsonify({'ok': True, 'id': new_id, 'public_id': pid_val,
                    'title': title[:255], 'chars': len(content),
                    'truncated': False, 'task_id': task_id})
