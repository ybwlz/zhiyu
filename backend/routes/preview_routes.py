# -*- coding: utf-8 -*-
"""原文件只读预览（P2-23）：PDF 直接回原文件；Office（docx/pptx/xlsx 及老格式
doc/ppt/xls）用 LibreOffice headless 一次性转 PDF，缓存到 uploads/previews/，
前端用 pdf.js 渲染。只读、不起常驻服务；转码用全局锁串行（防 1.9GB 生产机
并发 OOM），单次超时 120 秒，冷启动失败重试一次。MD/TXT/HTML 已有 Markdown
正文，不做原文件预览。

安全：只认 docs.attachment 里 imports/ 下的随机名文件（正则校验，防路径遍历）；
可见性复用 fetch_doc_visible（can_view_doc）；收费仅预览的笔记未购买者不给原文件。
"""
from flask import Blueprint, request, jsonify, send_file
import os
import re
import subprocess
import tempfile
import threading
import shutil

from config import UPLOAD_FOLDER
from db import get_conn
from shared import fetch_doc_visible

bp = Blueprint('preview', __name__)

DIRECT_EXT = {'pdf'}
CONVERTIBLE_EXT = {'docx', 'pptx', 'xlsx', 'doc', 'ppt', 'xls'}
NO_PREVIEW_EXT = {'md', 'markdown', 'txt', 'html', 'htm'}
CONVERT_TIMEOUT = 120
# imports/<16 位随机 hex>.<ext> —— P2-22 落盘时的命名规则
_ATT_RE = re.compile(r'^imports/[0-9a-f]{16}\.[A-Za-z0-9]+$')
# 全局转码锁：一次只转一个文件（实测单次峰值约 220MB，1.9GB 机器并发转会 OOM）
_convert_lock = threading.Lock()


def _purchased(user_id, doc_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM purchased_docs WHERE user_id=%s AND doc_id=%s",
                        (user_id, doc_id))
            return bool(cur.fetchone())
    except Exception:
        return False
    finally:
        conn.close()


def _check_origin(user, doc):
    """原文件预览的额外门禁：收费仅预览的笔记，未购买者不给原文件全文。"""
    if not doc.get('preview_only'):
        return None
    if user and (user.get('id') == doc.get('user_id') or user.get('role') == 'admin'):
        return None
    if user and _purchased(user['id'], doc['id']):
        return None
    return jsonify({'error': 'need_purchase', 'message': '该笔记为收费内容，请先购买再查看原文件'}), 403


def _resolve_source(doc):
    """校验 attachment 并返回 (ext, 原文件绝对路径)；不合法返回 (None, 错误响应)。"""
    att = (doc.get('attachment') or '').strip()
    if not att:
        return None, (jsonify({'error': 'no_source_file', 'message': '这篇笔记没有原文件'}), 404)
    if not _ATT_RE.match(att):
        return None, (jsonify({'error': 'no_source_file', 'message': '这篇笔记没有可预览的原文件'}), 404)
    ext = att.rsplit('.', 1)[-1].lower()
    src = os.path.join(UPLOAD_FOLDER, 'imports', os.path.basename(att))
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
    cache_path = os.path.join(UPLOAD_FOLDER, 'previews', base + '.pdf')
    if os.path.isfile(cache_path) and os.path.getmtime(cache_path) >= os.path.getmtime(src_path):
        return cache_path, None
    with _convert_lock:
        # 锁内再查一次：等待期间可能已有别的请求转好
        if os.path.isfile(cache_path) and os.path.getmtime(cache_path) >= os.path.getmtime(src_path):
            return cache_path, None
        if _convert_to_pdf(src_path, cache_path):
            return cache_path, None
        return None, '原文件转码失败，请稍后重试'


def _load_doc(doc_id):
    """取文档 + 可见性 + 原文件门禁；失败返回 (None, 错误响应)。"""
    doc, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return None, err
    from auth import get_current_user
    denied = _check_origin(get_current_user(), doc)
    if denied:
        return None, denied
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
