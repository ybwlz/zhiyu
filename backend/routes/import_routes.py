# -*- coding: utf-8 -*-
"""多格式导入（P2-22）：上传 Office / PDF / MD / TXT / HTML → 解析为 Markdown → 存为私密草稿。

解析链（见 docs/research-multiformat-mcp.md）：
  PDF  → PyMuPDF 先提文本，空了再走 MarkItDown；仍为空说明是扫描件 → 明确报错
  docx/pptx/xlsx/html → MarkItDown 统一转 Markdown，失败/为空时用专用库兜底
  md/txt → 直接读文本
原文件存 uploads/imports/（以后 P2-23 预览直接用）；解析结果存 docs.extracted_md，
正文 content 同步放一份（加一行来源标记），编辑器/阅读器/搜索不用改就能用。
"""
from flask import Blueprint, request, jsonify
import os
import re
import secrets
import tempfile
from datetime import datetime

from config import UPLOAD_FOLDER
from db import get_conn
from quota import (check_quota, find_file_by_sha256, mime_for_ext,
                   quota_exceeded_response, register_file, sha256_bytes)
from resource_sync import sync_doc
from resource_write import use_resources_write, insert_resource
from auth import require_login
from utils import make_slug, ensure_unique_slug, gen_public_id

bp = Blueprint('import', __name__)

MAX_IMPORT_SIZE = 20 * 1024 * 1024          # 单文件 20MB
MAX_MD_CHARS = 200_000                       # 提取文本上限（约 20 万字）
ALLOWED_EXT = {'docx', 'pptx', 'xlsx', 'pdf', 'md', 'markdown', 'txt', 'html', 'htm'}
# 扩展名 → 前端展示用的类型名（仅用于错误提示）
EXT_LABEL = {'docx': 'Word', 'pptx': 'PPT', 'xlsx': 'Excel', 'pdf': 'PDF',
             'md': 'Markdown', 'markdown': 'Markdown', 'txt': '文本', 'html': '网页', 'htm': '网页'}


def _clean_md(text):
    """基本清洗：统一换行、去行尾空白、3+ 空行压成 2 行、去首尾空白。"""
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = '\n'.join(ln.rstrip() for ln in text.split('\n'))
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    return text


def _extract_pdf(path):
    """PyMuPDF 逐页提文本（电子版 PDF 最快最准）。"""
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    parts = []
    doc = pymupdf.open(path)
    try:
        for page in doc:
            parts.append(page.get_text())
    finally:
        doc.close()
    return '\n\n'.join(p for p in parts if p.strip())


def _extract_markitdown(path):
    from markitdown import MarkItDown
    res = MarkItDown().convert(path)
    return (res.text_content or '') if res else ''


def _extract_docx_fallback(path):
    """python-docx 兜底：按文档顺序保留标题层级/列表/表格结构。
    （markitdown 未装 docx 附件依赖时实际走这里，结构不能全丢。）"""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(path)
    parts = []
    for child in d.element.body.iterchildren():
        if child.tag.endswith('}p'):
            para = Paragraph(child, d)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name or '') if para.style else ''
            m = re.match(r'(?:Heading|标题)\s*([1-6])', style)
            if m:
                parts.append('#' * int(m.group(1)) + ' ' + text)
            elif 'List' in style or '列表' in style:
                parts.append('- ' + text)
            else:
                parts.append(text)
        elif child.tag.endswith('}tbl'):
            table = Table(child, d)
            rows = []
            for row in table.rows:
                cells = [c.text.strip().replace('|', '\\|').replace('\n', ' ')
                         for c in row.cells]
                if any(cells):
                    rows.append(cells)
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [''] * (width - len(r)) for r in rows]
                parts.append('\n'.join(
                    ['| ' + ' | '.join(rows[0]) + ' |',
                     '| ' + ' | '.join(['---'] * width) + ' |'] +
                    ['| ' + ' | '.join(r) + ' |' for r in rows[1:]]))
    return '\n\n'.join(parts)


def _extract_pptx_fallback(path):
    """python-pptx 兜底：按幻灯片取形状文本。"""
    from pptx import Presentation
    prs = Presentation(path)
    parts = []
    for i, slide in enumerate(prs.slides, 1):
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    t = ''.join(r.text for r in para.runs).strip()
                    if t:
                        texts.append(t)
            if shape.has_table:
                for row in shape.table.rows:
                    texts.append(' | '.join(c.text.strip() for c in row.cells if c.text.strip()))
        if texts:
            parts.append('## 幻灯片 %d\n\n%s' % (i, '\n\n'.join(texts)))
    return '\n\n'.join(parts)


def _extract_xlsx_fallback(path):
    """openpyxl 兜底：按工作表逐行拼文本。"""
    import openpyxl
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    parts = []
    try:
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if cells:
                    rows.append(' | '.join(cells))
            if rows:
                parts.append('## %s\n\n%s' % (ws.title, '\n'.join(rows)))
    finally:
        wb.close()
    return '\n\n'.join(parts)


def _extract_html_fallback(path):
    """BeautifulSoup 兜底：去标签取纯文本。"""
    from bs4 import BeautifulSoup
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        soup = BeautifulSoup(f.read(), 'html.parser')
    for tag in soup(['script', 'style']):
        tag.decompose()
    return soup.get_text('\n')


_FALLBACKS = {'docx': _extract_docx_fallback, 'pptx': _extract_pptx_fallback,
              'xlsx': _extract_xlsx_fallback, 'html': _extract_html_fallback, 'htm': _extract_html_fallback}


# 给用户看的错误文案一律人话：原始异常只进日志，不许透给用户
#（异常里可能带临时文件路径、英文库报错，用户看不懂也没法处理）。
_ERR_DAMAGED = '这个文件读不出来，可能已损坏，换一个试试'
# 解析组件没装上是服务器的锅，不许伪装成文件损坏（2026-12-29 真机：
# 生产环境 markitdown/python-pptx 等全没装，任何 Office 文件都报
# 「可能已损坏」，yao 以为文件坏了，其实是服务器没装解析库）。
_ERR_PARSER_MISSING = '服务器暂时读不了这种文件（解析组件未就绪），稍后再试'
_ERR_EMPTY = '这个文件里没读到文字内容，换一个试试'
_ERR_SCANNED_PDF = '这份 PDF 没有文字层，像是扫描件，可以用拍照扫描'



# 导入文本里的相对路径图片（a.png、images/x.jpg）在笔记里是死链：
# 换成占位说明，明说图片没跟进来，不留点不开的假图。
_REL_IMG_RE = re.compile(r'!\[([^\]]*)\]\((?!https?://|data:|/uploads/)([^)\s]+)\)')

def _strip_relative_images(md):
    return _REL_IMG_RE.sub(
        lambda m: '> ［图片「%s」未跟随导入，原文件已存为附件］' % (m.group(1) or m.group(2)),
        md or '')

def _apply_image_rewrites(md, base_dir, image_urls):
    """zip/文件夹导入：正文相对图片引用按所在目录解析，命中已跟随
    上传的图片就换成站内地址；没命中的留给 _strip_relative_images 明说。"""
    if not image_urls:
        return md
    import posixpath
    from urllib.parse import unquote

    def resolve(ref):
        ref = unquote((ref or '').split('#')[0].split('?')[0]).replace('\\', '/')
        cands = [posixpath.normpath(posixpath.join(base_dir or '', ref)),
                 posixpath.normpath(ref.lstrip('./'))]
        for c in cands:
            if c in image_urls:
                return image_urls[c]
        # 同名图片全包唯一时按文件名兜底（引用写错一层目录也尽量跟随）
        base = posixpath.basename(ref)
        hits = [u for k, u in image_urls.items() if posixpath.basename(k) == base]
        return hits[0] if len(hits) == 1 else None

    def _md(m):
        url = resolve(m.group(2))
        return '![%s](%s)' % (m.group(1), url) if url else m.group(0)

    md = _REL_IMG_RE.sub(_md, md or '')
    return re.sub(r'(<img\b[^>]*?\bsrc=["\'])([^"\']+)(["\'])',
                  lambda m: m.group(1) + (resolve(m.group(2)) or m.group(2)) + m.group(3),
                  md, flags=re.I)


def _extract(path, ext, image_urls=None, image_base_dir=''):
    """按扩展名分流提取；返回 (markdown, error_msg)，error_msg 非空表示明确失败。"""
    try:
        if ext in ('md', 'markdown', 'txt'):
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                md = _clean_md(f.read())
            if not md:
                return '', _ERR_EMPTY
            return _strip_relative_images(_apply_image_rewrites(md, image_base_dir, image_urls)), None
        if ext == 'pdf':
            try:
                md = _clean_md(_extract_pdf(path))
            except ImportError as e:
                print('[import] PDF 解析组件缺失：', e, flush=True)
                return '', _ERR_PARSER_MISSING
            if md:
                return md, None
            # 文本层为空（扫描件或纯图 PDF）：再试 MarkItDown，仍为空就明说，
            # 并指向拍照扫描（那条路能 OCR），不让用户对着报错干瞪眼
            try:
                md = _clean_md(_extract_markitdown(path))
            except Exception:
                md = ''
            if md:
                return md, None
            return '', _ERR_SCANNED_PDF
        # Office / 网页：MarkItDown 主链路，失败或为空走专用库兜底
        md = ''
        try:
            md = _clean_md(_extract_markitdown(path))
        except Exception as e:
            print('[import] markitdown 失败：', e, flush=True)
        fallback_failed = False
        if not md:
            fb = _FALLBACKS.get(ext)
            if fb:
                try:
                    md = _clean_md(fb(path))
                except Exception as e:
                    # 专用库都读不开 = 文件本身坏了（MarkItDown 失败可能只是
                    # 缺可选依赖，不算文件坏，故只认兜底这一路）
                    print('[import] 兜底解析失败：', e, flush=True)
                    if isinstance(e, ImportError):
                        return '', _ERR_PARSER_MISSING
                    fallback_failed = True
        if not md:
            return '', _ERR_DAMAGED if fallback_failed else _ERR_EMPTY
        return _strip_relative_images(_apply_image_rewrites(md, image_base_dir, image_urls)), None
    except Exception as e:
        print('[import] 提取异常：', e, flush=True)
        return '', _ERR_DAMAGED


def extract_file_bytes(raw, filename):
    """AI 读文件复用（对账第 25 步切片 4）：在内存里解析上传文件字节，
    不落盘、不建笔记、不登记配额。返回 (markdown, error_msg)，
    error_msg 非空表示明确失败（文案与 /api/import 端点一致）。
    解析走同一条 _extract：扫描件 PDF 明确报错，不硬编。"""
    raw = raw or b''
    name = (filename or '').strip()
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext not in ALLOWED_EXT:
        return '', '不支持的文件类型：仅支持 docx / pptx / xlsx / pdf / md / txt / html'
    if len(raw) > MAX_IMPORT_SIZE:
        return '', '文件不能超过 20MB'
    if len(raw) == 0:
        return '', '文件为空'
    # 魔数校验：zip 系（docx/pptx/xlsx）与 PDF 防扩展名造假（与端点一致）
    head = raw[:8]
    if ext in ('docx', 'pptx', 'xlsx') and not head.startswith(b'PK\x03\x04'):
        return '', '文件损坏或不是真正的 %s 文件' % EXT_LABEL.get(ext, ext)
    if ext == 'pdf' and not head.startswith(b'%PDF'):
        return '', '文件损坏或不是真正的 PDF 文件'
    # _extract 只认路径：写临时文件解析完即删，原文件不落盘
    fd, path = tempfile.mkstemp(suffix='.' + ext)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(raw)
        return _extract(path, ext)
    finally:
        try:
            os.remove(path)
        except Exception:
            pass


def import_bytes_to_doc(user, raw, filename, title='', type_val='笔记',
                        folder_id=None, visibility='private',
                        image_urls=None, image_base_dir=''):
    """把一个文件字节导入成笔记，返回 (result, error_dict, status)。

    /api/import（私密草稿）与系列整套上传（直接公开并编入目录）共用
    同一条解析/配额/落盘链，避免两套导入口径。visibility 只接受
    private/public，调用方负责在自己的业务层决定。
    """
    try:
        raw = raw or b''
        if not (filename or '').strip():
            return None, {'error': '请先选择文件'}, 400
        orig_name = filename.strip()
        ext = orig_name.rsplit('.', 1)[-1].lower() if '.' in orig_name else ''
        if ext not in ALLOWED_EXT:
            return None, {'error': '不支持的文件类型：仅支持 docx / pptx / xlsx / pdf / md / txt / html'}, 400
        fsize = len(raw)
        if fsize > MAX_IMPORT_SIZE:
            return None, {'error': '文件不能超过 20MB'}, 400
        if fsize == 0:
            return None, {'error': '文件为空'}, 400
        # 魔数校验：zip 系（docx/pptx/xlsx）与 PDF 防扩展名造假
        head = raw[:8]
        if ext in ('docx', 'pptx', 'xlsx') and not head.startswith(b'PK\x03\x04'):
            return None, {'error': '文件损坏或不是真正的 %s 文件' % EXT_LABEL.get(ext, ext)}, 400
        if ext == 'pdf' and not head.startswith(b'%PDF'):
            return None, {'error': '文件损坏或不是真正的 PDF 文件'}, 400
        # 配额接线：已存过的内容直接复用原文件解析，不写新文件、
        # 不计费；新内容先查配额再落盘。
        digest = sha256_bytes(raw)
        conn_q = get_conn()
        try:
            with conn_q.cursor() as cur:
                dup = find_file_by_sha256(cur, digest)
                if not dup:
                    over = check_quota(cur, user['id'], fsize)
                    if over:
                        resp, status = quota_exceeded_response(*over)
                        return None, resp.get_json(), status
        finally:
            conn_q.commit()
            conn_q.close()
        # 落盘原文件（随机名，防路径遍历；以后 P2-23 预览直接用）
        imp_dir = os.path.join(UPLOAD_FOLDER, 'imports')
        os.makedirs(imp_dir, exist_ok=True)
        if dup and os.path.exists(os.path.join(UPLOAD_FOLDER, dup['storage_path'])):
            # 内容已存过：用已有文件解析，不再落盘
            att_path = os.path.join(UPLOAD_FOLDER, dup['storage_path'])
            attachment_rel = dup['storage_path']
            wrote_new = False
        else:
            # 无 dup，或 dup 记录在但文件已不在盘上（被清/换机）：照常落盘解析
            att_name = '%s.%s' % (secrets.token_hex(8), ext)
            att_path = os.path.join(imp_dir, att_name)
            with open(att_path, 'wb') as f:
                f.write(raw)
            attachment_rel = 'imports/' + att_name
            wrote_new = True
        # 解析
        md, err = _extract(att_path, ext, image_urls=image_urls,
                           image_base_dir=image_base_dir)
        if err:
            if wrote_new:
                try:
                    os.remove(att_path)
                except Exception:
                    pass
            return None, {'error': err}, 400
        truncated = False
        if len(md) > MAX_MD_CHARS:
            md = md[:MAX_MD_CHARS].rstrip() + '\n\n> （内容过长，已截断前 20 万字）'
            truncated = True
        # 标题 / 科目 / 文件夹
        title_val = (title or '').strip()[:255] or orig_name.rsplit('.', 1)[0][:100] or '导入的笔记'
        type_val = (type_val or '').strip() or '笔记'
        if visibility not in ('private', 'public'):
            visibility = 'private'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if folder_id is not None:
                    cur.execute("SELECT id FROM folders WHERE id=%s AND user_id=%s",
                                (folder_id, user['id']))
                    if not cur.fetchone():
                        return None, {'error': '目标文件夹不存在'}, 400
                base_slug = make_slug(title_val)
                slug_val = ensure_unique_slug(conn, base_slug, table='resources') if use_resources_write() else ensure_unique_slug(conn, base_slug)
                pid_val = gen_public_id()
                source_mark = '> 导入自「%s」· %s' % (orig_name, datetime.now().strftime('%Y-%m-%d'))
                content_val = source_mark + '\n\n' + md
                if use_resources_write():
                    _now = datetime.now()
                    new_id = insert_resource(
                        cur, user_id=user['id'], type=type_val, title=title_val,
                        slug=slug_val, public_id=pid_val, content=content_val,
                        extracted_md=md, visibility=visibility, audit_status='',
                        format='md', attachment=attachment_rel,
                        folder_id=folder_id, created_at=_now, updated_at=_now)
                else:
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, content, extracted_md, user_id, visibility, audit_status, format, attachment, folder_id, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, '', 'md', %s, %s, %s, %s)",
                        (type_val, title_val, slug_val, pid_val, content_val, md, user['id'], visibility,
                         attachment_rel, folder_id, datetime.now(), datetime.now())
                    )
                    new_id = cur.lastrowid
                # 配额接线：导入成功后登记 files 行（去重命中时只加引用）
                try:
                    register_file(cur, user['id'], digest, fsize,
                                  mime_for_ext(ext), attachment_rel)
                except Exception:
                    pass  # 登记失败不阻断导入（文件已落盘，孤儿扫描可找回）
                if not use_resources_write():
                    sync_doc(cur, new_id)  # resources 双写（失败不阻断主写）
            conn.commit()
        finally:
            conn.close()
        return ({'id': new_id, 'slug': slug_val, 'public_id': pid_val,
                 'title': title_val, 'chars': len(md),
                 'truncated': truncated, 'source_file': orig_name},
                None, 200)
    except Exception as e:
        print('[ERROR]', e)
        return None, {'error': 'server_error'}, 500


@bp.route('/api/import', methods=['POST'])
@require_login
def import_file(user=None):
    """上传一个文件并导入为私密笔记草稿。表单：file / title（可选）/ type（可选）/ folder_id（可选）。"""
    file = request.files.get('file')
    if not file or not (file.filename or '').strip():
        return jsonify({'error': '请先选择文件'}), 400
    folder_id = None
    if request.form.get('folder_id'):
        try:
            folder_id = int(request.form.get('folder_id'))
        except (TypeError, ValueError):
            return jsonify({'error': 'folder_id 非法'}), 400
    try:
        file.stream.seek(0)
        raw = file.stream.read()
    except Exception:
        raw = b''
    result, error, status = import_bytes_to_doc(
        user, raw, file.filename,
        title=request.form.get('title') or '',
        type_val=request.form.get('type') or '笔记',
        folder_id=folder_id, visibility='private')
    if error:
        return jsonify(error), status
    return jsonify(result), status


# ── zip / 文件夹整包导入（2026-12-27）──────────────────────────────
# 入口两种形态同一接口：①file=一个 .zip；②files[]=多个文件 + paths
# JSON 相对路径数组（网页选整个文件夹时）。逐篇结果回 results，单篇
# 失败不拖死整包，前端可只重试失败篇（only=JSON 名字数组）。
# 去处 destination=study（私密进书房）/ series（私密成合集，章节公开
# 后才上广场）。相对图片跟随上传并改写引用；同内容去重；限额当场明说。
MAX_ARCHIVE_SIZE = 50 * 1024 * 1024       # zip 本体 50MB
MAX_ARCHIVE_ENTRIES = 200                 # 一包最多 200 个文件
MAX_ARCHIVE_TOTAL = 100 * 1024 * 1024     # 解开总大小 100MB
MAX_ARCHIVE_IMAGE = 2 * 1024 * 1024       # 跟随图片每张 2MB
IMAGE_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def _archive_name(raw):
    """zip 条目名：老式中文 zip 没打 UTF-8 标记时 zipfile 按 cp437 解，
    试着按 GBK 还原；统一成 posix 相对路径。"""
    name = (raw or '').replace('\\', '/')
    try:
        fixed = name.encode('cp437').decode('gbk')
        if fixed and '�' not in fixed:
            name = fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return name


def _unsafe_entry(name):
    import posixpath
    if not name or name.startswith('/') or re.match(r'^[a-zA-Z]:', name):
        return True
    parts = posixpath.normpath(name).split('/')
    return '..' in parts


def _natural_key(name):
    return [int(t) if t.isdigit() else t.lower()
            for t in re.split(r'(\d+)', name or '')]


@bp.route('/api/import/archive', methods=['POST'])
@require_login
def import_archive(user=None):
    import hashlib
    import io as _io
    import json as _json
    import posixpath
    import zipfile
    try:
        destination = (request.form.get('destination') or 'study').strip()
        if destination not in ('study', 'series'):
            return jsonify({'error': '去处只能选书房或合集'}), 400
        type_val = request.form.get('type') or '笔记'
        folder_id = None
        if request.form.get('folder_id'):
            try:
                folder_id = int(request.form.get('folder_id'))
            except (TypeError, ValueError):
                return jsonify({'error': 'folder_id 非法'}), 400
        only = None
        if request.form.get('only'):
            try:
                only = set(_json.loads(request.form['only']))
            except (ValueError, TypeError):
                return jsonify({'error': 'only 非法'}), 400

        entries = []          # (相对路径, bytes)
        pack_name = ''
        zip_file = request.files.get('file')
        multi = request.files.getlist('files')
        if zip_file and (zip_file.filename or '').strip():
            pack_name = zip_file.filename.strip()
            if not pack_name.lower().endswith('.zip'):
                return jsonify({'error': '整包导入只支持 .zip 压缩包'}), 400
            zip_file.stream.seek(0)
            raw = zip_file.stream.read()
            if len(raw) > MAX_ARCHIVE_SIZE:
                return jsonify({'error': '压缩包不能超过 50MB'}), 400
            if not raw:
                return jsonify({'error': '压缩包是空的'}), 400
            try:
                zf = zipfile.ZipFile(_io.BytesIO(raw))
            except zipfile.BadZipFile:
                return jsonify({'error': '这个 zip 打不开，可能已损坏，换一个试试'}), 400
            infos = [i for i in zf.infolist() if not i.is_dir()]
            if len(infos) > MAX_ARCHIVE_ENTRIES:
                return jsonify({'error': '一包最多导入 200 个文件，这个包有 %d 个' % len(infos)}), 400
            if sum(i.file_size for i in infos) > MAX_ARCHIVE_TOTAL:
                return jsonify({'error': '压缩包解开后不能超过 100MB'}), 400
            for info in infos:
                name = _archive_name(info.filename)
                if info.flag_bits & 0x1:
                    entries.append((name, None, '这个文件在 zip 里加密了，解不开'))
                    continue
                # 符号链接条目不跟随，防指向包外
                if (info.external_attr >> 16) & 0o170000 == 0o120000:
                    entries.append((name, None, '链接文件不导入'))
                    continue
                try:
                    entries.append((name, zf.read(info), ''))
                except Exception:
                    entries.append((name, None, '这个文件读不出来，可能已损坏'))
        elif multi:
            try:
                paths = _json.loads(request.form.get('paths') or '[]')
            except (ValueError, TypeError):
                paths = []
            if len(multi) > MAX_ARCHIVE_ENTRIES:
                return jsonify({'error': '一次最多导入 200 个文件，这次选了 %d 个' % len(multi)}), 400
            total = 0
            for i, f in enumerate(multi):
                name = (paths[i] if i < len(paths) and paths[i] else f.filename) or ''
                name = name.replace('\\', '/')
                f.stream.seek(0)
                raw = f.stream.read()
                total += len(raw)
                entries.append((name, raw, ''))
            if total > MAX_ARCHIVE_TOTAL:
                return jsonify({'error': '选的文件加起来不能超过 100MB'}), 400
            pack_name = entries[0][0].split('/')[0] if entries else ''
        else:
            return jsonify({'error': '请先选择 zip 压缩包或文件夹'}), 400

        if only is not None:
            entries = [e for e in entries if e[0] in only
                       or (e[0].rsplit('.', 1)[-1].lower() in IMAGE_EXT)]
        if not entries:
            return jsonify({'error': '包里没有可导入的文件'}), 400

        entries.sort(key=lambda e: _natural_key(e[0]))
        results = []
        # 第一趟：图片跟随上传（相对引用改写要用），失败明说不拖死整包
        image_urls = {}
        batch_token = secrets.token_hex(6)
        for name, raw, err in entries:
            ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
            if ext not in IMAGE_EXT or _unsafe_entry(name) or '__MACOSX/' in name:
                continue
            if err or raw is None:
                results.append({'name': name, 'status': 'failed', 'error': err or '读不出来'})
                continue
            if len(raw) > MAX_ARCHIVE_IMAGE:
                results.append({'name': name, 'status': 'skipped',
                                'error': '图片超过 2MB，没跟随导入'})
                continue
            if not raw:
                results.append({'name': name, 'status': 'skipped', 'error': '图片是空的'})
                continue
            digest = sha256_bytes(raw)
            conn_q = get_conn()
            try:
                with conn_q.cursor() as cur:
                    dup = find_file_by_sha256(cur, digest)
                    if not dup:
                        over = check_quota(cur, user['id'], len(raw))
                        if over:
                            resp, _status = quota_exceeded_response(*over)
                            results.append({'name': name, 'status': 'failed',
                                            'error': resp.get_json().get('error', '空间不够了')})
                            continue
            finally:
                conn_q.commit()
                conn_q.close()
            if dup:
                rel = dup['storage_path']
            else:
                img_dir = os.path.join(UPLOAD_FOLDER, 'imports', batch_token)
                os.makedirs(img_dir, exist_ok=True)
                safe_base = re.sub(r'[^\w.\-]', '_', posixpath.basename(name)) or ('图.' + ext)
                att_name = '%s-%s' % (secrets.token_hex(4), safe_base)
                with open(os.path.join(img_dir, att_name), 'wb') as fh:
                    fh.write(raw)
                rel = 'imports/%s/%s' % (batch_token, att_name)
                conn_r = get_conn()
                try:
                    with conn_r.cursor() as cur:
                        register_file(cur, user['id'], digest, len(raw),
                                      mime_for_ext(ext), rel)
                    conn_r.commit()
                except Exception:
                    pass
                finally:
                    conn_r.close()
            image_urls[posixpath.normpath(name)] = '/uploads/' + rel
            results.append({'name': name, 'status': 'ok', 'note': '图片已跟随导入'})

        # 第二趟：文档逐篇导入，同内容去重，单篇失败只记该篇
        seen_hashes = set()
        doc_ids = []
        for name, raw, err in entries:
            base = posixpath.basename(name)
            ext = base.rsplit('.', 1)[-1].lower() if '.' in base else ''
            if ext in IMAGE_EXT:
                continue
            if '__MACOSX/' in name or base.startswith('.'):
                results.append({'name': name, 'status': 'skipped', 'error': '系统隐藏文件，不导入'})
                continue
            if _unsafe_entry(name):
                results.append({'name': name, 'status': 'skipped',
                                'error': '路径不安全，不导入'})
                continue
            if err or raw is None:
                results.append({'name': name, 'status': 'failed', 'error': err or '读不出来'})
                continue
            if ext not in ALLOWED_EXT:
                results.append({'name': name, 'status': 'skipped',
                                'error': '不支持这个格式：仅支持 Word / PPT / Excel / PDF / Markdown / 文本 / 网页，图片会跟随'})
                continue
            if not raw:
                results.append({'name': name, 'status': 'failed', 'error': '文件为空'})
                continue
            if len(raw) > MAX_IMPORT_SIZE:
                results.append({'name': name, 'status': 'failed',
                                'error': '单个文件不能超过 20MB'})
                continue
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen_hashes:
                results.append({'name': name, 'status': 'skipped',
                                'error': '和包里另一篇内容一样，不重复导入'})
                continue
            seen_hashes.add(digest)
            result, error, _status = import_bytes_to_doc(
                user, raw, base, title=base.rsplit('.', 1)[0][:100],
                type_val=type_val, folder_id=folder_id, visibility='private',
                image_urls=image_urls,
                image_base_dir=posixpath.dirname(posixpath.normpath(name)))
            if error:
                results.append({'name': name, 'status': 'failed',
                                'error': error.get('error', '导入失败，稍后再试')})
            else:
                doc_ids.append(result['id'])
                results.append({'name': name, 'status': 'ok',
                                'doc_id': result['id'], 'title': result['title'],
                                'chars': result.get('chars', 0),
                                'truncated': result.get('truncated', False)})

        results.sort(key=lambda r: _natural_key(r['name']))
        ok_docs = [r for r in results if r['status'] == 'ok' and r.get('doc_id')]
        series_id = None
        if destination == 'series' and doc_ids:
            title = (request.form.get('series_title') or '').strip()[:120] \
                or re.sub(r'\.zip$', '', pack_name, flags=re.I)[:120] or '导入的合集'
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO note_series (user_id, title, description) "
                        "VALUES (%s, %s, %s)",
                        (user['id'], title, '整包导入的合集（私密，章节公开后才上广场）'))
                    series_id = cur.lastrowid
                    for i, did in enumerate(doc_ids):
                        cur.execute(
                            "INSERT INTO note_series_items (series_id, doc_id, sort_order) "
                            "VALUES (%s, %s, %s)", (series_id, did, i))
                conn.commit()
            finally:
                conn.close()
        if not ok_docs:
            return jsonify({
                'error': '这一包没有一篇导入成功，看下面每篇的原因',
                'results': results, 'ok_count': 0,
                'fail_count': len([r for r in results if r['status'] == 'failed']),
                'skip_count': len([r for r in results if r['status'] == 'skipped']),
            }), 400
        return jsonify({
            'results': results,
            'ok_count': len(ok_docs),
            'fail_count': len([r for r in results if r['status'] == 'failed']),
            'skip_count': len([r for r in results if r['status'] == 'skipped']),
            'series_id': series_id,
            'destination': destination,
        })
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '导入失败，请稍后再试'}), 500
