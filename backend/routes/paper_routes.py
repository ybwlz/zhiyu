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

扫描成纸（00 §6.4，第二片）：ML Kit Document Scanner 不在 pub-cache、
禁止联网 pub get，端侧只做拍照/选图（image_picker 已在依赖里），
图像处理放服务端——Pillow 校验 + EXIF 旋正 + 长边限宽 → PyMuPDF
一图一页拼 PDF → 落成 imports/<16hex>.pdf 的私密 doc，之后整条纸链路
（信息/逐页渲染/墨迹层）零改动直接复用。透视校正/裁剪没有可用的包，
照片按原样整幅进纸。
- POST /api/paper/scan   收 1–20 张照片，返回 {id, title, pages}，201

OCR 转可编辑（00 §6.5，第三片）：本地 tesseract 识别（chi_sim+eng），
不走 AI vision（无逐词框、按图计费）。第四片改取图路径：优先取 PDF 页
内嵌原图（零重采样，根治渲染后生僻字读成拉丁串），取不到再回退 2 倍
渲染图；框仍以页坐标系为准、响应字段不变。结果存 paper_ocr 表，一页一行，
二次识别读缓存；PUT 只改用户校对后的 text，框不动。
- POST /api/paper/<doc_id>/page/<n>/ocr   识别（有缓存直接返回）
- GET  /api/paper/<doc_id>/page/<n>/ocr   读缓存，无则 404 no_ocr
- PUT  /api/paper/<doc_id>/page/<n>/ocr   保存校对后的 text

PDF 精读（文字层逐行）：有内嵌文字层的 PDF 不必 OCR，直接提文字层
逐行给客户端（行文本 + 0–1 归一化行框，坐标口径与 OCR 框一致），
客户端在页图上按行高亮/选读；扫描件无文字层时 source='none'、
空行返回（不报错），前端回退上面的 OCR 链路。文字层是原文件自带
的、每次现提即可，不落库。
- GET  /api/paper/<doc_id>/page/<n>/text  提取该页文字层逐行
"""
from flask import Blueprint, jsonify, request, send_file
import csv
import io
import json
import os
import secrets
import shutil
import subprocess
from datetime import datetime

from auth import require_login
from config import UPLOAD_FOLDER
from db import get_conn
from quota import (check_quota, find_file_by_sha256,
                   quota_exceeded_response, register_file, sha256_bytes)
from resource_sync import sync_doc
from resource_write import use_resources_write, insert_resource
from utils import make_slug, ensure_unique_slug, gen_public_id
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


def _pick_embedded_image(page):
    """页内嵌图片里挑最像正文的一张：面积最大，且宽高都不小于 50px
    （小图标/装饰图/透明遮罩排除）。返回 (xref, 宽, 高)；没有合条件的
    返回 None。get_images(full=True) 元组：(xref, smask, 宽, 高, ...)。"""
    try:
        images = page.get_images(full=True)
    except Exception:
        return None
    best = None
    for info in images or []:
        try:
            xref, w, h = info[0], int(info[2]), int(info[3])
        except (IndexError, TypeError, ValueError):
            continue
        if w < 50 or h < 50:
            continue
        if best is None or w * h > best[1] * best[2]:
            best = (xref, w, h)
    return best


def _embedded_cache_path(pdf_path, page, ext):
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    return os.path.join(UPLOAD_FOLDER, 'previews', 'paper', base,
                        'p%d-embedded.%s' % (page, ext))


def _ensure_page_ocr_image(pdf_path, page):
    """OCR 取图（第四片）：优先取页内嵌原图，取不到回退 2 倍渲染图。

    为什么取原图：渲染图经 ~5% 插值重采样后，tesseract 多语言 LSTM
    会把「知屿」这类生僻字读成拉丁串（64pt 夹具实测 RUG JE）；直接
    OCR 原图（native 分辨率、零重采样）则全对。

    返回 (图片路径, 落位矩形)：落位是该图在页内的归一化矩形
    (x0, y0, w, h)，OCR 框先按图归一化、再按此矩形换算到页坐标；
    整页图时为 (0, 0, 1, 1)。页越界/两路都失败返回 (None, None)。
    内嵌图抽取失败（非常见格式、转码失败）时静默回退渲染，不报错。"""
    try:
        d = _open_pdf(pdf_path)
        try:
            if page < 1 or page > d.page_count:
                return None, None
            pg = d.load_page(page - 1)
            pick = _pick_embedded_image(pg)
            if pick is not None:
                xref, _w, _h = pick
                try:
                    img = d.extract_image(xref)
                except Exception:
                    img = None
                raw = (img or {}).get('image')
                if raw:
                    ext = str((img or {}).get('ext') or 'png').lower()
                    if ext in ('png', 'jpg', 'jpeg', 'tif', 'tiff',
                               'bmp', 'gif', 'webp'):
                        blob, save_ext = raw, ext
                    else:
                        # JBIG2/JPX 等 tesseract 读不了的格式：PIL 转 PNG
                        #（只转编码、不重采样，像素与原图一致）；转不了就回退渲染。
                        try:
                            from PIL import Image
                            with Image.open(io.BytesIO(raw)) as im:
                                buf = io.BytesIO()
                                im.convert('RGB').save(buf, format='PNG')
                            blob, save_ext = buf.getvalue(), 'png'
                        except Exception:
                            blob, save_ext = None, None
                    if blob:
                        cache_path = _embedded_cache_path(pdf_path, page,
                                                          save_ext)
                        if not (os.path.isfile(cache_path)
                                and os.path.getmtime(cache_path)
                                >= os.path.getmtime(pdf_path)):
                            os.makedirs(os.path.dirname(cache_path),
                                        exist_ok=True)
                            with open(cache_path, 'wb') as f:
                                f.write(blob)
                        placement = (0.0, 0.0, 1.0, 1.0)
                        try:
                            rects = pg.get_image_rects(xref)
                            if rects:
                                r = max(rects,
                                        key=lambda x: x.width * x.height)
                                pw, ph = pg.rect.width, pg.rect.height
                                placement = (
                                    (r.x0 - pg.rect.x0) / pw,
                                    (r.y0 - pg.rect.y0) / ph,
                                    r.width / pw, r.height / ph)
                        except Exception:
                            pass
                        return cache_path, placement
            # 回退：2 倍渲染整页图（矢量文字页、空白页、无可用内嵌图）
            return _ensure_page_png(pdf_path, page), (0.0, 0.0, 1.0, 1.0)
        finally:
            d.close()
    except Exception as e:
        print('[paper-ocr] 取 OCR 图失败：', e)
        return None, None


def _remap_boxes_to_page(result, placement):
    """把图归一化框换算到页归一化坐标（内嵌图只占页一部分时用；
    整页图时 placement 为 (0,0,1,1)，原样返回）。"""
    x0, y0, w, h = placement
    if (x0, y0, w, h) == (0.0, 0.0, 1.0, 1.0):
        return result

    def remap(box):
        return [x0 + box[0] * w, y0 + box[1] * h,
                x0 + box[2] * w, y0 + box[3] * h]

    for line in result.get('lines', []):
        line['box'] = remap(line['box'])
        for wd in line.get('words', []):
            wd['box'] = remap(wd['box'])
    return result


def _paper_ocr_text(doc_id):
    """extracted_md（导入 OCR 搜索层）规范公式定界后返回；
    没有就空串，不编。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for table in ('docs', 'resources'):
                    try:
                        cur.execute(
                            "SELECT extracted_md FROM %s WHERE id=%%s"
                            % table, (doc_id,))
                        row = cur.fetchone()
                    except Exception:
                        row = None
                    if row and (row.get('extracted_md') or '').strip():
                        from formula_text import \
                            normalize_formula_delimiters
                        return normalize_formula_delimiters(
                            row['extracted_md'])
        finally:
            conn.close()
    except Exception:
        pass
    return ''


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
    content = doc.get('content') or ''
    ink_import = ':::ink-import' in content
    has_vector = False
    if ink_import and 'unlocked' not in content:
        try:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT id FROM ink_strokes WHERE resource_id=%s "
                        "AND block_id LIKE 'ink-import-base:%%' LIMIT 1",
                        (doc_id,))
                    has_vector = cur.fetchone() is not None
            finally:
                conn.close()
        except Exception:
            has_vector = False
    return _ok({
        'title': (doc.get('title') or '纸').strip() or '纸',
        'source_ext': ext,
        'pages': len(sizes),
        'page_sizes': sizes,
        # 归属：客户端据此决定给不给「在这一页写」（写走 /api/inks，
        # 本就只认作者；这里只是让界面先藏掉，免得点进去才吃 403）。
        'user_id': doc.get('user_id'),
        # 转手写导入标记：底图锁定/原笔画可解锁的界面口径
        'ink_import': ink_import,
        'ink_import_unlocked': ink_import and 'unlocked' in content,
        'ink_import_has_vector': has_vector,
        # 识别文字（搜索层）：手写版/原版/文字版三看法里文字版
        # 的数据源；公式定界规范后给，\\sin 不漏源码。
        'ocr_text': _paper_ocr_text(doc_id),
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


def _residual_pdf_path(doc, pdf_path):
    """转手写解锁后底图走残底 PDF（原笔画已并入可编辑层）；
    残底不在就回原文件（不让页面打不开）。"""
    content = (doc or {}).get('content') or ''
    if ':::ink-import' not in content or 'unlocked' not in content:
        return pdf_path
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    residual = os.path.join(UPLOAD_FOLDER, 'imports',
                            base + '-residual.pdf')
    return residual if os.path.isfile(residual) else pdf_path


@bp.route('/api/paper/<int:doc_id>/page/<int:page>/tile', methods=['GET'])
def paper_page_tile(doc_id, page):
    """一页的一段渲染图（长页瓦片）：?y0=&y1= 页 pt 纵向区间。

    享做长页 1524x4584pt 整页 2 倍渲染是 3048x9169 的大图，端上
    整图解码爆内存；瓦片按段出图（宽封顶约 1600px），客户端逐段
    解码、滚到哪段加载哪段。区间钳进页内，非法参数 400。"""
    doc, pdf_path, err = _prepare_pdf(doc_id)
    if err:
        return err
    try:
        y0 = float(request.args.get('y0', ''))
        y1 = float(request.args.get('y1', ''))
    except (TypeError, ValueError):
        return _err('bad_tile', '瓦片区间 y0/y1 必须是数字', 400)
    if y1 <= y0:
        return _err('bad_tile', '瓦片区间不对', 400)
    # ?original=1：对照原图开关要真原版（不走残底）
    if request.args.get('original') != '1':
        pdf_path = _residual_pdf_path(doc, pdf_path)
    fitz = _pymupdf()
    try:
        d = _open_pdf(pdf_path)
        try:
            if page < 1 or page > d.page_count:
                return _err('not_found', '没有这一页', 404)
            pg = d.load_page(page - 1)
            rect = pg.rect
            cy0 = max(rect.y0, rect.y0 + y0)
            cy1 = min(rect.y1, rect.y0 + y1)
            if cy1 <= cy0:
                return _err('bad_tile', '瓦片区间不在页内', 400)
            zoom = max(0.5, min(2.5, 1600 / max(rect.width, 1)))
            base = os.path.splitext(os.path.basename(pdf_path))[0]
            cache_path = os.path.join(
                UPLOAD_FOLDER, 'previews', 'paper', base,
                'p%d-tile-%d-%d-z%s.png' % (page, int(cy0 - rect.y0),
                                            int(cy1 - rect.y0),
                                            round(zoom, 2)))
            if not (os.path.isfile(cache_path)
                    and os.path.getmtime(cache_path)
                    >= os.path.getmtime(pdf_path)):
                clip = fitz.Rect(rect.x0, cy0, rect.x1, cy1)
                pix = pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom),
                                    clip=clip)
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                pix.save(cache_path)
        finally:
            d.close()
    except Exception as e:
        print('[paper] 瓦片渲染失败：', e)
        return _err('read_failed', '这一段读不出来', 500)
    resp = send_file(cache_path, mimetype='image/png', max_age=0)
    resp.headers['Cache-Control'] = 'private, max-age=0'
    return resp


# ── 扫描成纸（00 §6.4，第二片）─────────────────────────────

# 上限与 /api/import 同口径收敛：单张 10MB、总计 40MB（app 的
# MAX_CONTENT_LENGTH 是 50MB，留余量）、一次最多 20 页。
MAX_SCAN_IMAGES = 20
MAX_SCAN_IMAGE_BYTES = 10 * 1024 * 1024
MAX_SCAN_TOTAL_BYTES = 40 * 1024 * 1024
# 拼 PDF 前的限宽：手机照片长边常 3000+，压到 2480 仍够手写批注看清，
# PDF 体积也可控。改这里不影响已落盘的纸（页尺寸进 PDF 即钉死）。
MAX_SCAN_LONG_SIDE = 2480
SCAN_IMAGE_EXTS = {'jpg', 'jpeg', 'png', 'webp', 'heic', 'heif',
                   'avif', 'gif', 'bmp', 'tif', 'tiff'}


def _scan_image_to_jpeg(raw):
    """Pillow 校验 + EXIF 旋正 + 长边限宽 → JPEG 字节。

    按文件实际格式认（不只看扩展名）；读不出来/格式不对返回
    (None, 'bad_image')。透明 PNG 转 RGB（底色黑，扫描照片无透明）。
    """
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return None, 'unsupported'
    # 手机照片常见 HEIF/HEIC（小米等默认高效格式）：有 pillow-heif 就
    # 注册解码器；没有也不报错，落到下面按实际格式判断。
    try:
        from pillow_heif import register_heif_opener
        register_heif_opener()
    except Exception:
        pass
    try:
        img = Image.open(io.BytesIO(raw))
        fmt = (img.format or '').lower()
        if fmt not in ('jpeg', 'png', 'webp', 'avif', 'heif', 'gif',
                       'bmp', 'tiff'):
            return None, 'bad_image'
        img = ImageOps.exif_transpose(img)
        if img.mode != 'RGB':
            img = img.convert('RGB')
        if max(img.size) > MAX_SCAN_LONG_SIDE:
            img.thumbnail((MAX_SCAN_LONG_SIDE, MAX_SCAN_LONG_SIDE),
                          Image.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=85)
        return buf.getvalue(), None
    except Exception:
        return None, 'bad_image'


def _build_scan_pdf(jpegs):
    """一图一页拼 PDF：页长边 842pt（A4 长边），等比不拉伸；
    返回 PDF 字节，失败返回 None。"""
    try:
        from PIL import Image
        d = _pymupdf().open()
        try:
            for raw in jpegs:
                with Image.open(io.BytesIO(raw)) as im:
                    w, h = im.size
                scale = 842.0 / max(w, h)
                page = d.new_page(width=round(w * scale, 2),
                                  height=round(h * scale, 2))
                page.insert_image(page.rect, stream=raw)
            return d.tobytes()
        finally:
            d.close()
    except Exception as e:
        print('[paper-scan] 拼 PDF 失败：', e)
        return None


@bp.route('/api/paper/scan', methods=['POST'])
@require_login
def paper_scan(user=None):
    """拍照扫描：收 1–20 张照片 → 拼成一页一图的 PDF → 建私密 doc。

    表单：images（多文件）/ title（可选）/ folder_id（可选）。
    成功返回新信封 {ok, data: {id, title, pages}}，201；doc 的
    attachment 是 imports/<16hex>.pdf，此后纸信息/逐页渲染/墨迹层
    全走第一片的链路。配额与建 doc 与 /api/import 同口径。
    """
    total = request.content_length or 0
    if total > MAX_SCAN_TOTAL_BYTES:
        return _err('total_too_large', '照片加起来不能超过 40MB', 400)
    files = request.files.getlist('images')
    if not files:
        return _err('no_images', '请先选至少一张照片', 400)
    if len(files) > MAX_SCAN_IMAGES:
        return _err('too_many_images', '一次最多扫 20 页', 400)
    title_val = (request.form.get('title') or '').strip()
    folder_id = None
    if request.form.get('folder_id'):
        try:
            folder_id = int(request.form.get('folder_id'))
        except (TypeError, ValueError):
            return _err('bad_folder', 'folder_id 非法', 400)
    jpegs = []
    for i, f in enumerate(files, 1):
        name = (f.filename or '').strip()
        ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
        if ext not in SCAN_IMAGE_EXTS:
            return _err('unsupported_image',
                        '第 %d 张照片的格式读不了，换一张 jpg / png 照片试试' % i,
                        400)
        try:
            raw = f.read()
        except Exception:
            return _err('bad_image',
                        '第 %d 张照片读不出来，可能是格式太新，换一张 jpg / png 照片试试' % i, 400)
        if len(raw) > MAX_SCAN_IMAGE_BYTES:
            return _err('image_too_large',
                        '第 %d 张照片不能超过 10MB' % i, 400)
        if len(raw) == 0:
            return _err('bad_image', '第 %d 张照片是空的' % i, 400)
        jpg, err = _scan_image_to_jpeg(raw)
        if err:
            return _err('bad_image',
                        '第 %d 张照片读不出来，可能是格式太新，换一张 jpg / png 照片试试' % i, 400)
        jpegs.append(jpg)
    pdf_bytes = _build_scan_pdf(jpegs)
    if pdf_bytes is None:
        return _err('build_failed', '拼 PDF 失败，请稍后重试', 500)
    # 配额接线（与 /api/import 同口径）：按拼好的 PDF 大小算；
    # 内容已存过直接复用原文件，不重复计费。
    digest = sha256_bytes(pdf_bytes)
    conn_q = get_conn()
    try:
        with conn_q.cursor() as cur:
            dup = find_file_by_sha256(cur, digest)
            if not dup:
                over = check_quota(cur, user['id'], len(pdf_bytes))
                if over:
                    return quota_exceeded_response(*over)
    finally:
        conn_q.commit()
        conn_q.close()
    if not title_val:
        title_val = '扫描文档 ' + datetime.now().strftime('%Y-%m-%d %H:%M')
    title_val = title_val[:100] or '扫描文档'
    pdf_name = '%s.pdf' % secrets.token_hex(8)
    pdf_path = os.path.join(UPLOAD_FOLDER, 'imports', pdf_name)
    attachment_rel = 'imports/' + pdf_name
    wrote = False
    if not dup:
        try:
            os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
            with open(pdf_path, 'wb') as fh:
                fh.write(pdf_bytes)
            wrote = True
        except Exception as e:
            print('[paper-scan] 写 PDF 失败：', e)
            return _err('build_failed', '保存失败，请稍后重试', 500)
    else:
        attachment_rel = dup['storage_path']
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if folder_id is not None:
                cur.execute("SELECT id FROM folders WHERE id=%s AND user_id=%s",
                            (folder_id, user['id']))
                if not cur.fetchone():
                    return _err('bad_folder', '目标文件夹不存在', 400)
            base_slug = make_slug(title_val)
            if use_resources_write():
                slug_val = ensure_unique_slug(conn, base_slug,
                                              table='resources')
            else:
                slug_val = ensure_unique_slug(conn, base_slug)
            pid_val = gen_public_id()
            content_val = ('> 扫描自手机拍照 · %s\n\n'
                           '（这是一份扫描文档，打开后可以在每一页上写字批注。）'
                           % datetime.now().strftime('%Y-%m-%d'))
            if use_resources_write():
                _now = datetime.now()
                new_id = insert_resource(
                    cur, user_id=user['id'], type='笔记', title=title_val,
                    slug=slug_val, public_id=pid_val, content=content_val,
                    extracted_md='', visibility='private', audit_status='',
                    format='md', attachment=attachment_rel,
                    folder_id=folder_id, created_at=_now, updated_at=_now)
            else:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, extracted_md, user_id, visibility, audit_status, format, attachment, folder_id, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, 'private', '', 'md', %s, %s, %s, %s)",
                    ('笔记', title_val, slug_val, pid_val, content_val, '',
                     user['id'], attachment_rel, folder_id,
                     datetime.now(), datetime.now()))
                new_id = cur.lastrowid
            # 配额接线：扫描成功后登记 files 行（去重命中时只加引用）。
            try:
                register_file(cur, user['id'], digest, len(pdf_bytes),
                              'application/pdf', attachment_rel)
            except Exception:
                pass  # 登记失败不阻断（文件已落盘，孤儿扫描可找回）
            if not use_resources_write():
                sync_doc(cur, new_id)  # resources 双写（失败不阻断主写）
        conn.commit()
    except Exception as e:
        print('[paper-scan] 建 doc 失败：', e)
        if wrote:
            try:
                os.remove(pdf_path)
            except OSError:
                pass
        return _err('build_failed', '保存失败，请稍后重试', 500)
    finally:
        conn.close()
    return _ok({'id': new_id, 'title': title_val, 'pages': len(jpegs)}, 201)


# ── OCR 转可编辑（00 §6.5，第三片）─────────────────────────────

OCR_LANGS = 'chi_sim+eng'  # 简体中文 + 英文（审计实测：印刷中文可用）
OCR_ENGINE = 'tesseract'
OCR_TIMEOUT = 120  # 单页识别超时（秒）；A4 2 倍图实测几秒


def _load_ocr_row(doc_id, page):
    """读 paper_ocr 缓存行；无则返回 None。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT text, words FROM paper_ocr "
                        "WHERE doc_id=%s AND page=%s", (doc_id, page))
            return cur.fetchone()
    finally:
        conn.close()


def _ocr_row_to_data(row):
    """paper_ocr 行 → 接口数据 {text, lines}；lines 存 words 列。"""
    try:
        lines = json.loads(row['words'] or '[]')
    except (ValueError, TypeError):
        lines = []
    if not isinstance(lines, list):
        lines = []
    from formula_text import normalize_formula_delimiters
    text = normalize_formula_delimiters(row['text'] or '')
    # 转手写导入的 OCR 只存整页文字、没有行框（lines=[]）：
    # 按行拆给前端，不然识别文字页误报「没认出字」（2026-12-30
    # 《雅可比换元》已识别 4790 字却显示没认出）。
    if not lines and text.strip():
        lines = [{'text': ln, 'box': [0, 0, 0, 0], 'words': []}
                 for ln in text.splitlines() if ln.strip()]
    return {'text': text, 'lines': lines}


def _save_ocr_row(doc_id, page, text, lines):
    """写/覆盖一页识别结果（唯一键 doc_id+page）。公式定界规范
    后再存，\\sin 这类源码不漏进可编辑文字。"""
    from formula_text import normalize_formula_delimiters
    text = normalize_formula_delimiters(text or '')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO paper_ocr (doc_id, page, text, words, engine) "
                "VALUES (%s, %s, %s, %s, %s) "
                "ON DUPLICATE KEY UPDATE text=VALUES(text), "
                "words=VALUES(words), engine=VALUES(engine)",
                (doc_id, page, text, json.dumps(lines, ensure_ascii=False),
                 OCR_ENGINE))
        conn.commit()
    finally:
        conn.close()


def _join_words(words):
    """把同行词拼成行文本：中文词之间不加空格（tesseract 已按词切分，
    中文加空格会断词）；两个纯 ASCII 词之间加一个空格。"""
    import re
    out = ''
    for w in words:
        if not out:
            out = w
            continue
        cjk = re.compile(r'[\u2e80-\u9fff]')
        if cjk.search(out[-1]) or cjk.search(w[0]):
            out += w
        elif re.search(r'[A-Za-z0-9]', out[-1]) and re.search(r'[A-Za-z0-9]', w[0]):
            out += ' ' + w
        else:
            out += w
    return out


def _parse_tesseract_tsv(tsv, img_w, img_h):
    """tesseract TSV（level 5 = 词）→ {text, lines}；框 0–1 归一化。

    行按 (block, par, line) 聚合、按出现顺序排；行框取词框并集；
    行文本 = 词按 _join_words 拼；全文 = 行文本换行拼。"""
    lines = []
    by_key = {}
    try:
        reader = csv.DictReader(io.StringIO(tsv), delimiter='\t',
                                quoting=csv.QUOTE_NONE)
        rows = list(reader)
    except Exception:
        return {'text': '', 'lines': []}
    for r in rows:
        try:
            if (r.get('level') or '').strip() != '5':
                continue
            text = (r.get('text') or '').strip()
            if not text:
                continue
            left = float(r['left'])
            top = float(r['top'])
            width = float(r['width'])
            height = float(r['height'])
            if width <= 0 or height <= 0:
                continue
            try:
                conf = float(r.get('conf') or -1)
            except (TypeError, ValueError):
                conf = -1
        except (KeyError, TypeError, ValueError):
            continue
        box = [max(0.0, min(1.0, left / img_w)),
               max(0.0, min(1.0, top / img_h)),
               max(0.0, min(1.0, (left + width) / img_w)),
               max(0.0, min(1.0, (top + height) / img_h))]
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        key = (r.get('block_num'), r.get('par_num'), r.get('line_num'))
        line = by_key.get(key)
        if line is None:
            line = {'text': '', 'box': box, 'words': []}
            by_key[key] = line
            lines.append(line)
        line['words'].append({'text': text, 'box': box, 'conf': conf})
        line['box'] = [min(line['box'][0], box[0]),
                       min(line['box'][1], box[1]),
                       max(line['box'][2], box[2]),
                       max(line['box'][3], box[3])]
    for line in lines:
        line['text'] = _join_words([w['text'] for w in line['words']])
    return {'text': '\n'.join(l['text'] for l in lines), 'lines': lines}


def _run_tesseract(png_path):
    """跑 tesseract 取 TSV；返回 (结果 dict, 错误码/None)。

    错误码：ocr_unavailable（二进制缺失）、ocr_failed（识别失败/超时）。"""
    if not shutil.which('tesseract'):
        return None, 'ocr_unavailable'
    try:
        from PIL import Image
        with Image.open(png_path) as im:
            img_w, img_h = im.size
    except Exception as e:
        print('[paper-ocr] 读页图尺寸失败：', e)
        return None, 'ocr_failed'
    try:
        proc = subprocess.run(
            ['tesseract', png_path, 'stdout', '-l', OCR_LANGS, 'tsv'],
            capture_output=True, text=True, timeout=OCR_TIMEOUT)
    except subprocess.TimeoutExpired:
        print('[paper-ocr] tesseract 超时：', png_path)
        return None, 'ocr_failed'
    except FileNotFoundError:
        return None, 'ocr_unavailable'
    except Exception as e:
        print('[paper-ocr] tesseract 执行失败：', e)
        return None, 'ocr_failed'
    if proc.returncode != 0:
        print('[paper-ocr] tesseract 退出码 %s：%s'
              % (proc.returncode, (proc.stderr or '')[:500]))
        return None, 'ocr_failed'
    return _parse_tesseract_tsv(proc.stdout or '', img_w, img_h), None


@bp.route('/api/paper/<int:doc_id>/page/<int:page>/ocr', methods=['POST'])
@require_login
def paper_ocr_run(doc_id, page, user=None):
    """识别一页：有缓存直接返回，否则跑 tesseract、存库返回。

    门禁与纸信息同一套（_prepare_pdf：可见性 + 纸格式 + 原文件）；
    页越界 404 not_found；本机缺 tesseract 时 503 ocr_unavailable。"""
    doc, pdf_path, err = _prepare_pdf(doc_id)
    if err:
        return err
    row = _load_ocr_row(doc_id, page)
    if row is not None:
        return _ok(_ocr_row_to_data(row))
    img_path, placement = _ensure_page_ocr_image(pdf_path, page)
    if not img_path:
        return _err('not_found', '没有这一页', 404)
    result, err_code = _run_tesseract(img_path)
    if err_code == 'ocr_unavailable':
        return _err('ocr_unavailable', '服务器暂未安装文字识别服务', 503)
    if err_code:
        return _err('ocr_failed', '识别失败，请稍后重试', 502)
    result = _remap_boxes_to_page(result, placement)
    _save_ocr_row(doc_id, page, result['text'], result['lines'])
    return _ok(result)


@bp.route('/api/paper/<int:doc_id>/page/<int:page>/ocr', methods=['GET'])
@require_login
def paper_ocr_get(doc_id, page, user=None):
    """读一页识别缓存；无则 404 no_ocr（前端据此显示「识别文字」）。"""
    doc, pdf_path, err = _prepare_pdf(doc_id)
    if err:
        return err
    row = _load_ocr_row(doc_id, page)
    if row is None:
        return _err('no_ocr', '这一页还没有识别结果', 404)
    return _ok(_ocr_row_to_data(row))


@bp.route('/api/paper/<int:doc_id>/page/<int:page>/ocr', methods=['PUT'])
@require_login
def paper_ocr_put(doc_id, page, user=None):
    """保存用户校对后的 text（只改 text，不改框；框仍指向原文位置）。
    校对结果是全站共享的一行，只许作者改——公开笔记任何登录用户
    都能看，但不能涂改别人笔记的识别结果。"""
    doc, pdf_path, err = _prepare_pdf(doc_id)
    if err:
        return err
    if doc.get('user_id') != user['id'] and user.get('role') != 'admin':
        return _err('forbidden', '只有作者能校对这篇的识别文字', 403)
    row = _load_ocr_row(doc_id, page)
    if row is None:
        return _err('no_ocr', '这一页还没有识别结果', 404)
    body = request.get_json(silent=True) or {}
    text = body.get('text')
    if not isinstance(text, str):
        return _err('bad_text', '请传校对后的文本 text', 400)
    data = _ocr_row_to_data(row)
    if text != data['text']:
        _save_ocr_row(doc_id, page, text, data['lines'])
        data = {'text': text, 'lines': data['lines']}
    return _ok(data)


# ── PDF 精读：文字层逐行提取 ────────────────────────────────

# 单页行数上限：正常页几十行，500 已远超；防病态 PDF（整本塞一页）
# 把响应撑爆。超限截断并在 data 里带 truncated=true。
MAX_TEXT_LINES = 500


def _extract_page_text(pdf_path, page):
    """提第 page 页（1 起）的内嵌文字层，逐行返回。

    返回 (data, 错误码)：成功时 data 为 {text, lines, source}（截断
    时多带 truncated=true）；页越界错误码 'not_found'，读文件失败
    'read_failed'。无文字层（扫描件）不是错误：source='none'、
    text=''、lines=[]，前端据此回退 OCR。

    行按 PyMuPDF 的 block→line→span 顺序（即版面阅读顺序）；行文本
    由 span 按 _join_words 口径拼（ASCII 词间加空格、CJK 不加）；
    行框 bbox 除以页宽高归一化 0–1 并 clamp，与 OCR 框同坐标系，
    客户端可直接叠在页图上。空行/纯空白行丢弃。"""
    try:
        d = _open_pdf(pdf_path)
    except Exception as e:
        print('[paper-text] 打开 PDF 失败：', e)
        return None, 'read_failed'
    try:
        if page < 1 or page > d.page_count:
            return None, 'not_found'
        pg = d.load_page(page - 1)
        rect = pg.rect
        pw, ph = rect.width, rect.height
        if pw <= 0 or ph <= 0:
            return None, 'read_failed'
        try:
            blocks = pg.get_text('dict').get('blocks') or []
        except Exception as e:
            print('[paper-text] 提取文字层失败：', e)
            return None, 'read_failed'
        lines = []
        truncated = False
        for block in blocks:
            if block.get('type') != 0:  # 1 = 图片块，无文字
                continue
            for line in block.get('lines') or []:
                spans = [s.get('text') or ''
                         for s in (line.get('spans') or [])]
                text = _join_words([s for s in spans if s]).strip()
                if not text:
                    continue
                bbox = line.get('bbox') or (0, 0, 0, 0)
                try:
                    x0, y0, x1, y1 = (float(v) for v in bbox)
                except (TypeError, ValueError):
                    continue
                if x1 <= x0 or y1 <= y0:
                    continue
                box = [max(0.0, min(1.0, (x0 - rect.x0) / pw)),
                       max(0.0, min(1.0, (y0 - rect.y0) / ph)),
                       max(0.0, min(1.0, (x1 - rect.x0) / pw)),
                       max(0.0, min(1.0, (y1 - rect.y0) / ph))]
                if len(lines) >= MAX_TEXT_LINES:
                    truncated = True
                    break
                lines.append({'text': text, 'box': box})
            if truncated:
                break
    finally:
        d.close()
    data = {
        'text': '\n'.join(l['text'] for l in lines),
        'lines': lines,
        'source': 'embedded' if lines else 'none',
    }
    if truncated:
        data['truncated'] = True
    return data, None


@bp.route('/api/paper/<int:doc_id>/page/<int:page>/text', methods=['GET'])
@require_login
def paper_page_text(doc_id, page, user=None):
    """提取一页的内嵌文字层逐行（精读用）。

    门禁与 OCR 端点同一套（_prepare_pdf：可见性 + 纸格式 + 原文件）；
    页越界 404 not_found；无文字层 200 source='none'（前端回退 OCR）；
    读文件失败 500。"""
    doc, pdf_path, err = _prepare_pdf(doc_id)
    if err:
        return err
    data, err_code = _extract_page_text(pdf_path, page)
    if err_code == 'not_found':
        return _err('not_found', '没有这一页', 404)
    if err_code:
        return _err('read_failed', '原文件读不出来', 500)
    return _ok(data)


# ── 整份纸取字（AI 流水线第一片：纸/PDF → AI 整理成笔记草稿）──
# 执行器线程里没有请求上下文，不能走 _prepare_pdf（可见性靠请求
# 登录态）；调用方（ai_task_routes）先核作者归属，这里只做文件侧：
# attachment 形状/格式/原文件存在 + 逐页取字。取字顺序与单页端点
# 同口径：内嵌文字层 → OCR 缓存（用户校对过的优先）→ 现跑 OCR
# 并落缓存。空白页跳过（不算失败）；整份没字由调用方判失败。

MAX_PAPER_AI_PAGES = 50  # collect_paper_text 默认页数上限，超了明说不静默截断；paper_note 分段整理传硬上限 300（见 ai_task_routes）


def paper_attachment_ext(doc):
    """纸的原文件扩展名（小写）；不是导入原文件形状回 ''。"""
    att = ((doc or {}).get('attachment') or '').strip()
    if not att.startswith('imports/') or '.' not in att:
        return ''
    return att.rsplit('.', 1)[-1].lower()


def collect_paper_text(doc, max_pages=MAX_PAPER_AI_PAGES):
    """整份纸逐页取字。返回 (pages, 错误码, 总页数)：pages 是
    [{page, text, source}]（只含取到字的页，source 为
    embedded/ocr_cache/ocr）；错误码 not_paper/unsupported/
    no_source_file/convert_failed/read_failed/too_many_pages/
    ocr_unavailable/ocr_failed，失败时 pages=None。"""
    att = ((doc or {}).get('attachment') or '').strip()
    ext = paper_attachment_ext(doc)
    if not ext:
        return None, 'not_paper', 0
    if ext in NO_PREVIEW_EXT:
        return None, 'not_paper', 0
    if ext not in DIRECT_EXT and ext not in CONVERTIBLE_EXT:
        return None, 'unsupported', 0
    src_path = os.path.join(UPLOAD_FOLDER, 'imports',
                            os.path.basename(att))
    if not os.path.isfile(src_path):
        return None, 'no_source_file', 0
    pdf_path, conv_err = _ensure_pdf(doc.get('id'), ext, src_path)
    if conv_err:
        return None, 'convert_failed', 0
    sizes = _page_sizes(pdf_path)
    if sizes is None:
        return None, 'read_failed', 0
    total = len(sizes)
    if total > max_pages:
        return None, 'too_many_pages', total
    pages = []
    for page in range(1, total + 1):
        data, err_code = _extract_page_text(pdf_path, page)
        if err_code:
            return None, 'read_failed', total
        text = (data.get('text') or '').strip()
        if text:
            pages.append({'page': page, 'text': text, 'source': 'embedded'})
            continue
        row = _load_ocr_row(doc['id'], page)
        if row is not None:
            cached = (_ocr_row_to_data(row).get('text') or '').strip()
            if cached:
                pages.append({'page': page, 'text': cached,
                              'source': 'ocr_cache'})
                continue
        img_path, placement = _ensure_page_ocr_image(pdf_path, page)
        if not img_path:
            continue  # 这一页取不到图：跳过，整份没字时调用方明说
        result, ocr_err = _run_tesseract(img_path)
        if ocr_err:
            return None, ocr_err, total
        result = _remap_boxes_to_page(result, placement)
        _save_ocr_row(doc['id'], page, result['text'], result['lines'])
        text = (result.get('text') or '').strip()
        if text:
            pages.append({'page': page, 'text': text, 'source': 'ocr'})
    return pages, None, total
