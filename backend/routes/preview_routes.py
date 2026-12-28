# -*- coding: utf-8 -*-
"""原文件只读预览（P2-23）：PDF 直接回原文件；Office（docx/pptx/xlsx 及老格式
doc/ppt/xls）用 LibreOffice headless 一次性转 PDF，缓存到 uploads/previews/，
前端用 pdf.js 渲染。只读、不起常驻服务；转码用全局锁串行（防 1.9GB 生产机
并发 OOM），单次超时 120 秒，冷启动失败重试一次。MD/TXT/HTML 已有 Markdown
正文，不做原文件预览。

安全：只认 docs.attachment 里 imports/ 或 attachments/ 下的随机名文件（正则校验，防路径遍历）；
可见性复用 fetch_doc_visible（can_view_doc）。
"""
from flask import Blueprint, request, jsonify, send_file
import json
import os
import re
import subprocess
import tempfile
import threading
import shutil
import time

from auth import get_current_user, require_login
from config import UPLOAD_FOLDER
from db import get_conn
from shared import fetch_doc_visible

bp = Blueprint('preview', __name__)

DIRECT_EXT = {'pdf'}
CONVERTIBLE_EXT = {'docx', 'pptx', 'xlsx', 'doc', 'ppt', 'xls'}
NO_PREVIEW_EXT = {'md', 'markdown', 'txt', 'html', 'htm'}
CONVERT_TIMEOUT = 120
# imports|attachments/<16 位随机 hex>.<ext> —— 导入/附件落盘的命名规则
_ATT_RE = re.compile(r'^(imports|attachments)/[0-9a-f]{16}\.[A-Za-z0-9]+$')
# 全局转码锁：一次只转一个文件（实测单次峰值约 220MB，1.9GB 机器并发转会 OOM）
_convert_lock = threading.Lock()
# 转码失败负缓存（2026-12-29）：坏文件此前每次请求都重试两遍 soffice 并占住
# 全局锁，好文件排队等它。失败在 previews/ 落 .fail 标记（多 worker 共享，
# 内存 dict 跨不了 worker），TTL 内直接回失败不进锁；源文件被换新
# （mtime 晚于标记）或 TTL 过期后自动重试，成功即删标记。
NEGATIVE_CACHE_TTL = 600
_CONVERT_FAIL_MSG = '这个文件暂时转不出预览，可能已损坏；可以先下载原文件查看，稍后再试'


def _negative_cached(cache_path, src_path):
    marker = cache_path + '.fail'
    try:
        fail_at = os.path.getmtime(marker)
    except OSError:
        return False
    if time.time() - fail_at >= NEGATIVE_CACHE_TTL:
        return False
    try:
        return os.path.getmtime(src_path) <= fail_at
    except OSError:
        return False


def _mark_convert_failed(cache_path):
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        with open(cache_path + '.fail', 'w') as f:
            f.write(str(int(time.time())))
    except OSError:
        pass  # 标记写不上不影响本次失败响应，下次重试而已


def _resolve_source(doc):
    """校验 attachment 并返回 (ext, 原文件绝对路径)；不合法返回 (None, 错误响应)。"""
    att = (doc.get('attachment') or '').strip()
    if not att:
        return None, (jsonify({'error': 'no_source_file', 'message': '这篇笔记没有原文件'}), 404)
    if not _ATT_RE.match(att):
        return None, (jsonify({'error': 'no_source_file', 'message': '这篇笔记没有可预览的原文件'}), 404)
    ext = att.rsplit('.', 1)[-1].lower()
    src = os.path.join(UPLOAD_FOLDER, att.split('/')[0], os.path.basename(att))
    if not os.path.isfile(src):
        return None, (jsonify({'error': 'no_source_file', 'message': '原文件已丢失'}), 404)
    return (ext, src), None


def _pdf_pages(path):
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    try:
        d = pymupdf.open(path)
        try:
            return d.page_count
        finally:
            d.close()
    except Exception:
        return None


def _convert_to_pdf(src_path, cache_path):
    """soffice 一次性转码（串行 + 超时 + 冷启动重试一次）；成功返回 True。"""
    tmpdir = tempfile.mkdtemp(prefix='zhiyu-preview-')
    try:
        for attempt in (1, 2):
            try:
                p = subprocess.run(
                    ['soffice', '--headless', '--norestore',
                     '-env:UserInstallation=file://' + os.path.join(tmpdir, 'profile'),
                     '--convert-to', 'pdf', '--outdir', tmpdir, src_path],
                    capture_output=True, text=True, timeout=CONVERT_TIMEOUT)
            except subprocess.TimeoutExpired:
                print('[preview] 转码超时（120s）：', src_path)
                return False
            out_name = os.path.splitext(os.path.basename(src_path))[0] + '.pdf'
            out_path = os.path.join(tmpdir, out_name)
            if p.returncode == 0 and os.path.isfile(out_path):
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                # shutil.move：/tmp 是独立 tmpfs，os.replace 会报跨设备 EXDEV
                shutil.move(out_path, cache_path)
                return True
            print('[preview] 转码失败（第 %d 次）：rc=%s %s' % (
                attempt, p.returncode, (p.stderr or p.stdout or '')[-300:]))
        return False
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _ensure_pdf(doc_id, ext, src_path):
    """返回 (pdf 绝对路径, 错误信息)。PDF 直接用原文件；Office 走缓存或转码。"""
    if ext == 'pdf':
        return src_path, None
    base = os.path.splitext(os.path.basename(src_path))[0]
    cache_path = os.path.join(UPLOAD_FOLDER, 'previews',
                              os.path.basename(os.path.dirname(src_path)) + '-' + base + '.pdf')
    if os.path.isfile(cache_path) and os.path.getmtime(cache_path) >= os.path.getmtime(src_path):
        return cache_path, None
    # 负缓存快查在锁外：坏文件不排队、更不占锁拖住好文件
    if _negative_cached(cache_path, src_path):
        return None, _CONVERT_FAIL_MSG
    with _convert_lock:
        # 锁内再查一次：等待期间可能已有别的请求转好（或已失败落标记，
        # 并发同文件只转一次，等待者直接吃负缓存）
        if os.path.isfile(cache_path) and os.path.getmtime(cache_path) >= os.path.getmtime(src_path):
            return cache_path, None
        if _negative_cached(cache_path, src_path):
            return None, _CONVERT_FAIL_MSG
        if _convert_to_pdf(src_path, cache_path):
            try:
                os.remove(cache_path + '.fail')
            except OSError:
                pass
            return cache_path, None
        _mark_convert_failed(cache_path)
        return None, _CONVERT_FAIL_MSG


def _load_doc(doc_id):
    """取文档 + 可见性 + 原文件门禁；失败返回 (None, 错误响应)。

    私密笔记对无权者一律 404（与不存在同形，不泄露存在性）；
    作者关了下载（downloadable=0）的公开笔记，非作者不许借原文件
    预览拿到整份 PDF——与 /download、/export、合集导出同一口径，
    作者与管理员不受限。"""
    doc, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        if err[1] == 403:
            return None, (jsonify({'error': 'not_found'}), 404)
        return None, err
    if doc.get('downloadable') == 0:
        user = get_current_user()
        if not (user and (user.get('role') == 'admin'
                          or (doc.get('user_id')
                              and doc['user_id'] == user['id']))):
            return None, (jsonify({'error': '作者未开放下载'}), 403)
    return doc, None


@bp.route('/api/preview/<int:doc_id>', methods=['GET'])
def preview_info(doc_id):
    """预览元信息：{status, source_ext, pages, size, url}。
    status: ready（可预览）/ not_needed（MD/TXT/HTML，已有正文）/ failed（转码失败）。"""
    doc, err = _load_doc(doc_id)
    if err:
        return err
    res, err2 = _resolve_source(doc)
    if err2:
        return err2
    ext, src_path = res
    if ext in NO_PREVIEW_EXT:
        return jsonify({'status': 'not_needed', 'source_ext': ext,
                        'message': '已有 Markdown 正文，无需查看原文件'})
    if ext not in DIRECT_EXT and ext not in CONVERTIBLE_EXT:
        return jsonify({'error': 'unsupported', 'message': '该格式暂不支持原文件预览'}), 400
    pdf_path, conv_err = _ensure_pdf(doc_id, ext, src_path)
    if conv_err:
        return jsonify({'status': 'failed', 'source_ext': ext, 'message': conv_err})
    return jsonify({'status': 'ready', 'source_ext': ext,
                    'pages': _pdf_pages(pdf_path),
                    'size': os.path.getsize(pdf_path),
                    'url': '/api/preview/%d/file' % doc_id})


@bp.route('/api/preview/<int:doc_id>/file', methods=['GET'])
def preview_file(doc_id):
    """预览用 PDF 字节流（原 PDF 或转码缓存）；带鉴权，不走 /uploads 静态路由。"""
    doc, err = _load_doc(doc_id)
    if err:
        return err
    res, err2 = _resolve_source(doc)
    if err2:
        return err2
    ext, src_path = res
    if ext in NO_PREVIEW_EXT or (ext not in DIRECT_EXT and ext not in CONVERTIBLE_EXT):
        return jsonify({'error': 'unsupported', 'message': '该格式暂不支持原文件预览'}), 400
    pdf_path, conv_err = _ensure_pdf(doc_id, ext, src_path)
    if conv_err:
        return jsonify({'error': 'convert_failed', 'message': conv_err}), 500
    title = (doc.get('title') or '原文件').strip() or '原文件'
    resp = send_file(pdf_path, mimetype='application/pdf', as_attachment=False,
                     download_name=title + '.pdf', max_age=0)
    resp.headers['Cache-Control'] = 'private, max-age=0'
    return resp


# ── 消息文件预览（2026-12-26）：私聊/群聊附件 Office 在线预览 ──
# 与笔记预览同一条转码链（soffice 串行+缓存 previews/chat-<随机名>.pdf）。
# 隐私：成员条件写进 SQL，非成员/不存在/非文件/附件非法一律同一个 404，
# 不泄露消息是否存在、文件名是什么。签名链接口径不变：这里不拼签名 URL，
# 预览字节走带登录态的接口本身，前端用 Bearer 拉 blob 渲染。
_CHAT_ATT_RE = re.compile(r'^/uploads/chat/[0-9a-f]{16}\.([a-z0-9]+)$')
_NOT_FOUND = ({'error': 'not_found', 'message': '文件不存在或无权查看'}, 404)


def _load_chat_file(scope, msg_id, user_id):
    """取消息附件并验成员身份；成功返回 ((ext, src_path, name), None)。"""
    if scope not in ('direct', 'group'):
        return None, (jsonify(_NOT_FOUND[0]), _NOT_FOUND[1])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if scope == 'direct':
                cur.execute(
                    "SELECT id, sender_id, receiver_id, kind, attachment "
                    "FROM messages WHERE id=%s AND (sender_id=%s OR receiver_id=%s)",
                    (msg_id, user_id, user_id))
            else:
                cur.execute(
                    "SELECT gm.id, gm.group_id, gm.sender_id, gm.kind, gm.attachment "
                    "FROM group_messages gm "
                    "JOIN chat_group_members m ON m.group_id=gm.group_id AND m.user_id=%s "
                    "WHERE gm.id=%s",
                    (user_id, msg_id))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row or (row.get('kind') or 'text') != 'file':
        return None, (jsonify(_NOT_FOUND[0]), _NOT_FOUND[1])
    att = row.get('attachment')
    if isinstance(att, str):
        try:
            att = json.loads(att)
        except Exception:
            att = None
    url = str((att or {}).get('url') or '').split('?')[0]
    m = _CHAT_ATT_RE.match(url)
    if not m:
        return None, (jsonify(_NOT_FOUND[0]), _NOT_FOUND[1])
    ext = m.group(1).lower()
    src = os.path.join(UPLOAD_FOLDER, 'chat', os.path.basename(url))
    # 不支持的格式先由上层明说 400，不被「文件丢失」盖掉
    if (ext in DIRECT_EXT or ext in CONVERTIBLE_EXT) and not os.path.isfile(src):
        return None, (jsonify({'error': 'no_source_file',
                                'message': '原文件已丢失，请让对方重新发送'}), 404)
    name = str(att.get('name') or '文件').strip() or '文件'
    return (ext, src, name), None


@bp.route('/api/preview/chat/<scope>/<int:msg_id>', methods=['GET'])
@require_login
def chat_preview_info(scope, msg_id, user=None):
    """消息文件预览元信息，口径同笔记预览：ready/failed/400 不支持。"""
    res, err = _load_chat_file(scope, msg_id, user['id'])
    if err:
        return err
    ext, src_path, _name = res
    if ext not in DIRECT_EXT and ext not in CONVERTIBLE_EXT:
        return jsonify({'error': 'unsupported',
                        'message': '该格式暂不支持在线预览，请下载后查看'}), 400
    pdf_path, conv_err = _ensure_pdf(msg_id, ext, src_path)
    if conv_err:
        return jsonify({'status': 'failed', 'source_ext': ext,
                        'message': '在线预览转码失败，可以下载后查看'})
    return jsonify({'status': 'ready', 'source_ext': ext,
                    'pages': _pdf_pages(pdf_path),
                    'size': os.path.getsize(pdf_path),
                    'url': '/api/preview/chat/%s/%d/file' % (scope, msg_id)})


@bp.route('/api/preview/chat/<scope>/<int:msg_id>/file', methods=['GET'])
@require_login
def chat_preview_file(scope, msg_id, user=None):
    """消息文件预览 PDF 字节流（原 PDF 或转码缓存），成员才给。"""
    res, err = _load_chat_file(scope, msg_id, user['id'])
    if err:
        return err
    ext, src_path, name = res
    if ext not in DIRECT_EXT and ext not in CONVERTIBLE_EXT:
        return jsonify({'error': 'unsupported',
                        'message': '该格式暂不支持在线预览，请下载后查看'}), 400
    pdf_path, conv_err = _ensure_pdf(msg_id, ext, src_path)
    if conv_err:
        return jsonify({'error': 'convert_failed',
                        'message': '在线预览转码失败，可以下载后查看'}), 500
    title = os.path.splitext(name)[0] or '文件'
    resp = send_file(pdf_path, mimetype='application/pdf', as_attachment=False,
                     download_name=title + '.pdf', max_age=0)
    resp.headers['Cache-Control'] = 'private, max-age=0'
    return resp
