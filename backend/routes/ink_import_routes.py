# -*- coding: utf-8 -*-
"""转手写导入（2026-12-29）：享做/云记等导出的 PDF、或手写照片，
一键变成知屿手写笔记。

落地形态（不另造表）：
- doc：type='手写'（书房列表认得出、点开续写），attachment=原文件
  （imports/<16hex>.pdf，图片先拼成一图一页 PDF），content 只有
  标记行 `:::ink-import v1`（解锁后 `:::ink-import v1 unlocked`），
  前端据此走纸面编辑而不是空白画布；
- 底图：原页渲染瓦片（GET /api/paper/<id>/page/<n>/tile 分段出图，
  长页不整图爆内存），锁定——橡皮/套索只碰续写层
  （paper:<doc>:<page>，现有纸墨迹）；
- 矢量：PDF 里的中心线笔画原样提取存 ink_strokes
  （ink-import-base:<doc>:<page>），POST unlock-base 并入续写层并
  把底图换成残底（背景/填充/内嵌图），原笔画从此真笔画级可擦可移；
  图片导入没有这层，解锁返回 400 明说；
- OCR：逐页切片识别（视觉模型认手写优先、本地 tesseract 兜底，
  与导入/手写 OCR 同管线），文字存 extracted_md（搜索字段）+
  paper_ocr（页级缓存）；出题取字已接 extracted_md（question_routes）。
  识别失败不挡导入，ocr_status 如实回。
"""
from flask import Blueprint, request, jsonify
import json
import os
import secrets
from datetime import datetime

from auth import require_login
from config import UPLOAD_FOLDER
from db import get_conn
from quota import (check_quota, find_file_by_sha256, quota_exceeded_response,
                   register_file, sha256_bytes)
from resource_sync import sync_doc
from resource_write import use_resources_write, insert_resource
from utils import make_slug, ensure_unique_slug, gen_public_id
import ink_import

bp = Blueprint('ink_import', __name__)

MAX_IMPORT_BYTES = 20 * 1024 * 1024
IMAGE_EXTS = {'jpg', 'jpeg', 'png', 'webp', 'heic', 'heif', 'avif',
              'gif', 'bmp', 'tif', 'tiff'}
MAX_OCR_PAGES = 20
MAX_OCR_SLICES_PER_PAGE = 6
CONTENT_MARKER = ':::ink-import v1'
CONTENT_MARKER_UNLOCKED = ':::ink-import v1 unlocked'


def _ok(data, status=200):
    return jsonify({'ok': True, 'data': data}), status


def _err(code, message, status):
    return jsonify({'ok': False,
                    'error': {'code': code, 'message': message}}), status


def _ocr_slice_pngs(pdf_path, page_no):
    """一页切成近方形切片渲染（长页整图送识别会糊/爆），返回 PNG 列表。"""
    fitz = ink_import._pymupdf()
    doc = fitz.open(pdf_path)
    try:
        page = doc.load_page(page_no - 1)
        pw, ph = page.rect.width, page.rect.height
        slices = max(1, min(MAX_OCR_SLICES_PER_PAGE,
                            int(ph / max(pw, 1)) + (1 if ph % pw else 0)))
        zoom = max(0.5, min(2.0, 1600 / max(pw, 1)))
        out = []
        for i in range(slices):
            y0 = page.rect.y0 + ph * i / slices
            y1 = page.rect.y0 + ph * (i + 1) / slices
            clip = fitz.Rect(page.rect.x0, y0, page.rect.x1, y1)
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip)
            out.append(pix.tobytes('png'))
        return out
    finally:
        doc.close()


def _ocr_pdf(pdf_path, pages):
    """逐页识别，返回 (per_page_texts, status)。status: done/empty/
    unavailable/disabled。文字层够用直接取字（印刷 PDF 不花识别钱）。"""
    if os.environ.get('ZHIYU_INK_IMPORT_OCR', '1') == '0':
        return [], 'disabled'
    import ink_ocr
    from routes.import_routes import _ocr_png, _ocr_suspect
    fitz = ink_import._pymupdf()
    texts = []
    any_engine = False
    try:
        doc = fitz.open(pdf_path)
        try:
            for page_no in range(1, min(pages, MAX_OCR_PAGES) + 1):
                page = doc.load_page(page_no - 1)
                text = (page.get_text() or '').strip()
                if len(''.join(text.split())) >= 20:
                    texts.append(text)
                    any_engine = True
                    continue
                parts = []
                for png in _ocr_slice_pngs(pdf_path, page_no):
                    t = ink_ocr._vision_ocr(png)
                    if t:
                        any_engine = True
                        parts.append(ink_ocr._clean_ocr_text(t))
                        continue
                    t2, _engine, err = _ocr_png(png)
                    if err != 'unavailable':
                        any_engine = True
                    if t2 and not _ocr_suspect(t2):
                        parts.append(t2)
                texts.append('\n'.join(p for p in parts if p))
        finally:
            doc.close()
    except Exception as e:
        print('[ink-import] OCR 失败：', e, flush=True)
        return texts, 'failed'
    joined = ''.join(texts).strip()
    if joined:
        return texts, 'done'
    return texts, 'empty' if any_engine else 'unavailable'


def _store_ocr(doc_id, texts):
    """OCR 文字落 extracted_md（搜索+出题）与 paper_ocr（页级缓存）。"""
    joined = '\n\n'.join(t for t in texts if t.strip()).strip()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for table in ('docs', 'resources'):
                try:
                    cur.execute(
                        "UPDATE %s SET extracted_md=%%s WHERE id=%%s" % table,
                        (joined, doc_id))
                except Exception:
                    pass
            for i, text in enumerate(texts, 1):
                if not text.strip():
                    continue
                cur.execute(
                    "INSERT INTO paper_ocr (doc_id, page, text, words, "
                    "engine) VALUES (%s,%s,%s,'[]','ink-import') "
                    "ON DUPLICATE KEY UPDATE text=VALUES(text), "
                    "engine=VALUES(engine)", (doc_id, i, text))
        conn.commit()
    finally:
        conn.close()
    return joined


@bp.route('/api/ink-import', methods=['POST'])
@require_login
def ink_import_create(user=None):
    """导入 PDF/图片为手写笔记。表单 file/title(可选)/folder_id(可选)。"""
    file = request.files.get('file')
    if not file or not (file.filename or '').strip():
        return _err('no_file', '请先选择要导入的文件', 400)
    name = file.filename.strip()
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext != 'pdf' and ext not in IMAGE_EXTS:
        return _err('unsupported',
                    '只能导入 PDF 或图片（jpg/png/webp 等）', 400)
    raw = file.read()
    if not raw:
        return _err('empty_file', '文件是空的', 400)
    if len(raw) > MAX_IMPORT_BYTES:
        return _err('too_large', '文件不能超过 20MB', 400)
    if ext == 'pdf' and not raw.startswith(b'%PDF'):
        return _err('bad_pdf', '文件损坏或不是真正的 PDF 文件', 400)
    folder_id = None
    if request.form.get('folder_id'):
        try:
            folder_id = int(request.form['folder_id'])
        except (TypeError, ValueError):
            return _err('bad_folder', 'folder_id 非法', 400)
    title_val = (request.form.get('title') or '').strip()[:100] \
        or name.rsplit('.', 1)[0][:100] or '导入的手写笔记'

    # 图片先拼成一页 PDF（与拍照扫描同链），之后纸面/瓦片/续写全复用
    if ext in IMAGE_EXTS:
        from routes.paper_routes import _scan_image_to_jpeg, _build_scan_pdf
        jpg, err = _scan_image_to_jpeg(raw)
        if err:
            return _err('bad_image', '这张图片读不出来，换一张试试', 400)
        pdf_bytes = _build_scan_pdf([jpg])
        if not pdf_bytes:
            return _err('build_failed', '图片转手写页失败，请重试', 500)
    else:
        pdf_bytes = raw

    digest = sha256_bytes(pdf_bytes)
    conn_q = get_conn()
    try:
        with conn_q.cursor() as cur:
            dup = find_file_by_sha256(cur, digest)
            if not dup:
                over = check_quota(cur, user['id'], len(pdf_bytes))
                if over:
                    resp, status = quota_exceeded_response(*over)
                    return resp, status
    finally:
        conn_q.commit()
        conn_q.close()

    pdf_name = '%s.pdf' % secrets.token_hex(8)
    attachment_rel = 'imports/' + pdf_name
    pdf_path = os.path.join(UPLOAD_FOLDER, attachment_rel)
    wrote = False
    if dup and os.path.isfile(os.path.join(UPLOAD_FOLDER,
                                           dup['storage_path'])):
        attachment_rel = dup['storage_path']
        pdf_path = os.path.join(UPLOAD_FOLDER, attachment_rel)
    else:
        os.makedirs(os.path.dirname(pdf_path), exist_ok=True)
        with open(pdf_path, 'wb') as fh:
            fh.write(pdf_bytes)
        wrote = True

    def _cleanup():
        if wrote:
            try:
                os.remove(pdf_path)
            except OSError:
                pass

    # 解析页尺寸 + 矢量笔画（坏 PDF 在这里明说，不建空笔记）
    try:
        fitz = ink_import._pymupdf()
        doc = fitz.open(pdf_path)
        try:
            page_sizes = [[round(p.rect.width, 2), round(p.rect.height, 2)]
                          for p in doc]
        finally:
            doc.close()
        if not page_sizes:
            _cleanup()
            return _err('bad_pdf', '这份 PDF 没有页面', 400)
        vector_pages, stats = ink_import.extract_vector_strokes(pdf_path)
    except Exception as e:
        print('[ink-import] 解析失败：', e, flush=True)
        _cleanup()
        return _err('bad_pdf', '这份文件读不出来，换一份试试', 400)

    pages = len(page_sizes)
    if stats['strokes'] and stats['images']:
        mode = 'mixed'
    elif stats['strokes']:
        mode = 'vector'
    else:
        mode = 'image'

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if folder_id is not None:
                cur.execute("SELECT id FROM folders WHERE id=%s AND "
                            "user_id=%s", (folder_id, user['id']))
                if not cur.fetchone():
                    _cleanup()
                    return _err('bad_folder', '目标文件夹不存在', 400)
            if use_resources_write():
                slug_val = ensure_unique_slug(conn, make_slug(title_val),
                                              table='resources')
            else:
                slug_val = ensure_unique_slug(conn, make_slug(title_val))
            pid_val = gen_public_id()
            if use_resources_write():
                _now = datetime.now()
                doc_id = insert_resource(
                    cur, user_id=user['id'], type='手写', title=title_val,
                    slug=slug_val, public_id=pid_val,
                    content=CONTENT_MARKER, extracted_md='',
                    visibility='private', audit_status='', format='md',
                    attachment=attachment_rel, folder_id=folder_id,
                    created_at=_now, updated_at=_now)
            else:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, "
                    "content, extracted_md, user_id, visibility, "
                    "audit_status, format, attachment, folder_id, "
                    "created_at, updated_at) VALUES ('手写', %s, %s, %s, "
                    "%s, '', %s, 'private', '', 'md', %s, %s, %s, %s)",
                    (title_val, slug_val, pid_val, CONTENT_MARKER,
                     user['id'], attachment_rel, folder_id,
                     datetime.now(), datetime.now()))
                doc_id = cur.lastrowid
            # 矢量底笔画层（锁定；解锁时并入续写层）
            for i, strokes in enumerate(vector_pages, 1):
                if not strokes:
                    continue
                cur.execute(
                    "INSERT INTO ink_strokes (resource_id, kind, block_id, "
                    "page_id, owner_user_id, strokes, canvas_w, canvas_h, "
                    "created_at, updated_at) VALUES (%s,'layer',%s,%s,%s,"
                    "%s,%s,%s,NOW(),NOW())",
                    (doc_id, 'ink-import-base:%d:%d' % (doc_id, i), i,
                     user['id'], ink_import.encode_zyik(strokes),
                     int(page_sizes[i - 1][0]), int(page_sizes[i - 1][1])))
            try:
                register_file(cur, user['id'], digest, len(pdf_bytes),
                              'application/pdf', attachment_rel)
            except Exception:
                pass
            if not use_resources_write():
                sync_doc(cur, doc_id)
        conn.commit()
    except Exception as e:
        print('[ink-import] 建笔记失败：', e, flush=True)
        _cleanup()
        return _err('server_error', '导入失败，请重试', 500)
    finally:
        conn.close()

    # OCR 在建好笔记后跑：失败只影响可搜性，不回滚导入
    texts, ocr_status = _ocr_pdf(pdf_path, pages)
    ocr_chars = 0
    if texts:
        try:
            ocr_chars = len(_store_ocr(doc_id, texts))
        except Exception as e:
            print('[ink-import] OCR 落库失败：', e, flush=True)
            ocr_status = 'failed'

    return _ok({
        'id': doc_id, 'title': title_val, 'pages': pages,
        'page_sizes': page_sizes, 'mode': mode,
        'vector_strokes': stats['strokes'],
        'vector_truncated': stats['truncated'],
        'ocr_status': ocr_status, 'ocr_chars': ocr_chars,
    }, 201)


@bp.route('/api/ink-import/<int:doc_id>/unlock-base', methods=['POST'])
@require_login
def ink_import_unlock(doc_id, user=None):
    """原笔画转可编辑：矢量底笔画并入续写层，底图换残底。
    只有作者能解锁；没有矢量层（图片导入）明说 400。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = None
            for table in ('docs', 'resources'):
                try:
                    cur.execute(
                        "SELECT id, user_id, content, attachment FROM %s "
                        "WHERE id=%%s" % table, (doc_id,))
                    doc = cur.fetchone()
                except Exception:
                    doc = None
                if doc:
                    break
            if not doc:
                return _err('not_found', '笔记不存在', 404)
            if doc['user_id'] != user['id']:
                return _err('forbidden', '只能改自己的笔记', 403)
            if CONTENT_MARKER not in (doc.get('content') or ''):
                return _err('not_ink_import', '这不是导入的手写笔记', 400)
            if 'unlocked' in (doc.get('content') or ''):
                return _ok({'unlocked': True, 'strokes': 0,
                            'already': True})
            cur.execute(
                "SELECT id, block_id, page_id, strokes, canvas_w, "
                "canvas_h FROM ink_strokes WHERE resource_id=%s AND "
                "block_id LIKE 'ink-import-base:%%'", (doc_id,))
            base_rows = cur.fetchall()
            if not base_rows:
                return _err('no_vector',
                            '这份导入没有可提取的原笔画（图片导入只有底图）',
                            400)
            att = (doc.get('attachment') or '').strip()
            pdf_path = os.path.join(UPLOAD_FOLDER, att)
            if not att.startswith('imports/') or \
                    not os.path.isfile(pdf_path):
                return _err('no_source', '原文件找不到了', 404)
            # 残底先生成落盘，失败不解锁（不出现擦了露底的假解锁）
            try:
                residual = ink_import.build_residual_pdf(pdf_path)
            except Exception as e:
                print('[ink-import] 残底生成失败：', e, flush=True)
                return _err('residual_failed', '转换失败，请重试', 500)
            base_name = os.path.splitext(os.path.basename(att))[0]
            residual_path = os.path.join(
                UPLOAD_FOLDER, 'imports', base_name + '-residual.pdf')
            with open(residual_path, 'wb') as fh:
                fh.write(residual)

            total = 0
            for row in base_rows:
                page = row['page_id'] or 1
                base_strokes = ink_import.decode_zyik(row['strokes'])
                total += len(base_strokes)
                paper_block = 'paper:%d:%d' % (doc_id, page)
                cur.execute(
                    "SELECT id, strokes FROM ink_strokes WHERE "
                    "resource_id=%s AND block_id=%s ORDER BY id DESC "
                    "LIMIT 1", (doc_id, paper_block))
                existing = cur.fetchone()
                merged = base_strokes
                if existing:
                    try:
                        merged = base_strokes + ink_import.decode_zyik(
                            existing['strokes'])
                    except ValueError:
                        merged = base_strokes
                    cur.execute(
                        "UPDATE ink_strokes SET strokes=%s, "
                        "updated_at=NOW() WHERE id=%s",
                        (ink_import.encode_zyik(merged), existing['id']))
                else:
                    cur.execute(
                        "INSERT INTO ink_strokes (resource_id, kind, "
                        "block_id, page_id, owner_user_id, strokes, "
                        "canvas_w, canvas_h, created_at, updated_at) "
                        "VALUES (%s,'layer',%s,%s,%s,%s,%s,%s,NOW(),NOW())",
                        (doc_id, paper_block, page, user['id'],
                         ink_import.encode_zyik(merged),
                         row.get('canvas_w'), row.get('canvas_h')))
                cur.execute("DELETE FROM ink_strokes WHERE id=%s",
                            (row['id'],))
            for table in ('docs', 'resources'):
                try:
                    cur.execute(
                        "UPDATE %s SET content=%%s WHERE id=%%s" % table,
                        (CONTENT_MARKER_UNLOCKED, doc_id))
                except Exception:
                    pass
        conn.commit()
    finally:
        conn.close()
    return _ok({'unlocked': True, 'strokes': total})
