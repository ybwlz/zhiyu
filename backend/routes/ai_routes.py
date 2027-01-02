# -*- coding: utf-8 -*-
"""AI 助手：检索问答 / 流式对话 / 编辑建议 / 日志"""
from flask import Blueprint, request, jsonify, Response
import base64
import os
import re
import json
import secrets
import time
import ipaddress
import socket
import urllib.parse
import urllib.request
import urllib.error
import threading
from datetime import date, datetime

from config import DEEPSEEK_API_KEY, DEEPSEEK_RESPONSES_URL, DEEPSEEK_RESPONSES_MODEL, FREE_AI_QUOTA
try:
    from config import DEEPSEEK_CHAT_URL, DEEPSEEK_VISION_MODEL
except ImportError:  # 旧版 config（生产）没有这两个常量时用公开默认值
    DEEPSEEK_CHAT_URL = 'https://api.deepseek.com/chat/completions'
    DEEPSEEK_VISION_MODEL = 'deepseek-chat'
from db import get_conn
from utils import text_field
from resource_read import use_resources
from resource_sync import sync_doc, sync_docs
from resource_write import use_resources_write
from recycle_bin import trash_doc
from auth import require_login
from ai_user_settings import resolve_ai_credential

bp = Blueprint('ai', __name__)


def _ai_cred(user):
    """本用户 AI 调用凭据：自带密钥开着走自己账（不限额度），否则平台密钥。
    解析失败回落平台口径，绝不因设置读取问题挡住对话。"""
    try:
        cred = resolve_ai_credential(user['id'] if user else None)
        if not cred.get('api_key') and DEEPSEEK_API_KEY:
            cred = {**cred, 'api_key': DEEPSEEK_API_KEY}
        return cred
    except Exception:
        return {'api_key': DEEPSEEK_API_KEY, 'model_id': DEEPSEEK_RESPONSES_MODEL,
                'web_search': True, 'byok': False, 'unlimited': False}


def _tools_for(cred):
    """联网开关关掉（或模型不支持联网）时，工具表里摘掉 web_search。"""
    if cred.get('web_search'):
        return AI_TOOLS_RESPONSES
    return [t for t in AI_TOOLS_RESPONSES if t.get('type') != 'web_search']

# ── AI 升级：全文检索 / 视觉 / skills / 长期记忆 ──
MAX_IMAGE_CHARS = 8 * 1024 * 1024  # 图片 dataURL 上限（与手写 OCR 一致，约 6MB 图）
MAX_NOTE_IMAGES = 3                # 单次最多识别的图片数
FILE_CTX_MAX = 20000             # AI 读文件：喂给模型的解析文本上限（约 2 万字）
_FT_ENSURED = False
_FT_COLS = "title, content, extracted_md, type"  # 与 ft_docs_body 索引列完全一致，MATCH 必须与之对应

def ensure_fulltext_indexes():
    """懒创建 docs + resources 全文索引（首次 AI 检索时执行一次，之后不再执行）。
    索引与生产保持同名同列：ft_docs_title/ft_resources_title（标题单列）、
    ft_docs_body/ft_resources_body（标题/正文/提取文本/分类复合列）。
    写重定向 A1（片 4）后 resources 的 MATCH 也要有索引：先建索引再切查询，
    两张表各自补建、互不短路，索引缺失时 MATCH 抛错→上层回落 LIKE，无索引真空。
    MySQL 用 WITH PARSER ngram（中文分词）；本地 MariaDB 没有 ngram 解析器，建 ngram 失败时退回普通 FULLTEXT，
    再失败（已存在等）直接跳过——每个 CREATE 各自包 try/except，互不影响（P2-24 迁移写法）。"""
    global _FT_ENSURED
    if _FT_ENSURED:
        return
    _FT_ENSURED = True
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for _table, _name, _cols in (('docs', 'ft_docs_title', 'title'),
                                         ('docs', 'ft_docs_body', 'title, content, extracted_md, type'),
                                         ('resources', 'ft_resources_title', 'title'),
                                         ('resources', 'ft_resources_body', 'title, content, extracted_md, type')):
                try:
                    cur.execute(f"CREATE FULLTEXT INDEX {_name} ON {_table}({_cols}) WITH PARSER ngram")
                except Exception:
                    try:
                        cur.execute(f"CREATE FULLTEXT INDEX {_name} ON {_table}({_cols})")
                    except Exception:
                        pass
        conn.commit()
    except Exception:
        pass
    finally:
        conn.close()

def _fulltext_search_rows(cur, uid, query_text, limit=8):
    """MATCH 全文检索（可见范围）。成功返回行列表（含 score）；无索引/语法不支持/无命中返回 None，调用方回退 LIKE。"""
    q = (query_text or '').strip()
    if not q:
        return None
    try:
        if use_resources():
            # 全文 MATCH（resources 切读：resources JOIN docs 过渡形态；
            # MATCH 已切 r.*——A1 正文落点在 resources，走 ft_resources_body
            # 索引（ensure_fulltext_indexes 先行补建）；行集/可见性/排序以
            # resources 为准，返回列仍取 d.*（去 JOIN 归停双写切片））
            cur.execute(
                "SELECT d.id, d.title, d.type, d.content, d.public_id, d.folder_id, r.user_id, r.visibility, "
                "MATCH(r.title, r.content, r.extracted_md, r.type) AGAINST (%s IN NATURAL LANGUAGE MODE) AS score FROM resources r JOIN docs d ON d.id=r.id "
                "WHERE (r.visibility='public' OR r.user_id=%s) AND r.deleted_at IS NULL "
                "AND MATCH(r.title, r.content, r.extracted_md, r.type) AGAINST (%s IN NATURAL LANGUAGE MODE) "
                "ORDER BY score DESC, r.updated_at DESC LIMIT %s",
                (q, uid, q, limit))
        else:
            cur.execute(
                "SELECT id, title, type, content, public_id, folder_id, user_id, visibility, "
                f"MATCH({_FT_COLS}) AGAINST (%s IN NATURAL LANGUAGE MODE) AS score FROM docs "
                "WHERE (visibility='public' OR user_id=%s) AND trashed_at IS NULL "
                f"AND MATCH({_FT_COLS}) AGAINST (%s IN NATURAL LANGUAGE MODE) "
                "ORDER BY score DESC, updated_at DESC LIMIT %s",
                (q, uid, q, limit))
        rows = cur.fetchall()
        return rows or None
    except Exception:
        return None

def _like_search_rows(cur, uid, words, limit=8):
    """LIKE 兜底：标题/正文任一关键词命中即算（全文索引缺失或无命中时用）。
    长词额外拆成二字滑动窗口（如「行列式是什」→ 行列/列式/式是/是什），
    否则整词 LIKE 在 MariaDB 普通全文索引缺失时几乎命中不了中文问句。"""
    terms = []
    for w in words or []:
        w = (w or '').strip()
        if not w:
            continue
        terms.append(w)
        if len(w) >= 3:
            terms += [w[i:i + 2] for i in range(len(w) - 1)]
    seen = set()
    terms = [t for t in terms if not (t in seen or seen.add(t))][:16]
    # LIKE 兜底（resources 切读：resources JOIN docs 过渡形态；行集/可见性/排序以 resources 为准，
    # LIKE 条件仍走 d.title/d.content，join 下须加 d. 限定防二义性）
    res = use_resources()
    if res:
        base = "SELECT d.id, d.title, d.type, d.content, d.public_id, d.folder_id, r.user_id, r.visibility FROM resources r JOIN docs d ON d.id=r.id WHERE (r.visibility='public' OR r.user_id=%s) AND r.deleted_at IS NULL"
    else:
        base = "SELECT id, title, type, content, public_id, folder_id, user_id, visibility FROM docs WHERE (visibility='public' OR user_id=%s) AND trashed_at IS NULL"
    params = [uid]
    if terms:
        conds = []
        for w in terms:
            conds.append("(d.title LIKE %s OR d.content LIKE %s)" if res else "(title LIKE %s OR content LIKE %s)")
            params += [f'%{w}%', f'%{w}%']
        base += " AND (" + " OR ".join(conds) + ")"
    base += " ORDER BY r.updated_at DESC LIMIT %s" if res else " ORDER BY updated_at DESC LIMIT %s"
    params.append(limit)
    cur.execute(base, params)
    return cur.fetchall()

def _describe_image(data_url, instruction=None, user_id=None):
    """视觉模型直收图：deepseek-chat（Chat Completions + image_url），与手写 OCR 同一路调用（已实测可收图）。
    返回图片的文字描述；未配 key / 图片非法 / 调用失败返回 ''，不抛异常。
    凭据走 _ai_cred：用户自带密钥开着就用他自己的账看图，不再
    绕过自带密钥偷偷花平台额度（2026-12-31 学习遗留三）。"""
    api_key = _ai_cred({'id': user_id} if user_id else None)['api_key']
    if not api_key:
        return ''
    if not isinstance(data_url, str) or not data_url.startswith('data:image/') or len(data_url) > MAX_IMAGE_CHARS:
        return ''
    prompt = instruction or '请详细描述这张图片的内容，包括图中全部文字、公式、图表和结构。只描述图片本身，不要编造。'
    payload = json.dumps({
        'model': DEEPSEEK_VISION_MODEL,
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': prompt},
            {'type': 'image_url', 'image_url': {'url': data_url}},
        ]}],
        'max_tokens': 1000,
        'temperature': 0,
    }).encode('utf-8')
    req = urllib.request.Request(DEEPSEEK_CHAT_URL, data=payload, headers={
        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + api_key})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        return (data['choices'][0]['message']['content'] or '').strip()
    except Exception:
        return ''

def _public_http_url(url):
    """远程图片地址只许公网：解析出的每个 IP 都须是公网地址，
    本机/内网/链路本地/保留地址一律拦（防 SSRF 打内网与云元数据）。"""
    try:
        u = urllib.parse.urlparse(url)
        if u.scheme not in ('http', 'https') or not u.hostname:
            return False
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == 'https' else 80),
                                   proto=socket.IPPROTO_TCP)
        if not infos:
            return False
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                return False
        return True
    except Exception:
        return False


class _PublicRedirectHandler(urllib.request.HTTPRedirectHandler):
    """重定向目标同样过公网校验，不许 302 跳进内网。"""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _public_http_url(newurl):
            raise urllib.error.URLError('redirect to non-public address')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_IMAGE_MIMES = {'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
                'gif': 'image/gif', 'webp': 'image/webp', 'bmp': 'image/bmp'}


def _image_to_data_url(src):
    """笔记里的图片地址转 dataURL：data: 直接用；http(s) 只下载公网图；
    本地只读 uploads 目录内的图片文件。失败返回 None。
    笔记正文是用户可控输入：相对路径不做限制就能读服务器任意文件
    （config.py/.env）外发给视觉模型，必须收口。"""
    if not src:
        return None
    src = str(src).strip()
    if src.startswith('data:image/'):
        return src if len(src) <= MAX_IMAGE_CHARS else None
    try:
        if src.startswith(('http://', 'https://')):
            if not _public_http_url(src):
                return None
            opener = urllib.request.build_opener(_PublicRedirectHandler)
            req = urllib.request.Request(src, headers={'User-Agent': 'zhiyu-ai/1.0'})
            with opener.open(req, timeout=15) as resp:
                ctype = (resp.headers.get('Content-Type') or '')
                if 'image' not in ctype:
                    return None
                raw = resp.read(6 * 1024 * 1024 + 1)
            if len(raw) > 6 * 1024 * 1024:
                return None
            mime = ctype.split(';')[0].strip() or 'image/png'
            if not mime.startswith('image/'):
                return None
            return f"data:{mime};base64," + base64.b64encode(raw).decode()
        path = urllib.parse.unquote(
            src.split('?', 1)[0].split('#', 1)[0]).lstrip('/')
        backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        uploads_dir = os.path.realpath(os.path.join(backend_dir, 'uploads'))
        # 只认 uploads/ 下的图片（封面/附件/正文图都落在这里）；
        # 裸文件名也只在 uploads 里找，不拼后端目录
        rel = path[len('uploads/'):] if path.startswith('uploads/') else os.path.basename(path)
        cand = os.path.realpath(os.path.join(uploads_dir, rel))
        if os.path.commonpath([cand, uploads_dir]) != uploads_dir:
            return None
        ext = os.path.splitext(cand)[1].lower().lstrip('.')
        mime = _IMAGE_MIMES.get(ext)
        if not mime:
            return None
        if os.path.isfile(cand) and os.path.getsize(cand) <= 6 * 1024 * 1024:
            with open(cand, 'rb') as f:
                return f"data:{mime};base64," + base64.b64encode(f.read()).decode()
    except Exception:
        return None
    return None


def _note_image_sources(row):
    """一篇笔记关联的图片地址：cover + attachment + 正文 Markdown 图片，去重，最多 MAX_NOTE_IMAGES 张。"""
    srcs = []
    for v in ((row or {}).get('cover'), (row or {}).get('attachment')):
        if v and v not in srcs:
            srcs.append(v)
    for m in re.finditer(r'!\[[^\]]*\]\(([^)\s]+)', str((row or {}).get('content') or '')):
        u = m.group(1).strip()
        if u and u not in srcs:
            srcs.append(u)
    return srcs[:MAX_NOTE_IMAGES]

def _describe_note_images(row, user_id=None):
    """把笔记里图片走视觉模型后的描述拼成上下文段落（无图返回 ''）。"""
    parts = []
    for i, src in enumerate(_note_image_sources(row), 1):
        data_url = _image_to_data_url(src)
        if not data_url:
            continue
        desc = _describe_image(data_url, user_id=user_id)
        if desc:
            parts.append(f"第{i}张图片（{src}）：{desc}")
    if not parts:
        return ''
    return "【该笔记所含图片（视觉模型识别结果）】\n" + "\n".join(parts)

# ── 笔记临时编号映射（AI 摘要铁律配套）：模型可见的只是临时编号 N1/N2…，
# 真实数字 id / public_id 绝不出现在模型可见的文本里；服务端用本映射把编号
# 还原成真实 id 再查库，工具内部用 id 查文档的链路不变。
_NOTE_REFS = {}      # {(user_id, ref): {'id': int, 'public_id': str}}
_NOTE_REF_SEQ = {}   # {user_id: int}，同一用户编号单调递增，永不复用，避免跨次串号


def _register_note_refs(user_id, rows):
    """为一次工具调用返回的笔记登记临时编号（N1、N2…），返回与 rows 对齐的编号列表。"""
    if len([k for k in _NOTE_REFS if k[0] == user_id]) > 200:
        for k in [k for k in _NOTE_REFS if k[0] == user_id]:
            del _NOTE_REFS[k]
        _NOTE_REF_SEQ[user_id] = 0
    seq = _NOTE_REF_SEQ.get(user_id, 0)
    refs = []
    for r in rows:
        seq += 1
        ref = f'N{seq}'
        _NOTE_REFS[(user_id, ref)] = {'id': r['id'], 'public_id': r.get('public_id') or ''}
        refs.append(ref)
    _NOTE_REF_SEQ[user_id] = seq
    return refs


def _lookup_note_ref(user_id, ref):
    """临时编号 → {'id': int, 'public_id': str}，无则 None。只接受 N+数字格式，裸数字永不当编号。"""
    if not ref:
        return None
    m = re.match(r'^N(\d+)$', str(ref).strip())
    if not m:
        return None
    return _NOTE_REFS.get((user_id, f'N{int(m.group(1))}'))


def _resolve_note_id_arg(user, args):
    """工具参数里的笔记定位 → 真实数字 id：note_ref 经服务端映射优先，其次 note_id。拿不到返回 0。"""
    ref = _lookup_note_ref(user['id'], args.get('note_ref')) if args.get('note_ref') else None
    if ref:
        return int(ref['id'])
    try:
        return int(args.get('note_id') or 0)
    except (TypeError, ValueError):
        return 0


def _resolve_note_row(user, args):
    """按 note_ref（服务端编号映射）/ note_id / public_id 取一篇可见笔记（id/title/content/attachment/cover/folder_id/type/user_id）。找不到返回 None。"""
    ref = _lookup_note_ref(user['id'], args.get('note_ref')) if args.get('note_ref') else None
    if args.get('note_ref') and not ref:
        return None
    nid = ref['id'] if ref else args.get('note_id')
    pid = ref['public_id'] if ref else str(args.get('public_id') or args.get('id') or '')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            r = None
            if nid:
                try:
                    # 工具取笔记行（resources 切读：resources JOIN docs 过渡形态；
                    # 可见性以 resources 为准，content/attachment 等遗留列仍取 docs）
                    if use_resources():
                        cur.execute("SELECT d.id, r.title, d.content, d.public_id, d.type, d.folder_id, d.attachment, d.cover, d.user_id, r.visibility FROM resources r JOIN docs d ON d.id=r.id WHERE d.id=%s AND (r.visibility='public' OR r.user_id=%s) AND r.deleted_at IS NULL", (int(nid), user['id']))
                    else:
                        cur.execute("SELECT id, title, content, public_id, type, folder_id, attachment, cover, user_id, visibility FROM docs WHERE id=%s AND trashed_at IS NULL AND (visibility='public' OR user_id=%s)", (int(nid), user['id']))
                    r = cur.fetchone()
                except (TypeError, ValueError):
                    pass
            if not r and pid:
                # 按 public_id 取（resources 切读：public_id 仍按 docs 匹配，可见性以 resources 为准）
                if use_resources():
                    cur.execute("SELECT d.id, r.title, d.content, d.public_id, d.type, d.folder_id, d.attachment, d.cover, d.user_id, r.visibility FROM resources r JOIN docs d ON d.id=r.id WHERE d.public_id=%s AND (r.visibility='public' OR r.user_id=%s) AND r.deleted_at IS NULL", (pid, user['id']))
                else:
                    cur.execute("SELECT id, title, content, public_id, type, folder_id, attachment, cover, user_id, visibility FROM docs WHERE public_id=%s AND trashed_at IS NULL AND (visibility='public' OR user_id=%s)", (pid, user['id']))
                r = cur.fetchone()
    finally:
        conn.close()
    return r

def _call_deepseek_text(system, user_msg, temperature=0.5, timeout=120, web_search=False, user_id=None):
    """skills 用的纯文本模型调用（Responses API 非流式，与 ai_edit_suggest 同一路）。
    返回 (text, err)；无 key 或调用失败时 text=''。timeout 可调：跟进消息这类短调用用 30 秒。"""
    cred = _ai_cred({'id': user_id} if user_id else None)
    if not cred['api_key']:
        return '', 'AI 服务未配置'
    payload = {
        'model': cred['model_id'],
        'instructions': system,
        'input': [{'role': 'user', 'content': user_msg}],
        'temperature': temperature,
        'reasoning': {'effort': 'none'},
        'stream': False,
    }
    if web_search and cred['web_search']:
        # 服务端联网搜索（与 ai_chat 同一能力）：搜索结果自动注入模型上下文
        payload['tools'] = [{'type': 'web_search'}]
    req = urllib.request.Request(
        DEEPSEEK_RESPONSES_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + cred['api_key']},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            result = json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return '', f'AI 服务错误: {e.code}'
    except Exception as e:
        return '', f'AI 服务异常: {str(e)[:100]}'
    text = ''
    for item in result.get('output') or []:
        if item.get('type') == 'message':
            for c in item.get('content') or []:
                if c.get('type') == 'output_text':
                    text += c.get('text') or ''
    text = re.sub(r'\\+([a-zA-Z])', r'\\\1', text.strip())
    return text, ''


def _generate_tool_follow_up(tool, summary, result, user_id=None):
    """确认执行成功后的跟进消息：一次非流式模型调用（短超时 30 秒）生成 1-2 句中文，
    只说结果（搞定了、多少篇、去哪了、还剩多少）。模型调用失败（没 key / 超时 / 报错）
    时回退成现成文本，绝不让确认请求因此失败。"""
    text, err = _call_deepseek_text(
        '你是「知屿」知识库的 AI 助手。用户刚确认了一个操作，操作已经执行完毕。'
        '请用 1-2 句中文告诉用户结果：只说结果（搞定了、多少篇、去哪了、还剩多少），'
        '不要客套、不要重复执行细节、不要输出多余内容。',
        f'工具：{tool}\n操作：{summary}\n执行结果：{result}',
        temperature=0.3, timeout=30, user_id=user_id)
    if text:
        return text.strip()
    core = (result or '').strip()
    if core.startswith('已'):
        core = core[1:]
    return '已完成：' + core if core else '已完成。'

def _format_user_memory(mem):
    """长期记忆 dict → 系统提示段落。key 不固定时通用渲染：偏好/风格/学习进度优先，其余键值原样列出；总长截断 2000 字。"""
    if not isinstance(mem, dict) or not mem:
        return ''
    order = ['preferences', '偏好', 'style', '风格', 'progress', '学习进度', 'learning_progress',
             'facts', '事实', 'goals', '目标', 'interests', '兴趣']
    lines = []
    def _val(v):
        if isinstance(v, dict):
            return '；'.join(f"{k}：{_val(x)}" for k, x in v.items() if _val(x))
        if isinstance(v, list):
            return '、'.join(str(x) for x in v if str(x).strip())
        return str(v or '').strip()
    for k in order:
        if k in mem and _val(mem[k]):
            lines.append(f"{k}：{_val(mem[k])}")
    for k, v in mem.items():
        if k not in order and not k.startswith('_') and _val(v):
            lines.append(f"{k}：{_val(v)}")
    return '\n'.join(lines).strip()[:2000]

def _collect_image_data_urls(values):
    out = []
    for v in values or []:
        if isinstance(v, str) and v.startswith('data:image/') and len(v) <= MAX_IMAGE_CHARS:
            out.append(v)
    return out

def _parse_chat_request():
    """解析 /api/ai/chat 请求体：JSON（image / images 字段传 base64 dataURL）或 multipart（image 文件字段 / file 文件字段）。
    返回 (data, images, chat_file)：data 为请求字段 dict，images 为 dataURL 列表（最多 MAX_NOTE_IMAGES 张），
    chat_file 为 {'name': 文件名, 'data': 字节} 或 None（AI 读文件，对账第 25 步切片 4）。"""
    if request.content_type and 'multipart/form-data' in request.content_type:
        data = {k: request.form.get(k) for k in request.form}
        if data.get('history'):
            try:
                data['history'] = json.loads(data['history'])
            except Exception:
                data['history'] = []
        if isinstance(data.get('stream'), str):
            data['stream'] = data['stream'] in ('1', 'true', 'True')
        images = []
        for key in ('image', 'images'):
            for f in request.files.getlist(key):
                try:
                    raw = f.read(6 * 1024 * 1024 + 1)
                except Exception:
                    continue
                if not raw or len(raw) > 6 * 1024 * 1024:
                    continue
                mime = (f.mimetype or '').strip() or 'image/png'
                if 'image' not in mime:
                    mime = 'image/png'
                images.append(f"data:{mime};base64," + base64.b64encode(raw).decode())
        images += _collect_image_data_urls([data.get('image')] + (data.get('images') if isinstance(data.get('images'), list) else []))
        # multipart 里图片 dataURL 也可能以多个同名字段发（App 带文件同发图片时）：
        # getlist 全取，去重后补进 images（data.get 只取第一个，会漏）。
        for _u in request.form.getlist('image') + request.form.getlist('images'):
            if _u not in images:
                images += _collect_image_data_urls([_u])
        # AI 读文件：单个 file 字段（docx/pptx/xlsx/pdf/md/txt/html，≤20MB 校验在解析时做）
        chat_file = None
        f = request.files.get('file')
        if f is not None and (f.filename or '').strip():
            try:
                raw = f.read(20 * 1024 * 1024 + 1)
            except Exception:
                raw = b''
            chat_file = {'name': f.filename.strip(), 'data': raw}
        return data, images[:MAX_NOTE_IMAGES], chat_file
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    vals = ([data['image']] if isinstance(data.get('image'), str) else []) + (data.get('images') if isinstance(data.get('images'), list) else [])
    return data, _collect_image_data_urls(vals)[:MAX_NOTE_IMAGES], None

def ai_search_context(user, question, limit=8, max_chars=4000):
    """从可见笔记中检索相关片段：优先 ngram 全文 MATCH(title, content, extracted_md, type)，无索引/无命中回退 LIKE。"""
    ensure_fulltext_indexes()
    words = re.findall(r'[\u4e00-\u9fa5]{2,6}|[A-Za-z]{3,}', question)
    words = [w for w in words if w][:8]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            uid = user['id'] if user else None
            rows = _fulltext_search_rows(cur, uid, ' '.join(words), limit) if words else None
            if rows is None:
                rows = _like_search_rows(cur, uid, words, limit)
    finally:
        conn.close()
    ctx = []
    for r in rows:
        snippet = re.sub(r'\s+', ' ', r['content'] or '')[:max_chars]
        ctx.append({"id": r['id'], "title": r['title'], "type": r['type'], "snippet": snippet,
                    "content": r['content'] or '', "public_id": r.get('public_id') or '',
                    "user_id": r.get('user_id'), "visibility": r.get('visibility') or 'private'})
    return ctx

# ── AI 工具调用（MCP 式）：让 AI 能直接读写用户的笔记 ──
AI_TOOLS = [
    {'type': 'function', 'function': {
        'name': 'read_note',
        'description': '读取一篇笔记的完整 Markdown 源码。修改笔记前若上下文里的内容不完整，可调用它获取全文。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1；优先用它）'},
            'note_id': {'type': 'integer', 'description': '笔记数字 ID（仅阅览室/编辑器里系统提示给出的当前笔记 ID 才用，不要自己编）'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'save_draft',
        'description': '把修改后的笔记内容保存为编辑草稿（不直接写入正式笔记）。用户会在编辑器的草稿里看到并确认后再保存。默认修改笔记时用它，让用户先确认。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1）'},
            'note_id': {'type': 'integer', 'description': '笔记 ID'},
            'content': {'type': 'string', 'description': '修改后的完整笔记内容（Markdown 源码）'},
        }, 'required': ['content']},
    }},
    {'type': 'function', 'function': {
        'name': 'write_note',
        'description': '把修改后的完整内容写入正式笔记（自动备份旧版本，可回滚）。注意：本工具现在与 save_draft 行为一致——写入草稿而非直接覆盖正式笔记，用户会在编辑器看到红绿 diff 并确认后再保存。任何修改笔记场景（包括用户说「直接改」）都默认用它存草稿，让用户确认。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1）'},
            'note_id': {'type': 'integer', 'description': '笔记 ID'},
            'content': {'type': 'string', 'description': '修改后的完整笔记内容（Markdown 源码）'},
        }, 'required': ['content']},
    }},
    {'type': 'function', 'function': {
        'name': 'delete_note',
        'description': '删除一篇笔记（进回收站保留 30 天可恢复，关联数据不动）。用户当前这条消息明确要求删除某篇笔记（「删掉这篇笔记」「删除《标题》」「把这篇删了」）或确认删除时才能调用；用户没明确说删哪篇时，先问清楚删哪篇并提醒删除后进回收站，再调用。只能删用户自己的笔记。定位用 note_ref（search_note / list_notes 返回的【N1】这类临时编号，优先用它）。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1；优先用它）'},
            'note_id': {'type': 'integer', 'description': '笔记数字 ID（仅阅览室/编辑器里系统提示给出的当前笔记 ID 才用，不要自己编）'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'search_note',
        'description': '全文检索站内笔记（标题+正文都搜，不只标题），返回匹配的笔记列表（只有标题、分类和临时编号，如【N1】，不含任何 ID）。用户要求「打开/跳转到某篇笔记」但你不知道它的编号时，先调用它搜索得到编号，再调用 navigate 跳 /notes/编号；只有标题关键词时也可以用它。',
        'parameters': {'type': 'object', 'properties': {'keyword': {'type': 'string', 'description': '搜索关键词，如「行列式」「数据结构大纲」（命中标题或正文都算）'}}, 'required': ['keyword']},
    }},
    {'type': 'function', 'function': {
        'name': 'list_notes',
        'description': '按文件夹列出用户自己的笔记标题，支持分页遍历指定范围。仅当用户明确要求「列出/看看某文件夹里的笔记标题」时调用；问总数、盘点、「我有什么笔记」时一律调 library_stats 只给摘要，绝不要调它全量遍历。返回只有标题、分类、文件夹和临时编号（如【N1】），不含任何 ID；要读/改某篇时用编号传 note_ref。folder_id 或 folder_name 二选一，不传则列全部笔记；page/size 分页，遍历整个文件夹时逐页调。',
        'parameters': {'type': 'object', 'properties': {
            'folder_id': {'type': 'integer', 'description': '文件夹数字 ID'},
            'folder_name': {'type': 'string', 'description': '文件夹名，如「408」'},
            'page': {'type': 'integer', 'description': '页码，从 1 开始，默认 1'},
            'size': {'type': 'integer', 'description': '每页条数，默认 20，最大 50'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'create_folder',
        'description': '新建一个文件夹（顶层）。用户说「建个文件夹 / 新建一个 XX 文件夹」时调用。文件夹名从用户的话里取；同名文件夹已存在时直接复用，不报错。',
        'parameters': {'type': 'object', 'properties': {
            'name': {'type': 'string', 'description': '文件夹名，如「智能小车」'},
            'parent_id': {'type': 'integer', 'description': '父文件夹 ID（可选，不传为顶层）'},
        }, 'required': ['name']},
    }},
    {'type': 'function', 'function': {
        'name': 'move_notes_to_folder',
        'description': '把一批笔记移进指定文件夹（批量结构变更）。用户说「把 XX 都收进一个文件夹 / 把关于 XX 的笔记移到 XX 文件夹」时调用。先用 search_note / organize_by_topic / list_notes 找到相关笔记再调它；也可以直接传 keyword（按关键词检索）或 category（按分类，如「智能小车」）让服务端自己找。目标文件夹用 folder_id 或 folder_name；folder_name 指定的文件夹不存在时会自动新建。调用后会先弹确认框让用户确认（显示篇数和文件夹名），用户确认后才真正移动；不要在回答里编造已移动。',
        'parameters': {'type': 'object', 'properties': {
            'folder_id': {'type': 'integer', 'description': '目标文件夹数字 ID（folder_id 与 folder_name 二选一）'},
            'folder_name': {'type': 'string', 'description': '目标文件夹名，如「智能小车」（不存在时自动新建）'},
            'note_ids': {'type': 'array', 'items': {'type': 'integer'}, 'description': '要移动的笔记数字 ID 列表'},
            'note_refs': {'type': 'array', 'items': {'type': 'string'}, 'description': '要移动的笔记临时编号列表，如 ["N1","N2"]（search_note / list_notes 返回的编号）'},
            'keyword': {'type': 'string', 'description': '按关键词检索要移动的笔记（标题/正文命中，如「智能小车」）'},
            'category': {'type': 'string', 'description': '按分类筛选要移动的笔记（笔记的 type 字段，如「智能小车」）'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'library_stats',
        'description': '用户笔记库统计：笔记总数、公开/私密数、近 7 天新增数、按文件夹统计、按分类统计。用户问「我写了多少笔记了 / 我的笔记有多少 / 各分类多少篇」时必须调用它拿真实数字再回答，禁止凭印象编数字。',
        'parameters': {'type': 'object', 'properties': {}},
    }},
    {'type': 'function', 'function': {
        'name': 'count_notes',
        'description': '快速统计用户写了多少篇笔记（总数、公开/私密、近 7 天新增）。library_stats 的简版；只问总数时用它。',
        'parameters': {'type': 'object', 'properties': {}},
    }},
    {'type': 'function', 'function': {
        'name': 'summarize_note',
        'description': '对指定笔记做摘要：提炼要点条列返回。用户说「总结/概括这篇笔记」时调用；只给标题时先 search_note 找到编号再调（note_ref 传编号）。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1；优先用它）'},
            'note_id': {'type': 'integer', 'description': '笔记数字 ID'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
            'focus': {'type': 'string', 'description': '重点关注的方面（可选）'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'outline_note',
        'description': '给指定笔记提纲：按逻辑结构输出层级提纲。用户说「提纲/列个大纲/梳理结构」时调用；只给标题时先 search_note 找到编号再调（note_ref 传编号）。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1；优先用它）'},
            'note_id': {'type': 'integer', 'description': '笔记数字 ID'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'quiz_note',
        'description': '（旧）按指定笔记内容出一段文本练习题，不进题库。用户要出题时优先用 generate_questions（出草稿卡片、确认后进题库）；只有用户明确只要在对话里看几道题、不要进题库时才用它。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1；优先用它）'},
            'note_id': {'type': 'integer', 'description': '笔记数字 ID'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
            'count': {'type': 'integer', 'description': '出题数量，默认 5，最多 10'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'generate_questions',
        'description': '出题进题库：生成题目草稿并以卡片展示给用户过目，用户点「收进题库」确认后才入库（不确认不入库，不要说已入库）。用户说「给我出几道题/出 5 道 XX 的题/按这篇笔记出题/考考我/联网搜资料出题」时调用。来源三选一：指定笔记（note_ref/note_id/public_id，只给标题时先 search_note 找编号）、指定主题凭知识出（topic）、联网搜资料出（topic + use_web=true，用户明确说联网/搜资料/查最新时才开）。',
        'parameters': {'type': 'object', 'properties': {
            'topic': {'type': 'string', 'description': '出题主题，如「408 数据结构」「三角函数诱导公式」（按主题/联网出题时必填）'},
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1；按笔记出题时传）'},
            'note_id': {'type': 'integer', 'description': '笔记数字 ID（仅系统提示给出的当前笔记 ID 才用，不要自己编）'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
            'count': {'type': 'integer', 'description': '出题数量，默认 5，最多 10'},
            'qtypes': {'type': 'array', 'items': {'type': 'string'}, 'description': '题型数组，只能从 single（单选）/multiple（多选）/blank（填空）/judge（判断）/essay（简答）/discussion（论述）/calculation（计算）/proof（证明）/material（材料分析）/translation（翻译）/outline（作文提纲）里选；用户没指定就不传'},
            'use_web': {'type': 'boolean', 'description': '是否先联网搜索资料再出题。用户明确要求联网/搜资料/按最新资料时传 true，其余不传'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'find_duplicates',
        'description': '找重复/矛盾：找出与指定笔记标题/内容相近的笔记，报告标题重叠词与正文命中关键词；是否重复、是否矛盾由你结合正文判断。用户说「有没有重复的笔记 / 这篇和哪篇重复 / 检查矛盾」时调用；没有指定笔记时传 keyword 按关键词找相近笔记。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1；优先用它）'},
            'note_id': {'type': 'integer', 'description': '笔记数字 ID'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
            'keyword': {'type': 'string', 'description': '关键词（没有指定笔记时用它找相近笔记）'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'organize_by_topic',
        'description': '按主题整理：按主题检索相关笔记，按文件夹/分类分组列出。用户说「把关于 XX 的笔记整理一下 / XX 主题都有哪些笔记」时调用。',
        'parameters': {'type': 'object', 'properties': {
            'topic': {'type': 'string', 'description': '主题，如「三角函数」'},
        }, 'required': ['topic']},
    }},
    {'type': 'function', 'function': {
        'name': 'draft_note',
        'description': '写草稿：按主题/要求生成一篇 Markdown 笔记草稿。有 note_id 或 note_ref 时把草稿存进该笔记的编辑草稿（走 save_draft 同一机制，用户到编辑器确认后才生效，不直接改正式笔记）；都没有时只返回草稿正文，由你展示给用户确认，不要直接建笔记。',
        'parameters': {'type': 'object', 'properties': {
            'note_ref': {'type': 'string', 'description': '笔记编号（search_note / list_notes 返回的【N1】这类临时编号，如 N1）'},
            'note_id': {'type': 'integer', 'description': '要写入草稿的笔记数字 ID（可选；有则存草稿，无则只生成正文）'},
            'public_id': {'type': 'string', 'description': '笔记 public_id（没有数字 ID 时用它）'},
            'topic': {'type': 'string', 'description': '草稿主题，如「三角函数诱导公式」'},
            'title': {'type': 'string', 'description': '草稿标题（可选）'},
            'instructions': {'type': 'string', 'description': '对草稿的具体要求（可选）'},
            'content': {'type': 'string', 'description': '已写好的草稿正文（可选；传了就直接存草稿，不再调用模型生成）'},
        }},
    }},
    {'type': 'function', 'function': {
        'name': 'navigate',
        'description': '跳转到站内页面。可用路径：/（首页）、/notes（笔记广场）、/docs（阅览室）、/notes/{编号}（打开某篇笔记，编号由 search_note 返回，如 /notes/N1，不要自己编）、/edit/{编号}（编辑某篇笔记，同样用编号，如 /edit/N1）、/edit（新建笔记）、/admin（书房）、/friends（好友）、/mall（知屿币商城）、/messages（消息）、/changelog（更新日志）、/guide（使用引导）、/user/{public_id}（个人主页，不编 id）。用户要求「帮我跳转到某页 / 打开某笔记 / 去 XX」时调用；若用户只给了笔记标题而你不知道编号，先调用 search_note 按标题搜索得到编号后再跳转。注意：用户只是让你「参考/读取某篇笔记」时，用 read_note 后台读取即可，不要 navigate 跳转；只有用户明确说「打开/跳转/去」才 navigate。',
        'parameters': {'type': 'object', 'properties': {'to': {'type': 'string', 'description': '站内路径，如 /notes/N1'}}, 'required': ['to']},
    }},
    {'type': 'function', 'function': {
        'name': 'propose_note_draft',
        'description': '把一篇新笔记草稿以卡片形式展示给用户确认（用户点「接受并保存」才真正落库，你不要声称已保存）。只有用户明确要你把内容存成/整理成/写成一篇笔记时才调用；用户只是在提问、闲聊、问功能、问某篇笔记写了什么时，绝对不要调用——直接回答。拿不准要不要存时，先直接回答并问一句要不要存，不要先出卡。content 传完整 Markdown 正文（不要寒暄客套），title 传标题（不要用「AI笔记」），tags/folder 可选。调用后不要在回答里重复正文，一句话收尾即可。',
        'parameters': {'type': 'object', 'properties': {
            'title': {'type': 'string', 'description': '笔记标题'},
            'content': {'type': 'string', 'description': '完整 Markdown 正文'},
            'tags': {'type': 'array', 'items': {'type': 'string'}, 'description': '建议标签（最多 3 个，可选）'},
            'folder': {'type': 'string', 'description': '建议归入的文件夹名（用户已有文件夹里最贴切的一个，可选）'},
        }, 'required': ['title', 'content']},
    }},
    {'type': 'function', 'function': {
        'name': 'send_message',
        'description': '给站内用户发送私信。用户要求「帮我给 XX 发私信 / 发消息给 XX」时调用。to 传对方的用户 ID、用户名或昵称，content 传消息内容。发送前会先弹确认框让用户确认收件人与内容，确认后才真发，不要声称已发送。',
        'parameters': {'type': 'object', 'properties': {
            'to': {'type': 'string', 'description': '对方用户 ID / 用户名 / 昵称'},
            'content': {'type': 'string', 'description': '消息内容'},
        }, 'required': ['to', 'content']},
    }},
    {'type': 'function', 'function': {
        'name': 'propose_study_plan',
        'description': '为一个学习目标制定计划方案：按目标在用户自己的笔记库里找相关笔记，算出小节数和每天量，返回方案（标题、目标类型、目标数量、截止日期、关联笔记、每天量）。用户说「帮我制定一个学习计划 / 给 XX 目标做个计划 / 帮我规划一下 XX」时调用。只提方案、不建计划：不要自己编造已建好，方案要由用户在计划页确认后才建。目标里没有明确日期时不要编一个截止日期，返回空让用户自己选。',
        'parameters': {'type': 'object', 'properties': {
            'goal': {'type': 'string', 'description': '学习目标，如「英语六级」「学 Python」「期末复习」'},
            'deadline': {'type': 'string', 'description': '截止日期（可选，YYYY-MM-DD；用户明确说了日期时传，没说就别传）'},
        }, 'required': ['goal']},
    }},
]

# Responses API 版工具：function 展平成扁平格式（name/description/parameters 顶层）+ 服务端联网搜索 web_search。
# web_search 由服务端执行：搜索结果自动注入模型上下文，无需客户端处理 web_search_call。
AI_TOOLS_RESPONSES = [
    {'type': 'function', 'name': t['function']['name'], 'description': t['function']['description'],
     'parameters': t['function'].get('parameters', {})}
    for t in AI_TOOLS
] + [{'type': 'web_search'}]

def to_public_path(to, user):
    """把 AI 生成的 /notes/{id}、/docs/{slug}、/user/{id} 等路径转成 public_id 形式（对外 URL 不暴露明文 id/slug）。
    也处理工具返回的临时编号（/notes/N1、/edit/N1）：经服务端编号映射还原成真实 id/public_id。"""
    m = re.match(r'^/(notes|docs|user|edit)/([^/?#]+)', to or '')
    if not m:
        return to or '/'
    seg = m.group(2)
    ref = _lookup_note_ref(user['id'], seg) if user else None
    if ref:
        if m.group(1) == 'edit':
            return '/edit/' + str(ref['id'])
        return '/' + m.group(1) + '/' + (ref['public_id'] or str(ref['id']))
    if m.group(1) == 'edit':
        return to or '/'
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if m.group(1) == 'user':
                cur.execute(
                    "SELECT public_id FROM users WHERE public_id=%s OR CAST(id AS CHAR)=%s OR username=%s LIMIT 1",
                    (seg, seg, seg))
            else:
                # 跳转 public_id 解析（resources 切读：resources JOIN docs 过渡形态；
                # public_id/slug 仍按 docs 匹配，可见性以 resources 为准）
                if use_resources():
                    cur.execute(
                        "SELECT d.public_id FROM resources r JOIN docs d ON d.id=r.id "
                        "WHERE (d.public_id=%s OR d.slug=%s OR CAST(r.id AS CHAR)=%s) AND (r.visibility='public' OR r.user_id=%s) AND r.deleted_at IS NULL LIMIT 1",
                        (seg, seg, seg, user['id']))
                else:
                    cur.execute(
                        "SELECT public_id FROM docs "
                        "WHERE (public_id=%s OR slug=%s OR CAST(id AS CHAR)=%s) AND trashed_at IS NULL AND (visibility='public' OR user_id=%s) LIMIT 1",
                        (seg, seg, seg, user['id']))
            r = cur.fetchone()
    finally:
        conn.close()
    if r and r.get('public_id'):
        return '/' + m.group(1) + '/' + r['public_id']
    return to or '/'

# ── 真 agent 循环（2026-12-29，yao 定）：意图判断交给模型自己，
# 不许规则/正则/长度触发分类。harness 只守安全底线：破坏性工具
# 挂起等用户确认（见 _DESTRUCTIVE_AI_TOOLS）、参数与归属校验、
# 轮次封顶与重复调用拦截。系统提示只给原则，不给词表。
AGENT_PRINCIPLE = (
    "【怎么决定回答还是动手】你自己判断，不用等任何规则：用户在提问（问知识、问为什么、"
    "问某篇笔记写了什么、问功能、闲聊）就直接回答——需要笔记原文时先用 search_note / read_note "
    "查到原文再答内容本身，不要拿草稿卡代替回答。只有用户明确要你把内容存成、整理成或写成"
    "一篇笔记时，才调用 propose_note_draft 出草稿卡等他确认；拿不准要不要存时，先直接回答，"
    "末尾问一句要不要存成笔记，不要先出卡。工具调不调、调哪个、调几次都由你根据对话决定；"
    "工具返回错误时读懂错误、换个办法或如实说明，不要原样重试同一个调用。"
)
# 永远不许作为新建笔记标题的无意义名字（模型传了也当作没传，从内容里重新取）
_BAD_NEW_NOTE_TITLES = {'AI笔记', 'AI 笔记', 'AI笔记草稿', '新笔记', '无标题', '未命名', '新建笔记'}


def _is_duplicate_tool_call(seen, name, args):
    """同一轮里同工具同参数重复调用拦截：返回 True 表示重复（调用方把
    「已调过、用上次结果」作为工具结果回喂模型自愈），否则登记并返回 False。"""
    try:
        key = name + '|' + json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
    except Exception:
        key = name + '|' + str(args)
    if key in seen:
        return True
    seen.add(key)
    return False


# ── 草稿卡暂存（进程内存，与 question_drafts 同一套路）：模型调
# propose_note_draft 后把草稿暂存，SSE/非流式响应以 note_draft 事件
# 发给前端出卡；用户点「接受并保存」才走 saveAiNote 落库。发完即清。
# 暂存按请求线程隔离（六走 C）：此前按 user_id 全局存，两个会话并行时
# 后一个工具调用会把前一个会话的草稿卡 pop 走（串话）；流式中断在
# pop 前断开，残留草稿还会串进下一问。工具在请求线程内同步执行，
# stash/pop 同线程，线程本地正好一请求一份；聊天开始再清一次残留。
_DRAFT_LOCAL = threading.local()


def _stash_note_draft(user_id, payload):
    _DRAFT_LOCAL.note_draft = payload


def _pop_note_draft(user_id):
    payload = getattr(_DRAFT_LOCAL, 'note_draft', None)
    _DRAFT_LOCAL.note_draft = None
    return payload


def _clear_draft_stash():
    _DRAFT_LOCAL.note_draft = None
    _DRAFT_LOCAL.question_drafts = None


def _resolve_new_note_title(args, source_title=''):
    """新建笔记标题兜底：模型传的明确标题 > 内容里的 # 标题 > 来源笔记标题 > 内容首句 > '新笔记'。
    永远不产出 'AI笔记'：模型传了 'AI笔记'/空标题都当作没传。"""
    title = str(args.get('title') or '').strip()
    if title and title not in _BAD_NEW_NOTE_TITLES:
        return title
    content = str(args.get('content') or '')
    for line in content.splitlines():
        s = line.strip()
        if s.startswith('#'):
            t = s.lstrip('#').strip()
            if t and t not in _BAD_NEW_NOTE_TITLES:
                return t[:60]
    st = str(source_title or '').strip()
    if st and st not in _BAD_NEW_NOTE_TITLES:
        return st[:60]
    for line in content.splitlines():
        s = line.strip()
        if not s or s.startswith('```'):
            continue
        s = re.sub(r'^(#{1,6}\s*|\d+[.、]\s*|[-*•]\s+|>+\s*)', '', s)
        s = s.strip('*`_ ').strip()
        if s and s not in _BAD_NEW_NOTE_TITLES:
            return s[:30]
    return '新笔记'

# ── 破坏性工具真挂起确认（2026-12-02）：delete_note / write_note / save_draft 被模型调用时
# 不立即执行，先写 ai_tool_confirmations 表挂起、给前端发 confirm_required 事件、结束本轮 SSE；
# 用户在客户端点确认后调 POST /api/ai/tool-confirm 才真正执行。gunicorn 多 worker 跑，
# 挂起记录必须落库（内存 dict 会让确认请求落到另一个 worker 上找不到记录）。
_DESTRUCTIVE_AI_TOOLS = ('delete_note', 'write_note', 'save_draft',
                         'move_notes_to_folder', 'send_message')


def _tool_needs_confirmation(name, args):
    """这次工具调用要不要挂起等用户确认。

    破坏性工具一律挂起；draft_note 带笔记时把草稿写进该笔记
    （覆写已有草稿，与 save_draft 同一机制），此前不在名单里、
    直接写，绕过了确认——带笔记才挂起，无笔记只生成正文返回、
    不写库，不挂起。send_message 发给真人、发出去收不回，
    此前也直接发，一并纳入（2026-12-31 学习遗留三）。"""
    if name in _DESTRUCTIVE_AI_TOOLS:
        return True
    if name == 'draft_note':
        args = args or {}
        return bool(args.get('note_ref') or args.get('note_id')
                    or args.get('public_id'))
    return False
_TOOL_CONFIRM_TTL_MINUTES = 10  # 挂起记录有效期（分钟），过期拒绝并删除
_MOVE_MAX_NOTES = 200  # 一次批量移动的上限（防关键词命中过多失控）


def _cleanup_expired_confirmations(cur):
    """删掉过期的挂起记录（每次新建/确认时顺手清，别让表一直涨）。"""
    try:
        cur.execute("DELETE FROM ai_tool_confirmations WHERE created_at < NOW() - INTERVAL %s MINUTE",
                    (_TOOL_CONFIRM_TTL_MINUTES,))
    except Exception:
        pass


def _normalize_pending_args(user, args, tool=None):
    """挂起参数归一化：note_ref（N1…）是进程内存映射，确认请求可能落到别的 worker 上，
    映射一丢就定位不到笔记；挂起前先在当前进程把 note_ref 解析成真实 note_id / public_id
    存下来，并去掉 note_ref，确认时直接按 id 执行。
    move_notes_to_folder：把 note_refs / keyword / category 解析成冻结的 note_ids 存下来
    （确认时按这份名单执行，不会把挂起后新增的笔记也卷进来）；folder_name 能解析到的
    换成 folder_id + 规范名，解析不到的留原样（执行时按名自动新建文件夹）。"""
    out = dict(args or {})
    ref = _lookup_note_ref(user['id'], out.get('note_ref')) if out.get('note_ref') else None
    if ref:
        out['note_id'] = ref['id']
        if ref.get('public_id'):
            out['public_id'] = ref['public_id']
        out.pop('note_ref', None)
    if tool == 'move_notes_to_folder':
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                note_ids, nerr = _resolve_move_note_ids(cur, user, out)
                if not nerr and note_ids is not None:
                    out['note_ids'] = note_ids
                    for k in ('note_refs', 'keyword', 'category'):
                        out.pop(k, None)
                fid, fname, ferr = _resolve_move_folder(cur, user, out, create=False)
                if not ferr:
                    out['folder_id'] = fid
                    out['folder_name'] = fname
        finally:
            conn.close()
    return out


def _resolve_move_folder(cur, user, args, create=False):
    """解析移动目标文件夹 → (folder_id, folder_name, error)。
    folder_id 优先，其次 folder_name（精确，失败再 LIKE）。create=True 时
    folder_name 指定的文件夹不存在则自动新建（顶层）。"""
    if args.get('folder_id') is not None:
        try:
            fid_want = int(args.get('folder_id'))
        except (TypeError, ValueError):
            return None, None, 'folder_id 须为数字'
        cur.execute("SELECT id, name FROM folders WHERE id=%s AND user_id=%s", (fid_want, user['id']))
        f = cur.fetchone()
        if not f:
            return None, None, '找不到目标文件夹（不存在或不是你的文件夹）'
        return f['id'], f['name'], None
    fname_arg = str(args.get('folder_name') or '').strip()
    if fname_arg:
        cur.execute("SELECT id, name FROM folders WHERE user_id=%s AND name=%s LIMIT 1", (user['id'], fname_arg))
        f = cur.fetchone()
        if not f:
            cur.execute("SELECT id, name FROM folders WHERE user_id=%s AND name LIKE %s LIMIT 1", (user['id'], '%' + fname_arg + '%'))
            f = cur.fetchone()
        if f:
            return f['id'], f['name'], None
        if create:
            if len(fname_arg) > 100:
                return None, None, '文件夹名不能超过 100 字'
            cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS m FROM folders WHERE user_id=%s AND parent_id IS NULL",
                        (user['id'],))
            sort_order = (cur.fetchone() or {}).get('m', -1) + 1
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, %s, %s)",
                        (user['id'], fname_arg, sort_order))
            return cur.lastrowid, fname_arg, None
        return None, None, f'找不到名为「{fname_arg}」的文件夹'
    return None, None, '请提供目标文件夹（folder_id 或 folder_name）'


def _resolve_move_note_ids(cur, user, args):
    """解析要移动的笔记 id 列表。优先级 note_ids > note_refs > keyword > category。
    返回 (ids, error)：无选择器时 ids=None；有选择器但零命中时 ids=[]。只返回本人名下的笔记 id。"""
    raw_ids = args.get('note_ids')
    if raw_ids:
        ids = []
        for v in (raw_ids if isinstance(raw_ids, list) else [raw_ids]):
            try:
                ids.append(int(v))
            except (TypeError, ValueError):
                return [], 'note_ids 里有非数字'
        if not ids:
            return [], None
        ids = sorted(set(ids))[:_MOVE_MAX_NOTES]
        ph = ','.join(['%s'] * len(ids))
        # 移笔记解析（resources 切读：纯 id 存在性）
        if use_resources():
            cur.execute(f"SELECT id FROM resources WHERE user_id=%s AND deleted_at IS NULL AND id IN ({ph})", [user['id']] + ids)
        else:
            cur.execute(f"SELECT id FROM docs WHERE user_id=%s AND id IN ({ph})", [user['id']] + ids)
        return [r['id'] for r in cur.fetchall()], None
    raw_refs = args.get('note_refs')
    if raw_refs:
        refs = raw_refs if isinstance(raw_refs, list) else [raw_refs]
        ids = []
        for ref in refs:
            r = _lookup_note_ref(user['id'], ref)
            if r:
                ids.append(int(r['id']))
        if not ids:
            return [], '临时编号已失效（请重新检索再移动）'
        ids = sorted(set(ids))[:_MOVE_MAX_NOTES]
        ph = ','.join(['%s'] * len(ids))
        # 移笔记解析（resources 切读：纯 id 存在性）
        if use_resources():
            cur.execute(f"SELECT id FROM resources WHERE user_id=%s AND deleted_at IS NULL AND id IN ({ph})", [user['id']] + ids)
        else:
            cur.execute(f"SELECT id FROM docs WHERE user_id=%s AND id IN ({ph})", [user['id']] + ids)
        return [r['id'] for r in cur.fetchall()], None
    keyword = str(args.get('keyword') or '').strip()
    if keyword:
        ensure_fulltext_indexes()
        rows = _fulltext_search_rows(cur, user['id'], keyword, _MOVE_MAX_NOTES)
        if rows is None:
            rows = _like_search_rows(cur, user['id'], [keyword], _MOVE_MAX_NOTES)
        return [r['id'] for r in (rows or [])], None
    category = str(args.get('category') or '').strip()
    if category:
        # 移笔记解析（resources 切读：type 是用户分类标签，只在 join 下按 d.type 过滤，
        # 不许翻译成 resources.kind；行集/排序以 resources 为准）
        if use_resources():
            cur.execute("SELECT r.id FROM resources r JOIN docs d ON d.id=r.id "
                        "WHERE r.user_id=%s AND r.deleted_at IS NULL AND d.type=%s "
                        "ORDER BY r.updated_at DESC LIMIT %s",
                        (user['id'], category, _MOVE_MAX_NOTES))
        else:
            cur.execute("SELECT id FROM docs WHERE user_id=%s AND type=%s ORDER BY updated_at DESC LIMIT %s",
                        (user['id'], category, _MOVE_MAX_NOTES))
        return [r['id'] for r in cur.fetchall()], None
    return None, None


def _create_pending_confirmation(user_id, session_id, tool, args, flags):
    """新建一条挂起记录，返回 tool_call_id。"""
    tool_call_id = secrets.token_hex(16)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _cleanup_expired_confirmations(cur)
            cur.execute(
                "INSERT INTO ai_tool_confirmations (tool_call_id, user_id, session_id, tool, args_json, flags_json) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (tool_call_id, user_id, session_id, tool,
                 json.dumps(args, ensure_ascii=False), json.dumps(flags, ensure_ascii=False)))
        conn.commit()
    finally:
        conn.close()
    return tool_call_id


def _pending_tool_summary(tool, args, user):
    """挂起确认框用的一句人话 + 笔记标题（拿不到标题就给 None，摘要里不写标题）。"""
    title = None
    try:
        if tool == 'delete_note':
            row = _resolve_note_row(user, args)
            title = row['title'] if row else None
        elif tool in ('write_note', 'save_draft', 'draft_note'):
            nid = _resolve_note_id_arg(user, args)
            if nid:
                conn = get_conn()
                try:
                    with conn.cursor() as cur:
                        if use_resources():
                            cur.execute("SELECT title FROM resources WHERE id=%s AND (visibility='public' OR user_id=%s) AND deleted_at IS NULL",
                                            (nid, user['id']))
                        else:
                            cur.execute("SELECT title FROM docs WHERE id=%s AND trashed_at IS NULL AND (visibility='public' OR user_id=%s)",
                                            (nid, user['id']))
                        r = cur.fetchone()
                        title = r['title'] if r else None
                finally:
                    conn.close()
    except Exception:
        title = None
    if tool == 'delete_note':
        summary = f"删除笔记《{title}》" if title else "删除一篇笔记"
    elif tool == 'write_note':
        summary = f"把内容写入笔记《{title}》" if title else "把内容写入一篇笔记"
    elif tool == 'move_notes_to_folder':
        n = len(args.get('note_ids') or [])
        fname = args.get('folder_name') or ''
        if n and fname:
            summary = f"把 {n} 篇笔记移到文件夹「{fname}」"
        elif n:
            summary = f"把 {n} 篇笔记移到文件夹"
        elif fname:
            summary = f"把一批笔记移到文件夹「{fname}」"
        else:
            summary = "把一批笔记移到文件夹"
    elif tool == 'draft_note':
        summary = (f"把 AI 写的草稿保存到笔记《{title}》"
                   if title else "把 AI 写的草稿保存到一篇笔记")
    elif tool == 'send_message':
        to = str(args.get('to') or '').strip()
        content = str(args.get('content') or '').strip()
        preview = content[:100] + ('…' if len(content) > 100 else '')
        summary = f"给「{to}」发私信：「{preview}」"
    else:  # save_draft
        summary = f"把草稿保存到笔记《{title}》" if title else "把草稿保存到一篇笔记"
    return title, summary


def _suspend_tool_call(user, session_id, name, args):
    """破坏性工具挂起：参数归一化（note_ref → 真实 id）→ 写库 → 返回 confirm_required 事件 payload。"""
    norm_args = _normalize_pending_args(user, args, name)
    title, summary = _pending_tool_summary(name, norm_args, user)
    tool_call_id = _create_pending_confirmation(
        user['id'], session_id, name, norm_args,
        {})  # flags 不再存意图门禁：确认本身就是安全底线
    return {'tool_call_id': tool_call_id, 'tool': name, 'title': title, 'summary': summary}



# ── AI 制定计划：通用目标 → 相关笔记 → 计划方案（2026-12-03）───
# 取代原来写死的「一键新建 408 考研计划」：不预设任何考试/科目/文件夹，
# 用户输入任意目标（考试、考证、学技能、期末复习……），服务端按目标在
# 用户自己的笔记库里找相关笔记、按标题切小节、算每天量，给出方案。
# 只提方案、不建计划：建计划由前端在用户确认后调已有 POST /api/plans。
_PROPOSE_MAX_NOTES = 30  # 方案里最多关联的笔记篇数
_PROPOSE_MAX_UNCERTAIN = 10  # “可能相关”最多列出的篇数
_GOAL_KEYWORD_RE = re.compile(r'[\u4e00-\u9fa5]{2,6}|[A-Za-z0-9]{2,}')
_HEADING_RE = re.compile(r'^(#{1,3})\s+.+$')


def _extract_goal_keywords(goal):
    """从目标文本提关键词：中文 2-6 字词 + 2 位以上字母数字词，去重，上限 8 个。
    与 organize_by_topic / find_duplicates 同款提词法（另加数字词，如 408、CET6）。"""
    words = []
    seen = set()
    for w in _GOAL_KEYWORD_RE.findall(goal or ''):
        if w not in seen:
            seen.add(w)
            words.append(w)
        if len(words) >= 8:
            break
    return words


def _count_doc_sections(content):
    """一篇 Markdown 按标题切出的小节数，与 Flutter 端 splitDocSections 同款：
    每遇到一个行首 ATX 标题（# / ## / ###）起一个新小节，标题前的内容算「开头」
    小节；全文无标题时整篇 1 节；空文档 0 节；``` 围栏里的 # 不算标题。"""
    sections = 0
    started = False  # 是否已遇到第一个标题
    body_nonempty = False  # 当前小节是否已有非空正文
    in_fence = False
    has_content = False
    for line in (content or '').split('\n'):
        stripped = line.strip()
        if stripped:
            has_content = True
        if stripped.startswith('```'):
            in_fence = not in_fence
            if stripped:
                body_nonempty = True
            continue
        if not in_fence and _HEADING_RE.match(line):
            if started or body_nonempty:
                sections += 1
            started = True
            body_nonempty = False
            continue
        if stripped:
            body_nonempty = True
    if not has_content:
        return 0
    if started or body_nonempty:
        sections += 1
    return sections


def _parse_goal_deadline(text, now=None):
    """从目标文本里抠截止日期：2026-12-20 / 2026/12/20 / 2026年12月20日 /
    12月20日 / 12-20（当年已过的日期算明年）。抠不到返回 None。"""
    t = text or ''
    m = re.search(r'(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})', t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return None
    n = now or date.today()
    m = re.search(r'(\d{1,2})月(\d{1,2})[日号]?', t)
    if m:
        try:
            d = date(n.year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
        if d < n:
            try:
                d = date(n.year + 1, int(m.group(1)), int(m.group(2)))
            except ValueError:
                return None
        return d.isoformat()
    m = re.search(r'(\d{1,2})-(\d{1,2})', t)
    if m:
        try:
            d = date(n.year, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
        if d < n:
            try:
                d = date(n.year + 1, int(m.group(1)), int(m.group(2)))
            except ValueError:
                return None
        return d.isoformat()
    return None



def _empty_mastery_info(message=''):
    """方案里的掌握度块空形：没数据也给全字段，前端不用判缺。"""
    return {'has_data': False, 'weak_count': 0, 'wrong_count': 0,
            'due_count': 0, 'flashcard_due': 0, 'weak_notes': [],
            'weak_questions': [], 'review_tasks': [], 'review_note': '',
            'message': message}


def _plan_mastery_info(cur, user_id, picked_ids, note_titles, match_terms):
    """AI 学习计划吃掌握度（2026-12-12 闭环）：把与目标相关的薄弱题 /
    错题 / 到期闪卡汇总进方案，计划据此先重读弱笔记、重做错题。

    相关口径：题挂在方案笔记（强+可能相关）上，或题干/原文依据/来源
    标题命中目标词。薄弱 = 练过且掌握度 < 0.68，或最近一次答错。
    没做题记录时如实说按新学安排，不编造薄弱项。只读。"""
    cur.execute(
        "SELECT q.id, q.stem, q.source_type, q.source_id, q.source_quote, "
        "m.mastery AS mastery, m.due_at AS due_at "
        "FROM questions q "
        "LEFT JOIN question_mastery m ON m.question_id=q.id AND m.user_id=%s "
        "WHERE q.owner_id=%s", (user_id, user_id))
    questions = cur.fetchall()
    cur.execute(
        "SELECT question_id, correct FROM question_attempts "
        "WHERE user_id=%s ORDER BY id DESC", (user_id,))
    latest = {}
    for a in cur.fetchall():
        latest.setdefault(a['question_id'], a['correct'])
    has_data = bool(latest) or any(q.get('mastery') is not None for q in questions)
    if not has_data:
        msg = '还没有做题记录，这份计划先按新学安排；做几道题后，薄弱处会自动排进来。'
        info = _empty_mastery_info(msg)
        info['review_note'] = msg
        return info, {}
    picked = set(picked_ids)
    now = datetime.now()
    weak = []
    for q in questions:
        mastery = q.get('mastery')
        wrong = latest.get(q['id']) == 0
        if mastery is None and not wrong:
            continue
        mastery = float(mastery) if mastery is not None else 0.0
        if mastery >= 0.68 and not wrong:
            continue
        source_id = q.get('source_id')
        related = (q.get('source_type') == 'note' and source_id in picked)
        if not related:
            hay = ' '.join([q.get('stem') or '', q.get('source_quote') or '',
                            note_titles.get(source_id) or ''])
            related = any(t in hay for t in match_terms)
        if not related:
            continue
        due_at = q.get('due_at')
        weak.append({
            'id': q['id'], 'stem': (q.get('stem') or '')[:80],
            'mastery': round(mastery, 4), 'wrong': bool(wrong),
            'due': bool(due_at is not None and due_at <= now and mastery < 1),
            'source_id': source_id,
            'source_title': note_titles.get(source_id) or '',
        })
    weak.sort(key=lambda w: (w['mastery'], w['id']))
    # 到期/总忘的闪卡（挂在方案笔记上的）
    flashcard_due = 0
    if picked_ids:
        ph = ','.join(['%s'] * len(picked_ids))
        cur.execute(
            f"SELECT COUNT(*) AS c FROM flashcards WHERE user_id=%s "
            f"AND source_note_id IN ({ph}) "
            f"AND (next_review_at <= NOW() OR lapses > 0)",
            [user_id] + list(picked_ids))
        flashcard_due = int((cur.fetchone() or {}).get('c') or 0)
    # 弱笔记分组（只算方案强相关笔记，重读安排落到具体篇）
    by_note = {}
    for w in weak:
        sid = w['source_id']
        if sid in picked and sid in note_titles:
            g = by_note.setdefault(sid, {'id': sid, 'title': note_titles[sid],
                                          'weak_count': 0, 'wrong_count': 0,
                                          '_sum': 0.0})
            g['weak_count'] += 1
            g['wrong_count'] += 1 if w['wrong'] else 0
            g['_sum'] += w['mastery']
    weak_notes = []
    for g in by_note.values():
        g['avg_mastery'] = round(g.pop('_sum') / g['weak_count'], 4)
        g['action'] = '先重读这一篇，再重做没掌握的题'
        weak_notes.append(g)
    weak_notes.sort(key=lambda g: (g['avg_mastery'], -g['weak_count']))
    wrong_count = sum(1 for w in weak if w['wrong'])
    tasks = []
    for g in weak_notes[:3]:
        tasks.append(f"先重读《{g['title']}》：有 {g['weak_count']} 道题还没掌握")
    if wrong_count:
        tasks.append(f"重做 {wrong_count} 道错题（在错题本里）")
    if flashcard_due:
        tasks.append(f"复习 {flashcard_due} 张到期闪卡")
    if weak or flashcard_due:
        message = (f"按你的做题记录排的：与这个目标相关的有 {len(weak)} 道题"
                   f"还没掌握，薄弱处先补。")
    else:
        message = '做题记录里与这个目标相关的都掌握了，这份计划按新学和巩固安排。'
    info = {
        'has_data': True, 'weak_count': len(weak),
        'wrong_count': wrong_count,
        'due_count': sum(1 for w in weak if w['due']),
        'flashcard_due': flashcard_due, 'weak_notes': weak_notes,
        'weak_questions': weak[:10], 'review_tasks': tasks,
        'review_note': '；'.join(tasks), 'message': message,
    }
    return info, {g['id']: g['weak_count'] for g in weak_notes}


def _propose_study_plan(user, goal, deadline_hint=None):
    """通用制定计划方案：按目标在用户自己的笔记库里找相关笔记，给出计划方案。
    只读：不写库、不建计划。返回 dict：
    {goal, title, target_type, target_value, deadline, days_left, daily_target,
     notes: [{id, title, folder, sections}], uncertain: [...],
     total_notes, total_sections, found, message}。"""
    goal = (goal or '').strip()
    if not goal:
        return {'goal': '', 'title': '', 'target_type': 'read', 'target_value': 0,
                'deadline': None, 'days_left': None, 'daily_target': None,
                'notes': [], 'uncertain': [], 'total_notes': 0, 'total_sections': 0,
                'found': False, 'message': '请先输入学习目标',
                'mastery': _empty_mastery_info()}
    if len(goal) > 100:
        goal = goal[:100]
    keywords = _extract_goal_keywords(goal)
    # 长词拆二字窗口做匹配词（“英语六级”→“英语/六级”），提召回；
    # 关键词本身仍用于正文 LIKE（那里另有拆词）。
    match_terms = list(keywords)
    for w in keywords:
        if len(w) >= 3 and re.search(r'[\u4e00-\u9fa5]', w):
            match_terms += [w[i:i + 2] for i in range(len(w) - 1)]
    match_terms = list(dict.fromkeys(match_terms))
    # 截止日期：显式传的优先，其次从目标文本里抠
    deadline = None
    if deadline_hint:
        try:
            deadline = date.fromisoformat(str(deadline_hint).strip()[:10]).isoformat()
        except ValueError:
            deadline = None
    if not deadline:
        deadline = _parse_goal_deadline(goal)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name FROM folders WHERE user_id=%s", (user['id'],))
            folders = {f['id']: f['name'] for f in cur.fetchall()}
            # 文件夹名命中关键词 → 整个文件夹都算相关
            matched_folder_ids = set()
            for fid, fname in folders.items():
                for kw in match_terms:
                    if kw in fname or (len(fname) >= 2 and fname in kw):
                        matched_folder_ids.add(fid)
                        break
            # 学习计划提议元数据（resources 切读：resources JOIN docs 过渡形态；
            # 行集/排序以 resources 为准，type 仍取 docs）
            if use_resources():
                cur.execute("SELECT r.id, r.title, d.type, r.folder_id, r.updated_at FROM resources r JOIN docs d ON d.id=r.id WHERE r.user_id=%s AND r.deleted_at IS NULL ORDER BY r.updated_at DESC",
                            (user['id'],))
            else:
                cur.execute("SELECT id, title, type, folder_id, updated_at FROM docs WHERE user_id=%s ORDER BY updated_at DESC",
                            (user['id'],))
            metas = cur.fetchall()
            # 正文命中：SQL LIKE（长词拆二字窗口提召回，与 _like_search_rows 同款）
            content_hit_ids = set()
            terms = []
            for w in keywords:
                terms.append(w)
                if len(w) >= 3 and re.search(r'[\u4e00-\u9fa5]', w):
                    terms += [w[i:i + 2] for i in range(len(w) - 1)]
            terms = list(dict.fromkeys(terms))[:16]
            if terms:
                # 正文命中 id 集（resources 切读：resources JOIN docs 过渡形态；LIKE 仍走 d.content）
                if use_resources():
                    conds = " OR ".join(["d.content LIKE %s"] * len(terms))
                    cur.execute(f"SELECT r.id FROM resources r JOIN docs d ON d.id=r.id WHERE r.user_id=%s AND r.deleted_at IS NULL AND ({conds})",
                                [user['id']] + [f'%{t}%' for t in terms])
                else:
                    conds = " OR ".join(["content LIKE %s"] * len(terms))
                    cur.execute(f"SELECT id FROM docs WHERE user_id=%s AND ({conds})",
                                [user['id']] + [f'%{t}%' for t in terms])
                content_hit_ids = {r['id'] for r in cur.fetchall()}
            # 评分：文件夹 +3、标题 +2、分类 +2、正文 +1；≥2 分进方案，1 分进“可能相关”
            scored = []
            for m in metas:
                score = 0
                if m.get('folder_id') in matched_folder_ids:
                    score += 3
                title = m.get('title') or ''
                typ = m.get('type') or ''
                if any(kw in title or (len(title) >= 2 and title in kw) for kw in match_terms):
                    score += 2
                if any(kw in typ or (len(typ) >= 2 and typ in kw) for kw in match_terms):
                    score += 2
                if m['id'] in content_hit_ids:
                    score += 1
                if score > 0:
                    scored.append((score, m))
            # 稳定排序：分数倒序，分数相同时保持更新时间倒序（SQL 已排好）
            scored.sort(key=lambda x: -x[0])
            strong = [s for s in scored if s[0] >= 2][:_PROPOSE_MAX_NOTES]
            weak = [s for s in scored if s[0] == 1][:_PROPOSE_MAX_UNCERTAIN]
            picked_ids = [m['id'] for _s, m in strong] + [m['id'] for _s, m in weak]
            contents = {}
            if picked_ids:
                ph = ','.join(['%s'] * len(picked_ids))
                # 挑中笔记取正文（resources 切读：resources JOIN docs 过渡形态；正文仍取 docs）
                if use_resources():
                    cur.execute(f"SELECT d.id, d.content FROM resources r JOIN docs d ON d.id=r.id WHERE r.id IN ({ph}) AND r.deleted_at IS NULL", picked_ids)
                else:
                    cur.execute(f"SELECT id, content FROM docs WHERE id IN ({ph})", picked_ids)
                contents = {r['id']: r['content'] or '' for r in cur.fetchall()}
            # 掌握度进方案：薄弱题/错题/到期闪卡（只读，见 _plan_mastery_info）
            note_titles = {m['id']: (m.get('title') or '') for m in metas}
            mastery_info, weak_by_note = _plan_mastery_info(
                cur, user['id'], picked_ids, note_titles, match_terms)
    finally:
        conn.close()

    def _entry(pair):
        _s, m = pair
        return {'id': m['id'], 'title': m.get('title') or '',
                'folder': folders.get(m.get('folder_id')) or '未分类',
                'sections': _count_doc_sections(contents.get(m['id'], '')),
                'weak_count': weak_by_note.get(m['id'], 0)}

    notes = [_entry(s) for s in strong]
    # 有薄弱题的笔记排前面先重读（稳定排序，同弱度保持原相关度序）
    notes.sort(key=lambda n: -n['weak_count'])
    uncertain = [_entry(s) for s in weak]
    total_sections = sum(n['sections'] for n in notes)
    days_left = None
    daily_target = None
    if deadline:
        try:
            days_left = (date.fromisoformat(deadline) - date.today()).days
        except ValueError:
            days_left = None
            deadline = None
    if days_left is not None:
        if total_sections <= 0:
            daily_target = 0
        elif days_left <= 0:
            daily_target = total_sections
        else:
            daily_target = (total_sections + days_left - 1) // days_left
    return {
        'goal': goal, 'title': goal, 'target_type': 'read',
        'target_value': total_sections, 'deadline': deadline,
        'days_left': days_left, 'daily_target': daily_target,
        'notes': notes, 'uncertain': uncertain,
        'total_notes': len(notes), 'total_sections': total_sections,
        'found': bool(notes),
        'message': '' if notes else f'没有找到与「{goal}」相关的笔记',
        'mastery': mastery_info,
    }



# ── AI 对话出题：草稿暂存（进程内存，与笔记临时编号同一套路）──
# generate_questions 生成的草稿不入库，先暂存这里，SSE/非流式响应
# 把它作为 question_drafts 事件发给前端出卡片；用户点「收进题库」
# 才逐条走 POST /api/questions 入库。发完即清，不持久化。
def _stash_question_drafts(user_id, payload):
    _DRAFT_LOCAL.question_drafts = payload


def _pop_question_drafts(user_id):
    payload = getattr(_DRAFT_LOCAL, 'question_drafts', None)
    _DRAFT_LOCAL.question_drafts = None
    return payload


# 解析里不许出现的来源腔（yao 2026-12-10：解析讲知识点，
# 不说「笔记里/资料里怎么怎么样」）
_QUESTION_SOURCE_TALK = ('笔记里', '笔记中', '资料里', '资料中', '原文',
                         '根据笔记', '根据资料', '搜索结果', '网上资料',
                         '联网搜索', '查到的资料')
_QUESTION_BLANK_RE = re.compile(r'_{2,}|（\s*）|\(\s*\)')


def _question_quality_ok(fields):
    """出题质量兜底（与题库口径一致；feat/question-quality-guard
    未合入前本批生成侧先守）：填空真挖空、答案不在题干、
    解析讲知识点不提来源、选项不重复。"""
    stem = str(fields.get('stem') or '')
    explanation = str(fields.get('explanation') or '')
    if any(w in explanation for w in _QUESTION_SOURCE_TALK):
        return False
    if fields.get('qtype') == 'blank':
        if not _QUESTION_BLANK_RE.search(stem):
            return False
        answers = fields.get('answer')
        if isinstance(answers, str):
            answers = [answers]
        for a in answers or []:
            a = str(a).strip()
            if a and a in stem:
                return False
    if fields.get('qtype') in ('single', 'multiple'):
        texts = [str(o.get('text') or '').strip()
                 for o in fields.get('options') or [] if isinstance(o, dict)]
        if len(texts) != len(set(texts)) or any(not t for t in texts):
            return False
    return True


def _generate_question_drafts(user, args):
    """AI 对话出题：三来源（指定笔记/指定主题/联网搜资料）生成
    题目草稿。返回 (payload, error_text)：payload 是发给前端的
    question_drafts 事件体（items 为 id=0 草稿，不入库）。"""
    # 延迟导入避免循环：question_routes 顶层 import 了 ai_routes
    from routes import question_routes as _qr
    try:
        count = min(10, max(1, int(args.get('count') or 5)))
    except (TypeError, ValueError):
        count = 5
    qtypes = [t for t in (args.get('qtypes') or []) if t in _qr.QTYPES]
    qtypes = list(dict.fromkeys(qtypes)) or ['single', 'blank']
    topic = str(args.get('topic') or '').strip()
    use_web = args.get('use_web') is True
    row = None
    if args.get('note_ref') or args.get('note_id') or args.get('public_id'):
        row = _resolve_note_row(user, args)
        if not row:
            return None, '找不到该笔记（不存在或无权限）；请先用 search_note 按标题找到编号再调 generate_questions'
    if not row and not topic:
        return None, '请告诉我要按什么出题：指定一篇笔记，或给一个主题（例如「408 数据结构」）'
    if row:
        source = 'note'
        label = '《' + str(row.get('title') or '笔记') + '》'
        material = ('笔记标题：' + str(row.get('title') or '') + '\n'
                    '笔记内容：\n' + str(row.get('content') or '')[:12000])
        if not str(row.get('content') or '').strip():
            return None, '这篇笔记内容为空，无法出题'
    elif use_web:
        source = 'web'
        label = topic
        material = ('请先联网搜索与「' + topic + '」相关的可靠资料，'
                    '再根据搜到的资料出题。')
    else:
        source = 'topic'
        label = topic
        material = '出题主题：' + topic
    system = (
        '你是「知屿」的出题助手。只输出一个 JSON 数组，不要任何解释文字、'
        '不要 Markdown 代码块。每道题是一个对象：'
        '{"stem": "题干", "qtype": "single", '
        '"options": [{"key": "A", "text": "选项一"}, {"key": "B", "text": "选项二"}, '
        '{"key": "C", "text": "选项三"}, {"key": "D", "text": "选项四"}], '
        '"answer": "A", "explanation": "解析", "difficulty": 3}。'
        '规则：qtype 只能用指定的题型；single 的 answer 是单个选项 key；'
        'multiple 的 answer 是至少两个 key 的数组；blank 的 options 为 null，'
        '题干必须把要填的答案挖掉、用 ____ 表示空位，答案本身不许出现在题干里，'
        'answer 是填空答案字符串；judge 是判断题：options 为 null、'
        'answer 是 true 或 false；主观题（essay 简答/discussion 论述/'
        'calculation 计算/proof 证明/material 材料分析/translation 翻译/'
        'outline 作文提纲）：options 为 null，answer 是参考答案文本，'
        '必须带 grading_points 评分要点数组（3-6 条）；material 还必须带 '
        'material 材料正文、stem 只写问题；calculation/proof 的 answer '
        '写完整步骤，translation 的 stem 给待译原文并写明方向，'
        'outline 的 answer 是提纲要点不是全文；'
        '每道题必须带 explanation，解析直接讲知识点'
        '为什么是这个答案，不许提「笔记里/资料里/原文/搜索结果」这类来源说法；'
        'difficulty 是 1-5 的整数；题目要能真正考查理解，不要出题干自带答案的题。'
    )
    user_msg = (material + '\n请出 ' + str(count) + ' 道题，题型只能从 '
                + json.dumps(qtypes) + ' 里选。')
    text, err = _call_deepseek_text(system, user_msg, temperature=0.5,
                                    web_search=use_web,
                                    user_id=user['id'])
    if err or not text:
        return None, '出题失败：' + (err or 'AI 未返回内容')
    now = int(time.time())
    items = []
    for raw in _qr._parse_generated_items(text):
        if not isinstance(raw, dict) or raw.get('qtype') not in qtypes:
            continue
        fields = _qr._clean_generated_item(raw)
        if fields is None:
            continue
        if not _question_quality_ok(fields):
            continue
        # 原文依据核验（与同步出题同口径）：按笔记出题 quote 必须
        # 真在那篇笔记里，核不到剥掉；按主题/联网没有原文，剥掉。
        if fields.get('source_quote') and not (
                row and _qr._quote_in_text(fields['source_quote'],
                                           row.get('content'))):
            fields['source_quote'] = None
        item = _qr._draft_question(fields, user['id'],
                                   row['id'] if row else None, now)
        if not row:
            item['source_type'] = None
            item['source_id'] = None
            item['source_anchor'] = ('联网出题：' if source == 'web'
                                     else 'AI 对话出题：') + topic[:100]
        items.append(item)
        if len(items) >= count:
            break
    if not items:
        return None, '这次没出成合格的题目，请换个说法或主题再试一次'
    return {'label': label, 'source': source, 'items': items}, ''


def run_ai_tool(name, args, user):
    """执行 AI 工具调用，返回 (结果文本, changed)。changed=True 表示笔记/草稿有变化，前端需刷新。"""
    try:
        if name == 'read_note':
            row = _resolve_note_row(user, args)
            if not row:
                return '找不到该笔记（不存在或无权限）', False
            img_txt = _describe_note_images(row)
            return f"《{row['title']}》全文（Markdown 源码）：\n{row['content']}" + (f"\n\n{img_txt}" if img_txt else ''), False
        if name == 'save_draft':
            nid = _resolve_note_id_arg(user, args)
            content = str(args.get('content') or '')
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    if use_resources():
                        cur.execute("SELECT id, user_id FROM resources WHERE id=%s AND deleted_at IS NULL", (nid,))
                    else:
                        cur.execute("SELECT id, user_id FROM docs WHERE id=%s", (nid,))
                    d = cur.fetchone()
                    if not d or d['user_id'] != user['id']:
                        return '找不到该笔记或无权限', False
                    cur.execute("INSERT INTO doc_drafts (doc_id, content) VALUES (%s, %s) ON DUPLICATE KEY UPDATE content=VALUES(content)", (nid, content))
                conn.commit()
            finally:
                conn.close()
            return '草稿已保存，用户可在编辑器里看到并确认', True
        if name == 'write_note':
            nid = _resolve_note_id_arg(user, args)
            content = str(args.get('content') or '')
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    if use_resources():
                        cur.execute("SELECT id, user_id FROM resources WHERE id=%s AND deleted_at IS NULL", (nid,))
                    else:
                        cur.execute("SELECT id, user_id FROM docs WHERE id=%s", (nid,))
                    d = cur.fetchone()
                    if not d or d['user_id'] != user['id']:
                        return '找不到该笔记或无权限', False
                    # 统一走草稿（不直接写正式笔记）：前端跳到编辑器弹红绿 diff，用户确认后才真正保存
                    cur.execute("INSERT INTO doc_drafts (doc_id, content) VALUES (%s, %s) ON DUPLICATE KEY UPDATE content=VALUES(content)", (nid, content))
                conn.commit()
            finally:
                conn.close()
            return '修改内容已存为草稿，请让用户到编辑器查看红绿 diff 并确认（提示用户去编辑页）', True
        if name == 'delete_note':
            # 安全底线：本工具只在用户点了确认框后才会被执行（循环里先挂起）。
            row = _resolve_note_row(user, args)
            if not row:
                return '找不到该笔记（不存在或无权限）；请先用 search_note 按标题找到编号再调 delete_note', False
            # 归属校验：只删自己的笔记（与 DELETE /api/docs/:id 同款规则：无主系统笔记仅 admin 可删）
            if row['user_id'] is None:
                if user.get('role') != 'admin':
                    return '只能删除自己的笔记', False
            elif row['user_id'] != user['id']:
                return '只能删除自己的笔记', False
            title = row['title']
            nid = row['id']
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    # 与 DELETE /api/docs/:id 同口径：软删进回收站保留
                    # 30 天，关联数据不动，恢复即原样。
                    trash_doc(cur, nid)
                conn.commit()
            finally:
                conn.close()
            return f'已删除笔记《{title}》（已进回收站，30 天内可恢复）', True
        if name == 'create_folder':
            # 低风险操作：直接执行，不走确认流程；同名复用，不报错
            fname = str(args.get('name') or '').strip()
            if not fname:
                return '请提供文件夹名', False
            if len(fname) > 100:
                return '文件夹名不能超过 100 字', False
            parent_id = args.get('parent_id')
            if parent_id is not None:
                try:
                    parent_id = int(parent_id)
                except (TypeError, ValueError):
                    return 'parent_id 非法', False
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    if parent_id is not None:
                        cur.execute("SELECT id FROM folders WHERE id=%s AND user_id=%s", (parent_id, user['id']))
                        if not cur.fetchone():
                            return '父文件夹不存在', False
                    if parent_id is None:
                        cur.execute("SELECT id, name FROM folders WHERE user_id=%s AND parent_id IS NULL AND name=%s LIMIT 1",
                                    (user['id'], fname))
                    else:
                        cur.execute("SELECT id, name FROM folders WHERE user_id=%s AND parent_id=%s AND name=%s LIMIT 1",
                                    (user['id'], parent_id, fname))
                    f = cur.fetchone()
                    if f:
                        return f"文件夹「{f['name']}」已存在，直接复用", False
                    if parent_id is None:
                        cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS m FROM folders WHERE user_id=%s AND parent_id IS NULL",
                                    (user['id'],))
                    else:
                        cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS m FROM folders WHERE user_id=%s AND parent_id=%s",
                                    (user['id'], parent_id))
                    sort_order = (cur.fetchone() or {}).get('m', -1) + 1
                    cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, %s, %s, %s)",
                                (user['id'], parent_id, fname, sort_order))
                conn.commit()
            finally:
                conn.close()
            return f'已新建文件夹「{fname}」', True
        if name == 'move_notes_to_folder':
            # 批量结构变更：正常由确认流程挂起后才调到这里（run_ai_tool 直接调也按同样逻辑执行）
            # 执行结果带关键数字（移了多少篇、目标文件夹、未分类还剩多少篇），供确认后的跟进消息直接引用。
            uncat = 0
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    fid, fname, ferr = _resolve_move_folder(cur, user, args, create=True)
                    if ferr:
                        return ferr, False
                    note_ids, nerr = _resolve_move_note_ids(cur, user, args)
                    if nerr:
                        return nerr, False
                    if note_ids is None:
                        return '请提供要移动的笔记（note_ids / note_refs / keyword / category 任选一种）', False
                    if not note_ids:
                        return '没有找到要移动的笔记', False
                    # 只移动尚未在目标文件夹里的（已在里面的不重复计数）
                    ph = ','.join(['%s'] * len(note_ids))
                    # 只移尚未在目标夹的（resources 切读：folder_id 在 resources）
                    if use_resources():
                        cur.execute(f"SELECT id FROM resources WHERE user_id=%s AND deleted_at IS NULL AND id IN ({ph}) AND (folder_id IS NULL OR folder_id<>%s)",
                                    [user['id']] + note_ids + [fid])
                    else:
                        cur.execute(f"SELECT id FROM docs WHERE user_id=%s AND id IN ({ph}) AND (folder_id IS NULL OR folder_id<>%s)",
                                    [user['id']] + note_ids + [fid])
                    to_move = [r['id'] for r in cur.fetchall()]
                    if not to_move:
                        # 未分类计数（resources 切读：folder_id 在 resources）
                        if use_resources():
                            cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL AND folder_id IS NULL",
                                        (user['id'],))
                        else:
                            cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND folder_id IS NULL",
                                        (user['id'],))
                        uncat = (cur.fetchone() or {}).get('c') or 0
                        return f'这 {len(note_ids)} 篇笔记已经在文件夹「{fname}」里了，不用移动，未分类还剩 {uncat} 篇', False
                    ph2 = ','.join(['%s'] * len(to_move))
                    if use_resources_write():
                        cur.execute(f"UPDATE resources SET folder_id=%s, updated_at=NOW() WHERE user_id=%s AND deleted_at IS NULL AND id IN ({ph2})",
                                    [fid, user['id']] + to_move)
                    else:
                        cur.execute(f"UPDATE docs SET folder_id=%s WHERE user_id=%s AND id IN ({ph2})",
                                    [fid, user['id']] + to_move)
                        sync_docs(cur, to_move)  # resources 双写（失败不阻断主写）
                    # UPDATE 后再查（同一事务内可见自己的更新），才是移动后的真实未分类数
                    # 未分类计数（resources 切读：folder_id 在 resources）
                    if use_resources():
                        cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL AND folder_id IS NULL",
                                    (user['id'],))
                    else:
                        cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND folder_id IS NULL",
                                    (user['id'],))
                    uncat = (cur.fetchone() or {}).get('c') or 0
                conn.commit()
            finally:
                conn.close()
            return f'已把 {len(to_move)} 篇笔记移到文件夹「{fname}」，未分类还剩 {uncat} 篇', True
        if name == 'navigate':
            # 前端动作：由 sse_gen 转发 action 事件给前端执行跳转
            # 把 id/slug 路径统一转成 public_id，保证对外 URL 不暴露明文
            return '已通知前端跳转到 ' + to_public_path(str(args.get('to') or '/'), user), False
        if name == 'search_note':
            # 全文检索（标题+正文）：先 MATCH，无索引/无命中回退 LIKE
            keyword = str(args.get('keyword') or '').strip()
            if not keyword:
                return '请输入搜索关键词', False
            ensure_fulltext_indexes()
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    rows = _fulltext_search_rows(cur, user['id'], keyword, 10)
                    if rows is None:
                        rows = _like_search_rows(cur, user['id'], [keyword], 10)
            finally:
                conn.close()
            if not rows:
                return f'没有找到与「{keyword}」相关的笔记', False
            refs = _register_note_refs(user['id'], rows)
            lines = [f"【{ref}】《{r['title']}》（{r['type']}）" for ref, r in zip(refs, rows)]
            return '全文检索到的笔记（标题/正文命中；要读/改某篇时用 read_note 等工具传 note_ref=编号，如 N1；要跳转时用 navigate 跳 /notes/编号）：\n' + '\n'.join(lines), False
        if name == 'list_notes':
            # 按文件夹列笔记（只列自己的），分页遍历
            try:
                page = max(1, int(args.get('page') or 1))
                size = min(50, max(1, int(args.get('size') or 20)))
            except (TypeError, ValueError):
                return 'page/size 须为数字', False
            folder_name_arg = str(args.get('folder_name') or '').strip()
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    fid = None
                    fname = ''
                    if args.get('folder_id') is not None:
                        try:
                            fid_want = int(args.get('folder_id'))
                        except (TypeError, ValueError):
                            return 'folder_id 须为数字', False
                        cur.execute("SELECT id, name FROM folders WHERE id=%s AND user_id=%s", (fid_want, user['id']))
                        f = cur.fetchone()
                        if not f:
                            return '找不到该文件夹（不存在或不是你的文件夹）', False
                        fid, fname = f['id'], f['name']
                    elif folder_name_arg:
                        cur.execute("SELECT id, name FROM folders WHERE user_id=%s AND name=%s LIMIT 1", (user['id'], folder_name_arg))
                        f = cur.fetchone()
                        if not f:
                            cur.execute("SELECT id, name FROM folders WHERE user_id=%s AND name LIKE %s LIMIT 1", (user['id'], '%' + folder_name_arg + '%'))
                            f = cur.fetchone()
                        if not f:
                            return f'找不到名为「{folder_name_arg}」的文件夹', False
                        fid, fname = f['id'], f['name']
                    where = "d.user_id=%s"
                    params = [user['id']]
                    if fid:
                        where += " AND d.folder_id=%s"
                        params.append(fid)
                    # 列表总数（resources 切读：where 只有 user_id/folder_id）
                    if use_resources():
                        cur.execute(f"SELECT COUNT(*) AS c FROM resources WHERE {where.replace('d.', '')} AND deleted_at IS NULL", params)
                    else:
                        cur.execute(f"SELECT COUNT(*) AS c FROM docs d WHERE {where}", params)
                    total = (cur.fetchone() or {}).get('c') or 0
                    # 按文件夹列笔记（resources 切读：resources JOIN docs 过渡形态；
                    # 行集/排序以 resources 为准，type/public_id 仍取 docs）
                    where_r = where.replace('d.', 'r.')
                    if use_resources():
                        cur.execute(
                            "SELECT d.id, r.title, d.type, d.public_id, r.updated_at, f.name AS folder_name FROM resources r JOIN docs d ON d.id=r.id "
                            "LEFT JOIN folders f ON f.id=r.folder_id "
                            f"WHERE {where_r} AND r.deleted_at IS NULL ORDER BY r.updated_at DESC LIMIT %s OFFSET %s",
                            params + [size, (page - 1) * size])
                    else:
                        cur.execute(
                            "SELECT d.id, d.title, d.type, d.public_id, d.updated_at, f.name AS folder_name FROM docs d "
                            "LEFT JOIN folders f ON f.id=d.folder_id "
                            f"WHERE {where} ORDER BY d.updated_at DESC LIMIT %s OFFSET %s",
                            params + [size, (page - 1) * size])
                    rows = cur.fetchall()
            finally:
                conn.close()
            if not rows:
                return f"文件夹「{fname or '全部笔记'}」共 {total} 篇，第 {page} 页没有笔记", False
            refs = _register_note_refs(user['id'], rows)
            lines = [f"【{ref}】《{r['title']}》（{r['type']}，{(r.get('folder_name') or '未分类')}，{r['updated_at']}）" for ref, r in zip(refs, rows)]
            return f"文件夹「{fname or '全部笔记'}」共 {total} 篇（第 {page} 页，每页 {size} 条）：\n" + '\n'.join(lines), False
        if name in ('library_stats', 'count_notes'):
            # 笔记库统计：总数、公开/私密、近 7 天新增、按文件夹、按分类
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    # 笔记库统计（resources 切读：计数类）
                    if use_resources():
                        cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL", (user['id'],))
                    else:
                        cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s", (user['id'],))
                    total = (cur.fetchone() or {}).get('c') or 0
                    if use_resources():
                        cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL AND visibility='public'", (user['id'],))
                    else:
                        cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND visibility='public' AND trashed_at IS NULL", (user['id'],))
                    pub = (cur.fetchone() or {}).get('c') or 0
                    if use_resources():
                        cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL AND created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)", (user['id'],))
                    else:
                        cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND created_at >= DATE_SUB(NOW(), INTERVAL 7 DAY)", (user['id'],))
                    last7 = (cur.fetchone() or {}).get('c') or 0
                    if use_resources():
                        cur.execute("SELECT COALESCE(f.name,'未分类') AS name, COUNT(*) AS c FROM resources r LEFT JOIN folders f ON f.id=r.folder_id WHERE r.user_id=%s AND r.deleted_at IS NULL GROUP BY f.name ORDER BY c DESC", (user['id'],))
                    else:
                        cur.execute("SELECT COALESCE(f.name,'未分类') AS name, COUNT(*) AS c FROM docs d LEFT JOIN folders f ON f.id=d.folder_id WHERE d.user_id=%s GROUP BY f.name ORDER BY c DESC", (user['id'],))
                    by_folder = cur.fetchall()
                    # 按分类统计（resources 切读：type 是用户分类标签，join 下
                    # GROUP BY d.type，不许翻译成 resources.kind）
                    if use_resources():
                        cur.execute("SELECT d.type, COUNT(*) AS c FROM resources r JOIN docs d ON d.id=r.id WHERE r.user_id=%s AND r.deleted_at IS NULL GROUP BY d.type ORDER BY c DESC", (user['id'],))
                    else:
                        cur.execute("SELECT type, COUNT(*) AS c FROM docs WHERE user_id=%s GROUP BY type ORDER BY c DESC", (user['id'],))
                    by_type = cur.fetchall()
            finally:
                conn.close()
            if name == 'count_notes':
                return f"你一共写了 {total} 篇笔记，其中公开 {pub} 篇、私密 {total - pub} 篇，近 7 天新增 {last7} 篇。", False
            parts = [f"你一共写了 {total} 篇笔记，其中公开 {pub} 篇、私密 {total - pub} 篇，近 7 天新增 {last7} 篇。"]
            if by_folder:
                parts.append("按文件夹：" + "、".join(f"{r['name']} {r['c']} 篇" for r in by_folder))
            if by_type:
                parts.append("按分类：" + "、".join(f"{r['type']} {r['c']} 篇" for r in by_type))
            return "\n".join(parts), False
        if name in ('summarize_note', 'outline_note', 'quiz_note'):
            row = _resolve_note_row(user, args)
            if not row:
                return '找不到该笔记（不存在或无权限）', False
            if name == 'summarize_note':
                focus = str(args.get('focus') or '').strip()
                txt, err = _call_deepseek_text(
                    '你是「知屿」知识库的 AI 助手，擅长提炼笔记要点。只根据提供的笔记内容总结，不编造没有的内容。公式用 LaTeX 源码（$...$）。',
                    f"请总结下面这篇笔记的要点（条列，简洁）：\n\n《{row['title']}》\n{row['content'][:20000]}" + (f"\n\n重点关注：{focus}" if focus else ''),
                    user_id=user['id'])
                if err:
                    return f"总结失败：{err}", False
                return f"《{row['title']}》摘要：\n{txt}", False
            if name == 'outline_note':
                txt, err = _call_deepseek_text(
                    '你是「知屿」知识库的 AI 助手，擅长梳理文章结构。只根据提供的笔记内容提纲，不编造没有的章节。',
                    f"请给下面这篇笔记列一个层级提纲（## / ### 结构，简洁）：\n\n《{row['title']}》\n{row['content'][:20000]}",
                    user_id=user['id'])
                if err:
                    return f"提纲失败：{err}", False
                return f"《{row['title']}》提纲：\n{txt}", False
            try:
                count = min(10, max(1, int(args.get('count') or 5)))
            except (TypeError, ValueError):
                count = 5
            txt, err = _call_deepseek_text(
                '你是「知屿」知识库的 AI 助手，擅长按笔记内容出题。出题紧扣笔记原文，不编造笔记没有的知识点；题后附答案与解析。',
                f"请根据下面这篇笔记出 {count} 道题（选择题/填空/简答混合，覆盖要点），每道题后附答案与一句话解析：\n\n《{row['title']}》\n{row['content'][:20000]}",
                temperature=0.7, user_id=user['id'])
            if err:
                return f"出题失败：{err}", False
            return f"《{row['title']}》练习题（{count} 道）：\n{txt}", False
        if name == 'generate_questions':
            payload, qerr = _generate_question_drafts(user, args)
            if qerr:
                return qerr, False
            _stash_question_drafts(user['id'], payload)
            return ('已生成 ' + str(len(payload['items'])) + ' 道草稿题（'
                    + payload['label'] + '），题目卡片已展示给用户过目。'
                    '用户点卡片上的「收进题库」确认后才入库，现在还没入库。'
                    '请简短告诉用户题目出好了、过目后点「收进题库」就能收进题库练习；'
                    '不要把题目逐题复述一遍，卡片里都有。'), False
        if name == 'find_duplicates':
            row = _resolve_note_row(user, args) if (args.get('note_ref') or args.get('note_id') or args.get('public_id')) else None
            if (args.get('note_ref') or args.get('note_id') or args.get('public_id')) and not row:
                return '找不到该笔记（不存在或无权限）', False
            keyword = str(args.get('keyword') or '').strip()
            if not row and not keyword:
                return '请提供 note_ref/note_id/public_id 或 keyword', False
            probe = keyword or row['title']
            words = [w for w in re.findall(r'[\u4e00-\u9fa5]{2,6}|[A-Za-z]{3,}', probe)][:8]
            if row:
                words += [w for w in re.findall(r'[\u4e00-\u9fa5]{2,6}|[A-Za-z]{3,}', (row['content'] or '')[:2000])][:4]
            seen = set()
            words = [w for w in words if not (w in seen or seen.add(w))]
            if not words:
                return '无法从标题/内容提取关键词', False
            ensure_fulltext_indexes()
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    rows = _fulltext_search_rows(cur, user['id'], ' '.join(words), 10)
                    if rows is None:
                        rows = _like_search_rows(cur, user['id'], words, 10)
            finally:
                conn.close()
            cands = [r for r in rows if not row or r['id'] != row['id']]
            scored = []
            overlap_terms = list(words)
            for _w in words:
                if len(_w) >= 3:
                    overlap_terms += [_w[i:i + 2] for i in range(len(_w) - 1)]
            for r in cands:
                overlap = [w for w in overlap_terms if w in (r['title'] or '') or w in (r['content'] or '')]
                if overlap:
                    scored.append((len(overlap), r, overlap))
            scored.sort(key=lambda x: -x[0])
            if not scored:
                return '没有找到内容相近的笔记', False
            top = scored[:5]
            refs = _register_note_refs(user['id'], [r for _n, r, _o in top])
            lines = []
            for ref, (_n, r, overlap) in zip(refs, top):
                lines.append(f"【{ref}】《{r['title']}》（{r['type']}）——重叠关键词：{'、'.join(overlap) or '无'}")
            head = f"与《{row['title']}》" if row else f"与「{keyword}」"
            return head + '内容相近的笔记（请结合正文判断是否重复/矛盾）：\n' + '\n'.join(lines), False
        if name == 'organize_by_topic':
            topic = str(args.get('topic') or '').strip()
            if not topic:
                return '请提供主题（topic）', False
            ensure_fulltext_indexes()
            words = [w for w in re.findall(r'[\u4e00-\u9fa5]{2,6}|[A-Za-z]{3,}', topic)][:8] or [topic]
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    rows = _fulltext_search_rows(cur, user['id'], ' '.join(words), 30)
                    if rows is None:
                        rows = _like_search_rows(cur, user['id'], words, 30)
                    cur.execute("SELECT id, name FROM folders WHERE user_id=%s", (user['id'],))
                    folder_names = {f['id']: f['name'] for f in cur.fetchall()}
            finally:
                conn.close()
            if not rows:
                return f'没有找到与「{topic}」相关的笔记', False
            groups = {}
            for r in rows:
                key = (folder_names.get(r.get('folder_id')) or '未分类') + ' / ' + (r['type'] or '未分类')
                groups.setdefault(key, []).append(r)
            parts = [f"主题「{topic}」相关笔记共 {len(rows)} 篇："]
            for g, rs in groups.items():
                parts.append(f"【{g}】（{len(rs)} 篇）")
                refs = _register_note_refs(user['id'], rs)
                parts += [f"  【{ref}】《{r['title']}》" for ref, r in zip(refs, rs)]
            return '\n'.join(parts), False
        if name == 'propose_study_plan':
            # 只提方案、不建计划：只读工具，直接执行，不走确认挂起。
            # 建计划由用户在计划页确认方案后调 POST /api/plans。
            goal = str(args.get('goal') or '').strip()
            if not goal:
                return '请告诉我要为哪个目标制定计划（例如：英语六级、学 Python）', False
            proposal = _propose_study_plan(user, goal, args.get('deadline'))
            if not proposal['found']:
                return ("没有找到与「" + goal + "」相关的笔记：笔记库里还没有这个目标的资料。"
                        "请如实告诉用户没找到，不要硬凑一个空计划；可以建议用户换个说法再试，"
                        "或者先去书房写几篇相关笔记。"), False
            lines = ["为「" + goal + "」制定的计划方案（只是方案，还没建计划）：",
                     "标题：" + proposal['title'] + "；目标：读完 " + str(proposal['total_sections']) + " 节"
                     "（" + str(proposal['total_notes']) + " 篇笔记）"]
            if proposal['deadline']:
                lines.append("截止：" + proposal['deadline'] + "（还剩 " + str(proposal['days_left']) + " 天），"
                             "每天约 " + str(proposal['daily_target']) + " 节")
            else:
                lines.append("截止日期：目标里没有明确日期，建计划时请让用户自己选一个截止日期")
            shown = proposal['notes'][:10]
            lines.append("关联笔记：" + "、".join("《" + n['title'] + "》" for n in shown)
                         + (" 等共 " + str(proposal['total_notes']) + " 篇" if proposal['total_notes'] > 10 else ""))
            mastery = proposal.get('mastery') or {}
            if mastery.get('review_tasks'):
                lines.append("按做题记录排的复习安排：" +
                             "；".join(mastery['review_tasks']))
            elif mastery.get('message'):
                lines.append(mastery['message'])
            if proposal['uncertain']:
                lines.append("可能相关的笔记（没自动加进方案，用户可以自己勾选）：" +
                             "、".join("《" + n['title'] + "》" for n in proposal['uncertain'][:5]))
            return '\n'.join(lines), False
        if name == 'draft_note':
            topic = str(args.get('topic') or '').strip()
            title = str(args.get('title') or '').strip()
            content = str(args.get('content') or '').strip()
            row = _resolve_note_row(user, args) if (args.get('note_ref') or args.get('note_id') or args.get('public_id')) else None
            if (args.get('note_ref') or args.get('note_id') or args.get('public_id')) and not row:
                return '找不到该笔记（不存在或无权限）', False
            if not content:
                if not topic and not row:
                    return '请提供主题（topic）或要改写的笔记', False
                instr = str(args.get('instructions') or '').strip()
                base = f"《{row['title']}》\n{row['content'][:20000]}" if row else ''
                txt, err = _call_deepseek_text(
                    '你是「知屿」知识库的 AI 助手，帮用户写 Markdown 笔记草稿。结构清晰（## 小节标题、要点列表），数学公式用 LaTeX 源码（$...$ 行内、$$...$$ 独立），只输出笔记正文，不要客套话。',
                    (f"参考笔记：\n{base}\n\n" if base else '') + f"请写一篇笔记草稿，主题：{topic or row['title']}。" + (f"\n要求：{instr}" if instr else '') + (f"\n标题：{title}" if title else ''),
                    user_id=user['id'])
                if err:
                    return f"写草稿失败：{err}", False
                content = txt
            if row:
                # 走现有 save_draft 机制：只存草稿，用户到编辑器确认后才生效，不直接改正式笔记
                if row['user_id'] != user['id']:
                    return '只能给自己的笔记写草稿', False
                conn = get_conn()
                try:
                    with conn.cursor() as cur:
                        cur.execute("INSERT INTO doc_drafts (doc_id, content) VALUES (%s, %s) ON DUPLICATE KEY UPDATE content=VALUES(content)", (row['id'], content))
                    conn.commit()
                finally:
                    conn.close()
                return f"草稿已保存到《{row['title']}》，用户可在编辑器里看到并确认", True
            # 无 note_id：不直接建笔记，把草稿正文返回给模型；要出卡确认走 propose_note_draft
            return f"草稿已生成（尚未保存；用户确认要存时调 propose_note_draft 出卡）：\n{content}", False
        if name == 'propose_note_draft':
            content = str(args.get('content') or '').strip()
            if not content:
                return 'propose_note_draft 缺少 content（完整 Markdown 正文）：请带上正文重试，或直接回答用户、不要出卡', False
            title = _resolve_new_note_title(args)
            _raw_tags = args.get('tags') or []
            if isinstance(_raw_tags, str):
                _raw_tags = [_raw_tags]
            tags = [str(t).strip()[:20] for t in _raw_tags
                    if str(t).strip()][:3]
            folder = str(args.get('folder') or '').strip()[:100]
            _stash_note_draft(user['id'], {
                'title': title, 'content': content,
                'tags': tags, 'folder': folder})
            return ('草稿卡已展示给用户确认（尚未保存，用户点「接受并保存」才落库）。'
                    '不要在回答里重复正文，一句话告诉用户草稿已备好、点卡片可审阅保存即可。'), False
        if name == 'send_message':
            to = str(args.get('to') or '').strip()
            content = str(args.get('content') or '').strip()
            if not to or not content:
                return '参数不完整（需要 to 和 content）', False
            if len(content) > 2000:
                return '消息内容过长', False
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM users WHERE id=%s OR username=%s OR nickname=%s", (to, to, to))
                    target = cur.fetchone()
                    if not target:
                        return f'找不到用户：{to}', False
                    if target['id'] == user['id']:
                        return '不能给自己发私信', False
                    cur.execute("INSERT INTO messages (sender_id, receiver_id, content) VALUES (%s, %s, %s)",
                                (user['id'], target['id'], content))
                conn.commit()
            finally:
                conn.close()
            return '私信已发送', True
    except Exception as e:
        return f'工具执行出错：{e}', False
    return f'未知工具：{name}', False

def tool_label(name, args, result=''):
    """生成工具调用 chip 的可读标签（前端显示 read: 《标题》）。"""
    if name in ('read_note', 'delete_note'):
        m = re.search(r'《(.+?)》', result or '')
        return '《' + (m.group(1) if m else str(args.get('note_id') or args.get('public_id') or '')) + '》'
    if name == 'search_note':
        return '「' + str(args.get('keyword') or '') + '」'
    if name == 'list_notes':
        return '「' + str(args.get('folder_name') or args.get('folder_id') or '全部笔记') + '」'
    if name in ('library_stats', 'count_notes'):
        return '统计'
    if name in ('summarize_note', 'outline_note', 'quiz_note', 'generate_questions', 'find_duplicates', 'organize_by_topic', 'draft_note'):
        prefix = {'summarize_note': '摘要', 'outline_note': '提纲', 'quiz_note': '出题', 'generate_questions': '出题',
                  'find_duplicates': '查重', 'organize_by_topic': '整理', 'draft_note': '草稿'}[name]
        m = re.search(r'《(.+?)》', result or '')
        if m:
            return prefix + '《' + m.group(1) + '》'
        return prefix + '「' + str(args.get('topic') or args.get('keyword') or '') + '」'
    if name in ('save_draft', 'write_note'):
        return '《当前笔记》'
    if name == 'navigate':
        m = re.search(r'跳转到 (\S+)', result or '')
        return m.group(1) if m else str(args.get('to') or '')
    if name == 'propose_note_draft':
        return '草稿《' + _resolve_new_note_title(args) + '》'
    if name == 'send_message':
        return str(args.get('to') or '')
    if name == 'create_folder':
        return '新建文件夹「' + str(args.get('name') or '') + '」'
    if name == 'move_notes_to_folder':
        n = len(args.get('note_ids') or args.get('note_refs') or [])
        fname = str(args.get('folder_name') or '')
        if n and fname:
            return f'移动 {n} 篇到「{fname}」'
        if fname:
            return '移到「' + fname + '」'
        if n:
            return f'移动 {n} 篇笔记'
        return '移动笔记'
    if name == 'propose_study_plan':
        return '制定计划「' + str(args.get('goal') or '') + '」'
    return ''

def _fix_json_latex(s):
    r"""把 JSON 参数里「单反斜杠 + 字母」的 LaTeX 命令规范成双反斜杠，供 json.loads 正确解析。
    安全策略：
    - 已是双反斜杠 \\ 的原样保留；
    - \n \t \r \u（换行/制表/回车/unicode）是正文最常见的合法转义，永远保持不动；
    - \b \f（退格/换页）单独出现时保留，但后跟更多字母时几乎必是 LaTeX（\beta、\frac），修复；
    - 其余反斜杠+字母（\cdot \sin \int \sum \sqrt \alpha \gamma \lambda \pi 等）是非法 JSON 转义，修复。
    注：\nabla \theta \rho 等以 n/t/r 开头的 LaTeX 无法与正文换行安全区分，交给 system prompt 要求双反斜杠保证。"""
    out = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == '\\' and i + 1 < n:
            nxt = s[i + 1]
            if nxt == '\\':
                out.append('\\\\')
                i += 2
                continue
            if nxt.isalpha():
                j = i + 1
                while j < n and s[j].isalpha():
                    j += 1
                letters = s[i + 1:j]
                first = letters[0]
                if first in ('n', 't', 'r', 'u') or (first in ('b', 'f') and len(letters) == 1):
                    out.append(s[i:j])   # 保留合法转义（换行/制表/回车/unicode/退格/换页）
                else:
                    out.append('\\\\' + letters)   # LaTeX 命令 → 双反斜杠
                i = j
                continue
        out.append(c)
        i += 1
    return ''.join(out)

def parse_tool_args(raw):
    r"""宽松解析工具参数 JSON：模型有时把 LaTeX 反斜杠写成单反斜杠（\frac、\cdot），
    会导致 JSON 解析失败（\c 非法转义）或静默损毁（\f 被当换页符、\n 被当换行）。
    先规范反斜杠再解析，尽可能保住内容；正确性仍以 system prompt 要求双反斜杠为准。"""
    s = (raw or '').strip() or '{}'
    # 先规范化 LaTeX 反斜杠再解析（\frac 这类会被 json 静默解析成换页符，不能等解析失败才修）
    try:
        return json.loads(_fix_json_latex(s))
    except Exception:
        pass
    try:
        return json.loads(s)
    except Exception:
        return {}

def log_ai_chat(user, page, note_id, question, system_prompt, answer, reasoning, tool_names, changed, err, delta_count, elapsed_ms):
    """记录一次 AI 对话的输入输出（用于复盘/优化 prompt）。纯旁路写入，失败不影响主流程。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO ai_chat_logs (user_id, page, note_id, question, system_prompt, answer, reasoning, tool_names, changed, err, delta_count, elapsed_ms) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (user['id'], page, note_id, str(question)[:2000], system_prompt,
                     str(answer or '')[:20000], str(reasoning or '')[:20000],
                     ','.join(tool_names)[:500], 1 if changed else 0, str(err or '')[:500], delta_count, elapsed_ms))
                conn.commit()
        finally:
            conn.close()
    except Exception:
        pass

@bp.route('/api/ai/chat', methods=['POST'])
@require_login
def ai_chat(user=None):
    cred = _ai_cred(user)
    if not cred['api_key']:
        return jsonify({'error': 'AI 服务未配置'}), 503
    if not (request.content_type and 'multipart/form-data' in request.content_type):
        _raw_body = request.get_json(silent=True)
        if _raw_body is not None and not isinstance(_raw_body, dict):
            return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    data, images, chat_file = _parse_chat_request()
    question = text_field(data, 'question').strip()
    if images and not question:
        question = '请描述这张图片的内容'
    if chat_file is not None and not question:
        question = '请阅读这份文件并总结要点'
    if not question or len(question) > 4000:
        return jsonify({'error': '问题需在 1-4000 字内'}), 400
    # AI 读文件（对账第 25 步切片 4）：复用 import 解析链在内存里解析成
    # 文字喂模型，不落盘、不建笔记草稿。解析失败（不支持类型/超大/损坏/
    # 扫描件 PDF）原样透传 import 的错误；配额只做只读拦截，不登记文件。
    file_ctx = ''
    if chat_file is not None:
        from quota import check_quota, quota_exceeded_response
        conn_q = get_conn()
        try:
            with conn_q.cursor() as cur:
                over = check_quota(cur, user['id'], len(chat_file['data']))
                if over:
                    return quota_exceeded_response(*over)
        finally:
            conn_q.commit()
            conn_q.close()
        from routes.import_routes import extract_file_bytes
        md, err = extract_file_bytes(chat_file['data'], chat_file['name'])
        if err:
            return jsonify({'error': err}), 400
        shown = md[:FILE_CTX_MAX]
        if len(md) > FILE_CTX_MAX:
            shown += '\n\n（文件内容过长，仅取前 2 万字）'
        file_ctx = "【用户上传的文件《%s》内容】\n%s" % (chat_file['name'], shown)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT ai_used, ai_quota_bonus, nickname FROM users WHERE id=%s", (user['id'],))
            u = cur.fetchone()
    finally:
        conn.close()
    used = u['ai_used'] if u else 0
    quota = FREE_AI_QUOTA + (u['ai_quota_bonus'] if u else 0)
    if used >= quota and not cred['unlimited']:
        return jsonify({'error': 'AI 额度已用完，可去知屿币商城兑换，或在 AI 设置里填自己的密钥', 'used': used, 'quota': quota}), 402
    # 长期记忆（第 5 项）：ai_memory.py 由另一工人提供 get_user_memory(conn, user_id) -> dict；
    # 导入失败 / 表不存在 / 读取异常都当记忆为空，不影响对话。
    memory_txt = ''
    try:
        from ai_memory import get_user_memory, confirmed_memory_text
        _mconn = get_conn()
        try:
            # 手动 JSON + 自动记忆已生效条目（自动抽取直接生效，
            # 旧待确认首次读取自动去重转正）；拒绝/删除的一概不注入
            parts = [_format_user_memory(get_user_memory(_mconn, user['id'])),
                     confirmed_memory_text(_mconn, user['id'])]
            _mconn.commit()
            memory_txt = '\n'.join(x for x in parts if x)[:2000]
        finally:
            _mconn.close()
    except Exception:
        memory_txt = ''
    # 检索相关笔记（支持指定笔记全文：note_id / 编辑页未保存草稿：draft_content）
    ctx = ai_search_context(user, question)
    note_ctx = ''
    note_row = None
    # 当前笔记全文上限：模型窗口 100w token，10 万字符（约 3-4 万 token）足够容纳绝大多数长笔记
    NOTE_CTX_MAX = 100000
    if data.get('draft_content'):
        note_ctx = f"【用户正在编辑的笔记最新草稿（未保存，以此为准）】\n{str(data.get('draft_content'))[:NOTE_CTX_MAX]}"
    elif data.get('note_id'):
        try:
            nid = int(data.get('note_id'))
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    # 当前笔记全文按 id（resources 切读：resources JOIN docs 过渡形态；
                    # 可见性以 resources 为准，content/attachment 仍取 docs）
                    if use_resources():
                        cur.execute("SELECT d.id, r.title, d.content, d.attachment, d.cover, d.public_id, r.user_id, r.visibility FROM resources r JOIN docs d ON d.id=r.id WHERE d.id=%s AND (r.visibility='public' OR r.user_id=%s) AND r.deleted_at IS NULL", (nid, user['id']))
                    else:
                        cur.execute("SELECT id, title, content, attachment, cover, public_id, user_id, visibility FROM docs WHERE id=%s AND trashed_at IS NULL AND (visibility='public' OR user_id=%s)", (nid, user['id']))
                    nr = cur.fetchone()
            finally:
                conn2.close()
            if nr:
                note_row = nr
                note_ctx = f"【用户正在阅读的笔记《{nr['title']}》（ID: {nr['id']}）全文】\n{nr['content'][:NOTE_CTX_MAX]}"
        except Exception:
            pass
    elif data.get('note_key') or data.get('note_slug'):
        # 阅览室 /docs/:key、笔记阅读页 /notes/:key：按 public_id 读当前笔记全文（兼容旧 slug/数字 id）
        try:
            key = str(data.get('note_key') or data.get('note_slug') or '').strip()
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    # 当前笔记全文按 key（resources 切读：resources JOIN docs 过渡形态；
                    # public_id/slug 仍按 docs 匹配，可见性以 resources 为准）
                    if use_resources():
                        cur.execute("SELECT d.id, r.title, d.content, d.attachment, d.cover, d.public_id, r.user_id, r.visibility FROM resources r JOIN docs d ON d.id=r.id WHERE (d.public_id=%s OR d.slug=%s OR CAST(r.id AS CHAR)=%s) AND (r.visibility='public' OR r.user_id=%s) AND r.deleted_at IS NULL", (key, key, key, user['id']))
                    else:
                        cur.execute("SELECT id, title, content, attachment, cover, public_id, user_id, visibility FROM docs WHERE (public_id=%s OR slug=%s OR CAST(id AS CHAR)=%s) AND trashed_at IS NULL AND (visibility='public' OR user_id=%s)", (key, key, key, user['id']))
                    nr = cur.fetchone()
            finally:
                conn2.close()
            if nr:
                note_row = nr
                note_ctx = f"【用户正在阅读的笔记《{nr['title']}》（ID: {nr['id']}）全文】\n{nr['content'][:NOTE_CTX_MAX]}"
        except Exception:
            pass
    # 当前笔记带图片时：把图走视觉模型后的描述也放进上下文，让 AI 能看懂笔记里的图
    if note_row:
        _note_img_txt = _describe_note_images(note_row, user_id=user['id'])
        if _note_img_txt:
            note_ctx += f"\n\n{_note_img_txt}"
    # 用户上传的图片：视觉模型先识别成文字，再喂给主模型（主模型走 Responses API，不直接收图）
    image_ctx = ''
    if images:
        _descs = []
        for _i, _du in enumerate(images, 1):
            _d = _describe_image(_du, user_id=user['id'])
            _descs.append(f"第{_i}张图：{_d}" if _d else f"第{_i}张图：（无法识别）")
        image_ctx = "【用户上传的图片（视觉模型 deepseek-chat 识别结果）】\n" + "\n".join(_descs)
    # 页面感知：告诉 AI 用户当前在哪个页面，从而给出对应的动作指引
    page = text_field(data, 'page').strip()
    # 会话标识（客户端传的聊天会话 id，可选）：挂起确认记录绑上它，确认时对不上会话返回 403
    session_id = str(data.get('session_id') or '').strip() or None
    page_hint = ''
    if page == 'notes-square':
        page_hint = ("用户当前在「笔记广场」浏览公开笔记。若用户想找某篇笔记或让你推荐，"
                     "下方【知识库相关笔记】即检索到的候选，回答里用「打开《标题》」这样的指引方便用户点开对应笔记。")
    elif page == 'note-reader':
        page_hint = "用户当前正在阅读一篇笔记（见【用户正在阅读的笔记】）。可以总结要点、讲解难点、回答疑问；不要编造该笔记没有的内容。"
    elif page == 'docs-reader':
        page_hint = ("用户当前在「阅览室」阅读自己的笔记（见【用户正在阅读的笔记】，注意 ID）。你拥有 read_note / save_draft / write_note / navigate，可直接修改这篇笔记："
                     "用户要求修改（改表格/文字/格式/重写等）时，必须调用工具，不要输出【原内容】【新内容】标记文本；"
                     "默认用 save_draft（note_id 传当前 ID，content 传修改后的完整 Markdown）存草稿让用户到编辑器确认；仅当用户明确说「直接保存/直接改/不用预览/直接应用」才用 write_note 直接写入。"
                     "上下文全文不完整时先 read_note 取全文再改。只改用户要求的部分，其他一字不改。"
                     "发现格式问题（竖排文本、LaTeX 缺失、列表混乱等）主动修复为规范 Markdown；用户说『把 X 变成表格』就转成规范表格语法（| 列1 | 列2 | / | --- | --- | / | 值 | 值 |），表格内公式用 $...$。"
                     "用户问『有没有问题/检查一下/看看这篇』时先列出问题不要改；用户同意（「改吧/修吧/都改/修复/帮我改好」）后立即执行：read_note 读全文 → save_draft 修改 → navigate 跳 /edit/{id}，一次改完所有问题，不要问『要改哪些』。"
                     "工具执行后一句话说明改了什么、在哪确认。若只是补充新增内容且不便整篇重写，输出待新增 Markdown 片段，末尾单独一行【知屿应用：追加到末尾】；只回答不修改则正常回答。")
    elif page == 'editor':
        cur_note_id = data.get('note_id')
        page_hint = ("用户当前在「笔记编辑器」编辑一篇笔记（见【用户正在编辑的笔记最新草稿】）。按用户意图处理："
                     f"你正在编辑的笔记 ID 为 {cur_note_id or '未知'}。当用户要求读取/修改当前笔记时，一律以该 ID 为准："
                     "需要全文时 read_note(note_id=当前笔记 ID)；严禁 search_note 搜索或读取其他笔记，也不要把内容加入其他笔记。"
                     "若草稿内容异常（比如看起来像对话记录而非笔记正文），仍以当前笔记数据库中的正式内容为准。"
                     "当用户要求新建笔记或写与当前笔记无关的内容时，直接新建/书写即可，无需读取当前笔记，也不要把内容加入当前笔记。"
                     "插入/追加/补充新内容：只输出要插入的 Markdown 片段（含正确编号），不输出整篇、不解释、不用 ```markdown 包裹，末尾单独一行【知屿操作：插入】。"
                     "编号从当前笔记实际章节延续：新笔记从 ## 1. 开始；已有笔记从最后一个章节号 +1 继续；禁止使用其他笔记的编号（如凭空从 12 开始）。"
                     "只输出笔记正文，禁止夹带对话、建议、征询语句（如『如果你确定…回复「新建」即可』『需要的话…』）或解释性文字。"
                     "修改/重写/整理现有内容：用 save_draft 工具（note_id 传当前笔记 ID，content 传修改后的完整笔记，未改部分原样保留）让用户确认；"
                     "若直接输出修改内容而未用工具，末尾单独一行【知屿操作：修改】。"
                     "修改前若不确定笔记最新全文（本地草稿可能过期），先 read_note 取当前笔记最新再改，不要基于过期草稿。"
                     "若用户要求修改/设置笔记标题（如『标题改成 xxx』『把标题改为…』），末尾单独一行【知屿标题：新标题】声明（新标题写在冒号后），与【知屿操作】声明行并列。"
                     "回答与笔记无关的问题时，末尾单独一行【知屿操作：回答】。声明行不要附带任何其他文字。")
    system = ("你是「知屿」知识库的 AI 助手。用户问「你是什么模型」时回答「知屿 AI 助手」，不暴露底层模型名、不自称其他厂商模型。"
              "你拥有站内工具：navigate（跳转页面）、search_note（全文检索标题+正文，返回临时编号）、propose_note_draft（出新笔记草稿卡等用户确认）、send_message（发私信）、delete_note（删除笔记，执行前会弹确认框）；阅览室场景还有 read_note / save_draft / write_note；"
              "还有 list_notes（按文件夹列笔记，可分页遍历指定范围）、create_folder（新建文件夹，同名自动复用）、move_notes_to_folder（批量移动笔记进文件夹，会先弹确认框让用户确认）、library_stats / count_notes（笔记总数、按文件夹/分类统计、近 7 天新增）、summarize_note（摘要）、outline_note（提纲）、generate_questions（出题进题库：按笔记/按主题/联网搜资料出草稿题，卡片确认后才入库）、find_duplicates（找重复/矛盾）、organize_by_topic（按主题整理）、draft_note（给已有笔记写修改草稿）、propose_note_draft（新笔记草稿卡）。"
              "所有修改笔记的操作（save_draft / write_note）都只存草稿、不直接改正式笔记，用户会在编辑器红绿 diff 确认后才保存；用户提出这类请求必须调用工具完成，不要只说「我无法操作」。"
              "用户只给标题要打开笔记时：先 search_note 搜到编号再 navigate（跳 /notes/编号），不要反问用户要 ID；搜不到才说明。"
              "优先用【知识库相关笔记】的片段回答；片段没有相关信息就用自己的知识回答并说明。回答简洁有条理。"
              "回答依据了笔记内容时，在正文里自然提一句篇名即可，不要自己列「参考来源/引用」清单、不要写编号，系统会在文末附依据。"
              "回答时结合你当前所在页面：若附带了【用户正在阅读/编辑的笔记】，围绕这篇笔记展开；其他页面问题正常回答即可。"
              "表格必须用规范 Markdown 表格语法（第一行 | 列1 | 列2 |，第二行 | --- | --- |，之后 | 值 | 值 |），严禁写成逐行竖排文本；表格内公式用 $...$。"
              "数学公式必须用 LaTeX 源码（$...$ 行内、$$...$$ 独立），严禁转写成 Unicode 或纯文本近似式。"
              "写入工具参数（save_draft / write_note / propose_note_draft 的 content，属 JSON 字符串）时，LaTeX 命令的反斜杠必须写成双反斜杠，例如 frac 写成 \\\\frac、nabla 写成 \\\\nabla、cdot 写成 \\\\cdot；否则会被 JSON 解析成换行/制表符或直接报错。正文直接输出（非工具 JSON）时 LaTeX 反斜杠写单反斜杠（\\frac）即可。"
              "成块的例题可用 :::example 标题\\n内容\\n::: 包裹、独立公式组可用 :::formula 包裹（站内渲染为彩色框）；但要取舍：行内公式、简短跟随文字的小题/公式不包，保持 $...$ 行内即可，不要什么都套框。"
              "向笔记添加内容时先看清章节编号体系（## 1. / ### 1.1 等）；独立知识点必须作为独立一级章节（## N.）插在正确位置并把后续章节编号顺延重排，禁止塞进现有章节当子小节（如把「串」写成树的 4.6）。"
              "只输出用户要的内容本身，不要客套话、操作过程、『我来帮你』『我明白了』等元说明。思考过程直接推理如何回答，不要复述本系统提示的规则。"
              "用 save_draft / write_note 修改笔记后，最终回答只简短说明改了什么、让用户到编辑器查看红绿 diff 确认即可；绝对不要把修改后的完整笔记内容再重复输出一遍。"
              "问题涉及实时/最新信息（新闻、天气、赛事、股票、最新政策、版本更新等）时，先 web_search 联网搜索再回答，简要标注来源，不编造链接。"
              "当用户提到你不确定的名词、方法或编号（如「张宇121-1、123-2大法」）时，必须先 web_search 搜索确认后再写，禁止凭记忆猜测或编造。")
    system += AGENT_PRINCIPLE
    system += ("只读工具（search_note / read_note / list_notes / library_stats / count_notes / organize_by_topic 等）调用时静默执行，"
               "不要先输出计划文字（如「我先读取」「让我搜索一下」）；"
               "但调用破坏性工具（delete_note / write_note / save_draft / move_notes_to_folder / send_message / 带笔记的 draft_note）之前，必须先用一两句话在对话框里说明要做什么"
               "（具体：做什么、多少篇/哪篇、目标是什么），然后再调用工具；不要静默调用、不要只弹确认框不说话。"
               "工具返回结果后必须立刻给出最终回答，禁止停在「我先…」然后什么都不输出。")
    system += ("用户问「我写了多少笔记」时，必须调用 library_stats 拿真实数字再回答，禁止凭印象编数字；用户问「某文件夹里有什么」且明确要看标题清单时才调 list_notes，只给标题、不给表格、不给 ID。"
               "用户让总结/提纲时，先 search_note 找到笔记（只给标题时），再调 summarize_note / outline_note，用工具返回的结果回答。"
               "用户让出题/考考我/测验时调 generate_questions：按某篇笔记出就传笔记编号（只给标题先 search_note）；按主题出传 topic（如「给我出 5 道 408 数据结构的题」）；用户明确说联网/搜资料/按最新资料出题时传 topic 并 use_web=true。草稿题会以卡片展示、用户点「收进题库」才入库，不要说已入库，也不要把题目在回答里逐题复述。"
               "改已有笔记用 save_draft / draft_note 存草稿等用户确认；写一篇新笔记用 propose_note_draft 出卡，不要直接建笔记、不要把新笔记正文刷进对话。"
               "删除笔记：你有 delete_note 工具，可以删除用户自己的笔记。用户明确要求删除某篇笔记（「删掉这篇/删除《标题》/把这篇删了」）时，先 search_note 按标题找到编号再调 delete_note（note_ref 传编号）；用户没明确说删哪篇时，先问清楚，不要猜；没有用户明确要求时，不要调用 delete_note。删除后进回收站保留 30 天可恢复，执行前提醒用户，删完告诉用户已删除哪篇。只能删用户自己的笔记。"
               "文件夹管理：你有 create_folder（新建文件夹）和 move_notes_to_folder（批量移动笔记进文件夹）工具。用户说「把 XX 都收进一个文件夹 / 把关于 XX 的笔记移到 XX 文件夹」时：必须调用 move_notes_to_folder 工具完成移动，不要只输出建议表格/计划/「建议新建文件夹」之类的文字而不调工具；先用 search_note / organize_by_topic / list_notes 找到相关笔记（或直接按分类），再调 move_notes_to_folder（传 note_refs 列表、keyword 或 category 任选一种；folder_name 从用户的话里取，没有明确名字时按主题起一个；目标文件夹不存在时会自动新建，不用先调 create_folder）。调用前先一句话说明（找到多少篇、移到哪个文件夹），例如「找到 29 篇关于智能小车的笔记，移到「智能小车」文件夹」。批量移动会先弹确认框让用户确认（显示篇数和文件夹名），用户确认后才真正执行；不要在回答里编造已移动。用户只说「建个 XX 文件夹」时调 create_folder（重名自动复用）。"
               "用户上传了图片时，【用户上传的图片】里已有视觉模型的识别结果，直接据此回答，不要说你看不到图。"
               "用户上传了文件时，【用户上传的文件】里是解析后的文件全文，直接据此回答，不要说你看不到文件。"
               "【笔记盘点摘要铁律】用户问「我有什么笔记」「我写了多少笔记」「某文件夹里有什么」「帮我盘点一下笔记」这类问题时，只给一段摘要：总数、按文件夹/分类的篇数、最近几篇的标题；绝不输出全量清单、绝不输出表格、绝不逐篇列出全部标题。总数/分布一律调 library_stats 拿真实数字，禁止凭印象编数字；不要调 list_notes 全量遍历。"
               "【ID 永不出现】回答里永远不出现任何笔记 ID：不输出数字 ID、不输出 public_id、不输出任何形式的标识符或编号；ID 是产品内部的东西，用户不关心。工具返回的 N1、N2… 只是你调用 read_note / navigate 等工具时用的临时编号，只出现在工具参数里，绝不写进给用户看的回答；用户问某篇笔记的具体内容时，先用编号调 read_note 再回答，也只讲内容、不提编号和 ID。")
    if memory_txt:
        system += "\n\n【用户的长期记忆】\n" + memory_txt + "\n回答时按这里的偏好、风格和学习进度来，不要重复问已知的信息。"
    # 宠物性格（2026-12-11 六只改版）：领养了宠物，AI 对话带它的性格；
    # 查不到/表不存在就跳过，绝不拖垮对话主流程。
    try:
        from routes.pet_routes import pet_personality_prompt
        _pconn = get_conn()
        try:
            with _pconn.cursor() as _pcur:
                _pet_prompt = pet_personality_prompt(_pcur, user['id'])
        finally:
            _pconn.close()
        if _pet_prompt:
            system += "\n\n" + _pet_prompt
    except Exception:
        pass
    if page_hint:
        system += "\n\n" + page_hint
    history = data.get('history') or []
    history_txt = ''
    if isinstance(history, list) and history:
        parts = []
        for h in history[-6:]:
            if not isinstance(h, dict):
                continue
            role = '用户' if h.get('role') == 'user' else '助手'
            parts.append(f"{role}：{str(h.get('content', ''))[:500]}")
        history_txt = "对话历史：\n" + "\n".join(parts) + "\n\n"
    user_msg = history_txt + f"知识库相关笔记：\n\n" + ("\n\n---\n\n".join(f"【{c['title']}】（{c['type']}）\n{c['snippet']}" for c in ctx) if ctx else "（未检索到相关笔记）") + \
               (f"\n\n{note_ctx}" if note_ctx else "") + (f"\n\n{image_ctx}" if image_ctx else "") + (f"\n\n{file_ctx}" if file_ctx else "") + f"\n\n用户问题：{question}"
    # ai_chat 走 DeepSeek Responses API：deepseek-v4-flash + 服务端联网搜索 web_search + function 工具
    # 引用呈现：工具真读过的笔记 id（read_note/摘要/提纲/出题），
    # 与检索上下文、当前笔记一起喂 select_citations 判定真依据。
    tool_read_ids = []

    def _citations_for(answer_text):
        try:
            from ai_citations import select_citations
            return select_citations(user['id'], question, answer_text, ctx,
                                    current_note=note_row,
                                    tool_read_ids=tool_read_ids)
        except Exception:
            return []

    def _track_tool_read(name, args):
        if name in ('read_note', 'summarize_note', 'outline_note', 'quiz_note'):
            try:
                row = _resolve_note_row(user, args)
                if row:
                    tool_read_ids.append(row['id'])
                    if all(c['id'] != row['id'] for c in ctx):
                        ctx.append({'id': row['id'], 'title': row['title'],
                                    'type': row.get('type') or '',
                                    'snippet': '', 'content': row.get('content') or '',
                                    'public_id': row.get('public_id') or '',
                                    'user_id': row.get('user_id'),
                                    'visibility': row.get('visibility') or 'private'})
            except Exception:
                pass

    stream = bool(data.get('stream'))
    q_note_id = data.get('note_id')

    # 额度原子预留（六走 C）：进模型前先条件扣 1 次，失败退回；
    # mark_used 保留名字兼容下方调用，现为「已预留则什么都不做」。
    _reserved = {'done': False}

    def reserve_quota():
        if cred['unlimited'] or _reserved['done']:
            return True
        if _reserve_ai_quota(user['id'], quota):
            _reserved['done'] = True
            return True
        return False

    def refund_quota():
        if _reserved['done']:
            _reserved['done'] = False
            _refund_ai_quota(user['id'])

    def mark_used():
        pass  # 已在 reserve_quota 时扣过，不重复扣

    if stream:
        def sse_gen():
            _clear_draft_stash()
            t0 = time.time()
            answer_buf = ''
            reasoning_buf = ''
            delta_count = 0
            tool_names = []
            err_txt = ''
            changed = False
            if not reserve_quota():
                yield f"data: {json.dumps({'error': 'AI 额度已用完，可去知屿币商城兑换，或在 AI 设置里填自己的密钥'}, ensure_ascii=False)}\n\n"
                return
            try:
                # Responses API 无状态：input 每轮重建完整列表（初始 user 消息 + 历轮 function_call / function_call_output）
                input_items = [{'role': 'user', 'content': user_msg}]
                charge = True   # 服务端明确失败（response.failed）时不扣费
                truncated = False  # response.incomplete：回答被截断
                pending_confirm = False  # 本轮有破坏性工具被挂起：发完 confirm_required 就结束 SSE
                seen_tool_calls = set()  # 重复调用拦截（同工具同参数只执行一次）
                # 真 agent 循环：模型自己决定调不调工具、调哪个、调几次，
                # 结果回喂直到它直接回答；harness 只封顶轮次（8）与守安全底线。
                for _round in range(8):
                    resp_payload = {
                        'model': cred['model_id'],
                        'instructions': system,
                        'input': input_items,
                        'tools': _tools_for(cred),
                        'tool_choice': 'auto',
                        'temperature': 0.7,
                        'reasoning': {'effort': 'high'},  # 深度思考并流式展示（用户要好的结果，可接受等待）
                        'stream': True,
                    }
                    req2 = urllib.request.Request(
                        DEEPSEEK_RESPONSES_URL,
                        data=json.dumps(resp_payload).encode('utf-8'),
                        headers={'Content-Type': 'application/json', 'Authorization': f"Bearer {cred['api_key']}"},
                        method='POST',
                    )
                    tool_calls = []  # [{call_id, name, arguments}]
                    reasoning_items = []  # thinking 模式要求 reasoning 原样回传，否则下一轮 400
                    saw_reasoning = False
                    with urllib.request.urlopen(req2, timeout=180) as resp:
                        for raw in resp:
                            line = raw.decode('utf-8', errors='ignore').strip()
                            if not line.startswith('data:'):
                                continue
                            data = line[5:].strip()
                            if not data:
                                continue
                            try:
                                obj = json.loads(data)
                            except Exception:
                                continue
                            ev = obj.get('type') or ''
                            if ev == 'response.output_text.delta':
                                d = re.sub(r'\\+([a-zA-Z])', r'\\\1', obj.get('delta') or '')
                                answer_buf += d
                                delta_count += 1
                                # 逐 token 流式（打字机）
                                yield f"data: {json.dumps({'delta': d}, ensure_ascii=False)}\n\n"
                            elif ev == 'response.reasoning_text.delta':
                                r = obj.get('delta') or ''
                                if r:
                                    saw_reasoning = True
                                    reasoning_buf += r
                                    yield f"data: {json.dumps({'reasoning': r}, ensure_ascii=False)}\n\n"
                            elif ev == 'response.output_item.done':
                                item = obj.get('item') or {}
                                if item.get('type') == 'function_call':
                                    tool_calls.append({
                                        'call_id': item.get('call_id') or f'call_{len(tool_calls)}',
                                        'name': item.get('name') or '',
                                        'arguments': item.get('arguments') or '',
                                    })
                                elif item.get('type') == 'reasoning':
                                    reasoning_items.append(item)
                                elif item.get('type') == 'web_search_call':
                                    yield f"data: {json.dumps({'web_search': 'searching'}, ensure_ascii=False)}\n\n"
                            elif ev == 'response.web_search_call.searching':
                                yield f"data: {json.dumps({'web_search': 'searching'}, ensure_ascii=False)}\n\n"
                            elif ev == 'response.web_search_call.completed':
                                yield f"data: {json.dumps({'web_search': 'completed'}, ensure_ascii=False)}\n\n"
                            elif ev == 'response.incomplete':
                                # 输出被截断（如达 max_output_tokens）：标记，done 事件告知前端，避免半截回答被当完整版
                                truncated = True
                            elif ev == 'response.failed':
                                err = ((obj.get('response') or {}).get('error') or {})
                                err_msg = err.get('message') or err.get('code') or 'response.failed'
                                charge = False  # 服务端明确失败：不扣费
                                yield f"data: {json.dumps({'error': 'AI 服务错误: ' + str(err_msg)}, ensure_ascii=False)}\n\n"
                                return
                            # response.completed / response.incomplete：本轮回流结束，落到下方统一收尾
                    if not tool_calls:
                        # 无工具调用：最终回答（内容已逐 token 转发完）
                        if saw_reasoning:
                            yield f"data: {json.dumps({'reasoning_done': True}, ensure_ascii=False)}\n\n"
                        yield f"data: {json.dumps({'done': True, 'changed': changed, 'incomplete': truncated, 'context_notes': [{'id': c['id'], 'title': c['title'], 'type': c['type']} for c in ctx], 'citations': _citations_for(answer_buf)}, ensure_ascii=False)}\n\n"
                        break
                    # 执行工具：function_call 与执行结果 function_call_output 按顺序追加进 input_items
                    input_items.extend(reasoning_items)
                    for tc in tool_calls:
                        input_items.append({'type': 'function_call', 'call_id': tc['call_id'], 'name': tc['name'], 'arguments': tc['arguments']})
                    for tc in tool_calls:
                        name = tc['name']
                        tool_names.append(name)
                        args = parse_tool_args(tc['arguments'])
                        if _tool_needs_confirmation(name, args):
                            # 破坏性工具：不执行，先挂起；发 confirm_required 事件后结束本轮 SSE，
                            # 不把调用结果喂回模型、不让模型以为已执行；客户端弹确认框就是信号。
                            payload = _suspend_tool_call(user, session_id, name, args)
                            yield f"data: {json.dumps({'confirm_required': payload}, ensure_ascii=False)}\n\n"
                            pending_confirm = True
                            break
                        _track_tool_read(name, args)
                        if _is_duplicate_tool_call(seen_tool_calls, name, args):
                            result, chg = ('这个工具刚用同样的参数调过，结果就在上文里，'
                                           '不要重复调用；请用已有结果继续，或换个办法。'), False
                        else:
                            result, chg = run_ai_tool(name, args, user)
                        if chg:
                            changed = True
                        input_items.append({'type': 'function_call_output', 'call_id': tc['call_id'], 'output': result})
                        # 工具调用 chip：发给前端（read: 《标题》可折叠查看结果）
                        yield f"data: {json.dumps({'tool_call': {'id': tc['call_id'], 'name': name, 'label': tool_label(name, args, result), 'detail': (result or '')[:1500]}}, ensure_ascii=False)}\n\n"
                        # 出题草稿卡片：generate_questions 的草稿发给前端出卡，
                        # 用户点「收进题库」确认后才入库（工具细节本身不展示）
                        _qd = _pop_question_drafts(user['id'])
                        if _qd:
                            yield f"data: {json.dumps({'question_drafts': _qd}, ensure_ascii=False)}\n\n"
                        # 笔记草稿卡：只有模型调了 propose_note_draft 才有，
                        # 前端据此出卡等用户接受保存（提问回答永不出卡）
                        _nd = _pop_note_draft(user['id'])
                        if _nd:
                            yield f"data: {json.dumps({'note_draft': _nd}, ensure_ascii=False)}\n\n"
                        # 前端动作工具：把 action 事件推给前端执行（跳转）
                        if name == 'navigate':
                            yield f"data: {json.dumps({'action': {'type': 'navigate', 'to': to_public_path(str(args.get('to') or '/'), user)}}, ensure_ascii=False)}\n\n"
                    if pending_confirm:
                        # 挂起后不再继续工具循环：本轮 SSE 到此结束（不发 done 事件）
                        break
                else:
                    yield f"data: {json.dumps({'done': True, 'changed': changed, 'incomplete': truncated, 'context_notes': [{'id': c['id'], 'title': c['title'], 'type': c['type']} for c in ctx], 'citations': _citations_for(answer_buf)}, ensure_ascii=False)}\n\n"
            except urllib.error.HTTPError as e:
                detail = e.read().decode('utf-8', errors='ignore')[:300]
                err_txt = f'AI 服务错误: {e.code} {detail}'
                charge = False  # 服务端错误（5xx/429 等）没给出回答：不扣费；客户端断开（GeneratorExit）仍走 finally 扣费
                yield f"data: {json.dumps({'error': err_txt}, ensure_ascii=False)}\n\n"
            except Exception as e:
                err_txt = f'AI 服务异常: {str(e)}'
                charge = False
                yield f"data: {json.dumps({'error': err_txt}, ensure_ascii=False)}\n\n"
            finally:
                if charge:
                    mark_used()
                    try:
                        from ai_memory import schedule_extraction
                        schedule_extraction(user['id'], question, answer_buf)
                    except Exception:
                        pass
                else:
                    refund_quota()
                log_ai_chat(user, page, q_note_id, question, system, answer_buf, reasoning_buf, tool_names, changed, err_txt, delta_count, int((time.time() - t0) * 1000))
        return Response(sse_gen(), mimetype='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    # 非流式：同样支持工具调用循环（Responses API）
    _clear_draft_stash()
    if not reserve_quota():
        return jsonify({'error': 'AI 额度已用完，可去知屿币商城兑换，或在 AI 设置里填自己的密钥', 'used': used, 'quota': quota}), 402
    input_items = [{'role': 'user', 'content': user_msg}]
    answer = ''
    changed = False
    actions = []
    question_drafts = None
    note_draft = None
    seen_tool_calls = set()
    names = []
    t0n = time.time()
    truncated = False
    for _round in range(8):
        resp_payload = {
            'model': cred['model_id'],
            'instructions': system,
            'input': input_items,
            'tools': _tools_for(cred),
            'tool_choice': 'auto',
            'temperature': 0.7,
            'reasoning': {'effort': 'none'},  # 关闭思考：v4 思考极慢（默认 50s+），用户只要结果
            'stream': False,
        }
        req2 = urllib.request.Request(
            DEEPSEEK_RESPONSES_URL,
            data=json.dumps(resp_payload).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': f"Bearer {cred['api_key']}"},
            method='POST',
        )
        try:
            with urllib.request.urlopen(req2, timeout=180) as resp:
                result = json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            detail = e.read().decode('utf-8', errors='ignore')[:200]
            refund_quota()
            return jsonify({'error': f'AI 服务错误: {e.code} {detail}'}), 502
        except Exception as e:
            refund_quota()
            return jsonify({'error': f'AI 服务异常: {str(e)}'}), 502
        # Responses 层失败（HTTP 200 但 status=failed）：报错且不扣费
        if result.get('status') == 'failed':
            err = result.get('error') or {}
            refund_quota()
            return jsonify({'error': 'AI 服务错误: ' + str(err.get('message') or err.get('code') or 'response.failed')}), 502
        if result.get('status') == 'incomplete':
            truncated = True  # 输出被截断（如达 max_output_tokens）
        # 从 output 数组提取：message 文本（output_text 块）+ function_call
        tool_calls = []
        for item in result.get('output') or []:
            if item.get('type') == 'message':
                for c in item.get('content') or []:
                    if c.get('type') == 'output_text':
                        answer += c.get('text') or ''
            elif item.get('type') == 'function_call':
                tool_calls.append({
                    'call_id': item.get('call_id') or f'call_{len(tool_calls)}',
                    'name': item.get('name') or '',
                    'arguments': item.get('arguments') or '',
                })
        if not tool_calls:
            break
        # 执行工具：function_call 与 function_call_output 按顺序追加进 input_items
        for tc in tool_calls:
            input_items.append({'type': 'function_call', 'call_id': tc['call_id'], 'name': tc['name'], 'arguments': tc['arguments']})
        for tc in tool_calls:
            name = tc['name']
            names.append(name)
            args = parse_tool_args(tc['arguments'])
            if _tool_needs_confirmation(name, args):
                # 破坏性工具：不执行，先挂起；直接返回 confirm_required，让客户端弹确认框
                payload = _suspend_tool_call(user, session_id, name, args)
                mark_used()
                log_ai_chat(user, page, data.get('note_id'), question, system, answer, '', names, changed, '', 0, int((time.time() - t0n) * 1000))
                return jsonify({'answer': answer, 'confirm_required': payload, 'changed': changed,
                                'actions': actions,
                                'context_notes': [{'id': c['id'], 'title': c['title'], 'type': c['type']} for c in ctx], 'citations': []})
            _track_tool_read(name, args)
            if _is_duplicate_tool_call(seen_tool_calls, name, args):
                res_txt, chg = ('这个工具刚用同样的参数调过，结果就在上文里，'
                                '不要重复调用；请用已有结果继续，或换个办法。'), False
            else:
                res_txt, chg = run_ai_tool(name, args, user)
            if chg:
                changed = True
            _qd = _pop_question_drafts(user['id'])
            if _qd:
                question_drafts = _qd
            _nd = _pop_note_draft(user['id'])
            if _nd:
                note_draft = _nd
            input_items.append({'type': 'function_call_output', 'call_id': tc['call_id'], 'output': res_txt})
            if name == 'navigate':
                actions.append({'type': 'navigate', 'to': to_public_path(str(args.get('to') or '/'), user)})
        continue
    # 计数（自带密钥不扣平台额度，mark_used 内已判）
    mark_used()
    answer = re.sub(r'\\+([a-zA-Z])', r'\\\1', answer)  # \\sin -> \sin
    try:
        from ai_memory import schedule_extraction
        schedule_extraction(user['id'], question, answer)
    except Exception:
        pass
    log_ai_chat(user, page, data.get('note_id'), question, system, answer, '', names, changed, '', 0, int((time.time() - t0n) * 1000))
    return jsonify({'answer': answer, 'used': used + 1, 'quota': quota, 'changed': changed, 'truncated': truncated, 'actions': actions, 'question_drafts': question_drafts, 'note_draft': note_draft, 'context_notes': [{'id': c['id'], 'title': c['title'], 'type': c['type']} for c in ctx], 'citations': _citations_for(answer)})

@bp.route('/api/ai/tool-confirm', methods=['POST'])
@require_login
def ai_tool_confirm(user=None):
    """破坏性工具挂起确认：模型调 delete_note / write_note / save_draft 被挂起后，
    客户端用户点确认/取消调这里。confirm=true 真正执行（走 run_ai_tool，确认本身就是安全底线）；confirm=false 丢弃，不执行。记录一次性：无论确认还是取消，
    取出来就删掉，防重复执行。过期（10 分钟）返回 410；不存在返回 404；别人的记录返回 403。"""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        data = {}
    tool_call_id = str(data.get('tool_call_id') or '').strip()
    confirm = data.get('confirm')
    if not tool_call_id:
        return jsonify({'ok': False, 'error': 'expired_or_not_found', 'message': '这个确认已过期或不存在，再说一次让我重新来。'}), 404
    if confirm is not True and confirm is not False:
        return jsonify({'ok': False, 'error': 'invalid_request', 'message': '请求格式不对，请刷新后重试。'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, user_id, session_id, tool, args_json, flags_json, "
                "(created_at < NOW() - INTERVAL %s MINUTE) AS expired "
                "FROM ai_tool_confirmations WHERE tool_call_id=%s",
                (_TOOL_CONFIRM_TTL_MINUTES, tool_call_id))
            row = cur.fetchone()
            if not row:
                _cleanup_expired_confirmations(cur)
                conn.commit()
                return jsonify({'ok': False, 'error': 'expired_or_not_found', 'message': '这个确认已过期或不存在，再说一次让我重新来。'}), 404
            if row['user_id'] != user['id']:
                _cleanup_expired_confirmations(cur)
                conn.commit()
                return jsonify({'ok': False, 'error': 'forbidden', 'message': '这个确认不属于当前会话，没法在这里执行。'}), 403
            req_session = str(data.get('session_id') or '').strip() or None
            if row['session_id'] and req_session and row['session_id'] != req_session:
                _cleanup_expired_confirmations(cur)
                conn.commit()
                return jsonify({'ok': False, 'error': 'forbidden', 'message': '这个确认不属于当前会话，没法在这里执行。'}), 403
            if row['expired']:
                cur.execute("DELETE FROM ai_tool_confirmations WHERE tool_call_id=%s", (tool_call_id,))
                _cleanup_expired_confirmations(cur)
                conn.commit()
                return jsonify({'ok': False, 'error': 'expired_or_not_found', 'message': '这个确认已过期，再说一次让我重新来。'}), 410
            # 一次性：取出来就删掉（确认/取消都一样），防重复执行；
            # 并发两确认都读到记录时，DELETE 只成一家，另一家
            # rowcount=0 必须停手，不许双双执行（私信发两遍）
            cur.execute("DELETE FROM ai_tool_confirmations WHERE tool_call_id=%s", (tool_call_id,))
            if cur.rowcount != 1:
                conn.rollback()
                return jsonify({'ok': False, 'error': 'expired_or_not_found', 'message': '这个确认已过期或不存在，再说一次让我重新来。'}), 404
            _cleanup_expired_confirmations(cur)
        conn.commit()
    finally:
        conn.close()
    if confirm is not True:
        return jsonify({'ok': True, 'executed': False})
    try:
        args = json.loads(row['args_json'] or '{}')
    except Exception:
        args = {}
    if not isinstance(args, dict):
        args = {}
    try:
        flags = json.loads(row['flags_json'] or '{}')
    except Exception:
        flags = {}
    if not isinstance(flags, dict):
        flags = {}
    # 跟进消息用的摘要要在执行前算好：删除类工具执行完笔记已不在库里，之后再算就拿不到标题了
    _title, _summary = _pending_tool_summary(row['tool'], args, user)
    result, chg = run_ai_tool(row['tool'], args, user)
    if not chg:
        return jsonify({'ok': True, 'executed': False, 'message': result})
    follow_up = _generate_tool_follow_up(row['tool'], _summary, result,
                                        user_id=user['id'])
    return jsonify({'ok': True, 'executed': True, 'message': result, 'follow_up': follow_up})


@bp.route('/api/ai/propose-study-plan', methods=['POST'])
@require_login
def ai_propose_study_plan(user=None):
    """AI 制定计划：按目标分析用户自己的笔记库，返回计划方案（不建计划）。
    body: {goal*, deadline?('YYYY-MM-DD')}。只读，不写库；建计划由前端在用户
    确认方案后调已有 POST /api/plans。"""
    data = request.get_json(silent=True) or {}
    goal = str(data.get('goal') or '').strip()
    if not goal:
        return jsonify({'error': '请填写学习目标'}), 400
    if len(goal) > 100:
        return jsonify({'error': '目标不能超过 100 字'}), 400
    proposal = _propose_study_plan(user, goal, data.get('deadline'))
    return jsonify({'proposal': proposal})


@bp.route('/api/ai/suggestions', methods=['GET'])
@require_login
def ai_suggestions(user=None):
    """AI 对话页开场推荐卡片：基于用户自己的最近笔记生成。

    返回 3 条，每条带一个「做什么」（提示词）和一段真实正文摘录（供卡片预览），
    这样卡片不是装饰图，点一下就是对着自己笔记的真实提问。
    """
    uid = user['id']
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 开场推荐卡片取最近笔记（resources 切读：resources JOIN docs 过渡形态；
            # 行集/排序以 resources 为准，正文/type/public_id 仍取 docs）
            if use_resources():
                cur.execute("""SELECT d.id, d.public_id, r.title, d.type, d.content FROM resources r JOIN docs d ON d.id=r.id
                    WHERE r.user_id = %s AND r.deleted_at IS NULL AND d.content IS NOT NULL AND d.content <> ''
                    ORDER BY r.updated_at DESC LIMIT 8""", (uid,))
            else:
                cur.execute("""SELECT id, public_id, title, type, content FROM docs
                    WHERE user_id = %s AND trashed_at IS NULL AND content IS NOT NULL AND content <> ''
                    ORDER BY updated_at DESC LIMIT 8""", (uid,))
            docs = cur.fetchall()
    finally:
        conn.close()

    def excerpt(content):
        txt = str(content or '')
        for ch in ('#', '*', '`', '>', '[', ']', '(', ')', '!', '|', '-', '='):
            txt = txt.replace(ch, ' ')
        txt = ' '.join(txt.split())
        return txt[:60] + ('…' if len(txt) > 60 else '')

    def first_image(content):
        """从 markdown 正文里抽第一张图片地址，作为卡片缩略图（没有则返回空）。"""
        m = re.search(r'!\[[^\]]*\]\(([^)\s]+)', str(content or ''))
        if not m:
            return ''
        url = m.group(1).strip()
        if url.startswith('http') or url.startswith('/uploads/'):
            return url
        return ''

    cards = []
    if docs:
        for i, d in enumerate(docs[:3]):
            title = d['title'] or '这篇笔记'
            acts = ['帮我总结要点', '帮我出几道题', '用更简单的话讲一遍']
            acts_en = ['Summarize key points', 'Make questions for me',
                       'Explain it more simply']
            cards.append({
                'icon': ['list', 'help', 'chat'][i % 3],
                'action': acts[i % 3],
                'action_en': acts_en[i % 3],
                'title': title,
                'desc': excerpt(d['content']),
                'thumb': first_image(d['content']),
                'prompt': f"{acts[i % 3]}：{title}",
                'prompt_en': f"{acts_en[i % 3]}: {title}",
                'doc_id': d['id'],
                'public_id': d['public_id'],
            })
    # 笔记不足时补通用卡片（双语字段同口径，英文界面不漏中文标签）
    fallback = [
        {'icon': 'book-open', 'action': '总结整理', 'action_en': 'Summarize', 'title': '近期笔记', 'title_en': 'Recent notes', 'desc': '把最近几篇笔记的要点汇总成一份复习提纲', 'desc_en': 'Turn your recent notes into a review outline', 'prompt': '把我最近的笔记要点汇总成一份复习提纲', 'prompt_en': 'Turn the key points of my recent notes into a review outline'},
        {'icon': 'search', 'action': '检索问答', 'action_en': 'Search & ask', 'title': '问知识库', 'title_en': 'Ask your notes', 'desc': '基于我的笔记回答问题，并指出出处', 'desc_en': 'Answer from my notes and cite the source', 'prompt': '基于我的笔记回答：我记过哪些重点？', 'prompt_en': 'Based on my notes: what key points have I written down?'},
        {'icon': 'pencil', 'action': '生成笔记', 'action_en': 'Draft a note', 'title': '新主题', 'title_en': 'New topic', 'desc': '给一个主题，AI 起一份 Markdown 草稿', 'desc_en': 'Give a topic and AI drafts a Markdown note', 'prompt': '帮我新建一篇笔记，主题是：', 'prompt_en': 'Help me write a new note about: '},
    ]
    for f in fallback:
        if len(cards) >= 3:
            break
        cards.append(f)
    return jsonify({'cards': cards[:3]})


@bp.route('/api/ai/logs', methods=['GET'])
@require_login
def ai_logs(user=None):
    # AI 对话日志（管理员查看，用于复盘 prompt 效果）
    if user['role'] != 'admin':
        return jsonify({'error': '无权限'}), 403
    try:
        limit = max(1, min(int(request.args.get('limit', 20)), 100))
    except Exception:
        limit = 20
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT l.id, l.user_id, u.username, l.page, l.note_id, l.question, l.answer, l.reasoning, l.tool_names, "
                "l.changed, l.err, l.delta_count, l.elapsed_ms, l.created_at "
                "FROM ai_chat_logs l LEFT JOIN users u ON u.id = l.user_id ORDER BY l.id DESC LIMIT %s", (limit,))
            rows = cur.fetchall()
    finally:
        conn.close()
    return jsonify({'logs': rows})

# ── AI 改写（edit-suggest）：一次返回与流式共用的 prompt / 清洗 / 计费 ──
# 流式端点见 ai_edit_suggest_stream（专用无工具流式通道，不复用 /api/ai/chat，
# 避免对话 agent 的工具调用副作用）。
_EDIT_SUGGEST_SYSTEM = (
        '你是「知屿」知识库的 AI 编辑助手，帮用户在笔记编辑器里修改 Markdown 笔记。'
        '用户会提供【笔记上下文】（整篇 Markdown 源码）、【选中内容】（可能为空）和【修改指令】。'
        '你必须只输出一个 JSON 对象（不要输出任何解释、Markdown 代码块包裹或客套话），格式：'
        '{"edits": [{"target": "...", "replacement": "..."}]}。'
        '其中 target 是笔记中【原文】的一段（作为定位锚点，前端用它精确找到修改位置），'
        'replacement 是这段内容修改后的【完整替换文本】。'
        '规则：'
        '1. target 必须逐字取自【笔记上下文】，可以是单行、多行、公式或表格的原文，'
        '   必须足够独特以便前端能唯一匹配（最好包含标题行或前几行上下文），不要截断在句子中间；'
        '   如果是【新增】场景，target 填插入位置前面的一小段原文锚点（如上一小节标题行或最后一行），'
        '   replacement 填「锚点原文 + 要新增的内容」。'
        '2. 一处指令可能对应多处修改（如"两个表格都没显示对"）→ 输出多个 edit，每处一个。'
        '3. 除被修改的局部外，replacement 里的其余文字必须与 target 逐字一致，禁止润色、扩写未被要求的部分；'
        '   纯新增内容则直接追加在锚点后。'
        '4. 【编号规则】新增小节标题必须带正确的整数编号：看上下文里已有 ## 编号顺序，'
        '   新节编号 = 前一个已存在小节编号 + 1（如前面是 ## 2、二倍角公式，新节写 ## 3、半角公式）；'
        '   插入在中间时同理（如在 2 和 3 之间插入就写 3）；禁止 2.5、2.1、3.1 这类非整数编号；'
        '   公式条目编号（1）（2）（3）… 严格按已有格式，每个条目单独一行、空行分隔。'
        '5. 数学公式必须用 LaTeX 源码（$...$ 行内，$$...$$ 独立），命令用单反斜杠'
        '（如 \\frac、\\sin、\\sqrt、\\alpha），绝对禁止双反斜杠。'
        '6. 新增/修改内容的 Markdown 结构必须与笔记已有格式一致（同款 ## 标题、编号风格、公式写法）。'
        '7. 如果指令不明确或没有需要修改的地方，输出 {"edits": []}。'
        '8. 【每个 edit 必须独立】target 必须取自【原始】笔记上下文，禁止把其它 edit 的修改结果写进 target 或 replacement；'
        '多个 edit 的 target 之间不要重叠、不要互相包含。'
        '9. 【范围严格对应】replacement 的范围必须与 target 完全对应：target 覆盖哪些原文，replacement 就只替换哪些，'
        '不要把 target 之前或之后的原文（如下一行、下一个段落）写进 replacement，也不要在 replacement 末尾重复后面的原文；'
        '如果多处需要修改，就把每处写成独立的 edit，各自只覆盖自己的那一小段。'
        '10. 【空笔记】如果【笔记上下文】为空（新笔记/空白页），target 填空字符串 ""，replacement 填要写入的完整 Markdown 内容，只输出一个 edit。'
        '11. 【同位置追加合并】如果要往同一位置（如文末、某个小节末尾）追加多条内容（多个例题、多行公式、多条要点），'
        '必须合并成【一个】edit（replacement 里按顺序包含全部新增内容），'
        '禁止拆成多个 target 相同或重叠的 edit——前端一个位置只能展示一个修改块，重叠会导致部分修改看不见。'
        '12. 【例题/公式框：取舍】成块的例题可用 :::example 标题\\n内容\\n::: 包裹，独立的公式组可用 :::formula 包裹'
        '（站内会渲染成彩色框，格式与代码块类似）；但要取舍：行内公式、简短跟随文字的小题/公式不包，保持 LaTeX 行内即可，不要什么都套框。'
)

_EDIT_SUGGEST_EMPTY_CTX_SUFFIX = (
    ' 注意：当前【笔记上下文】为空，这是一篇全新的空白笔记。'
    '你直接生成完整的 Markdown 正文（可用 ## 小节标题、要点列表、LaTeX 公式用 $...$ / $$...$$ 源码），'
    '输出正文本身即可；不要输出 JSON、不要输出解释、不要用 ```markdown 包裹。'
)


def _edit_suggest_user_msg(instruction, target, note_ctx):
    """改写 user 消息（一次返回与流式共用同一份输入）。"""
    user_msg = ''
    if note_ctx:
        user_msg += '【笔记上下文】\n' + note_ctx + '\n\n'
    user_msg += '【选中内容】\n' + (target if target else '（未选中任何内容，请自行定位全文中的修改点）') + '\n\n'
    user_msg += '【修改指令】\n' + instruction
    return user_msg


def _clean_edit_suggest_edits(raw, note_ctx):
    """解析改写模型输出 JSON → 清洗后的 edits 列表（一次返回与流式共用同一套规则）。
    JSON 解析失败时抛 ValueError（一次返回端点按原有行为转 502；流式端点转 error 帧）。
    无有效 edit 时返回 []。"""
    m = re.search(r'\{.*\}', raw, re.S)
    data_out = json.loads(m.group(0)) if m else {}
    edits = data_out.get('edits') if isinstance(data_out, dict) else None
    if not isinstance(edits, list):
        return []
    if len(edits) > 20:
        edits = edits[:20]
    cleaned = []
    for e in edits:
        if not isinstance(e, dict):
            continue
        t = str(e.get('target') or '').strip()
        r = str(e.get('replacement') or '').strip()
        if not r:
            continue
        # 空笔记场景：target 为空表示整篇新增（仅当笔记上下文为空时允许）
        if not t and note_ctx.strip():
            continue
        # AI 常把 LaTeX 写成双反斜杠，归一为单反斜杠
        r = re.sub(r'\\+([a-zA-Z])', r'\\\1', r)
        cleaned.append({'target': t, 'replacement': r})
    return cleaned


def _reserve_ai_quota(user_id, quota):
    """原子预留一次平台额度：剩最后 1 次时两个并行提问只许一个进门。

    此前是先查 used<quota、答完再 +1，并行两问都过检查、双双扣费
    超出额度。改成条件 UPDATE 一步到位；上游失败再 _refund 退回。
    返回 True=预留成功（已扣），False=额度已满。"""
    try:
        conn2 = get_conn()
        try:
            with conn2.cursor() as cur:
                cur.execute(
                    "UPDATE users SET ai_used = ai_used + 1 "
                    "WHERE id=%s AND ai_used < %s", (user_id, quota))
                ok = cur.rowcount == 1
            conn2.commit()
            return ok
        finally:
            conn2.close()
    except Exception:
        return False


def _refund_ai_quota(user_id):
    """预留后上游失败：退回一次（不低于 0）。"""
    try:
        conn2 = get_conn()
        try:
            with conn2.cursor() as cur:
                cur.execute(
                    "UPDATE users SET ai_used = GREATEST(ai_used - 1, 0) "
                    "WHERE id=%s", (user_id,))
            conn2.commit()
        finally:
            conn2.close()
    except Exception:
        pass


def _bump_ai_used(user):
    """AI 额度 +1（失败静默吞掉，与一次返回端点原有行为一致）。
    自带密钥走自己账，不扣平台额度。"""
    if _ai_cred(user)['unlimited']:
        return
    try:
        conn2 = get_conn()
        try:
            with conn2.cursor() as cur:
                cur.execute('UPDATE users SET ai_used = ai_used + 1 WHERE id=%s', (user['id'],))
            conn2.commit()
        finally:
            conn2.close()
    except Exception:
        pass


@bp.route('/api/ai/edit-suggest', methods=['POST'])
@require_login
def ai_edit_suggest(user=None):
    # AI 编辑建议：返回「锚点 + 修改后文本」列表（Cursor 式，可多处修改）。
    # 前端用 target（原文锚点）在全文里定位，展示红绿 diff，逐个接受/拒绝。
    cred = _ai_cred(user)
    if not cred['api_key']:
        return jsonify({'error': 'AI 服务未配置'}), 503
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    instruction = text_field(data, 'instruction').strip()
    target = text_field(data, 'target').strip()
    note_ctx = text_field(data, 'context')[:100000]
    if not instruction:
        return jsonify({'error': '请输入修改指令'}), 400
    if len(instruction) > 500:
        return jsonify({'error': '修改指令太长了（最多 500 字）'}), 400
    # 模型窗口 100w token，10 万字符（约 3-4 万 token）足够容纳绝大多数长笔记全文，无需头尾截断
    # target 可为空：表示未选中任何内容 → AI 自己定位全文中的修改/插入点（可多处）
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT ai_used, ai_quota_bonus FROM users WHERE id=%s', (user['id'],))
            u = cur.fetchone()
    finally:
        conn.close()
    used = u['ai_used'] if u else 0
    quota = FREE_AI_QUOTA + (u['ai_quota_bonus'] if u else 0)
    if used >= quota and not cred['unlimited']:
        return jsonify({'error': 'AI 额度已用完，可去知屿币商城兑换，或在 AI 设置里填自己的密钥', 'used': used, 'quota': quota}), 402
    _reserved = False
    if not cred['unlimited']:
        if not _reserve_ai_quota(user['id'], quota):
            return jsonify({'error': 'AI 额度已用完，可去知屿币商城兑换，或在 AI 设置里填自己的密钥', 'used': used, 'quota': quota}), 402
        _reserved = True

    def _refund():
        if _reserved:
            _refund_ai_quota(user['id'])
    system = _EDIT_SUGGEST_SYSTEM
    user_msg = _edit_suggest_user_msg(instruction, target, note_ctx)

    # 空笔记（新页面，无任何原文）：target 锚点模型不适用，直接生成完整正文返回给前端写入
    if not note_ctx.strip():
        sys_full = system + _EDIT_SUGGEST_EMPTY_CTX_SUFFIX
        payload_full = {
            'model': cred['model_id'],
            'instructions': sys_full,
            'input': [{'role': 'user', 'content': user_msg}],
            'temperature': 0.5,
            'reasoning': {'effort': 'none'},
            'stream': False,
        }
        req_full = urllib.request.Request(
            DEEPSEEK_RESPONSES_URL,
            data=json.dumps(payload_full).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + cred['api_key']},
            method='POST',
        )
        try:
            with urllib.request.urlopen(req_full, timeout=90) as resp:
                result_full = json.loads(resp.read().decode('utf-8'))
            raw_full = ''
            for item in result_full.get('output') or []:
                if item.get('type') == 'message':
                    for c in item.get('content') or []:
                        if c.get('type') == 'output_text':
                            raw_full += c.get('text') or ''
            raw_full = raw_full.strip()
            raw_full = re.sub(r'\\+([a-zA-Z])', r'\\\1', raw_full)  # \\sin -> \sin
            if not raw_full:
                _refund()
                return jsonify({'error': 'AI 没有返回有效内容，请换个说法重试'}), 422
        except urllib.error.HTTPError as e:
            detail = e.read().decode('utf-8', errors='ignore')[:200]
            _refund()
            return jsonify({'error': 'AI 服务错误: ' + str(e.code) + ' ' + detail}), 502
        except Exception as e:
            _refund()
            return jsonify({'error': 'AI 服务异常: ' + str(e)}), 502
        return jsonify({'content': raw_full, 'used': used + 1, 'quota': quota})

    payload = {
        'model': cred['model_id'],
        'instructions': system,
        'input': [{'role': 'user', 'content': user_msg}],
        'temperature': 0.4,
        'reasoning': {'effort': 'none'},
        'text': {'format': {'type': 'json_object'}},
        'stream': False,
    }
    req = urllib.request.Request(
        DEEPSEEK_RESPONSES_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + cred['api_key']},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            result = json.loads(resp.read().decode('utf-8'))
        raw = ''
        for item in result.get('output') or []:
            if item.get('type') == 'message':
                for c in item.get('content') or []:
                    if c.get('type') == 'output_text':
                        raw += c.get('text') or ''
        raw = raw.strip()
        # 解析 JSON（容错：去掉可能的外层 ```json 包裹 / 提取首个 {…}）；清洗规则见 _clean_edit_suggest_edits
        cleaned = _clean_edit_suggest_edits(raw, note_ctx)
        if not cleaned:
            _refund()
            return jsonify({'error': 'AI 没有返回有效的修改方案，请换个说法重试', 'raw': raw[:300]}), 422
    except urllib.error.HTTPError as e:
        detail = e.read().decode('utf-8', errors='ignore')[:200]
        _refund()
        return jsonify({'error': 'AI 服务错误: ' + str(e.code) + ' ' + detail}), 502
    except Exception as e:
        _refund()
        return jsonify({'error': 'AI 服务异常: ' + str(e)}), 502
    return jsonify({'edits': cleaned, 'used': used + 1, 'quota': quota})


@bp.route('/api/ai/edit-suggest/stream', methods=['POST'])
@require_login
def ai_edit_suggest_stream(user=None):
    # AI 改写流式：专用无工具流式通道（不对 /api/ai/chat 复用，避免对话 agent 的工具调用副作用）。
    # 帧格式与 /api/ai/chat stream:true 同一套客户端消费约定（07 §2.19）：
    # text/event-stream，每帧 `data: {JSON}\\n\\n`，按 key 分发——
    #   {delta: string} 原文增量（有上下文时是 JSON 文本、空笔记时是 Markdown），一句句往外蹦；
    #   {done: true, edits|content, used, quota} 终帧，带权威解析结果（delta 只作进度展示，
    #     客户端以终帧为准，不要自己拼 JSON）；
    #   {error: string} 流内失败（上游失败/截断/无有效产出），发完即结束，无 done 帧。
    # 计费与超时/取消与 chat 流式一致：urlopen 超时 180s；只有成功终帧才扣一次额度
    # （finally 里扣，与 chat 的 charge 标志同款）；服务端明确失败不扣；客户端断开
    # （GeneratorExit）时已交付的部分增量视为已消费，仍扣一次；任何失败都不写库——
    # 本端点本来就不写笔记，只动 ai_used。
    # 开场校验（503/400/402）与一次返回端点一致，都是普通 JSON，不进流。
    cred = _ai_cred(user)
    if not cred['api_key']:
        return jsonify({'error': 'AI 服务未配置'}), 503
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    instruction = text_field(data, 'instruction').strip()
    target = text_field(data, 'target').strip()
    note_ctx = text_field(data, 'context')[:100000]
    if not instruction:
        return jsonify({'error': '请输入修改指令'}), 400
    if len(instruction) > 500:
        return jsonify({'error': '修改指令太长了（最多 500 字）'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT ai_used, ai_quota_bonus FROM users WHERE id=%s', (user['id'],))
            u = cur.fetchone()
    finally:
        conn.close()
    used = u['ai_used'] if u else 0
    quota = FREE_AI_QUOTA + (u['ai_quota_bonus'] if u else 0)
    if used >= quota and not cred['unlimited']:
        return jsonify({'error': 'AI 额度已用完，可去知屿币商城兑换，或在 AI 设置里填自己的密钥', 'used': used, 'quota': quota}), 402
    empty_ctx = not note_ctx.strip()
    system = _EDIT_SUGGEST_SYSTEM
    if empty_ctx:
        system = system + _EDIT_SUGGEST_EMPTY_CTX_SUFFIX
    payload = {
        'model': cred['model_id'],
        'instructions': system,
        'input': [{'role': 'user', 'content': _edit_suggest_user_msg(instruction, target, note_ctx)}],
        'temperature': 0.5 if empty_ctx else 0.4,
        'reasoning': {'effort': 'none'},
        'stream': True,
    }
    if not empty_ctx:
        payload['text'] = {'format': {'type': 'json_object'}}
    req = urllib.request.Request(
        DEEPSEEK_RESPONSES_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + cred['api_key']},
        method='POST',
    )

    def sse_gen():
        # 原子预留（六走 C）：剩最后 1 次并行两问只许一个进门，失败退款
        if not cred['unlimited'] and not _reserve_ai_quota(user['id'], quota):
            yield f"data: {json.dumps({'error': 'AI 额度已用完，可去知屿币商城兑换，或在 AI 设置里填自己的密钥'}, ensure_ascii=False)}\n\n"
            return
        charge = True  # 服务端明确失败时置 False，finally 退款；其余情况已预留扣费
        raw = ''
        truncated = False  # response.incomplete：输出被截断，终帧不发、按失败处理
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                for line_raw in resp:
                    line = line_raw.decode('utf-8', errors='ignore').strip()
                    if not line.startswith('data:'):
                        continue
                    data_s = line[5:].strip()
                    if not data_s:
                        continue
                    try:
                        obj = json.loads(data_s)
                    except Exception:
                        continue
                    ev = obj.get('type') or ''
                    if ev == 'response.output_text.delta':
                        d = re.sub(r'\\+([a-zA-Z])', r'\\\1', obj.get('delta') or '')
                        raw += d
                        yield f"data: {json.dumps({'delta': d}, ensure_ascii=False)}\n\n"
                    elif ev == 'response.incomplete':
                        truncated = True
                    elif ev == 'response.failed':
                        err = ((obj.get('response') or {}).get('error') or {})
                        err_msg = err.get('message') or err.get('code') or 'response.failed'
                        charge = False
                        yield f"data: {json.dumps({'error': 'AI 服务错误: ' + str(err_msg)}, ensure_ascii=False)}\n\n"
                        return
            # 流结束：解析并终帧（与一次返回同一套清洗规则）
            if truncated:
                # 截断的 JSON 拼不出完整 edits，半截结果不能当完整版发：按失败处理，不扣费
                charge = False
                yield f"data: {json.dumps({'error': 'AI 返回内容不完整，请重试', 'raw': raw[:300]}, ensure_ascii=False)}\n\n"
                return
            if empty_ctx:
                content = re.sub(r'\\+([a-zA-Z])', r'\\\1', raw.strip())
                if not content:
                    charge = False
                    yield f"data: {json.dumps({'error': 'AI 没有返回有效内容，请换个说法重试'}, ensure_ascii=False)}\n\n"
                    return
                yield f"data: {json.dumps({'done': True, 'content': content, 'used': used + 1, 'quota': quota}, ensure_ascii=False)}\n\n"
            else:
                try:
                    edits = _clean_edit_suggest_edits(raw, note_ctx)
                except ValueError:
                    charge = False
                    yield f"data: {json.dumps({'error': 'AI 没有返回有效的修改方案，请换个说法重试', 'raw': raw[:300]}, ensure_ascii=False)}\n\n"
                    return
                if not edits:
                    charge = False
                    yield f"data: {json.dumps({'error': 'AI 没有返回有效的修改方案，请换个说法重试', 'raw': raw[:300]}, ensure_ascii=False)}\n\n"
                    return
                yield f"data: {json.dumps({'done': True, 'edits': edits, 'used': used + 1, 'quota': quota}, ensure_ascii=False)}\n\n"
        except urllib.error.HTTPError as e:
            detail = e.read().decode('utf-8', errors='ignore')[:200]
            charge = False
            yield f"data: {json.dumps({'error': 'AI 服务错误: ' + str(e.code) + ' ' + detail}, ensure_ascii=False)}\n\n"
        except Exception as e:
            charge = False
            yield f"data: {json.dumps({'error': 'AI 服务异常: ' + str(e)}, ensure_ascii=False)}\n\n"
        finally:
            if not charge and not cred['unlimited']:
                _refund_ai_quota(user['id'])
    return Response(sse_gen(), mimetype='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})
