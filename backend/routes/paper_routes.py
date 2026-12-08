# -*- coding: utf-8 -*-
"""纸（00 §6.2 / L4 纸模型第一片，2026-12-08 yao 定案）：导入的 PDF /
Word 就是一张纸——不转 Markdown、不重排，服务端把每一页按原版面
渲染成图，客户端在页图上叠手写图层（笔画走 /api/inks，kind='layer'，
block_id = paper:<docId>:<page>，坐标 0–1 归一化，见 Flutter
lib/paper/paper_ink.dart）。

为什么服务端渲染：Flutter 端没有能渲染已有 PDF 页面的包（pub-cache
只有生成 PDF 的 pdf 库），且禁止联网 pub get；后端 PyMuPDF 本来就在
（import/preview 都在用），逐页渲染 PNG 后版面由 PDF 本身钉死，
端上只是图片 + 墨迹层，零重排风险。

门禁与 preview_routes 完全同一套（直接复用其 _load_doc /
_resolve_source / _ensure_pdf）：fetch_doc_visible 可见性 + 收费仅
预览未购买不给原文件。Word 先经 LibreOffice 转 PDF（缓存
uploads/previews/），PDF 直接用原件。

端点（新信封 {ok, data/error}，与 /api/inks 同口径）：
- GET /api/paper/<doc_id>            纸信息：页数 + 每页尺寸（pt）
- GET /api/paper/<doc_id>/page/<n>   第 n 页（1 起）渲染图 PNG
渲染缓存 uploads/previews/paper/<源文件基名>/p<n>.png，缓存 mtime
不早于 PDF mtime 才用（与 preview 缓存同口径）。
"""
from flask import Blueprint, jsonify, send_file
import os

from config import UPLOAD_FOLDER
from routes.preview_routes import (
    _load_doc, _resolve_source, _ensure_pdf,
    DIRECT_EXT, CONVERTIBLE_EXT, NO_PREVIEW_EXT,
)

bp = Blueprint('paper', __name__)

# 渲染倍率：2.0 = 144dpi，A4 页约 1190×1684，笔画放大看不糊，
# 单页 PNG 体积也可控。改这里要同步改缓存键（文件名带倍率）。
RENDER_ZOOM = 2.0


def _ok(data, status=200):
    return jsonify({'ok': True, 'data': data}), status


def _err(code, message, status):
    return jsonify({'ok': False, 'error': {'code': code, 'message': message}}), status


def _pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


def _open_pdf(pdf_path):
    return _pymupdf().open(pdf_path)


def _prepare_pdf(doc_id):
    """过门禁 + 拿到 PDF 路径；返回 (doc, pdf_path, 错误响应)。
    错误响应可能是 preview 的旧式 {error} 形态，原样透传。"""
    doc, err = _load_doc(doc_id)
    if err:
        return None, None, err
    res, err2 = _resolve_source(doc)
    if err2:
        return None, None, err2
    ext, src_path = res
    if ext in NO_PREVIEW_EXT:
        return None, None, _err('not_paper', '这份文件已有正文，不是纸', 400)
    if ext not in DIRECT_EXT and ext not in CONVERTIBLE_EXT:
        return None, None, _err('unsupported', '该格式暂不能当纸打开', 400)
    pdf_path, conv_err = _ensure_pdf(doc_id, ext, src_path)
    if conv_err:
        return None, None, _err('convert_failed', conv_err, 500)
    return doc, pdf_path, None


def _page_sizes(pdf_path):
    """每页尺寸（pt，PDF 原生坐标）：[[w, h], ...]，读失败给 None。"""
    try:
        d = _open_pdf(pdf_path)
        try:
            return [[round(p.rect.width, 2), round(p.rect.height, 2)]
                    for p in d]
        finally:
            d.close()
    except Exception:
        return None


def _render_cache_path(pdf_path, page):
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    return os.path.join(UPLOAD_FOLDER, 'previews', 'paper', base,
                        'p%d-z%s.png' % (page, RENDER_ZOOM))


def _ensure_page_png(pdf_path, page):
    """第 page 页（1 起）的渲染图路径；越界/失败返回 None。
    缓存 mtime 不早于 PDF mtime 才复用。"""
    cache_path = _render_cache_path(pdf_path, page)
    if (os.path.isfile(cache_path)
            and os.path.getmtime(cache_path) >= os.path.getmtime(pdf_path)):
        return cache_path
    try:
        d = _open_pdf(pdf_path)
        try:
            if page < 1 or page > d.page_count:
                return None
            pix = d.load_page(page - 1).get_pixmap(
                matrix=_pymupdf().Matrix(RENDER_ZOOM, RENDER_ZOOM))
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            pix.save(cache_path)
        finally:
            d.close()
    except Exception as e:
        print('[paper] 渲染第 %d 页失败：' % page, e)
        return None
    return cache_path


@bp.route('/api/paper/<int:doc_id>', methods=['GET'])
def paper_info(doc_id):
    """纸信息：{title, source_ext, pages, page_sizes}。"""
    doc, pdf_path, err = _prepare_pdf(doc_id)
    if err:
        return err
    sizes = _page_sizes(pdf_path)
    if sizes is None:
        return _err('read_failed', '原文件读不出来', 500)
    att = (doc.get('attachment') or '').strip()
    ext = att.rsplit('.', 1)[-1].lower() if '.' in att else ''
    return _ok({
        'title': (doc.get('title') or '纸').strip() or '纸',
        'source_ext': ext,
        'pages': len(sizes),
        'page_sizes': sizes,
        # 归属：客户端据此决定给不给「在这一页写」（写走 /api/inks，
        # 本就只认作者；这里只是让界面先藏掉，免得点进去才吃 403）。
        'user_id': doc.get('user_id'),
    })


@bp.route('/api/paper/<int:doc_id>/page/<int:page>', methods=['GET'])
def paper_page(doc_id, page):
    """第 page 页（1 起）的渲染图 PNG。"""
    doc, pdf_path, err = _prepare_pdf(doc_id)
    if err:
        return err
    png_path = _ensure_page_png(pdf_path, page)
    if not png_path:
        return _err('not_found', '没有这一页', 404)
    resp = send_file(png_path, mimetype='image/png', max_age=0)
    resp.headers['Cache-Control'] = 'private, max-age=0'
    return resp
