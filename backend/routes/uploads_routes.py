# -*- coding: utf-8 -*-
"""上传文件访问（私有签名止血，2026-12-12 yao 批准）。

/uploads/<path> 不再裸奔，按引用方定性放行：
1. 头像/主页背景/预设封面：天生公开，public 缓存；
2. 带有效签名（exp+sig，见 signed_uploads）：放行，private 缓存；
3. 被公开内容引用（公开笔记/合集/主页）：公开地址照常，public 缓存；
4. 登录且为归属方（首传者/引用笔记作者/聊天参与方/管理员）：
   放行，private 缓存；
5. 其余（私有文件无签名、签名过期/伪造、陌生人）：403。
去重共用同一物理文件时按引用方判：有公开引用即公开，
只有私有引用则必须签名——私有图不会因去重被永久公开，
除非作者自己把它放进了公开笔记。

POST /api/uploads/sign：客户端签名过期时换新签（登录态，
逐个按同一套归属规则校验，无权的不给签）。
"""
import hashlib
import os

from flask import Blueprint, jsonify, request, send_from_directory

from auth import get_current_user, require_login
from config import UPLOAD_FOLDER
from db import get_conn
from signed_uploads import (chat_file_revoked, has_public_reference,
                            is_always_public, normalize_rel, sign_rel,
                            user_may_access, verify)

bp = Blueprint('uploads', __name__)

# 公开图文件名唯一（随机段/内容去重、从不原地覆盖），可长缓存；
# 私有图签名窗口 5–30 分钟，private 短缓存不进共享缓存。
_PUBLIC_CC = 'public, max-age=604800, immutable'
_PRIVATE_CC = 'private, max-age=600'

# 缩略图（2026-12-27 性能批）：列表页按显示尺寸封顶 ?w=，不再拉原图
# 当缩略图。只认白名单宽度防滥用生成；生成结果落 uploads 同级
# uploads_thumbs/（不挂静态路由，仍走本路由权限判定后才发）。
_THUMB_WIDTHS = (96, 192, 320, 640, 960)
_THUMB_EXTS = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp')


def _thumb_path(rel, width):
    src = os.path.join(UPLOAD_FOLDER, rel)
    try:
        st = os.stat(src)
    except OSError:
        return None
    key = hashlib.sha256(
        ('%s|%d|%d|%d' % (rel, st.st_mtime_ns, st.st_size, width))
        .encode('utf-8')).hexdigest()
    thumb_dir = os.path.join(os.path.dirname(UPLOAD_FOLDER), 'uploads_thumbs')
    return thumb_dir, key + '.jpg'


def _serve(rel, cache_control):
    width = request.args.get('w', type=int)
    if width in _THUMB_WIDTHS and rel.lower().endswith(_THUMB_EXTS):
        made = _make_thumb(rel, width)
        if made:
            thumb_dir, name = made
            resp = send_from_directory(thumb_dir, name)
            resp.headers['Cache-Control'] = cache_control
            return resp
    resp = send_from_directory(UPLOAD_FOLDER, rel)
    resp.headers['Cache-Control'] = cache_control
    return resp


def _make_thumb(rel, width):
    got = _thumb_path(rel, width)
    if not got:
        return None
    thumb_dir, name = got
    dst = os.path.join(thumb_dir, name)
    if os.path.isfile(dst):
        return thumb_dir, name
    try:
        from PIL import Image, ImageOps
        src = os.path.join(UPLOAD_FOLDER, rel)
        with Image.open(src) as img:
            if img.width <= width:
                return None  # 原图已不宽于显示尺寸，直接发原图
            img = ImageOps.exif_transpose(img)
            img.thumbnail((width, width * 4))
            if img.mode in ('RGBA', 'LA', 'P'):
                bg = Image.new('RGB', img.size, (255, 255, 255))
                rgba = img.convert('RGBA')
                bg.paste(rgba, mask=rgba.split()[-1])
                img = bg
            else:
                img = img.convert('RGB')
            os.makedirs(thumb_dir, exist_ok=True)
            tmp = dst + '.tmp%d' % os.getpid()
            img.save(tmp, 'JPEG', quality=82)
            os.replace(tmp, dst)
        return thumb_dir, name
    except Exception:
        return None  # 缩略图生成失败回原图，不挡看图


@bp.route('/uploads/<path:filename>')
def uploaded_file(filename):
    rel = normalize_rel(filename)
    if not rel:
        return jsonify({'error': 'not_found'}), 404
    if is_always_public(rel):
        return _serve(rel, _PUBLIC_CC)
    if rel.startswith('chat/'):
        # 聊天文件（语音/文件消息）：先查撤回/清空，旧签名链接
        # 在撤回后立刻失效，不能等 30 分钟签名过期。被公开内容
        # 引用过的按公开对待（作者自己放进公开笔记的）。
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if has_public_reference(cur, rel):
                    return _serve(rel, _PUBLIC_CC)
                if chat_file_revoked(cur, rel):
                    return jsonify(
                        {'error': 'forbidden',
                         'message': '这条消息已撤回或删除，文件不能再打开'}), 403
                if verify(rel, request.args.get('exp'),
                          request.args.get('sig')):
                    return _serve(rel, _PRIVATE_CC)
                user = get_current_user()
                if user and user_may_access(cur, rel, user):
                    return _serve(rel, _PRIVATE_CC)
        finally:
            conn.close()
        return jsonify({'error': 'forbidden',
                        'message': '这个文件是私有的，链接已过期或无权访问'}), 403
    if verify(rel, request.args.get('exp'), request.args.get('sig')):
        return _serve(rel, _PRIVATE_CC)
    # 无有效签名：公开引用放行（公开地址照常），否则查登录归属
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if has_public_reference(cur, rel):
                return _serve(rel, _PUBLIC_CC)
            user = get_current_user()
            if user and user_may_access(cur, rel, user):
                return _serve(rel, _PRIVATE_CC)
    finally:
        conn.close()
    return jsonify({'error': 'forbidden',
                    'message': '这个文件是私有的，链接已过期或无权访问'}), 403


@bp.route('/api/uploads/sign', methods=['POST'])
@require_login
def sign_uploads(user=None):
    """批量换签：{urls: [...]} → {signed: {原地址: 签名地址}}。
    只给本人有权读的（归属/公开引用/天生公开），无权的跳过不报错，
    客户端拿不到就保持原样显示失败态。"""
    data = request.get_json(silent=True) or {}
    urls = data.get('urls') or []
    if not isinstance(urls, list) or len(urls) > 50:
        return jsonify({'error': 'bad_request'}), 400
    signed = {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for u in urls:
                rel = normalize_rel(u)
                if not rel:
                    continue
                if (is_always_public(rel)
                        or has_public_reference(cur, rel)
                        or user_may_access(cur, rel, user)):
                    signed[str(u)] = sign_rel(rel)
    finally:
        conn.close()
    return jsonify({'signed': signed})
