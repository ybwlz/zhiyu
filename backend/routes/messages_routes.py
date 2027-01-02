# -*- coding: utf-8 -*-
"""私信 / 群聊 / AI 官方账号回复；P2-28：群管理、文件消息、typing、在线、已读回执"""
from flask import Blueprint, request, jsonify
import json
import os
import re
import secrets
import time
import urllib.request
import pymysql

from pymysql.cursors import DictCursor

from config import DEEPSEEK_API_KEY, DEEPSEEK_RESPONSES_MODEL, DEEPSEEK_RESPONSES_URL, FREE_AI_QUOTA, UPLOAD_FOLDER
from db import get_conn
from quota import (check_quota, find_file_by_sha256, quota_exceeded_response,
                   register_file, release_file, sha256_bytes,
                   storage_path_to_url)
from auth import require_login
from signed_uploads import rewrite_content, sign_url, strip_signatures
from utils import notify, text_field
from mentions import notify_mentions

bp = Blueprint('messages', __name__)

# ── 轻量内存态（P2-28）：typing 与在线不建表、不上 Redis；单进程够用，
# 重启即丢（typing 丢了无所谓，在线 30 秒内靠心跳重建）。gunicorn 多 worker
# 下各 worker 各自记一份，属已知限制，见 docs 备注。
_typing = {}      # {('d', lo, hi) | ('g', gid): {user_id: expiry_epoch}}
_presence = {}    # {user_id: last_seen_epoch}
TYPING_TTL = 5
PRESENCE_TTL = 30


def _now():
    return time.time()


def _group_access_error(cur, gid, uid):
    """点开群聊时的失效明说：群已解散 404、被移出/不在群里 403。
    以前两种都回 403「你不是群成员」，前端只能误报「没加载出来」，
    用户点 @ 通知进来一脸懵还以为是网络问题。"""
    cur.execute("SELECT id FROM chat_groups WHERE id=%s", (gid,))
    if not cur.fetchone():
        return jsonify({'error': '这个群已经解散了'}), 404
    cur.execute("SELECT id FROM chat_group_members WHERE group_id=%s AND user_id=%s",
                (gid, uid))
    if not cur.fetchone():
        return jsonify({'error': '你已不在这个群里了'}), 403
    return None

def _mark_presence(uid):
    _presence[uid] = _now()


def _is_online(uid):
    return _now() - _presence.get(uid, 0) <= PRESENCE_TTL


def _online_shown(cur, uid, viewer_id=None):
    """在线状态是否对 viewer 可见：本人照常，online_visible 关则藏。"""
    if viewer_id is not None and viewer_id == uid:
        return _is_online(uid)
    if not _is_online(uid):
        return False
    cur.execute("SELECT online_visible FROM users WHERE id=%s", (uid,))
    row = cur.fetchone()
    return bool(row and row['online_visible'])


def _my_friend_remark(cur, uid, peer_id):
    """我给对方的好友备注（单向私有）：只在双方仍是 accepted 好友时
    才带，陈旧备注行（已删好友等）不泄露；对方看不到我给他的备注。"""
    cur.execute(
        "SELECT fr.remark FROM friend_remarks fr "
        "JOIN friendships f ON f.status='accepted' AND "
        "((f.user_id=%s AND f.friend_id=%s) OR (f.user_id=%s AND f.friend_id=%s)) "
        "WHERE fr.user_id=%s AND fr.friend_id=%s LIMIT 1",
        (uid, peer_id, peer_id, uid, uid, peer_id))
    row = cur.fetchone()
    return (row or {}).get('remark') or ''


def _typing_key_direct(a, b):
    lo, hi = (a, b) if a < b else (b, a)
    return ('d', lo, hi)


def _history_page_params(default_limit):
    """聊天历史分页参数：?limit=N&before=<消息id>。

    无 before = 拉最新一页（打开会话，标已读）；带 before = 加载比它
    更早的一页（翻历史，不标已读）。旧调用不传参时 default_limit 与
    旧上限一致（单聊 500/群聊 200），只是改取最新那批而非最旧那批，
    响应形状不变、messages 仍升序。参数写坏一律回退默认，不报错。
    返回 (limit, before_id_or_None)；取 limit+1 条判 has_more。
    """
    try:
        limit = int(request.args.get('limit') or default_limit)
    except (TypeError, ValueError):
        limit = default_limit
    limit = max(1, min(500, limit))
    before = None
    raw_before = request.args.get('before')
    if raw_before is not None and str(raw_before).strip() != '':
        try:
            before = int(raw_before)
            if before <= 0:
                before = None
        except (TypeError, ValueError):
            before = None
    return limit, before


def _page_meta(rows_desc, limit):
    """rows_desc 为倒序取的 limit+1 条；裁成 limit 条升序并算游标。"""
    has_more = len(rows_desc) > limit
    rows = list(reversed(rows_desc[:limit]))
    next_before = rows[0]['id'] if (has_more and rows) else None
    return rows, has_more, next_before


def _set_typing(key, uid):
    _typing.setdefault(key, {})[uid] = _now() + TYPING_TTL


def _get_typing(key, exclude_uid=None):
    """返回 key 下未过期的 typing 用户 id 列表（不含 exclude_uid）"""
    now = _now()
    users = _typing.get(key) or {}
    alive = {u: exp for u, exp in users.items() if exp > now}
    if alive:
        _typing[key] = alive
    elif key in _typing:
        del _typing[key]
    return [u for u in alive if u != exclude_uid]


# ── 文件上传（P2-28）：白名单 + 魔数 + 20MB，与 import_routes.py 同款做法 ──
CHAT_FILE_EXT = {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'txt', 'md', 'zip',
                 'png', 'jpg', 'jpeg', 'gif', 'webp'}
CHAT_FILE_MAX = 20 * 1024 * 1024
CHAT_URL_RE = re.compile(r'^/uploads/chat/[0-9a-f]{16}\.[a-z0-9]+$')

# 语音消息（2026-12-28 核真补齐，此前只有 text/file）：录音走同一
# 上传口 kind=voice，时长 1-60 秒、文件 ≤5MB，格式按魔数认
# webm/ogg/mp3/wav/m4a/mp4/aac（浏览器 MediaRecorder 常见产出：
# Chrome/Edge webm、Safari mp4/m4a、Firefox ogg）。
VOICE_EXT = {'webm', 'ogg', 'mp3', 'wav', 'm4a', 'mp4', 'aac'}
VOICE_MAX = 5 * 1024 * 1024
VOICE_MIN_SECONDS = 1
VOICE_MAX_SECONDS = 60
VOICE_MIME = {'webm': 'audio/webm', 'ogg': 'audio/ogg',
              'mp3': 'audio/mpeg', 'wav': 'audio/wav',
              'm4a': 'audio/mp4', 'mp4': 'audio/mp4',
              'aac': 'audio/aac'}


def _detect_audio_format(head):
    """按魔数识别音频真实格式，认不出回 None（同图片口径，
    保存后缀以内容为准，文件名后缀不可信）。"""
    if head.startswith(b'\x1a\x45\xdf\xa3'):
        return 'webm'
    if head.startswith(b'OggS'):
        return 'ogg'
    if head.startswith(b'RIFF') and len(head) >= 12 and head[8:12] == b'WAVE':
        return 'wav'
    if head.startswith(b'ID3') or (
            len(head) >= 2 and head[0] == 0xFF
            and head[1] in (0xFB, 0xF3, 0xF2)):
        return 'mp3'
    if len(head) >= 2 and head[0] == 0xFF and head[1] in (0xF1, 0xF9):
        return 'aac'
    if len(head) >= 12 and head[4:8] == b'ftyp':
        brand = head[8:12]
        if brand.startswith(b'M4A') or brand.startswith(b'M4B'):
            return 'm4a'
        if brand[:3] in (b'iso', b'mp4', b'avc', b'das'):
            return 'mp4'
    return None


def _voice_duration(value):
    """时长归一：1-60 的整数秒，坏值回 None。"""
    if isinstance(value, bool):
        return None
    try:
        dur = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    if dur < VOICE_MIN_SECONDS or dur > VOICE_MAX_SECONDS:
        return None
    return dur


def _check_chat_magic(ext, head):
    if ext in ('docx', 'pptx', 'xlsx', 'zip') and not head.startswith(b'PK\x03\x04'):
        return False
    if ext == 'pdf' and not head.startswith(b'%PDF'):
        return False
    if ext == 'png' and not head.startswith(b'\x89PNG'):
        return False
    if ext in ('jpg', 'jpeg') and not head.startswith(b'\xff\xd8\xff'):
        return False
    if ext == 'gif' and not head.startswith(b'GIF8'):
        return False
    if ext == 'webp' and not (head.startswith(b'RIFF') and len(head) >= 12 and head[8:12] == b'WEBP'):
        return False
    return True


def _detect_image_format(head):
    """按魔数识别图片真实格式，返回 png/jpg/gif/webp，认不出返回 None。

    文件名后缀不可信：手机相册选图（imageQuality 重压）会把 PNG
    压成 JPEG，但文件名仍保留原 .png 后缀——以后缀验魔数会误杀
    这种图。保存后缀以内容为准。
    """
    if head.startswith(b'\x89PNG'):
        return 'png'
    if head.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if head.startswith(b'GIF8'):
        return 'gif'
    if head.startswith(b'RIFF') and len(head) >= 12 and head[8:12] == b'WEBP':
        return 'webp'
    return None


def _save_chat_file(file, user_id=None, voice_duration=None):
    """校验并落盘聊天文件，返回 (url, name, size, mime) 或 (None, error)。
    配额接线：内容哈希去重（命中则复用已有文件、不计费）；新内容先查
    配额再落盘；超额时 err 为 {'quota': (used, limit)}，调用方按 07 纪律
    回 quota_exceeded。user_id 为 None 时跳过配额接线（兼容旧调用）。"""
    orig_name = (file.filename or '').strip()
    if not orig_name:
        return None, '请先选择文件'
    ext = orig_name.rsplit('.', 1)[-1].lower() if '.' in orig_name else ''
    is_voice = voice_duration is not None
    if is_voice:
        if _voice_duration(voice_duration) is None:
            return None, '语音时长需在 1-60 秒内'
        if ext not in VOICE_EXT:
            return None, '语音只支持 webm/ogg/mp3/wav/m4a/mp4/aac 格式'
    elif ext not in CHAT_FILE_EXT:
        return None, '不支持的文件类型'
    try:
        file.stream.seek(0, os.SEEK_END)
        fsize = file.stream.tell()
        file.stream.seek(0)
    except Exception:
        fsize = 0
    if is_voice and fsize > VOICE_MAX:
        return None, '语音不能超过 5MB，请录短一点'
    if fsize > CHAT_FILE_MAX:
        return None, '文件不能超过 20MB'
    if fsize == 0:
        return None, '文件为空'
    try:
        head = file.stream.read(12)
        file.stream.seek(0)
    except Exception:
        head = b''
    if is_voice:
        real_ext = _detect_audio_format(head)
        if real_ext is None:
            return None, '这段语音文件损坏或不是真正的音频，请重新录'
        ext = real_ext
    elif ext in ('png', 'jpg', 'jpeg', 'gif', 'webp'):
        # 图片：按魔数识别真实格式，保存后缀以内容为准（见 _detect_image_format）。
        # 只有内容完全不认、不是任何已知图片时，才报“文件损坏”。
        real_ext = _detect_image_format(head)
        if real_ext is None:
            return None, '文件损坏或不是真正的 %s 文件' % ext
        ext = real_ext
    elif not _check_chat_magic(ext, head):
        return None, '文件损坏或不是真正的 %s 文件' % ext
    # 配额接线：读出字节算哈希（≤20MB，已在上游限流）；去重命中直接复用
    try:
        file.stream.seek(0)
        data = file.stream.read()
    except Exception:
        data = b''
    if len(data) != fsize:
        fsize = len(data)
    digest = sha256_bytes(data)
    mime = VOICE_MIME[ext] if is_voice else (file.mimetype or '')
    if user_id is not None:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                dup = find_file_by_sha256(cur, digest)
                if dup:
                    register_file(cur, user_id, digest, fsize, mime,
                                  dup['storage_path'])
                    conn.commit()
                    meta = {'url': sign_url(storage_path_to_url(dup['storage_path'])),
                            'name': orig_name, 'size': fsize,
                            'mime': mime}
                    if is_voice:
                        meta['duration'] = _voice_duration(voice_duration)
                    return meta, None
                over = check_quota(cur, user_id, fsize)
                if over:
                    return None, {'quota': over}
        finally:
            conn.close()
    chat_dir = os.path.join(UPLOAD_FOLDER, 'chat')
    os.makedirs(chat_dir, exist_ok=True)
    fname = secrets.token_hex(8) + '.' + ext
    try:
        file.stream.seek(0)
    except Exception:
        pass
    file.save(os.path.join(chat_dir, fname))
    if user_id is not None:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                register_file(cur, user_id, digest, fsize, mime, 'chat/' + fname)
            conn.commit()
        finally:
            conn.close()
    meta = {'url': sign_url('/uploads/chat/' + fname), 'name': orig_name,
            'size': fsize, 'mime': mime}
    if is_voice:
        meta['duration'] = _voice_duration(voice_duration)
    return meta, None


def _validate_attachment(att):
    """文件消息附件校验：只认本站 chat 目录下的随机名。返回 (ok, error)。"""
    if not isinstance(att, dict):
        return False, '附件格式错误'
    url = strip_signatures(str(att.get('url') or ''))
    att['url'] = url
    name = str(att.get('name') or '')
    size = att.get('size')
    if not CHAT_URL_RE.match(url):
        return False, '附件链接非法'
    if not name or len(name) > 200:
        return False, '附件名非法'
    if not isinstance(size, int) or size <= 0 or size > CHAT_FILE_MAX:
        return False, '附件大小非法'
    return True, None


def _validate_voice_attachment(att):
    """语音附件校验：本站 chat 音频 + 时长 1-60 秒 + ≤5MB。
    归一 duration/mime 后返回 (ok, error)。"""
    if not isinstance(att, dict):
        return False, '语音格式错误，请重新录'
    url = strip_signatures(str(att.get('url') or ''))
    att['url'] = url
    if not CHAT_URL_RE.match(url):
        return False, '语音链接非法，请重新录'
    ext = url.rsplit('.', 1)[-1].lower()
    if ext not in VOICE_EXT:
        return False, '语音只支持 webm/ogg/mp3/wav/m4a/mp4/aac 格式'
    size = att.get('size')
    if not isinstance(size, int) or isinstance(size, bool) \
            or size <= 0 or size > VOICE_MAX:
        return False, '语音不能超过 5MB，请录短一点'
    dur = _voice_duration(att.get('duration'))
    if dur is None:
        return False, '语音时长需在 1-60 秒内'
    att['duration'] = dur
    att['mime'] = VOICE_MIME[ext]
    if not str(att.get('name') or ''):
        att['name'] = '语音.' + ext
    return True, None


def _voice_owner_ok(cur, att, uid):
    """语音只能发自己上传的：files 首传者是本人。防把别人发来的
    语音附件原样转发给第三人（链接在手也不行）。"""
    rel = att['url'][len('/uploads/'):]
    cur.execute("SELECT 1 FROM files WHERE storage_path=%s "
                "AND owner_user_id=%s LIMIT 1", (rel, uid))
    return bool(cur.fetchone())


RECALL_WINDOW_SECONDS = 120  # 撤回时限 2 分钟（App 无撤回口径，取通用值）


def _recalled_placeholder(row, viewer_id=None):
    if viewer_id is not None and row.get('sender_id') == viewer_id:
        return '你撤回了一条消息'
    nick = row.get('nickname')
    return ('%s 撤回了一条消息' % nick) if nick else '对方撤回了一条消息'


CLIENT_MSG_ID_RE = re.compile(r'^[A-Za-z0-9_-]{8,64}$')


def _client_msg_id(data):
    """发送幂等编号：没带回 (None, None) 老行为不变；带了就得是
    8-64 位字母数字_-，写坏 400 明说，不静默当没带（否则重发
    照样重复，用户还以为防住了）。"""
    raw = data.get('client_msg_id')
    if raw is None or raw == '':
        return None, None
    if not isinstance(raw, str) or not CLIENT_MSG_ID_RE.match(raw):
        return None, (jsonify({'error': '消息编号不对，请重新发送'}), 400)
    return raw, None


def _find_client_msg(cur, table, sender_id, client_msg_id):
    if not client_msg_id:
        return None
    cur.execute("SELECT id, receiver_id FROM messages WHERE sender_id=%s "
                "AND client_msg_id=%s LIMIT 1", (sender_id, client_msg_id)) \
        if table == 'messages' else cur.execute(
            "SELECT id, group_id AS receiver_id FROM group_messages "
            "WHERE sender_id=%s AND client_msg_id=%s LIMIT 1",
            (sender_id, client_msg_id))
    return cur.fetchone()


def _shape_msg(row, viewer_id=None):
    """给消息行补 kind/attachment（旧行无这两列时默认 text）。
    已撤回行只回占位文案：原文与附件一律遮蔽，id/时间/已读原样保留
    （分页游标不乱、已读不回退）。"""
    if row.get('recalled_at'):
        row['recalled_at'] = str(row['recalled_at'])
        row['kind'] = 'recalled'
        row['attachment'] = None
        row['content'] = _recalled_placeholder(row, viewer_id)
        return row
    row['recalled_at'] = None
    kind = row.get('kind') or 'text'
    att = row.get('attachment')
    if isinstance(att, str):
        try:
            att = json.loads(att)
        except Exception:
            att = None
    row['kind'] = kind
    if isinstance(att, dict) and att.get('url'):
        att = dict(att)
        att['url'] = sign_url(att['url'])
    row['attachment'] = att
    if row.get('content'):
        row['content'] = rewrite_content(row['content'])
    return row


def _recalled_since_param():
    """撤回增量水位 ?recalled_since=YYYY-MM-DD HH:MM:SS（服务端时间）。

    轮询只拉最新一页，已翻到的更早消息不在最新页里，对方撤回后
    旧气泡一直留原文（需重进才变占位）。客户端把上次响应带的
    server_time 作为水位传回，服务端回这之后撤回的占位增量，
    客户端原地替换不跳位。没带参数回 (None, None) 行为不变；
    写坏回 (None, 400 响应) 说人话，不静默当没撤回。
    """
    raw = request.args.get('recalled_since')
    if raw is None or raw == '':
        return None, None
    import datetime as _dt
    try:
        _dt.datetime.strptime(raw, '%Y-%m-%d %H:%M:%S')
    except (TypeError, ValueError):
        return None, (jsonify(
            {'error': '撤回水位不对，应该是年-月-日 时:分:秒'}), 400)
    return raw, None


def _server_now(cur):
    cur.execute("SELECT CAST(NOW() AS CHAR) AS t")
    return cur.fetchone()['t']


def _recalled_increment(cur, table, where_sql, params, since, viewer_id):
    """水位之后撤回的占位增量（只回 id/占位/时间，原文附件不回）。

    水位回退 2 秒重叠：秒级时间戳边界上刚撤回的不漏，客户端
    原地替换幂等，重复收到无妨。
    """
    if not since:
        return []
    cur.execute(
        "SELECT m.id, m.sender_id, CAST(m.recalled_at AS CHAR) "
        "AS recalled_at, CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 "
        "THEN '已注销用户' ELSE u.nickname END AS nickname "
        "FROM " + table + " m LEFT JOIN users u ON u.id = m.sender_id "
        "WHERE " + where_sql + " AND m.recalled_at IS NOT NULL "
        "AND m.recalled_at >= %s - INTERVAL 2 SECOND "
        "ORDER BY m.recalled_at, m.id LIMIT 200",
        list(params) + [since])
    return [{'id': r['id'], 'kind': 'recalled',
             'content': _recalled_placeholder(r, viewer_id),
             'recalled_at': r['recalled_at']} for r in cur.fetchall()]


@bp.route('/api/messages/upload', methods=['POST'])
@require_login
def message_upload(user=None):
    """聊天文件上传（图片也可走这里；图片消息仍保留旧的 /api/upload/image 路径）。"""
    file = request.files.get('file')
    if not file:
        return jsonify({'error': '请先选择文件'}), 400
    voice_duration = None
    if str(request.form.get('kind') or '') == 'voice':
        voice_duration = request.form.get('duration')
        if _voice_duration(voice_duration) is None:
            return jsonify({'error': '语音时长需在 1-60 秒内'}), 400
    meta, err = _save_chat_file(file, user['id'],
                                voice_duration=voice_duration)
    if isinstance(err, dict) and 'quota' in err:
        return quota_exceeded_response(*err['quota'])
    if err:
        return jsonify({'error': err}), 400
    return jsonify(meta)


@bp.route('/api/messages', methods=['POST'])
@require_login
def message_send(user=None):
    data = request.get_json(silent=True) or {}
    to_key = str(data.get('to_user_id') or '').strip()
    content = strip_signatures(text_field(data, 'content').strip())
    kind = str(data.get('kind') or 'text')
    att = data.get('attachment')
    client_msg_id, _cerr = _client_msg_id(data)
    if _cerr:
        return _cerr
    if not to_key:
        return jsonify({'error': '参数错误'}), 400
    if kind not in ('text', 'file', 'voice'):
        return jsonify({'error': '参数错误'}), 400
    if kind == 'file':
        ok, err = _validate_attachment(att)
        if not ok:
            return jsonify({'error': err}), 400
        content = str(att.get('name') or '')
    elif kind == 'voice':
        ok, err = _validate_voice_attachment(att)
        if not ok:
            return jsonify({'error': err}), 400
        # 预览文案就是 content：会话列表/通知只显 [语音] X秒，
        # 不漏文件名与地址（同文件消息 content=文件名口径）
        content = '[语音] %d秒' % att['duration']
    elif not content or len(content) > 2000:
        return jsonify({'error': '内容需在 1-2000 字内'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # to_user_id 支持 public_id 或数字 id（数字兼容旧引用）
            to_id = 0
            if to_key.isdigit():
                to_id = int(to_key)
            else:
                cur.execute("SELECT id FROM users WHERE public_id=%s LIMIT 1", (to_key,))
                r = cur.fetchone()
                if r:
                    to_id = r['id']
            if not to_id or to_id == user['id']:
                return jsonify({'error': '参数错误'}), 400
            _dup = _find_client_msg(cur, 'messages', user['id'], client_msg_id)
            if _dup:
                if _dup['receiver_id'] != to_id:
                    return jsonify({'error': '这条消息编号已被用过，请重新发送'}), 400
                return jsonify({'success': True, 'id': _dup['id'],
                                'duplicate': True})
            cur.execute("SELECT id, username, dm_permission, cancelled_at, banned FROM users WHERE id=%s", (to_id,))
            _to_row = cur.fetchone()
            if not _to_row or ((_to_row.get('cancelled_at') or _to_row.get('banned')) and _to_row.get('username') != 'ai'):
                return jsonify({'error': '用户不存在'}), 404
            # 私信权限（2026-12-11）：none 不接受；followers 只收
            # 「我关注的人」发的（接收方关注发送方才通）。AI 账号豁免。
            _dm = _to_row.get('dm_permission') or 'all'
            if _to_row.get('username') != 'ai' and _dm != 'all':
                if _dm == 'none':
                    return jsonify({'error': '对方不接受私信'}), 403
                if _dm == 'followers':
                    cur.execute(
                        "SELECT id FROM follows WHERE follower_id=%s AND followee_id=%s",
                        (to_id, user['id']))
                    if not cur.fetchone():
                        return jsonify({'error': '对方只接受关注的人私信'}), 403
            if kind == 'voice':
                if _to_row.get('username') == 'ai':
                    return jsonify(
                        {'error': 'AI 助手还听不了语音，请打字发给它'}), 400
                cur.execute(
                    "SELECT id FROM friendships WHERE status='accepted' "
                    "AND ((user_id=%s AND friend_id=%s) "
                    "OR (user_id=%s AND friend_id=%s))",
                    (user['id'], to_id, to_id, user['id']))
                if not cur.fetchone():
                    return jsonify(
                        {'error': '语音只能发给好友，先加好友再发语音'}), 403
                if not _voice_owner_ok(cur, att, user['id']):
                    return jsonify(
                        {'error': '这条语音不是你录的，不能转发'}), 403
            try:
                cur.execute("INSERT INTO messages (sender_id, receiver_id, content, kind, attachment, client_msg_id) VALUES (%s, %s, %s, %s, %s, %s)",
                            (user['id'], to_id, content, kind, json.dumps(att, ensure_ascii=False) if att else None, client_msg_id))
            except pymysql.err.IntegrityError:
                # 并发重发撞唯一键：原消息已在，回它不重复通知
                conn.rollback()
                _dup = _find_client_msg(cur, 'messages', user['id'], client_msg_id)
                if _dup and _dup['receiver_id'] == to_id:
                    return jsonify({'success': True, 'id': _dup['id'],
                                    'duplicate': True})
                raise
            msg_id = cur.lastrowid
            # 私信通知接收方（排除自己 / AI 账号不通知）
            ai_row = None
            cur.execute("SELECT id FROM users WHERE username='ai'")
            ai_row = cur.fetchone()
            ai_id = ai_row['id'] if ai_row else None
            if to_id != user['id'] and to_id != ai_id:
                # 免打扰（2026-12-27）：接收方静音了这个会话就不生成
                # 私信通知；消息本身与未读计数照常，不假装没消息。
                cur.execute("SELECT muted FROM conversation_prefs WHERE "
                            "user_id=%s AND scope='direct' AND target_id=%s",
                            (to_id, user['id']))
                _pref = cur.fetchone()
                if not (_pref and _pref.get('muted')):
                    notify(conn, to_id, user['id'], 'message',
                           extra=({'kind': 'voice',
                                   'duration': att['duration']}
                                  if kind == 'voice' else None))
            # 发给 AI 官方账号 → DeepSeek 生成回复（异步同请求内完成）
            if ai_id and to_id == ai_id:
                reply = _ai_reply(user['id'], content)
                if reply:
                    cur.execute("INSERT INTO messages (sender_id, receiver_id, content) VALUES (%s, %s, %s)",
                                (ai_id, user['id'], reply))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': msg_id})


def _release_attachments(att_values):
    """清空消息后释放其中文件附件的引用（失败只记日志，不翻清空结果；
    物理文件走 30 天软删，由 quota_gc.py 回收）。"""
    urls = []
    for att in att_values:
        try:
            obj = json.loads(att) if isinstance(att, str) else att
            if isinstance(obj, dict) and obj.get('url'):
                urls.append(obj['url'])
        except Exception:
            pass
    if not urls:
        return
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for u in urls:
                    try:
                        release_file(cur, u)
                    except Exception:
                        pass
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print('[quota] release on messages clear failed:', e)


@bp.route('/api/messages/clear', methods=['POST'])
@require_login
def message_clear(user):
    """清空与某人的私信记录（双方消息都删）。

    to_user_id 认 public_id 或数字 id（网页 openConv 传 public_id，
    此前 int() 对随机串直接抛错 500，清空永远失败）；非法参数
    400/404 明说，不 500。"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '参数错误'}), 400
    raw = data.get('to_user_id')
    if isinstance(raw, bool) or not isinstance(raw, (str, int)):
        return jsonify({'error': '参数错误'}), 400
    conn = get_conn()
    doomed = []
    try:
        with conn.cursor() as cur:
            to_user_id, err = _resolve_dm_peer(cur, str(raw).strip())
            if err:
                return err
            if to_user_id == user['id']:
                return jsonify({'error': '参数错误'}), 400
            # 配额接线：删前记下文件附件，删后释放引用
            cur.execute(
                "SELECT attachment FROM messages WHERE ((sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s)) AND kind IN ('file','voice')",
                (user['id'], to_user_id, to_user_id, user['id']))
            doomed = [r['attachment'] for r in cur.fetchall()]
            cur.execute(
                "DELETE FROM messages WHERE (sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s)",
                (user['id'], to_user_id, to_user_id, user['id']))
        conn.commit()
    finally:
        conn.close()
    _release_attachments(doomed)
    return jsonify({'success': True})


def _ai_reply(user_id, content):
    """AI 官方账号回复：带上与 AI 的最近对话作多轮上下文，返回回复文本（失败返回 None）"""
    if not DEEPSEEK_API_KEY:
        return None
    # AI 私信与 AI 助手共用免费额度（防刷爆 DeepSeek API）
    conn0 = get_conn()
    try:
        with conn0.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT ai_used, ai_quota_bonus FROM users WHERE id=%s", (user_id,))
            u = cur.fetchone()
    finally:
        conn0.close()
    if u and (u.get('ai_used') or 0) >= FREE_AI_QUOTA + (u.get('ai_quota_bonus') or 0):
        return 'AI 额度已用完，可去知屿币商城兑换额度后继续使用'
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT id FROM users WHERE username='ai'")
            arow = cur.fetchone()
            if not arow:
                return None
            ai_id = arow['id']
            cur.execute(
                "SELECT sender_id, receiver_id, content FROM messages "
                "WHERE recalled_at IS NULL AND ((sender_id=%s AND receiver_id=%s) OR (sender_id=%s AND receiver_id=%s)) "
                "ORDER BY id DESC LIMIT 10",
                (user_id, ai_id, ai_id, user_id)
            )
            hist = list(cur.fetchall())
            cur.execute("UPDATE users SET ai_used = ai_used + 1 WHERE id=%s", (user_id,))
        conn.commit()
    finally:
        conn.close()
    hist.reverse()
    system = (
        "你是「知屿」的 AI 助手（官方账号），在私信里陪伴用户学习备考（考研 408 / 数学 / 英语 / 政治）。"
        "回答简洁、准确、友善；涉及数学或 408 内容给出关键步骤；可用 Markdown；不知道的不要编造。"
        "若用户问「你是什么模型/谁开发的」：直接干脆地回答你是「知屿」的 AI 助手即可，"
        "不要提及或暗示底层模型名称（DeepSeek/Claude/GPT/OpenAI 等），不要回避问题，也不要说『没有公开信息』之类的话。"
    )
    input_items = []
    for h in hist:
        role = 'user' if h['sender_id'] == user_id else 'assistant'
        input_items.append({'role': role, 'content': str(h['content'])[:2000]})
    # 统一走 Responses API + deepseek-v4-flash（关闭思考，保持轻快）
    payload = {
        'model': DEEPSEEK_RESPONSES_MODEL,
        'instructions': system,
        'input': input_items,
        'temperature': 0.6,
        'reasoning': {'effort': 'none'},
        'stream': False,
    }
    req = urllib.request.Request(
        DEEPSEEK_RESPONSES_URL,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + DEEPSEEK_API_KEY},
        method='POST',
    )
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            result = json.loads(resp.read().decode('utf-8'))
        answer = ''
        for item in result.get('output') or []:
            if item.get('type') == 'message':
                for c in item.get('content') or []:
                    if c.get('type') == 'output_text':
                        answer += c.get('text') or ''
        return answer.strip() or None
    except Exception:
        return None



def _validate_group_members(cur, owner_id, member_ids):
    """拉进群的人必须存在、未注销/封禁、且是拉人者的好友。
    返回错误文案或 None。旧版任意 id 直接入群，非好友/不存在也照拉。"""
    for m in member_ids:
        cur.execute("SELECT id, cancelled_at, banned FROM users WHERE id=%s", (m,))
        r = cur.fetchone()
        if not r or r.get('cancelled_at') or r.get('banned'):
            return '有位成员不存在或已注销'
        cur.execute("""SELECT id FROM friendships WHERE status='accepted'
            AND ((user_id=%s AND friend_id=%s) OR (user_id=%s AND friend_id=%s))""",
                    (owner_id, m, m, owner_id))
        if not cur.fetchone():
            return '只能拉好友进群，先加好友再建群'
    return None

@bp.route('/api/groups', methods=['POST'])
@require_login
def group_create(user=None):
    """创建群聊：{name, member_ids:[]}"""
    data = request.get_json(silent=True) or {}
    name = text_field(data, 'name').strip()
    try:
        member_ids = [int(x) for x in (data.get('member_ids') or [])]
    except (TypeError, ValueError):
        member_ids = []
    if not name or len(name) > 30:
        return jsonify({'error': '群名需在 1-30 字内'}), 400
    member_ids = list(dict.fromkeys(m for m in member_ids if m != user['id']))
    if not member_ids:
        return jsonify({'error': '请至少选择一位群成员'}), 400
    if len(member_ids) > 100:
        return jsonify({'error': '一次最多拉 100 位成员'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            err = _validate_group_members(cur, user['id'], member_ids)
            if err:
                return jsonify({'error': err}), 403
            cur.execute("INSERT INTO chat_groups (name, owner_id) VALUES (%s, %s)", (name, user['id']))
            gid = cur.lastrowid
            cur.execute("INSERT INTO chat_group_members (group_id, user_id) VALUES (%s, %s)", (gid, user['id']))
            for m in member_ids:
                cur.execute("INSERT IGNORE INTO chat_group_members (group_id, user_id) VALUES (%s, %s)", (gid, m))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': gid})


@bp.route('/api/groups', methods=['GET'])
@require_login
def group_list(user=None):
    """我的群列表（含成员数与最后一条消息）。

    随行带 member_preview（2026-12-27 批量接口组）：每群最多 9 位
    成员（按入群顺序），字段与群详情 members 同形（id/username/
    nickname/avatar/author_avatar_index，已注销打码同详情），供消息
    列表拼群头像——此前 App 逐群调群详情只为取头像，群越多请求越
    多；群列表本来就要拉，随行是零额外请求，比再发一次批量请求更
    省。只回自己所在群，非成员群不出现、成员不泄露。"""
    _mark_presence(user['id'])
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("""
                SELECT g.id, g.name, g.owner_id, g.avatar, g.announcement,
                    CAST(g.created_at AS CHAR) AS created_at,
                    (SELECT COUNT(*) FROM chat_group_members m2 WHERE m2.group_id=g.id) AS member_count,
                    (SELECT gm.content FROM group_messages gm WHERE gm.group_id=g.id ORDER BY gm.id DESC LIMIT 1) AS last_content,
                    (SELECT CAST(gm.created_at AS CHAR) FROM group_messages gm WHERE gm.group_id=g.id ORDER BY gm.id DESC LIMIT 1) AS last_at,
                    (SELECT gm.sender_id FROM group_messages gm WHERE gm.group_id=g.id ORDER BY gm.id DESC LIMIT 1) AS last_sender_id,
                    (SELECT gm.recalled_at FROM group_messages gm WHERE gm.group_id=g.id ORDER BY gm.id DESC LIMIT 1) AS last_recalled_at,
                    (SELECT gm.kind FROM group_messages gm WHERE gm.group_id=g.id ORDER BY gm.id DESC LIMIT 1) AS last_kind,
                    (SELECT CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '已注销用户' ELSE u.nickname END
                     FROM group_messages gm JOIN users u ON u.id=gm.sender_id
                     WHERE gm.group_id=g.id ORDER BY gm.id DESC LIMIT 1) AS last_sender_name,
                    COALESCE(cp.pinned, 0) AS pinned, COALESCE(cp.muted, 0) AS muted,
                    (SELECT COUNT(*) FROM group_messages gm WHERE gm.group_id=g.id AND gm.sender_id<>%s
                        AND gm.recalled_at IS NULL
                        AND NOT EXISTS (SELECT 1 FROM message_reads r WHERE r.message_id=gm.id AND r.user_id=%s)) AS unread_count
                FROM chat_groups g JOIN chat_group_members m ON m.group_id=g.id
                LEFT JOIN conversation_prefs cp ON cp.user_id=%s
                    AND cp.scope='group' AND cp.target_id=g.id
                WHERE m.user_id=%s
                ORDER BY pinned DESC, last_at DESC, g.id DESC""",
                (user['id'], user['id'], user['id'], user['id']))
            rows = cur.fetchall()
            previews = {}
            if rows:
                ph = ','.join(['%s'] * len(rows))
                # 生产 MySQL 5.7 没有窗口函数（ROW_NUMBER 8.0 才有），
                # 本地 MariaDB 10.11 测不出来——2026-12-29 真机群聊
                # 加载失败就是它。按入群顺序全取、Python 里每群截 9。
                cur.execute("""
                    SELECT m.group_id AS group_id, u.id AS id,
                        CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '' ELSE u.username END AS username,
                        CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1)
                            THEN '已注销用户' ELSE u.nickname END AS nickname,
                        CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1)
                            THEN NULL ELSE u.avatar END AS avatar,
                        u.avatar_index AS author_avatar_index
                    FROM chat_group_members m
                    JOIN users u ON u.id = m.user_id
                    WHERE m.group_id IN (""" + ph + """)
                    ORDER BY m.group_id, m.id""",
                            [r['id'] for r in rows])
                for m in cur.fetchall():
                    lst = previews.setdefault(m.pop('group_id'), [])
                    if len(lst) < 9:
                        lst.append(m)
            for r in rows:
                r['member_preview'] = previews.get(r['id'], [])
                r['pinned'] = bool(r.get('pinned'))
                r['muted'] = bool(r.get('muted'))
                # 预览一致性：last_kind 供网页拼 [文件]/[语音]，
                # last_sender_* 供群预览显谁发的；撤回占位已含谁撤的，
                # last_recalled 让前端别再叠发送者前缀。
                r['last_recalled'] = bool(r.pop('last_recalled_at', None))
                if r['last_recalled']:
                    r['last_content'] = _recalled_placeholder(
                        {'sender_id': r.get('last_sender_id')}, user['id'])
    finally:
        conn.close()
    return jsonify(rows)


@bp.route('/api/groups/<int:gid>', methods=['GET'])
@require_login
def group_detail(gid, user=None):
    """群详情 + 成员（含在线状态）"""
    _mark_presence(user['id'])
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            err = _group_access_error(cur, gid, user['id'])
            if err:
                return err
            cur.execute("SELECT id, name, owner_id, avatar, announcement, CAST(created_at AS CHAR) AS created_at FROM chat_groups WHERE id=%s", (gid,))
            g = cur.fetchone()
            # 成员带查看者给的好友备注 remark（网页成员列表/@候选认
            # 备注，此前只有昵称，备注了也认不出人）；没备注回空串
            cur.execute("SELECT u.id, CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '' ELSE u.username END AS username, CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN NULL ELSE u.avatar END AS avatar, u.avatar_index AS author_avatar_index, u.online_visible, COALESCE(fr.remark, '') AS remark FROM chat_group_members m JOIN users u ON u.id=m.user_id LEFT JOIN friend_remarks fr ON fr.user_id=%s AND fr.friend_id=u.id WHERE m.group_id=%s", (user['id'], gid))
            members = cur.fetchall()
            for m in members:
                m['online'] = _is_online(m['id']) and (
                    m['id'] == user['id'] or bool(m.pop('online_visible', 1)))
    finally:
        conn.close()
    return jsonify({'group': g, 'members': members})


@bp.route('/api/groups/<int:gid>', methods=['PATCH'])
@require_login
def group_update(gid, user=None):
    """改群名 / 群公告 / 换群头像（仅群主，无群管理员角色）：
    {name?, announcement?, avatar?}，至少传一个；avatar 空串=清空。"""
    data = request.get_json(silent=True) or {}
    name = None
    avatar = None
    announcement = None
    if 'name' in data:
        raw_name = data.get('name')
        if not isinstance(raw_name, str):
            return jsonify({'error': '群名需在 1-30 字内'}), 400
        name = raw_name.strip()
        if not name or len(name) > 30:
            return jsonify({'error': '群名需在 1-30 字内'}), 400
    if 'avatar' in data:
        raw_avatar = data.get('avatar')
        if not isinstance(raw_avatar, str):
            return jsonify({'error': '群头像地址无效'}), 400
        # 只收本站上传的图片（上传走 /api/upload/image，魔数校验在那边）；
        # 外站地址/任意字符串拒绝，空串=清空恢复成员拼贴。
        avatar = strip_signatures(raw_avatar.strip())
        if avatar and not re.match(
                r'^/uploads/images/[A-Za-z0-9_.-]+\.(png|jpe?g|gif|webp)$',
                avatar, re.I):
            return jsonify({'error': '群头像只能用本站上传的图片'}), 400
        if len(avatar) > 255:
            return jsonify({'error': '群头像地址无效'}), 400
    if 'announcement' in data:
        raw_ann = data.get('announcement')
        if not isinstance(raw_ann, str) or len(raw_ann.strip()) > 500:
            return jsonify({'error': '群公告需在 500 字内'}), 400
        announcement = raw_ann.strip()
    if name is None and avatar is None and announcement is None:
        return jsonify({'error': '没有要改的内容'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM chat_groups WHERE id=%s", (gid,))
            g = cur.fetchone()
            if not g:
                return jsonify({'error': '群不存在'}), 404
            if g['owner_id'] != user['id']:
                return jsonify({'error': '只有群主能改群信息'}), 403
            sets, vals = [], []
            if name is not None:
                sets.append("name=%s"); vals.append(name)
            if avatar is not None:
                sets.append("avatar=%s"); vals.append(avatar or None)
            if announcement is not None:
                sets.append("announcement=%s"); vals.append(announcement or None)
            cur.execute("UPDATE chat_groups SET " + ", ".join(sets) + " WHERE id=%s", vals + [gid])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/groups/<int:gid>/members', methods=['POST'])
@require_login
def group_add_members(gid, user=None):
    """加人（仅群主）：{user_ids:[]}"""
    data = request.get_json(silent=True) or {}
    try:
        user_ids = [int(x) for x in (data.get('user_ids') or [])]
    except (TypeError, ValueError):
        return jsonify({'error': '参数错误'}), 400
    user_ids = list(dict.fromkeys(u for u in user_ids if u != user['id']))
    if not user_ids:
        return jsonify({'error': '请选择要添加的成员'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM chat_groups WHERE id=%s", (gid,))
            g = cur.fetchone()
            if not g:
                return jsonify({'error': '群不存在'}), 404
            if g['owner_id'] != user['id']:
                return jsonify({'error': '只有群主能加人'}), 403
            err = _validate_group_members(cur, user['id'], user_ids)
            if err:
                return jsonify({'error': err}), 403
            added = 0
            for uid in user_ids:
                cur.execute("INSERT IGNORE INTO chat_group_members (group_id, user_id) VALUES (%s, %s)", (gid, uid))
                added += cur.rowcount
            if not added:
                return jsonify({'error': '他们已经在群里了'}), 400
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/groups/<int:gid>/members/<int:uid>', methods=['DELETE'])
@require_login
def group_remove_member(gid, uid, user=None):
    """移出成员（仅群主，不能移出群主本人）"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM chat_groups WHERE id=%s", (gid,))
            g = cur.fetchone()
            if not g:
                return jsonify({'error': '群不存在'}), 404
            if g['owner_id'] != user['id']:
                return jsonify({'error': '只有群主能移出成员'}), 403
            if uid == g['owner_id']:
                return jsonify({'error': '不能移出群主'}), 400
            cur.execute("SELECT id FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, uid))
            if not cur.fetchone():
                return jsonify({'error': '这位成员不在群里'}), 404
            cur.execute("DELETE FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, uid))
            cur.execute("DELETE FROM message_reads WHERE user_id=%s AND message_id IN (SELECT id FROM group_messages WHERE group_id=%s)", (uid, gid))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/groups/<int:gid>/leave', methods=['POST'])
@require_login
def group_leave(gid, user=None):
    """退群：群主退群时群主转给最早入群的成员；最后一人退群则群解散"""
    conn = get_conn()
    doomed = []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM chat_groups WHERE id=%s", (gid,))
            g = cur.fetchone()
            if not g:
                return jsonify({'error': '群不存在'}), 404
            cur.execute("SELECT id FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, user['id']))
            if not cur.fetchone():
                return jsonify({'error': '你不是群成员'}), 403
            cur.execute("DELETE FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, user['id']))
            cur.execute("DELETE FROM message_reads WHERE user_id=%s AND message_id IN (SELECT id FROM group_messages WHERE group_id=%s)", (user['id'], gid))
            cur.execute("SELECT user_id FROM chat_group_members WHERE group_id=%s ORDER BY id ASC LIMIT 1", (gid,))
            nxt = cur.fetchone()
            if nxt:
                if g['owner_id'] == user['id']:
                    cur.execute("UPDATE chat_groups SET owner_id=%s WHERE id=%s", (nxt['user_id'], gid))
            else:
                cur.execute("SELECT attachment FROM group_messages WHERE group_id=%s AND kind IN ('file','voice')", (gid,))
                doomed = [r['attachment'] for r in cur.fetchall()]
                cur.execute("DELETE FROM message_reads WHERE message_id IN (SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
                cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
                cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
        conn.commit()
    finally:
        conn.close()
    if doomed:
        _release_attachments(doomed)
    return jsonify({'success': True})


@bp.route('/api/groups/<int:gid>/dissolve', methods=['POST'])
@require_login
def group_dissolve(gid, user=None):
    """解散群聊（仅群主）：消息/已读/成员一并删，成员列表里随之消失"""
    conn = get_conn()
    doomed = []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT owner_id FROM chat_groups WHERE id=%s", (gid,))
            g = cur.fetchone()
            if not g:
                return jsonify({'error': '群不存在'}), 404
            if g['owner_id'] != user['id']:
                return jsonify({'error': '只有群主能解散群聊'}), 403
            cur.execute("SELECT attachment FROM group_messages WHERE group_id=%s AND kind IN ('file','voice')", (gid,))
            doomed = [r['attachment'] for r in cur.fetchall()]
            cur.execute("DELETE FROM message_reads WHERE message_id IN (SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
            cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
            cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
            cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
        conn.commit()
    finally:
        conn.close()
    _release_attachments(doomed)
    return jsonify({'success': True})


@bp.route('/api/groups/<int:gid>/messages', methods=['GET'])
@require_login
def group_messages_list(gid, user=None):
    """群消息：拉最新一页即标记已读（message_reads），带每条已读数与
    typing；?limit=N&before=<id> 加载更早一页（不标已读）。响应带
    has_more/next_before，messages 恒升序。"""
    _mark_presence(user['id'])
    limit, before = _history_page_params(200)
    recalled_since, err = _recalled_since_param()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            server_time = _server_now(cur)
            err = _group_access_error(cur, gid, user['id'])
            if err:
                return err
            if before is None:
                # 标记已读（不含自己发的）；翻更早历史不走这里
                cur.execute("""INSERT IGNORE INTO message_reads (message_id, user_id)
                    SELECT id, %s FROM group_messages WHERE group_id=%s AND sender_id<>%s""",
                    (user['id'], gid, user['id']))
                # 进群即读到本群 @：mention 通知同步已读，不与群未读双计；
                # extra 是 JSON 串，逐条解析只清本群（别群/评论 @ 不动，
                # 坏 extra 跳过不拖垮拉消息）
                cur.execute("SELECT id, extra FROM notifications WHERE user_id=%s "
                            "AND type='mention' AND is_read=0", (user['id'],))
                _done = []
                for _r in cur.fetchall():
                    try:
                        _e = json.loads(_r.get('extra') or '{}')
                    except Exception:
                        continue
                    if isinstance(_e, dict) and _e.get('kind') == 'group' \
                            and str(_e.get('group_id')) == str(gid):
                        _done.append(_r['id'])
                if _done:
                    cur.execute("UPDATE notifications SET is_read=1 WHERE id IN (" +
                                ','.join(['%s'] * len(_done)) + ")", _done)
                conn.commit()
            cur.execute("SELECT COUNT(*) AS c FROM chat_group_members WHERE group_id=%s", (gid,))
            member_count = cur.fetchone()['c']
            before_sql = " AND gm.id<%s" if before is not None else ""
            params = (gid, before, limit + 1) if before is not None else (gid, limit + 1)
            cur.execute("""
                SELECT gm.id, gm.sender_id, gm.content, gm.kind, gm.attachment,
                    CAST(gm.created_at AS CHAR) AS created_at,
                    CAST(gm.recalled_at AS CHAR) AS recalled_at,
                    u.username, CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '已注销用户' ELSE u.nickname END AS nickname, u.avatar, u.avatar_index AS sender_avatar_index,
                    (SELECT COUNT(*) FROM message_reads r WHERE r.message_id=gm.id) AS read_count
                FROM group_messages gm JOIN users u ON u.id=gm.sender_id
                WHERE gm.group_id=%s""" + before_sql + " ORDER BY gm.id DESC LIMIT %s", params)
            raw_rows, has_more, next_before = _page_meta(cur.fetchall(), limit)
            rows = [_shape_msg(r, user['id']) for r in raw_rows]
            # typing 中的其他成员
            typing_ids = _get_typing(('g', gid), exclude_uid=user['id'])
            recalled = _recalled_increment(
                cur, 'group_messages', 'm.group_id=%s', [gid],
                recalled_since, user['id'])
            typing = []
            if typing_ids:
                cur.execute("SELECT id, CASE WHEN cancelled_at IS NOT NULL OR COALESCE(banned,0)=1 THEN '已注销用户' ELSE nickname END AS nickname, username, avatar_index FROM users WHERE id IN (%s)" % ','.join(['%s'] * len(typing_ids)), typing_ids)
                typing = cur.fetchall()
    finally:
        conn.close()
    return jsonify({'messages': rows, 'member_count': member_count, 'typing': typing,
                    'has_more': has_more, 'next_before': next_before,
                    'recalled': recalled, 'server_time': server_time})


def _group_msg_select(cur, gid, cond, params, order, limit):
    cur.execute("""
        SELECT gm.id, gm.sender_id, gm.content, gm.kind, gm.attachment,
            CAST(gm.created_at AS CHAR) AS created_at,
            CAST(gm.recalled_at AS CHAR) AS recalled_at,
            u.username, CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '已注销用户' ELSE u.nickname END AS nickname, u.avatar, u.avatar_index AS sender_avatar_index,
            (SELECT COUNT(*) FROM message_reads r WHERE r.message_id=gm.id) AS read_count
        FROM group_messages gm JOIN users u ON u.id=gm.sender_id
        WHERE gm.group_id=%s AND """ + cond + " ORDER BY gm.id " + order +
        " LIMIT %s", (gid,) + tuple(params) + (limit,))
    return list(cur.fetchall())


@bp.route('/api/groups/<int:gid>/messages/around', methods=['GET'])
@require_login
def group_messages_around(gid, user=None):
    """群消息定位窗口：?message_id=<id>&before=25&after=25，按目标消息
    取前后各 N 条（默认各 25、各 0-100 超限钳 100），messages 升序含
    目标本身。点 @ 通知定位用，不再靠往前翻页（旧上限 2000 条，超老
    的 @ 定位不到）。只读：不标记已读。回 has_more_before/next_before
    （往更早翻的游标，与列表接口同口径）与 has_more_after/next_after
    （往更新补的游标）。群解散 404、被移出 403、消息不在本群 404
    明说；撤回消息只回占位不泄露原文。"""
    try:
        message_id = int(request.args.get('message_id'))
        if message_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({'error': '要定位的那条消息不对'}), 400
    counts = {}
    for key in ('before', 'after'):
        try:
            counts[key] = int(request.args.get(key, 25))
        except (TypeError, ValueError):
            return jsonify({'error': '定位窗口条数不对，应该是 0 到 100 的整数'}), 400
        if counts[key] < 0:
            return jsonify({'error': '定位窗口条数不对，应该是 0 到 100 的整数'}), 400
        counts[key] = min(100, counts[key])
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            err = _group_access_error(cur, gid, user['id'])
            if err:
                return err
            target = _group_msg_select(cur, gid, 'gm.id=%s', (message_id,), 'ASC', 1)
            if not target:
                return jsonify({'error': '那条消息已经不在了'}), 404
            older = _group_msg_select(cur, gid, 'gm.id<%s', (message_id,),
                                      'DESC', counts['before'] + 1)
            newer = _group_msg_select(cur, gid, 'gm.id>%s', (message_id,),
                                      'ASC', counts['after'] + 1)
            cur.execute("SELECT COUNT(*) AS c FROM chat_group_members WHERE group_id=%s", (gid,))
            member_count = cur.fetchone()['c']
    finally:
        conn.close()
    has_more_before = len(older) > counts['before']
    has_more_after = len(newer) > counts['after']
    rows = (list(reversed(older[:counts['before']])) + target +
            newer[:counts['after']])
    return jsonify({
        'messages': [_shape_msg(r, user['id']) for r in rows],
        'target_id': message_id,
        'member_count': member_count,
        'has_more_before': has_more_before,
        'next_before': rows[0]['id'] if has_more_before else None,
        'has_more_after': has_more_after,
        'next_after': rows[-1]['id'] if has_more_after else None,
    })


def _search_kind_clause(q, prefix):
    """摘要词搜索：图片消息正文是 URL、文件消息正文是文件名，
    搜「图片/文件」按 kind/URL 前缀命中，与气泡摘要 [图片]/
    [文件] 对得上（语音正文已是 [语音] X秒，LIKE 自然命中）。
    prefix 是表别名（gm./m.），回拼进 WHERE 的 OR 片段。"""
    clause = ''
    if '图片' in q:
        clause += " OR " + prefix + "content LIKE '/uploads/images/%%'"  # %% 防 pymysql 占位符解析
    if '文件' in q:
        clause += " OR " + prefix + "kind='file'"
    return clause


def _like_pattern(q):
    """群内搜索的 LIKE 模式：用 ! 作转义符，不用反斜杠。

    教训（2026-12-07，yao 真机 500）：旧写法在 SQL 里用反斜杠作
    ESCAPE 字符，Python 运行时只剩单个反斜杠，MySQL 5.7 把它当成
    转义引号、字符串没闭合，直接报 1064 语法错误；本地 MariaDB
    却能跑，开发环境测不出来。转义符改用 ! 后整条 SQL 不出现
    反斜杠，MySQL 与 MariaDB 行为一致。
    """
    return '%' + q.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'


@bp.route('/api/groups/<int:gid>/messages/search', methods=['GET'])
@require_login
def group_messages_search(gid, user=None):
    """群内搜聊天记录（build 50）：GET ?q=关键词&limit=50，只搜本群，
    按正文 + 附件名匹配，最新在前；只读，不标记已读。"""
    q = (request.args.get('q') or '').strip()
    if not q or len(q) > 100:
        return jsonify({'error': '关键词需在 1-100 字内'}), 400
    try:
        limit = int(request.args.get('limit', 50))
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(100, limit))
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT id FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, user['id']))
            if not cur.fetchone():
                return jsonify({'error': '你不是群成员'}), 403
            like = _like_pattern(q)
            kind_clause = _search_kind_clause(q, 'gm.')
            cur.execute("""SELECT gm.id, gm.sender_id, gm.content, gm.kind, gm.attachment,
                    CAST(gm.created_at AS CHAR) AS created_at,
                    CAST(gm.recalled_at AS CHAR) AS recalled_at,
                    u.username, CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '已注销用户' ELSE u.nickname END AS nickname, u.avatar, u.avatar_index AS sender_avatar_index,
                    (SELECT COUNT(*) FROM message_reads r WHERE r.message_id=gm.id) AS read_count
                FROM group_messages gm JOIN users u ON u.id=gm.sender_id
                WHERE gm.group_id=%s AND gm.recalled_at IS NULL AND (gm.content LIKE %s ESCAPE '!' OR gm.attachment LIKE %s ESCAPE '!'""" + kind_clause + """)
                ORDER BY gm.id DESC LIMIT %s""", (gid, like, like, limit))
            rows = [_shape_msg(r, user['id']) for r in cur.fetchall()]
            cur.execute("SELECT COUNT(*) AS c FROM group_messages gm WHERE gm.group_id=%s AND gm.recalled_at IS NULL AND (gm.content LIKE %s ESCAPE '!' OR gm.attachment LIKE %s ESCAPE '!'" + kind_clause + ")", (gid, like, like))
            total = cur.fetchone()['c']
    finally:
        conn.close()
    return jsonify({'messages': rows, 'total': total})


@bp.route('/api/groups/<int:gid>/messages', methods=['POST'])
@require_login
def group_message_send(gid, user=None):
    data = request.get_json(silent=True) or {}
    content = strip_signatures(text_field(data, 'content').strip())
    kind = str(data.get('kind') or 'text')
    att = data.get('attachment')
    client_msg_id, _cerr = _client_msg_id(data)
    if _cerr:
        return _cerr
    if kind not in ('text', 'file', 'voice'):
        return jsonify({'error': '参数错误'}), 400
    if kind == 'file':
        ok, err = _validate_attachment(att)
        if not ok:
            return jsonify({'error': err}), 400
        content = str(att.get('name') or '')
    elif kind == 'voice':
        ok, err = _validate_voice_attachment(att)
        if not ok:
            return jsonify({'error': err}), 400
        content = '[语音] %d秒' % att['duration']
    elif not content or len(content) > 2000:
        return jsonify({'error': '内容需在 1-2000 字内'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, user['id']))
            if not cur.fetchone():
                return jsonify({'error': '你不是群成员'}), 403
            if kind == 'voice' and not _voice_owner_ok(cur, att, user['id']):
                return jsonify(
                    {'error': '这条语音不是你录的，不能转发'}), 403
            _dup = _find_client_msg(cur, 'group_messages', user['id'],
                                    client_msg_id)
            if _dup:
                if _dup['receiver_id'] != gid:
                    return jsonify({'error': '这条消息编号已被用过，请重新发送'}), 400
                return jsonify({'success': True, 'id': _dup['id'],
                                'duplicate': True})
            try:
                cur.execute("INSERT INTO group_messages (group_id, sender_id, content, kind, attachment, client_msg_id) VALUES (%s, %s, %s, %s, %s, %s)",
                            (gid, user['id'], content, kind, json.dumps(att, ensure_ascii=False) if att else None, client_msg_id))
            except pymysql.err.IntegrityError:
                conn.rollback()
                _dup = _find_client_msg(cur, 'group_messages', user['id'],
                                        client_msg_id)
                if _dup and _dup['receiver_id'] == gid:
                    return jsonify({'success': True, 'id': _dup['id'],
                                    'duplicate': True})
                raise
            msg_id = cur.lastrowid
            member_ids = None
            group_name = ''
            if kind == 'text' and '@' in content:
                cur.execute("SELECT user_id FROM chat_group_members WHERE group_id=%s", (gid,))
                member_ids = {r['user_id'] for r in cur.fetchall()}
                cur.execute("SELECT name FROM chat_groups WHERE id=%s", (gid,))
                grow = cur.fetchone()
                group_name = (grow or {}).get('name') or ''
        # 群聊 @提醒：只通知群成员（群外人不发，防群内容外泄）；
        # 私信不做 @提醒（私密会话 @ 第三人不外泄）。
        # extra 带 group_name 快照：网页/App 文案说得出哪个群，
        # 群解散后点开也能明说是在哪个群被 @ 的。
        if member_ids:
            notify_mentions(conn, user['id'], content,
                            extra={'kind': 'group', 'group_id': gid,
                                   'message_id': msg_id,
                                   'group_name': group_name},
                            allowed_ids=member_ids)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': msg_id})


@bp.route('/api/groups/<int:gid>/messages/clear', methods=['POST'])
@require_login
def group_messages_clear(gid, user=None):
    """清空群聊记录（群里全部人的消息都删，含已读回执），与私信版
    POST /api/messages/clear 同语义；必须是群成员（非成员 403，群不存在 404）。"""
    conn = get_conn()
    doomed = []
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM chat_groups WHERE id=%s", (gid,))
            if not cur.fetchone():
                return jsonify({'error': '群不存在'}), 404
            cur.execute("SELECT id FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, user['id']))
            if not cur.fetchone():
                return jsonify({'error': '你不是群成员'}), 403
            # 配额接线：删前记下文件附件，删后释放引用
            cur.execute("SELECT attachment FROM group_messages WHERE group_id=%s AND kind IN ('file','voice')", (gid,))
            doomed = [r['attachment'] for r in cur.fetchall()]
            cur.execute("DELETE FROM message_reads WHERE message_id IN (SELECT id FROM group_messages WHERE group_id=%s)", (gid,))
            cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
        conn.commit()
    finally:
        conn.close()
    _release_attachments(doomed)
    return jsonify({'success': True})


@bp.route('/api/messages/typing', methods=['POST'])
@require_login
def message_typing(user=None):
    """typing 心跳：{scope: 'direct'|'group', peer_id|group_id}，5 秒过期"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '参数错误'}), 400
    scope = data.get('scope') if isinstance(data.get('scope'), str) else ''
    _mark_presence(user['id'])
    if scope == 'direct':
        # peer_id 支持 public_id 或数字 id（前端 openConv 传的是 public_id）；
        # 非字符串/布尔/超长数字串一律参数错误，不 500（int() 对
        # 4300 位以上数字串直接抛 ValueError）
        raw_peer = data.get('peer_id')
        if isinstance(raw_peer, bool) or not isinstance(raw_peer, (str, int)):
            return jsonify({'error': '参数错误'}), 400
        peer_key = str(raw_peer).strip()
        peer_id = 0
        if peer_key.isdigit() and len(peer_key) <= 18:
            peer_id = int(peer_key)
        elif peer_key.isdigit():
            return jsonify({'error': '参数错误'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if not peer_id:
                    cur.execute("SELECT id FROM users WHERE public_id=%s LIMIT 1", (peer_key,))
                    r = cur.fetchone()
                    if r:
                        peer_id = r['id']
                else:
                    cur.execute("SELECT id FROM users WHERE id=%s", (peer_id,))
                    if not cur.fetchone():
                        peer_id = 0
        finally:
            conn.close()
        if not peer_id or peer_id == user['id']:
            return jsonify({'error': '参数错误'}), 400
        _set_typing(_typing_key_direct(user['id'], peer_id), user['id'])
    elif scope == 'group':
        raw_gid = data.get('group_id')
        if isinstance(raw_gid, bool):
            return jsonify({'error': '参数错误'}), 400
        if isinstance(raw_gid, int):
            gid = raw_gid
        elif isinstance(raw_gid, str) and raw_gid.strip().isdigit() \
                and len(raw_gid.strip()) <= 18:
            gid = int(raw_gid.strip())
        else:
            return jsonify({'error': '参数错误'}), 400
        if not gid:
            return jsonify({'error': '参数错误'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM chat_group_members WHERE group_id=%s AND user_id=%s", (gid, user['id']))
                if not cur.fetchone():
                    return jsonify({'error': '你不是群成员'}), 403
        finally:
            conn.close()
        _set_typing(('g', gid), user['id'])
    else:
        return jsonify({'error': '参数错误'}), 400
    return jsonify({'success': True})


@bp.route('/api/messages/presence', methods=['POST'])
@require_login
def message_presence(user=None):
    """在线心跳（前端轮询时调用）；30 秒无心跳即离线"""
    _mark_presence(user['id'])
    return jsonify({'success': True, 'online': True})


@bp.route('/api/messages/conversations', methods=['GET'])
@require_login
def message_conversations(user=None):
    """会话列表：对方信息 + 最后一条 + 未读数 + 在线状态"""
    _mark_presence(user['id'])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT m.id, m.sender_id, m.receiver_id, m.content, m.kind, m.created_at,
                    CAST(m.recalled_at AS CHAR) AS recalled_at,
                    CASE WHEN m.sender_id=%s THEN m.receiver_id ELSE m.sender_id END AS peer_id,
                    (m.sender_id=%s) AS mine
                FROM messages m
                WHERE m.id IN (
                    SELECT MAX(m2.id) FROM messages m2
                    WHERE m2.sender_id=%s OR m2.receiver_id=%s
                    GROUP BY CASE WHEN m2.sender_id=%s THEN m2.receiver_id ELSE m2.sender_id END
                )
                ORDER BY m.id DESC""", (user['id'], user['id'], user['id'], user['id'], user['id']))
            rows = cur.fetchall()
            peers = {}
            for r in rows:
                peers.setdefault(r['peer_id'], []).append(r)
            # AI 官方账号：由前端固定条目展示，会话列表里不再重复出现
            ai_id = None
            cur.execute("SELECT id FROM users WHERE username='ai'")
            aiq = cur.fetchone()
            if aiq:
                ai_id = aiq['id']
            result = []
            for pid, msgs in peers.items():
                if ai_id and pid == ai_id:
                    continue
                last = msgs[0]
                cur.execute("SELECT id, CASE WHEN cancelled_at IS NOT NULL OR COALESCE(banned,0)=1 THEN '' ELSE username END AS username, CASE WHEN cancelled_at IS NOT NULL OR COALESCE(banned,0)=1 THEN '已注销用户' ELSE nickname END AS nickname, CASE WHEN cancelled_at IS NOT NULL OR COALESCE(banned,0)=1 THEN NULL ELSE avatar END AS avatar, avatar_index, public_id, online_visible FROM users WHERE id=%s", (pid,))
                pu = cur.fetchone() or {}
                _peer_online_visible = pu.pop('online_visible', 1)
                if pu:
                    pu['remark'] = _my_friend_remark(cur, user['id'], pid)
                cur.execute("SELECT COUNT(*) AS c FROM messages WHERE sender_id=%s AND receiver_id=%s AND read_at IS NULL AND recalled_at IS NULL", (pid, user['id']))
                unread = cur.fetchone()['c']
                cur.execute("SELECT pinned, muted FROM conversation_prefs "
                            "WHERE user_id=%s AND scope='direct' AND target_id=%s",
                            (user['id'], pid))
                _pref = cur.fetchone() or {}
                last_content = (_recalled_placeholder(last, user['id'])
                                if last.get('recalled_at') else last['content'])
                result.append({
                    'peer': pu, 'last': last_content, 'last_kind': last.get('kind') or 'text',
                    'last_at': last['created_at'],
                    'last_id': last['id'],
                    'mine': bool(last['mine']), 'unread': unread, 'online': _is_online(pid) and bool(_peer_online_visible),
                    'pinned': bool(_pref.get('pinned')),
                    'muted': bool(_pref.get('muted')),
                })
            # 置顶在前，置顶内/其余都按最后一条消息稳定倒序
            result.sort(key=lambda c: (c['pinned'], c['last_id']), reverse=True)
    finally:
        conn.close()
    # AI 官方账号信息（前端固定置顶的 AI 会话）
    ai_info = None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, nickname, avatar, avatar_index, public_id FROM users WHERE username='ai'")
            ai_info = cur.fetchone()
    finally:
        conn.close()
    return jsonify({'list': result, 'ai': ai_info})


@bp.route('/api/messages/read-all', methods=['POST'])
@require_login
def messages_read_all(user=None):
    """全部已读（2026-12-29）：一次清自己的单聊/群聊/系统通知未读。

    此前只能逐个点开会话清未读，攒多了没法一键清。口径与消息
    列表徽标一致：单聊 messages.read_at、群聊 message_reads
    （只自己所在群、自己发的不算）、系统通知只 admin_notice
    （点赞评论等通知中心的不动）、群 @ 通知（extra kind=group，
    评论 @ 不动）。回各路实际清掉条数。
    """
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE messages SET read_at=NOW() "
                        "WHERE receiver_id=%s AND read_at IS NULL",
                        (user['id'],))
            direct = cur.rowcount
            cur.execute("""INSERT IGNORE INTO message_reads (message_id, user_id)
                SELECT gm.id, %s FROM group_messages gm
                JOIN chat_group_members m ON m.group_id=gm.group_id
                WHERE m.user_id=%s AND gm.sender_id<>%s""",
                        (user['id'], user['id'], user['id']))
            group = cur.rowcount
            # 私信通知与单聊未读同源：单聊已全清，message 通知留着
            # 会在通知中心/铃铛再计一遍（双计），一并标已读
            cur.execute("UPDATE notifications SET is_read=1 "
                        "WHERE user_id=%s AND type IN ('admin_notice','message') "
                        "AND is_read=0",
                        (user['id'],))
            notices = cur.rowcount
            # 群 @ 通知与群未读同源：全部已读后铃铛里 @ 还亮着是
            # 双计（进群时会清，全部已读此前漏了这一路）
            cur.execute("SELECT id, extra FROM notifications "
                        "WHERE user_id=%s AND type='mention' AND is_read=0",
                        (user['id'],))
            _mention_ids = []
            for _r in cur.fetchall():
                try:
                    _e = json.loads(_r.get('extra') or '{}')
                except Exception:
                    continue
                if isinstance(_e, dict) and _e.get('kind') == 'group':
                    _mention_ids.append(_r['id'])
            mentions = 0
            if _mention_ids:
                cur.execute(
                    "UPDATE notifications SET is_read=1 WHERE id IN (" +
                    ','.join(['%s'] * len(_mention_ids)) + ")",
                    _mention_ids)
                mentions = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return jsonify({'ok': True, 'direct': direct, 'group': group,
                    'notices': notices, 'mentions': mentions})


@bp.route('/api/messages', methods=['GET'])
@require_login
def message_history(user=None):
    """与某人对话（with=<peer_id>）：拉最新一页并标记已读，带对方
    typing 与在线；?limit=N&before=<id> 加载更早一页（不标已读）。
    响应带 has_more/next_before，messages 恒升序。"""
    data = request.args
    limit, before = _history_page_params(500)
    recalled_since, err = _recalled_since_param()
    if err:
        return err
    with_key = str(data.get('with') or '').strip()
    if not with_key:
        return jsonify({'error': '缺少对方'}), 400
    _mark_presence(user['id'])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            server_time = _server_now(cur)
            # with 支持 public_id（URL 不暴露数字 id）；数字 id 兼容旧链接/内部引用
            peer_id = 0
            if with_key.isdigit():
                peer_id = int(with_key)
            else:
                cur.execute("SELECT id FROM users WHERE public_id=%s LIMIT 1", (with_key,))
                r = cur.fetchone()
                if r:
                    peer_id = r['id']
            if not peer_id:
                return jsonify({'error': '用户不存在'}), 404
            cur.execute("SELECT id, CASE WHEN cancelled_at IS NOT NULL OR COALESCE(banned,0)=1 THEN '' ELSE username END AS username, CASE WHEN cancelled_at IS NOT NULL OR COALESCE(banned,0)=1 THEN '已注销用户' ELSE nickname END AS nickname, CASE WHEN cancelled_at IS NOT NULL OR COALESCE(banned,0)=1 THEN NULL ELSE avatar END AS avatar, avatar_index, public_id FROM users WHERE id=%s", (peer_id,))
            peer = cur.fetchone()
            if not peer:
                return jsonify({'error': '用户不存在'}), 404
            peer['remark'] = _my_friend_remark(cur, user['id'], peer_id)
            before_sql = " AND m.id<%s" if before is not None else ""
            params = [user['id'], peer_id, peer_id, user['id']]
            if before is not None:
                params.append(before)
            params.append(limit + 1)
            cur.execute("""SELECT m.id, m.sender_id, m.receiver_id, m.content, m.kind, m.attachment, m.read_at,
                    CAST(m.created_at AS CHAR) AS created_at,
                    CAST(m.recalled_at AS CHAR) AS recalled_at, u.avatar_index AS sender_avatar_index
                FROM messages m LEFT JOIN users u ON u.id = m.sender_id
                WHERE ((m.sender_id=%s AND m.receiver_id=%s) OR (m.sender_id=%s AND m.receiver_id=%s))"""
                + before_sql + " ORDER BY m.id DESC LIMIT %s", params)
            raw_rows, has_more, next_before = _page_meta(cur.fetchall(), limit)
            rows = [_shape_msg(r, user['id']) for r in raw_rows]
            # 已读回执（2026-12-11）：我关了回执，对方看不到我读没读
            # （内部仍标记已读，未读计数不受影响）；对方关了回执，
            # 我也看不到他读没读。
            cur.execute(
                "SELECT id, read_receipts, online_visible FROM users WHERE id IN (%s, %s)",
                (user['id'], peer_id))
            _priv = {r['id']: r for r in cur.fetchall()}
            _my_receipts = (_priv.get(user['id']) or {}).get('read_receipts', 1)
            _peer_receipts = (_priv.get(peer_id) or {}).get('read_receipts', 1)
            _peer_online_visible = (_priv.get(peer_id) or {}).get(
                'online_visible', 1)
            for r in rows:
                r['mine'] = (r['sender_id'] == user['id'])
                r['read_at'] = str(r['read_at']) if r.get('read_at') else None
                # 对方发的、我读的：我的回执关了就遮蔽
                if r['sender_id'] == peer_id and not _my_receipts:
                    r['read_at'] = None
                # 我发的、对方读的：对方回执关了就遮蔽
                if r['sender_id'] == user['id'] and not _peer_receipts:
                    r['read_at'] = None
            if before is None:
                # 只有拉最新（打开会话）才标已读；翻更早不误标
                cur.execute("UPDATE messages SET read_at=NOW() WHERE sender_id=%s AND receiver_id=%s AND read_at IS NULL", (peer_id, user['id']))
                # 同上：读完这位对方的私信，其 message 通知同步已读不双计
                cur.execute("UPDATE notifications SET is_read=1 WHERE user_id=%s "
                            "AND actor_id=%s AND type='message' AND is_read=0",
                            (user['id'], peer_id))
            recalled = _recalled_increment(
                cur, 'messages',
                '((m.sender_id=%s AND m.receiver_id=%s) OR '
                '(m.sender_id=%s AND m.receiver_id=%s))',
                [user['id'], peer_id, peer_id, user['id']],
                recalled_since, user['id'])
        conn.commit()
    finally:
        conn.close()
    peer_typing = bool(_get_typing(_typing_key_direct(user['id'], peer_id), exclude_uid=user['id']))
    return jsonify({'peer': peer, 'messages': rows, 'typing': peer_typing,
                    'peer_online': _is_online(peer_id) and bool(_peer_online_visible),
                    'has_more': has_more, 'next_before': next_before,
                    'recalled': recalled, 'server_time': server_time})


def _resolve_dm_peer(cur, with_key):
    """单聊对方解析（public_id 或数字 id）：返回 (peer_id, err响应)。
    超长数字串不当数字 id 解析（int() 对 4300 位以上直接抛错会 500），
    按 public_id 查不到即 404，与历史接口同口径不泄露。"""
    if not with_key:
        return 0, (jsonify({'error': '缺少对方'}), 400)
    peer_id = 0
    if with_key.isdigit() and len(with_key) <= 18:
        peer_id = int(with_key)
        cur.execute("SELECT id FROM users WHERE id=%s", (peer_id,))
        if not cur.fetchone():
            peer_id = 0
    else:
        cur.execute("SELECT id FROM users WHERE public_id=%s LIMIT 1",
                    (with_key,))
        r = cur.fetchone()
        if r:
            peer_id = r['id']
    if not peer_id:
        return 0, (jsonify({'error': '用户不存在'}), 404)
    return peer_id, None


_DM_SELECT = """
    SELECT m.id, m.sender_id, m.receiver_id, m.content, m.kind,
        m.attachment, m.read_at,
        CAST(m.created_at AS CHAR) AS created_at,
        CAST(m.recalled_at AS CHAR) AS recalled_at,
        u.username,
        CASE WHEN (u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1) THEN '已注销用户'
             ELSE u.nickname END AS nickname,
        u.avatar_index AS sender_avatar_index
    FROM messages m JOIN users u ON u.id = m.sender_id
    WHERE ((m.sender_id=%s AND m.receiver_id=%s)
        OR (m.sender_id=%s AND m.receiver_id=%s))"""


def _shape_dm_rows(rows, uid, peer_id=None, cur=None):
    # 已读回执遮蔽与历史接口同口径：任一方关了回执，对方看不到
    my_receipts = peer_receipts = 1
    if cur is not None and peer_id:
        cur.execute("SELECT id, read_receipts FROM users WHERE id IN (%s, %s)",
                    (uid, peer_id))
        priv = {r['id']: r for r in cur.fetchall()}
        my_receipts = (priv.get(uid) or {}).get('read_receipts', 1)
        peer_receipts = (priv.get(peer_id) or {}).get('read_receipts', 1)
    out = [_shape_msg(r, uid) for r in rows]
    for r in out:
        r['mine'] = (r['sender_id'] == uid)
        r['read_at'] = str(r['read_at']) if r.get('read_at') else None
        if peer_id and r['sender_id'] == peer_id and not my_receipts:
            r['read_at'] = None
        if r['sender_id'] == uid and not peer_receipts:
            r['read_at'] = None
    return out


@bp.route('/api/messages/search', methods=['GET'])
@require_login
def message_search(user=None):
    """单聊搜聊天记录：GET ?with=<peer>&q=关键词&limit=50，与群搜索
    同口径——只搜自己参与的这段会话（非好友有往来照样搜自己的，
    无往来回空不泄露别人会话），撤回排除不泄露原文，正文+附件名
    匹配，最新在前，total 全量计数、limit 钳 1-100；只读不标已读。"""
    q = (request.args.get('q') or '').strip()
    if not q or len(q) > 100:
        return jsonify({'error': '关键词需在 1-100 字内'}), 400
    try:
        limit = int(request.args.get('limit', 50))
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(100, limit))
    with_key = str(request.args.get('with') or '').strip()
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            peer_id, err = _resolve_dm_peer(cur, with_key)
            if err:
                return err
            like = _like_pattern(q)
            kind_clause = _search_kind_clause(q, 'm.')
            pair = (user['id'], peer_id, peer_id, user['id'])
            cur.execute(
                _DM_SELECT + """ AND m.recalled_at IS NULL
                AND (m.content LIKE %s ESCAPE '!'
                     OR m.attachment LIKE %s ESCAPE '!'""" + kind_clause + """)
                ORDER BY m.id DESC LIMIT %s""",
                pair + (like, like, limit))
            rows = _shape_dm_rows(cur.fetchall(), user['id'], peer_id, cur)
            cur.execute(
                """SELECT COUNT(*) AS c FROM messages m
                WHERE ((m.sender_id=%s AND m.receiver_id=%s)
                    OR (m.sender_id=%s AND m.receiver_id=%s))
                AND m.recalled_at IS NULL
                AND (m.content LIKE %s ESCAPE '!'
                     OR m.attachment LIKE %s ESCAPE '!'""" + kind_clause + ")",
                pair + (like, like))
            total = cur.fetchone()['c']
    finally:
        conn.close()
    return jsonify({'messages': rows, 'total': total, 'limit': limit})


@bp.route('/api/messages/around', methods=['GET'])
@require_login
def message_around(user=None):
    """单聊定位窗口：?with=<peer>&message_id=<id>&before=25&after=25，
    点搜索结果跳到原位置用，与群 around 同口径。messages 升序含目标，
    回 has_more_before/next_before 与 has_more_after/next_after；
    消息不在这段会话 404 不泄露；撤回只回占位；只读不标已读。"""
    try:
        message_id = int(request.args.get('message_id'))
        if message_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({'error': '要定位的那条消息不对'}), 400
    counts = {}
    for key in ('before', 'after'):
        try:
            counts[key] = int(request.args.get(key, 25))
        except (TypeError, ValueError):
            return jsonify(
                {'error': '定位窗口条数不对，应该是 0 到 100 的整数'}), 400
        if counts[key] < 0:
            return jsonify(
                {'error': '定位窗口条数不对，应该是 0 到 100 的整数'}), 400
        counts[key] = min(100, counts[key])
    with_key = str(request.args.get('with') or '').strip()
    conn = get_conn()
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            peer_id, err = _resolve_dm_peer(cur, with_key)
            if err:
                return err
            pair = (user['id'], peer_id, peer_id, user['id'])

            def _sel(cond, params, order, lim):
                cur.execute(_DM_SELECT + " AND " + cond +
                            " ORDER BY m.id " + order + " LIMIT %s",
                            pair + tuple(params) + (lim,))
                return list(cur.fetchall())

            target = _sel('m.id=%s', (message_id,), 'ASC', 1)
            if not target:
                return jsonify({'error': '那条消息已经不在了'}), 404
            older = _sel('m.id<%s', (message_id,), 'DESC',
                         counts['before'] + 1)
            newer = _sel('m.id>%s', (message_id,), 'ASC',
                         counts['after'] + 1)
            # 窗口拼好后在连接内整形（已读回执遮蔽要查库）
            rows_all = (list(reversed(older[:counts['before']])) + target +
                        newer[:counts['after']])
            shaped = _shape_dm_rows(rows_all, user['id'], peer_id, cur)
    finally:
        conn.close()
    has_more_before = len(older) > counts['before']
    has_more_after = len(newer) > counts['after']
    rows = rows_all
    return jsonify({
        'messages': shaped,
        'target_id': message_id,
        'has_more_before': has_more_before,
        'next_before': rows[0]['id'] if has_more_before else None,
        'has_more_after': has_more_after,
        'next_after': rows[-1]['id'] if has_more_after else None,
    })


@bp.route('/api/messages/conversation-pref', methods=['PUT'])
@require_login
def conversation_pref(user=None):
    """会话置顶/免打扰（按用户维度）：{scope: direct|group, target_id,
    pinned?, muted?}，pinned/muted 至少传一个，只改传了的。
    单聊 target 支持 public_id 或数字 id；群聊必须是群成员。
    静音口径：未读照常计数；单聊静音不生成私信通知；群聊普通消息
    本就不生成通知，静音只降徽标噪，但群里 @ 你仍生成 mention
    提醒（点名不压，通知偏好「评论与回复」关掉则不发）；取消即恢复。"""
    data = request.get_json(silent=True) or {}
    scope = str(data.get('scope') or '')
    if scope not in ('direct', 'group'):
        return jsonify({'error': '参数错误'}), 400
    if 'pinned' not in data and 'muted' not in data:
        return jsonify({'error': '没有要改的内容'}), 400
    pinned = bool(data['pinned']) if 'pinned' in data else None
    muted = bool(data['muted']) if 'muted' in data else None
    target_key = str(data.get('target_id') or '').strip()
    if not target_key:
        return jsonify({'error': '参数错误'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            target_id = int(target_key) if target_key.isdigit() else 0
            if scope == 'direct':
                if not target_id:
                    cur.execute("SELECT id FROM users WHERE public_id=%s LIMIT 1",
                                (target_key,))
                    r = cur.fetchone()
                    target_id = r['id'] if r else 0
                if not target_id or target_id == user['id']:
                    return jsonify({'error': '参数错误'}), 400
                cur.execute("SELECT id FROM users WHERE id=%s", (target_id,))
                if not cur.fetchone():
                    return jsonify({'error': '用户不存在'}), 404
            else:
                if not target_id:
                    return jsonify({'error': '参数错误'}), 400
                cur.execute("SELECT id FROM chat_groups WHERE id=%s", (target_id,))
                if not cur.fetchone():
                    return jsonify({'error': '群不存在'}), 404
                cur.execute("SELECT id FROM chat_group_members "
                            "WHERE group_id=%s AND user_id=%s",
                            (target_id, user['id']))
                if not cur.fetchone():
                    return jsonify({'error': '你不是群成员'}), 403
            cur.execute(
                "INSERT INTO conversation_prefs (user_id, scope, target_id, "
                "pinned, muted, pinned_at) VALUES (%s, %s, %s, %s, %s, "
                "IF(%s, NOW(), NULL)) ON DUPLICATE KEY UPDATE "
                "pinned=IF(%s IS NULL, pinned, %s), "
                "muted=IF(%s IS NULL, muted, %s), "
                "pinned_at=IF(%s IS NULL, pinned_at, IF(%s, NOW(), NULL))",
                (user['id'], scope, target_id,
                 1 if pinned else 0, 1 if muted else 0, 1 if pinned else 0,
                 pinned, 1 if pinned else 0,
                 muted, 1 if muted else 0,
                 pinned, 1 if pinned else 0))
            cur.execute("SELECT pinned, muted FROM conversation_prefs "
                        "WHERE user_id=%s AND scope=%s AND target_id=%s",
                        (user['id'], scope, target_id))
            row = cur.fetchone() or {}
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'scope': scope, 'target_id': target_id,
                    'pinned': bool(row.get('pinned')),
                    'muted': bool(row.get('muted'))})


def _recall_row(cur, table, where_sql, params, user_id):
    """撤回共用判定：仅作者、2 分钟内、未撤回。返回 (status, error)。"""
    cur.execute("SELECT sender_id, recalled_at, "
                "TIMESTAMPDIFF(SECOND, created_at, NOW()) AS age "
                "FROM " + table + " WHERE " + where_sql, params)
    row = cur.fetchone()
    if not row:
        return 404, '消息不存在'
    if row['sender_id'] != user_id:
        return 403, '只能撤回自己发的消息'
    if row.get('recalled_at'):
        return 400, '这条已经撤回了'
    if row.get('age') is not None and row['age'] > RECALL_WINDOW_SECONDS:
        return 400, '超过 2 分钟，不能撤回了'
    cur.execute("UPDATE " + table + " SET recalled_at=NOW() WHERE " + where_sql,
                params)
    return 200, None


@bp.route('/api/messages/<int:mid>/recall', methods=['POST'])
@require_login
def message_recall(mid, user=None):
    """撤回自己发的单聊消息（2 分钟内）；占位展示，已读不回退。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            status, err = _recall_row(cur, 'messages', 'id=%s', (mid,), user['id'])
            if err:
                return jsonify({'error': err}), status
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': mid,
                    'placeholder': '你撤回了一条消息'})


@bp.route('/api/groups/<int:gid>/messages/<int:mid>/recall', methods=['POST'])
@require_login
def group_message_recall(gid, mid, user=None):
    """撤回自己发的群消息（2 分钟内，须仍是群成员）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM chat_group_members "
                        "WHERE group_id=%s AND user_id=%s", (gid, user['id']))
            if not cur.fetchone():
                return jsonify({'error': '你不是群成员'}), 403
            status, err = _recall_row(cur, 'group_messages',
                                      'id=%s AND group_id=%s', (mid, gid),
                                      user['id'])
            if err:
                return jsonify({'error': err}), status
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': mid,
                    'placeholder': '你撤回了一条消息'})


# ── 系统通知（用户侧入口，批次 12 任务 17） ──
# 管理后台发通知走 /api/admin/notices，写入 notifications 表（type='admin_notice'，
# extra 是 JSON {"title": ..., "content": ...}，每人一行）；这里只读当前用户自己的行，
# 不动管理后台的发通知功能和接口。
@bp.route('/api/notices', methods=['GET'])
@require_login
def user_notices(user=None):
    """当前用户可见的系统通知（管理后台发给全体/该用户的），按时间倒序。

    与通知中心 /api/notifications 同源同一行（is_read 同步），这里是
    消息页/App 系统 tab 的专用口径：只 admin_notice、带 total/unread。
    """
    try:
        page = max(1, int(request.args.get('page') or 1))
        size = min(50, max(1, int(request.args.get('size') or 20)))
    except (TypeError, ValueError):
        return jsonify({'error': '分页参数不对'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) c FROM notifications WHERE user_id=%s AND type='admin_notice'", (user['id'],))
            total = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) c FROM notifications WHERE user_id=%s AND type='admin_notice' AND is_read=0", (user['id'],))
            unread = cur.fetchone()['c']
            cur.execute("""SELECT id, extra, is_read, CAST(created_at AS CHAR) created_at
                FROM notifications WHERE user_id=%s AND type='admin_notice'
                ORDER BY id DESC LIMIT %s OFFSET %s""", (user['id'], size, (page - 1) * size))
            items = []
            for r in cur.fetchall():
                title, content = '系统通知', ''
                try:
                    e = json.loads(r['extra'] or '{}')
                    if isinstance(e, dict):
                        if isinstance(e.get('title'), str) and e['title']:
                            title = e['title']
                        if isinstance(e.get('content'), str):
                            content = e['content']
                    else:
                        content = (r['extra'] or '')[:500]
                except Exception:
                    content = (r['extra'] or '')[:500]
                items.append({'id': r['id'], 'title': title, 'content': content,
                              'is_read': bool(r['is_read']), 'created_at': r['created_at']})
        return jsonify({'total': total, 'unread': unread, 'page': page, 'items': items})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '系统通知没加载出来，稍后再试'}), 500
    finally:
        conn.close()


@bp.route('/api/notices/read', methods=['POST'])
@require_login
def user_notices_read(user=None):
    """把系统通知标为已读：不传 ids 或 ids=[] 则全部标已读（App 既有
    契约），传非空 ids 只标指定几条。ids 全非法时 400 明说，绝不
    顺手把全部标已读；回 updated 实际更新条数。"""
    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify({'error': '参数不对'}), 400
    raw = data.get('ids')
    if raw is not None and not isinstance(raw, list):
        return jsonify({'error': '参数不对'}), 400
    ids = []
    for x in (raw or [])[:200]:
        if isinstance(x, bool):
            continue
        if isinstance(x, int):
            n = x
        elif isinstance(x, str) and x.strip().isdigit():
            n = int(x.strip())
        else:
            continue
        if n > 0 and n not in ids:
            ids.append(n)
    if raw and not ids:
        return jsonify({'error': '没有要标已读的通知'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if ids:
                ph = ','.join(['%s'] * len(ids))
                cur.execute("UPDATE notifications SET is_read=1 WHERE user_id=%s AND type='admin_notice' AND id IN (" + ph + ")",
                            (user['id'], *ids))
            else:
                cur.execute("UPDATE notifications SET is_read=1 WHERE user_id=%s AND type='admin_notice' AND is_read=0", (user['id'],))
            updated = cur.rowcount
        conn.commit()
        return jsonify({'ok': True, 'updated': updated})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '标已读没成功，稍后再试'}), 500
    finally:
        conn.close()
