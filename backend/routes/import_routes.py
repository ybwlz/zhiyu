# -*- coding: utf-8 -*-
"""多格式导入（P2-22）：上传 Office / PDF / MD / TXT / HTML → 解析为 Markdown → 存为私密草稿。

解析链（见 docs/research-multiformat-mcp.md）：
  PDF  → PyMuPDF 逐页提文本；无文字层的页（扫描件）自动 OCR
         （内嵌原图优先、否则整页渲染 → 本地 tesseract chi_sim+eng，
         与纸 OCR 同引擎；引擎缺失/全空时视觉模型兜底），
         不再把用户赶去拍照扫描（2026-12-29 yao《时政十页纸》真机）
  docx/pptx/xlsx/html → MarkItDown 统一转 Markdown，失败/为空时用专用库兜底；
         内嵌图片另抽出来进正文（见 extract_embedded_images）
  md/txt → 直接读文本
原文件存 uploads/imports/（以后 P2-23 预览直接用）；解析结果存 docs.extracted_md，
正文 content 同步放一份（加一行来源标记），编辑器/阅读器/搜索不用改就能用。
"""
from flask import Blueprint, request, jsonify
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import time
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
# 扫描件自动 OCR 的上限：页数封顶防整本扫描书把同步导入拖死，
# 超出的页在正文与 meta 里明说截断，不静默丢。
MAX_OCR_PAGES = 30
OCR_PAGE_TIMEOUT = 60                        # 单页 tesseract 超时（秒）
OCR_TOTAL_BUDGET = 270                       # 全部 OCR 页总预算（秒）
OCR_LANGS = 'chi_sim+eng'                    # 与纸 OCR / 手写 OCR 同语言包
MAX_EMBEDDED_IMAGES = 20                     # 内嵌图片进正文的张数上限
MAX_EMBEDDED_IMAGE_SIZE = 5 * 1024 * 1024
ALLOWED_EXT = {'docx', 'pptx', 'xlsx', 'pdf', 'md', 'markdown', 'txt', 'html', 'htm'}
# 扩展名 → 前端展示用的类型名（仅用于错误提示）
EXT_LABEL = {'docx': 'Word', 'pptx': 'PPT', 'xlsx': 'Excel', 'pdf': 'PDF',
             'md': 'Markdown', 'markdown': 'Markdown', 'txt': '文本', 'html': '网页', 'htm': '网页'}


def _clean_md(text):
    """基本清洗：统一换行、去行尾空白、3+ 空行压成 2 行、去首尾空白；
    公式定界规范（OCR/抽取的 \\( \\) 与裸 \\sin 不漏进正文）。"""
    from formula_text import normalize_formula_delimiters
    text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = '\n'.join(ln.rstrip() for ln in text.split('\n'))
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    return normalize_formula_delimiters(text)


def _open_pdf(path):
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    return pymupdf.open(path)


def _page_png(doc, page):
    """一页 → PNG bytes，供 OCR。内嵌图占整页大半（典型扫描件）时取
    原图（零重采样，纸 OCR 第四片实测渲染重采样会把生僻字读错）；
    否则整页渲染（图只占一部分时取原图会漏掉页上其余内容）。"""
    try:
        images = page.get_images(full=True) or []
    except Exception:
        images = []
    best = None
    for info in images:
        try:
            xref, w, h = info[0], int(info[2]), int(info[3])
        except (IndexError, TypeError, ValueError):
            continue
        if w < 50 or h < 50:
            continue
        if best is None or w * h > best[1] * best[2]:
            best = (xref, w, h)
    if best is not None:
        try:
            rects = page.get_image_rects(best[0])
            cover = 0.0
            if rects and page.rect.width and page.rect.height:
                r = max(rects, key=lambda x: x.width * x.height)
                cover = (r.width * r.height) / (page.rect.width * page.rect.height)
            if cover >= 0.6:
                img = doc.extract_image(best[0])
                raw = (img or {}).get('image')
                if raw:
                    from PIL import Image
                    import io as _io
                    with Image.open(_io.BytesIO(raw)) as im:
                        buf = _io.BytesIO()
                        im.convert('RGB').save(buf, format='PNG')
                    return buf.getvalue()
        except Exception as e:
            print('[import-ocr] 取内嵌原图失败，回退渲染：', e, flush=True)
    dpi = 200
    if page.rect.width:
        dpi = int(max(120, min(300, 2000 / page.rect.width * 72)))
    pix = page.get_pixmap(dpi=dpi)
    return pix.tobytes('png')


def _vision_ocr_page(png):
    """视觉模型认印刷页（tesseract 缺失/全空时的兜底，与手写 OCR
    同一路 deepseek-chat）。未配 key/失败返回 ''。"""
    try:
        import base64
        import json
        import urllib.request
        from config import DEEPSEEK_API_KEY, DEEPSEEK_CHAT_URL, DEEPSEEK_VISION_MODEL
    except Exception:
        return ''
    if not DEEPSEEK_API_KEY:
        return ''
    data_url = 'data:image/png;base64,' + base64.b64encode(png).decode()
    payload = json.dumps({
        'model': DEEPSEEK_VISION_MODEL,
        'messages': [{'role': 'user', 'content': [
            {'type': 'text', 'text': '这是扫描文档的一页。请逐字转写图中的全部文字，'
             '保持原有分行与标题层级；公式用 LaTeX 写，行内 $...$、独立 $$...$$，不要用 \( \) 或 \[ \] 定界；图不要用方括号描述占位，看不清的图写成引用行「> 图：……」。只输出转写结果，不要解释，'
             '认不出的字用□代替，图中没有文字就输出空。'},
            {'type': 'image_url', 'image_url': {'url': data_url}},
        ]}],
        'max_tokens': 4000,
        'temperature': 0,
    }).encode('utf-8')
    req = urllib.request.Request(DEEPSEEK_CHAT_URL, data=payload, headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + DEEPSEEK_API_KEY})
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        return (data['choices'][0]['message']['content'] or '').strip()
    except Exception as e:
        print('[import-ocr] 视觉识别失败：', e, flush=True)
        return ''


def _ocr_png(png):
    """一页图 → (文本, 引擎, 错误码/None)。本地 tesseract 主引擎
    （纸 OCR 同款，生产已装 chi_sim+eng）；二进制缺失才走视觉模型。
    错误码 unavailable=两条路都不可用，failed=识别执行失败。"""
    from ink_ocr import _clean_ocr_text
    if not shutil.which('tesseract'):
        text = _vision_ocr_page(png)
        if text:
            return _clean_ocr_text(text), 'vision', None
        return '', 'vision', 'unavailable'
    fd, tmp = tempfile.mkstemp(suffix='.png', prefix='import-ocr-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(png)
        proc = subprocess.run(
            ['tesseract', tmp, 'stdout', '-l', OCR_LANGS],
            capture_output=True, text=True, timeout=OCR_PAGE_TIMEOUT)
    except subprocess.TimeoutExpired:
        print('[import-ocr] tesseract 超时', flush=True)
        return '', 'tesseract', 'failed'
    except Exception as e:
        print('[import-ocr] tesseract 执行失败：', e, flush=True)
        return '', 'tesseract', 'failed'
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    if proc.returncode != 0:
        print('[import-ocr] tesseract 退出码 %s：%s'
              % (proc.returncode, (proc.stderr or '')[:300]), flush=True)
        return '', 'tesseract', 'failed'
    return _clean_ocr_text(proc.stdout), 'tesseract', None


def _ocr_score(text):
    """识别质量粗分：中文占比高、符号乱码占比低得分高。"""
    ns = re.sub(r'\s', '', text or '')
    if not ns:
        return -1.0
    cjk = len(re.findall(r'[\u4e00-\u9fff]', ns))
    alnum = len(re.findall(r'[A-Za-z0-9]', ns))
    other = len(ns) - cjk - alnum
    return cjk / len(ns) - other / len(ns)


def _ocr_suspect(text):
    """tesseract 结果疑似乱码（手写页被印刷引擎读碎：中文占比低
    且符号占比高）。印刷中文/英文页不会命中；命中才花视觉模型重认。"""
    ns = re.sub(r'\s', '', text or '')
    if len(ns) < 50:
        return False
    cjk = len(re.findall(r'[\u4e00-\u9fff]', ns))
    alnum = len(re.findall(r'[A-Za-z0-9]', ns))
    other = len(ns) - cjk - alnum
    return cjk / len(ns) < 0.25 and other / len(ns) > 0.08


def _extract_pdf(path, meta=None):
    """PDF 逐页提取：有文字层的页直接取字；无文字层的页（扫描件）
    自动 OCR 后按页序拼回。meta 回填 method/pages/ocr_pages/
    ocr_engine/ocr_truncated_pages，供任务中心显示真实阶段与结果。
    pymupdf 缺失抛 ImportError（调用方明说解析组件未就绪）。"""
    meta = meta if meta is not None else {}
    doc = _open_pdf(path)
    try:
        page_texts = []
        ocr_candidates = []
        for i, page in enumerate(doc):
            text = (page.get_text() or '').strip()
            page_texts.append(text)
            # 一页只有页码/水印几个字、其余是扫描图时也算无文字层
            if len(re.sub(r'\s', '', text)) < 10:
                ocr_candidates.append(i)
        meta['pages'] = len(page_texts)
        meta['ocr_pages'] = []
        meta['ocr_truncated_pages'] = 0
        if not ocr_candidates:
            meta['method'] = 'text'
            return '\n\n'.join(p for p in page_texts if p)
        todo = ocr_candidates[:MAX_OCR_PAGES]
        meta['ocr_truncated_pages'] = len(ocr_candidates) - len(todo)
        deadline = time.time() + OCR_TOTAL_BUDGET
        ocr_texts = {}
        engines = set()
        unavailable = False
        png_cache = {}
        for i in todo:
            if time.time() > deadline:
                meta['ocr_truncated_pages'] += len(todo) - len(ocr_texts)
                break
            try:
                png = _page_png(doc, doc.load_page(i))
            except Exception as e:
                print('[import-ocr] 第 %d 页取图失败：%s' % (i + 1, e), flush=True)
                continue
            png_cache[i] = png
            text, engine, err = _ocr_png(png)
            engines.add(engine)
            if err == 'unavailable':
                unavailable = True
            # 手写页 tesseract 读成乱码（2026-12-29《雅可比换元》实测）：
            # 疑似乱码时视觉模型重认，按质量分择优，不把乱码当正文
            if text and engine == 'tesseract' and _ocr_suspect(text) \
                    and time.time() < deadline:
                vtext = _vision_ocr_page(png)
                if vtext:
                    from ink_ocr import _clean_ocr_text
                    vtext = _clean_ocr_text(vtext)
                    # 数学页 LaTeX 符号多，纯占比评分会误杀视觉结果
                    # （《雅可比换元》实测）：视觉不乱码、或认出的
                    # 中文量翻倍，就选视觉。
                    cjk = lambda s: len(re.findall(r'[\u4e00-\u9fff]', s))
                    if not _ocr_suspect(vtext) or cjk(vtext) > 2 * cjk(text):
                        text = vtext
                        engines.add('vision')
            if text:
                ocr_texts[i] = text
        # tesseract 在场却一页都没读出来（图太糊/对比度差）：视觉模型
        # 再试一遍，别直接判死刑；空白页最多多花一次调用。
        if not ocr_texts and not unavailable and png_cache:
            for i in todo:
                if i not in png_cache or time.time() > deadline:
                    continue
                text = _vision_ocr_page(png_cache[i])
                if text:
                    from ink_ocr import _clean_ocr_text
                    ocr_texts[i] = _clean_ocr_text(text)
                    engines.add('vision')
        meta['ocr_pages'] = sorted(i + 1 for i in ocr_texts)
        meta['ocr_engine'] = '+'.join(sorted(engines)) if engines else ''
        meta['ocr_unavailable'] = unavailable and not ocr_texts
        has_text = any(p for j, p in enumerate(page_texts)
                       if j not in ocr_candidates)
        meta['method'] = 'mixed' if (has_text and ocr_texts) else (
            'ocr' if ocr_texts else 'text')
        parts = []
        for i, text in enumerate(page_texts):
            if i in ocr_texts:
                parts.append(ocr_texts[i])
            elif text:
                parts.append(text)
        md = '\n\n'.join(parts)
        if md and meta['ocr_truncated_pages']:
            md += ('\n\n> （这份 PDF 页数较多，自动识别只处理了前 %d 页扫描页，'
                   '其余 %d 页没识别，原文件已存为附件）'
                   % (MAX_OCR_PAGES, meta['ocr_truncated_pages']))
        return md
    finally:
        doc.close()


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
# 扫描件已自动 OCR（2026-12-29）：读不出来明说识别试过，不许再赶
# 用户去拍照扫描重拍一遍。
_ERR_OCR_EMPTY = '这份 PDF 没有文字层，自动识别也没读出文字，换一份更清晰的试试'
_ERR_OCR_UNAVAILABLE = '服务器暂时读不了扫描件（文字识别未就绪），稍后再试'
_ERR_SCANNED_PDF = _ERR_OCR_EMPTY  # 旧名保留，文案已换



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


def _extract(path, ext, image_urls=None, image_base_dir='', meta=None):
    """按扩展名分流提取；返回 (markdown, error_msg)，error_msg 非空表示明确失败。
    meta（可选 dict）回填真实阶段/结果：method（text/ocr/mixed/office…）、
    pages、ocr_pages、ocr_engine、ocr_truncated_pages、stage。"""
    meta = meta if meta is not None else {}
    meta.setdefault('stage', 'extracting')
    try:
        if ext in ('md', 'markdown', 'txt'):
            with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                md = _clean_md(f.read())
            if not md:
                meta['stage'] = 'extract_failed'
                return '', _ERR_EMPTY
            meta['method'] = 'text'
            meta['stage'] = 'done'
            return _strip_relative_images(_apply_image_rewrites(md, image_base_dir, image_urls)), None
        if ext == 'pdf':
            try:
                md = _clean_md(_extract_pdf(path, meta=meta))
            except ImportError as e:
                print('[import] PDF 解析组件缺失：', e, flush=True)
                meta['stage'] = 'extract_failed'
                return '', _ERR_PARSER_MISSING
            if md:
                meta['stage'] = 'done'
                return md, None
            # 文字层与自动 OCR 都没读出：再试 MarkItDown 兜底，仍为空
            # 按真实原因明说（识别服务未就绪 / 识别了但没字）。
            try:
                md = _clean_md(_extract_markitdown(path))
            except Exception:
                md = ''
            if md:
                meta['method'] = 'text'
                meta['stage'] = 'done'
                return md, None
            meta['stage'] = 'extract_failed'
            if meta.get('ocr_unavailable'):
                return '', _ERR_OCR_UNAVAILABLE
            return '', _ERR_OCR_EMPTY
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
                        meta['stage'] = 'extract_failed'
                        return '', _ERR_PARSER_MISSING
                    fallback_failed = True
        if not md:
            meta['stage'] = 'extract_failed'
            return '', _ERR_DAMAGED if fallback_failed else _ERR_EMPTY
        meta['method'] = 'office'
        meta['stage'] = 'done'
        return _strip_relative_images(_apply_image_rewrites(md, image_base_dir, image_urls)), None
    except Exception as e:
        print('[import] 提取异常：', e, flush=True)
        meta['stage'] = 'extract_failed'
        return '', _ERR_DAMAGED


_MEDIA_DIRS = {'docx': 'word/media/', 'pptx': 'ppt/media/',
               'xlsx': 'xl/media/'}
_IMG_EXT_OK = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def _embedded_image_blobs(path, ext):
    """原文件内嵌图片 [(扩展名, bytes)]：Office 走 zip media 目录，
    PDF 走 pymupdf 按 xref 去重（小图标/装饰图排除）。读不出回空表，
    不连累正文提取。"""
    blobs = []
    try:
        if ext in _MEDIA_DIRS:
            import zipfile
            prefix = _MEDIA_DIRS[ext]
            with zipfile.ZipFile(path) as zf:
                for name in sorted(zf.namelist()):
                    if not name.startswith(prefix) or name.endswith('/'):
                        continue
                    iext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
                    blobs.append((iext, zf.read(name)))
        elif ext == 'pdf':
            doc = _open_pdf(path)
            try:
                seen = set()
                for page in doc:
                    for info in page.get_images(full=True) or []:
                        xref = info[0]
                        if xref in seen:
                            continue
                        seen.add(xref)
                        try:
                            w, h = int(info[2]), int(info[3])
                        except (IndexError, TypeError, ValueError):
                            continue
                        if w < 100 or h < 100:
                            continue
                        img = doc.extract_image(xref)
                        raw = (img or {}).get('image')
                        if raw:
                            blobs.append((str((img or {}).get('ext') or 'png').lower(), raw))
            finally:
                doc.close()
    except Exception as e:
        print('[import] 内嵌图片抽取失败：', e, flush=True)
        return []
    return blobs


def extract_embedded_images(path, ext, user_id=None):
    """内嵌图片落盘成站内文件，返回 (站内地址列表, 没跟进来的张数)。
    张数/单张大小封顶；emf/wmf 等浏览器显示不了的格式计入没跟进来，
    调用方在正文明说。user_id 给了就走配额检查+登记（同整包导入
    图片跟随口径），配额不够的图片不落盘、计入没跟进来。"""
    blobs = _embedded_image_blobs(path, ext)
    if not blobs:
        return [], 0
    urls = []
    skipped = 0
    batch = secrets.token_hex(6)
    for iext, raw in blobs:
        if len(urls) >= MAX_EMBEDDED_IMAGES or not raw \
                or len(raw) > MAX_EMBEDDED_IMAGE_SIZE:
            skipped += 1
            continue
        if iext not in _IMG_EXT_OK:
            # bmp/tiff 等转 PNG 再进正文；转不了（emf/wmf）明说没跟进来
            try:
                from PIL import Image
                import io as _io
                with Image.open(_io.BytesIO(raw)) as im:
                    buf = _io.BytesIO()
                    im.convert('RGB').save(buf, format='PNG')
                raw, iext = buf.getvalue(), 'png'
            except Exception:
                skipped += 1
                continue
        digest = sha256_bytes(raw)
        rel = None
        if user_id is not None:
            conn_q = get_conn()
            try:
                with conn_q.cursor() as cur:
                    dup = find_file_by_sha256(cur, digest)
                    if dup:
                        rel = dup['storage_path']
                    elif check_quota(cur, user_id, len(raw)):
                        skipped += 1
                        continue
            finally:
                conn_q.commit()
                conn_q.close()
        if rel is None:
            img_dir = os.path.join(UPLOAD_FOLDER, 'imports', batch)
            os.makedirs(img_dir, exist_ok=True)
            att_name = '%s-%d.%s' % (secrets.token_hex(4), len(urls) + 1, iext)
            with open(os.path.join(img_dir, att_name), 'wb') as f:
                f.write(raw)
            rel = 'imports/%s/%s' % (batch, att_name)
            if user_id is not None:
                conn_r = get_conn()
                try:
                    with conn_r.cursor() as cur:
                        register_file(cur, user_id, digest, len(raw),
                                      mime_for_ext(iext), rel)
                    conn_r.commit()
                except Exception:
                    pass
                finally:
                    conn_r.close()
        urls.append('/uploads/' + rel)
    return urls, skipped


def append_image_gallery(md, urls, skipped=0):
    """内嵌图片进正文：文末「原文件图片」一节逐张嵌图。图片已跟进来，
    先前「图片未跟随导入」的占位说明就成假话，一并去掉。"""
    if not urls and not skipped:
        return md
    md = re.sub(r'(?m)^> ［图片「[^」]*」未跟随导入，原文件已存为附件］\n?', '', md or '')
    parts = [md.rstrip()] if md.strip() else []
    if urls:
        parts.append('## 原文件图片\n\n' + '\n\n'.join(
            '![原文件图片 %d](%s)' % (i + 1, u) for i, u in enumerate(urls)))
    if skipped:
        parts.append('> （原文件里还有 %d 张图片没跟随进来，可下载附件查看）' % skipped)
    return '\n\n'.join(parts)


def extract_file_bytes(raw, filename):
    """AI 读文件复用（对账第 25 步切片 4）：在内存里解析上传文件字节，
    不落盘、不建笔记、不登记配额。返回 (markdown, error_msg)，
    error_msg 非空表示明确失败（文案与 /api/import 端点一致）。
    解析走同一条 _extract：扫描件 PDF 自动 OCR，读不出明说，不硬编。"""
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
                        image_urls=None, image_base_dir='', mode='auto', on_stage=None):
    """把一个文件字节导入成笔记，返回 (result, error_dict, status)。

    /api/import（私密草稿）与系列整套上传（直接公开并编入目录）共用
    同一条解析/配额/落盘链，避免两套导入口径。visibility 只接受
    private/public，调用方负责在自己的业务层决定。
    mode: auto（默认，手写 PDF 自动分流转手写）/ handwriting /
    text（用户在导入前选择页明确选的）。所有导入入口（书房/任务
    中心/整包/合集整套/聊天存笔记）都走这里，分流一处生效。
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
        # 手写 PDF 分流（2026-12-30）：享做/云记导出是矢量笔画、
        # 无文字层，走抽正文路线会被 OCR 成文字笔记、笔迹排版全没。
        # auto 只认确凿手写特征（classify_pdf），扫描图不自动改道；
        # 用户明确选 handwriting 时任何 PDF 都转手写。
        if ext == 'pdf' and mode in ('auto', 'handwriting'):
            if on_stage:
                on_stage('classifying', 15)
            classify = None
            if mode == 'auto':
                fd_c, path_c = tempfile.mkstemp(suffix='.pdf')
                try:
                    with os.fdopen(fd_c, 'wb') as fh:
                        fh.write(raw)
                    import ink_import as _ink_import
                    classify = _ink_import.classify_pdf(path_c)
                except Exception as e:
                    print('[import] 手写识别失败，按文字导入：', e, flush=True)
                    classify = None
                finally:
                    try:
                        os.remove(path_c)
                    except OSError:
                        pass
            if mode == 'handwriting' or \
                    (classify and classify['kind'] == 'handwriting'):
                from routes.ink_import_routes import create_ink_import_doc
                data, error = create_ink_import_doc(
                    user, raw, orig_name, title=title,
                    folder_id=folder_id, visibility=visibility,
                    on_stage=on_stage)
                if error:
                    body, status = error
                    payload = body.get_json() if hasattr(body, 'get_json') else {}
                    msg = ((payload.get('error') or {}).get('message')
                           if isinstance(payload, dict) else None) \
                        or '导入失败，请重试'
                    return None, {'error': msg}, status
                return ({'id': data['id'], 'slug': '', 'public_id': '',
                         'title': data['title'],
                         'chars': data.get('chars',
                                           data.get('ocr_chars', 0)),
                         'truncated': bool(data.get('truncated')),
                         'ocr_chars': data.get('ocr_chars', 0),
                         'vector_truncated':
                             bool(data.get('vector_truncated')),
                         'source_file': orig_name,
                         'stage': 'done', 'kind': 'handwriting',
                         'pages': data.get('pages'),
                         'vector_strokes': data.get('vector_strokes'),
                         'ocr_status': data.get('ocr_status'),
                         'extract': {'method': 'handwriting',
                                     'classify': classify}},
                        None, 200)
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
        # 解析（扫描件在此自动 OCR；meta 带真实阶段/方法回给任务中心）
        if on_stage:
            on_stage('extracting', 40)
        meta = {}
        md, err = _extract(att_path, ext, image_urls=image_urls,
                           image_base_dir=image_base_dir, meta=meta)
        if err:
            if wrote_new:
                try:
                    os.remove(att_path)
                except Exception:
                    pass
            return None, {'error': err, 'stage': meta.get('stage'),
                          'extract': meta}, 400
        # 内嵌图片进正文（纯 OCR 的扫描件整页图就是正文来源，不再
        # 把整页图当「图片」重复嵌一遍）
        if meta.get('method') != 'ocr':
            img_urls, img_skipped = extract_embedded_images(
                att_path, ext, user_id=user['id'])
            if img_urls or img_skipped:
                md = append_image_gallery(md, img_urls, img_skipped)
                meta['images'] = len(img_urls)
                meta['images_skipped'] = img_skipped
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
                 'truncated': truncated, 'source_file': orig_name,
                 'stage': 'done', 'kind': 'text', 'extract': meta},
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
    mode = (request.form.get('mode') or 'auto').strip()
    if mode not in ('auto', 'handwriting', 'text'):
        return jsonify({'error': '导入方式只能选手写笔记或文字笔记'}), 400
    import import_tasks
    task_id = import_tasks.create_task(
        user['id'], file.filename,
        title=request.form.get('title') or '', mode=mode)
    import_tasks.update_task(task_id, status='running', stage='parsing',
                             progress=10)
    result, error, status = import_bytes_to_doc(
        user, raw, file.filename,
        title=request.form.get('title') or '',
        type_val=request.form.get('type') or '笔记',
        folder_id=folder_id, visibility='private', mode=mode,
        on_stage=lambda stage, progress: import_tasks.update_task(
            task_id, stage=stage, progress=progress))
    if error:
        import_tasks.fail_task(
            task_id, user['id'],
            error.get('error') or '导入失败，请重试',
            title=request.form.get('title') or file.filename)
        return jsonify(error), status
    import_tasks.finish_task(task_id, user['id'], result)
    result = dict(result, task_id=task_id)
    return jsonify(result), status


@bp.route('/api/import/async', methods=['POST'])
@require_login
def import_file_async(user=None):
    """异步导入：建任务记录立刻返回 task_id，后台跑导入管线，
    客户端轮询 GET /api/import/tasks/<id> 看阶段进度；完成/失败
    发通知，切走回来在任务中心能看到结果。表单同 /api/import。"""
    import threading
    import import_tasks
    file = request.files.get('file')
    if not file or not (file.filename or '').strip():
        return jsonify({'error': '请先选择文件'}), 400
    folder_id = None
    if request.form.get('folder_id'):
        try:
            folder_id = int(request.form.get('folder_id'))
        except (TypeError, ValueError):
            return jsonify({'error': 'folder_id 非法'}), 400
    mode = (request.form.get('mode') or 'auto').strip()
    if mode not in ('auto', 'handwriting', 'text'):
        return jsonify({'error': '导入方式只能选手写笔记或文字笔记'}), 400
    file.stream.seek(0)
    raw = file.stream.read()
    filename = file.filename
    title = request.form.get('title') or ''
    type_val = request.form.get('type') or '笔记'
    task_id = import_tasks.create_task(user['id'], filename, title=title,
                                       mode=mode)

    def _run():
        import_tasks.update_task(task_id, status='running',
                                 stage='parsing', progress=10)
        try:
            result, error, _status = import_bytes_to_doc(
                user, raw, filename, title=title, type_val=type_val,
                folder_id=folder_id, visibility='private', mode=mode,
                on_stage=lambda stage, progress: import_tasks.update_task(
                    task_id, stage=stage, progress=progress))
        except Exception as e:
            print('[import-async] 任务 %s 异常：%s' % (task_id, e),
                  flush=True)
            import_tasks.fail_task(task_id, user['id'],
                                   '导入失败，请重试', title=title or filename)
            return
        if error:
            import_tasks.fail_task(
                task_id, user['id'],
                error.get('error') or '导入失败，请重试',
                title=title or filename)
        else:
            import_tasks.finish_task(task_id, user['id'], result)

    threading.Thread(target=_run, daemon=True,
                     name='import-task-%d' % task_id).start()
    return jsonify({'task_id': task_id, 'status': 'pending',
                    'stage': 'queued', 'progress': 0}), 202


@bp.route('/api/import/tasks', methods=['GET'])
@require_login
def import_tasks_list(user=None):
    """我的导入任务（最近 50 条）：任务中心切走回来/换设备对账。"""
    import import_tasks
    return jsonify({'tasks': import_tasks.list_tasks(user['id'])})


@bp.route('/api/import/tasks/<int:task_id>', methods=['GET'])
@require_login
def import_task_get(task_id, user=None):
    import import_tasks
    task = import_tasks.get_task(task_id, user['id'])
    if not task:
        return jsonify({'error': '任务不存在'}), 404
    return jsonify(task)


@bp.route('/api/import/classify', methods=['POST'])
@require_login
def import_classify(user=None):
    """导入前预检：判这份 PDF 是手写/扫描/普通文档，给选择页
    默认项与人话依据。不建笔记、不落盘（临时文件判完即删）。"""
    file = request.files.get('file')
    if not file or not (file.filename or '').strip():
        return jsonify({'error': '请先选择文件'}), 400
    name = file.filename.strip()
    ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
    if ext != 'pdf':
        return jsonify({'kind': 'document', 'pages': 0,
                        'default_mode': 'text',
                        'reason': '这份文件导成文字笔记可以编辑和搜索'})
    file.stream.seek(0)
    raw = file.stream.read()
    if not raw:
        return jsonify({'error': '文件为空'}), 400
    if len(raw) > MAX_IMPORT_SIZE:
        return jsonify({'error': '文件不能超过 20MB'}), 400
    if not raw.startswith(b'%PDF'):
        return jsonify({'error': '文件损坏或不是真正的 PDF 文件'}), 400
    fd, path = tempfile.mkstemp(suffix='.pdf')
    try:
        with os.fdopen(fd, 'wb') as fh:
            fh.write(raw)
        import ink_import
        info = ink_import.classify_pdf(path)
    except Exception as e:
        print('[import] 预检识别失败：', e, flush=True)
        return jsonify({'error': '这个文件读不出来，可能已损坏，换一个试试'}), 400
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return jsonify(info)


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
    task_id = None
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
        # 整包/批量/合集也建导入任务（2026-12-31）：任务中心对账
        # 能看到整包结果与总字数，不只单文件有记录。建任务失败
        # 不挡导入本身。
        try:
            import import_tasks as _it
            task_id = _it.create_task(
                user['id'], pack_name or '整包导入',
                title=(request.form.get('series_title') or '').strip()
                or pack_name or '整包导入', mode='auto')
            _it.update_task(task_id, status='running', stage='parsing',
                            progress=10)
        except Exception as e:
            print('[import-archive] 建任务失败：', e, flush=True)
            task_id = None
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
                                'kind': result.get('kind', 'text'),
                                'chars': result.get('chars', 0),
                                'truncated': result.get('truncated', False),
                                'extract': result.get('extract')})

        results.sort(key=lambda r: _natural_key(r['name']))
        ok_docs = [r for r in results if r['status'] == 'ok' and r.get('doc_id')]
        series_id = None
        if destination == 'series' and doc_ids:
            title = (request.form.get('series_title') or '').strip()[:120] \
                or re.sub(r'\.zip$', '', pack_name, flags=re.I)[:120] or '导入的合集'
            # 重试带原合集 id：补进原合集（追加到末尾、已在合集里的跳过），
            # 不新建第二本同名合集让原合集永远缺章
            want_series = None
            if request.form.get('series_id'):
                try:
                    want_series = int(request.form['series_id'])
                except (TypeError, ValueError):
                    want_series = None
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    if want_series:
                        cur.execute(
                            "SELECT id FROM note_series WHERE id=%s AND user_id=%s",
                            (want_series, user['id']))
                        if cur.fetchone():
                            series_id = want_series
                    if series_id is None:
                        cur.execute(
                            "INSERT INTO note_series (user_id, title, description) "
                            "VALUES (%s, %s, %s)",
                            (user['id'], title, '整包导入的合集（私密，章节公开后才上广场）'))
                        series_id = cur.lastrowid
                    cur.execute(
                        "SELECT COALESCE(MAX(sort_order), -1) AS m FROM note_series_items "
                        "WHERE series_id=%s", (series_id,))
                    base = int(cur.fetchone()['m']) + 1
                    cur.execute(
                        "SELECT doc_id FROM note_series_items WHERE series_id=%s",
                        (series_id,))
                    in_series = {r['doc_id'] for r in cur.fetchall()}
                    for did in doc_ids:
                        if did in in_series:
                            continue
                        cur.execute(
                            "INSERT INTO note_series_items (series_id, doc_id, sort_order) "
                            "VALUES (%s, %s, %s)", (series_id, did, base))
                        base += 1
                conn.commit()
            finally:
                conn.close()
        total_chars = sum(r.get('chars') or 0 for r in ok_docs)
        any_truncated = any(r.get('truncated') for r in ok_docs)
        fail_count = len([r for r in results if r['status'] == 'failed'])
        skip_count = len([r for r in results if r['status'] == 'skipped'])
        if not ok_docs:
            if task_id:
                try:
                    import import_tasks as _it
                    _it.fail_task(task_id, user['id'],
                                  '这一包没有一篇导入成功',
                                  title=pack_name or '整包导入')
                except Exception:
                    pass
            return jsonify({
                'error': '这一包没有一篇导入成功，看下面每篇的原因',
                'results': results, 'ok_count': 0,
                'fail_count': fail_count,
                'skip_count': skip_count,
                'chars': 0, 'truncated': False, 'task_id': task_id,
            }), 400
        pack_title = ((request.form.get('series_title') or '').strip()
                      if destination == 'series' else '') \
            or re.sub(r'\.zip$', '', pack_name, flags=re.I) or '整包导入'
        if task_id:
            try:
                import import_tasks as _it
                _it.finish_task(task_id, user['id'], {
                    'id': series_id or (doc_ids[0] if doc_ids else None),
                    'title': pack_title, 'kind': 'archive',
                    'chars': total_chars, 'truncated': any_truncated,
                    'ok_count': len(ok_docs), 'fail_count': fail_count,
                    'skip_count': skip_count, 'series_id': series_id,
                    'destination': destination})
            except Exception as e:
                print('[import-archive] 任务收尾失败：', e, flush=True)
        return jsonify({
            'results': results,
            'ok_count': len(ok_docs),
            'fail_count': fail_count,
            'skip_count': skip_count,
            'chars': total_chars,
            'truncated': any_truncated,
            'task_id': task_id,
            'series_id': series_id,
            'destination': destination,
        })
    except Exception as e:
        print('[ERROR]', e)
        if task_id:
            try:
                import import_tasks as _it
                _it.fail_task(task_id, user['id'], '导入失败，请稍后再试',
                              title='整包导入')
            except Exception:
                pass
        return jsonify({'error': '导入失败，请稍后再试'}), 500


# ── 导入后转换（2026-12-30 定案：导入时不逼选，导入后在条目
# 上想转再转）──────────────────────────────────────────────

def _owned_doc(doc_id, user_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for table in ('docs', 'resources'):
                try:
                    cur.execute(
                        "SELECT id, user_id, type, title, content, "
                        "extracted_md, attachment, folder_id FROM %s "
                        "WHERE id=%%s" % table, (doc_id,))
                    row = cur.fetchone()
                except Exception:
                    row = None
                if row:
                    return row
    finally:
        conn.close()
    return None


def _convert_async(user, doc, kind, work):
    """转换建任务记录后台跑：进度进任务中心、完成发通知，
    客户端轮询 /api/import/tasks/<id>。"""
    import import_tasks
    import threading
    title = doc.get('title') or '导入的笔记'
    task_id = import_tasks.create_task(
        user['id'], title, title=title,
        mode='handwriting' if kind == 'handwriting' else 'text')
    import_tasks.update_task(task_id, status='running', stage='parsing',
                             progress=10)

    def run():
        try:
            result, error = work(
                lambda stage, progress: import_tasks.update_task(
                    task_id, stage=stage, progress=progress))
            if error:
                import_tasks.fail_task(task_id, user['id'], error,
                                       title=title)
            else:
                import_tasks.finish_task(
                    task_id, user['id'],
                    dict(result, kind=kind))
        except Exception as e:
            print('[import-convert] 转换失败：', e, flush=True)
            import_tasks.fail_task(task_id, user['id'],
                                   '转换失败，请重试', title=title)

    threading.Thread(target=run, daemon=True).start()
    return jsonify({'task_id': task_id, 'status': 'pending',
                    'progress': 0, 'stage': 'queued'}), 202


@bp.route('/api/import/<int:doc_id>/convert-to-handwriting',
          methods=['POST'])
@require_login
def convert_to_handwriting(doc_id, user=None):
    """已导入条目转为手写笔记：原附件 PDF/图片走转手写管线
    新建一篇（原条目不动）。Word 等无笔迹文件明说转不了。"""
    doc = _owned_doc(doc_id, user['id'])
    if not doc:
        return jsonify({'error': '笔记不存在'}), 404
    if doc['user_id'] != user['id']:
        return jsonify({'error': '只能改自己的笔记'}), 403
    att = (doc.get('attachment') or '').strip()
    ext = att.rsplit('.', 1)[-1].lower() if '.' in att else ''
    if ext not in ('pdf', 'jpg', 'jpeg', 'png', 'webp', 'heic', 'heif'):
        return jsonify({'error': '这份文件没有手写笔迹，转不了手写笔记；'
                                 'Word 等文档转文字笔记即可'}), 400
    path = os.path.join(UPLOAD_FOLDER, att)
    if not att.startswith('imports/') or not os.path.isfile(path):
        return jsonify({'error': '原文件找不到了'}), 404
    raw = open(path, 'rb').read()
    name = os.path.basename(att)
    # 附件名是随机名，标题沿用原条目
    if '.' in name:
        name = (doc.get('title') or '手写笔记') + '.' + ext

    def work(on_stage):
        from routes.ink_import_routes import create_ink_import_doc
        data, error = create_ink_import_doc(
            user, raw, name, title=doc.get('title') or '',
            folder_id=doc.get('folder_id'), on_stage=on_stage)
        if error:
            body, _status = error
            payload = body.get_json() if hasattr(body, 'get_json') else {}
            msg = ((payload.get('error') or {}).get('message')
                   if isinstance(payload, dict) else None)
            return None, msg or '转换失败，请重试'
        return data, None

    return _convert_async(user, doc, 'handwriting', work)


@bp.route('/api/import/<int:doc_id>/convert-to-text', methods=['POST'])
@require_login
def convert_to_text(doc_id, user=None):
    """已导入手写条目转为文字笔记：识别文字（搜索层）成正文
    新建一篇（原手写条目不动）；没识别出字明说。"""
    doc = _owned_doc(doc_id, user['id'])
    if not doc:
        return jsonify({'error': '笔记不存在'}), 404
    if doc['user_id'] != user['id']:
        return jsonify({'error': '只能改自己的笔记'}), 403

    def work(on_stage):
        on_stage('extracting', 40)
        md = (doc.get('extracted_md') or '').strip()
        if not md:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT text FROM paper_ocr WHERE doc_id=%s "
                        "ORDER BY page", (doc_id,))
                    md = '\n\n'.join(
                        (r.get('text') or '').strip()
                        for r in cur.fetchall()
                        if (r.get('text') or '').strip())
            finally:
                conn.close()
        if not md:
            return None, '这篇还没识别出文字，转不了文字笔记'
        from formula_text import normalize_formula_delimiters
        md = normalize_formula_delimiters(md)
        title_val = (doc.get('title') or '导入的笔记')[:255]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                base_slug = make_slug(title_val)
                slug_val = (ensure_unique_slug(conn, base_slug,
                                               table='resources')
                            if use_resources_write()
                            else ensure_unique_slug(conn, base_slug))
                pid_val = gen_public_id()
                content_val = ('> 由手写笔记《%s》转成文字 · %s\n\n%s'
                               % (title_val,
                                  datetime.now().strftime('%Y-%m-%d'),
                                  md))
                if use_resources_write():
                    _now = datetime.now()
                    new_id = insert_resource(
                        cur, user_id=user['id'], type='笔记',
                        title=title_val, slug=slug_val,
                        public_id=pid_val, content=content_val,
                        extracted_md=md, visibility='private',
                        audit_status='', format='md',
                        attachment=doc.get('attachment'),
                        folder_id=doc.get('folder_id'),
                        created_at=_now, updated_at=_now)
                else:
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, extracted_md, user_id, visibility, "
                        "audit_status, format, attachment, folder_id, "
                        "created_at, updated_at) VALUES (%s, %s, %s, %s, "
                        "%s, %s, %s, 'private', '', 'md', %s, %s, %s, %s)",
                        ('笔记', title_val, slug_val, pid_val, content_val,
                         md, user['id'], doc.get('attachment'),
                         doc.get('folder_id'), datetime.now(),
                         datetime.now()))
                    new_id = cur.lastrowid
                    sync_doc(cur, new_id)
            conn.commit()
        finally:
            conn.close()
        on_stage('done', 100)
        return {'id': new_id, 'title': title_val, 'chars': len(md),
                'truncated': False}, None

    return _convert_async(user, doc, 'text', work)
