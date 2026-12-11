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
from flask import Blueprint, jsonify, request, send_from_directory

from auth import get_current_user, require_login
from config import UPLOAD_FOLDER
from db import get_conn
from signed_uploads import (has_public_reference, is_always_public,
                            normalize_rel, sign_rel, user_may_access, verify)

bp = Blueprint('uploads', __name__)


@bp.route('/uploads/<path:filename>')
def uploaded_file(filename):
    rel = normalize_rel(filename)
    if not rel:
        return jsonify({'error': 'not_found'}), 404
    if is_always_public(rel):
        resp = send_from_directory(UPLOAD_FOLDER, rel)
        resp.headers['Cache-Control'] = 'public, max-age=600'
        return resp
    if verify(rel, request.args.get('exp'), request.args.get('sig')):
        resp = send_from_directory(UPLOAD_FOLDER, rel)
        # 私有文件不进共享缓存；浏览器私有缓存 10 分钟内复用
        resp.headers['Cache-Control'] = 'private, max-age=600'
        return resp
    # 无有效签名：公开引用放行（公开地址照常），否则查登录归属
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if has_public_reference(cur, rel):
                resp = send_from_directory(UPLOAD_FOLDER, rel)
                resp.headers['Cache-Control'] = 'public, max-age=600'
                return resp
            user = get_current_user()
            if user and user_may_access(cur, rel, user):
                resp = send_from_directory(UPLOAD_FOLDER, rel)
                resp.headers['Cache-Control'] = 'private, max-age=600'
                return resp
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
