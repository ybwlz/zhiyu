# -*- coding: utf-8 -*-
"""转手写导入的纯逻辑（2026-12-29）：外部手写 PDF/图片进知屿手写笔记。

真文件实测（享做笔记导出《雅可比换元》1 页 1524x4584.5pt）：不是图片
切片——4922 条矢量中心线笔画（m/l/c + RG 颜色 + w 线宽）+ 77 个填充
路径 + 2 张内嵌图。所以分两层：
- 底图层（锁定）：原页渲染瓦片（paper_routes tile 端点），橡皮/套索
  碰不到，续写笔画在独立的 paper:<doc>:<page> 层；
- 矢量层（可解锁）：中心线笔画原样提取成真笔画存 ink_strokes
  （block_id=ink-import-base:<doc>:<page>，0-1 归一化坐标与纸墨迹
  同口径）。用户点「原笔画转可编辑」后并入续写层、底图换成残底
  （只剩背景/填充/内嵌图，见 build_residual_pdf），擦除/移动粒度
  是真笔画级。边界：填充路径（77 个，多为点/粗笔头轮廓）与内嵌图
  不是中心线，解锁后仍留在残底里不可擦——不假装全矢量化。
图片导入没有矢量笔画，只有底图层（mode=image）。
"""
import struct

MAX_VECTOR_STROKES = 30000      # 单份导入矢量笔画上限（享做长页约 5k）
MAX_VECTOR_POINTS = 600000      # 采样点上限，防病态 PDF 撑爆存储
MIN_POINT_DIST_PT = 0.7         # 点距下限（pt）：原文件点很密，抽稀保形


def _pymupdf():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        import fitz
        return fitz


# ── ZYIK v2 编解码（与 Flutter lib/editor/ink_binary.dart 同格式）──

def encode_zyik(strokes):
    """strokes: [{tool,color(argb int),width,page,points:[(x,y,p)]}] -> bytes。"""
    out = bytearray(b'ZYIK')
    out.append(2)
    out += struct.pack('<I', len(strokes))
    for s in strokes:
        pts = s['points']
        out.append(int(s.get('tool', 0)) & 0xFF)
        out += struct.pack('<I', int(s.get('color', 0xFF000000)) & 0xFFFFFFFF)
        out += struct.pack('<f', float(s.get('width', 2.0)))
        out += struct.pack('<I', int(s.get('page', 0)))
        out += struct.pack('<I', len(pts))
        if pts:
            x0 = min(p[0] for p in pts); x1 = max(p[0] for p in pts)
            y0 = min(p[1] for p in pts); y1 = max(p[1] for p in pts)
        else:
            x0 = y0 = x1 = y1 = 0.0
        w, h = x1 - x0, y1 - y0
        out += struct.pack('<ffff', x0, y0, w, h)
        for x, y, p in pts:
            out += struct.pack(
                '<fff fI'.replace(' ', ''),
                0.0 if w == 0 else (x - x0) / w,
                0.0 if h == 0 else (y - y0) / h,
                float(p), 0.0, 0)
    return bytes(out)


def decode_zyik(blob):
    """ZYIK v1/v2 -> strokes（同 encode 形状）；坏数据抛 ValueError。"""
    if isinstance(blob, str):
        blob = blob.encode('latin-1')
    if not blob or len(blob) < 9 or blob[:4] != b'ZYIK':
        raise ValueError('笔画二进制 magic 不对')
    version = blob[4]
    if version not in (1, 2):
        raise ValueError('笔画二进制版本不支持')
    o = 5
    (count,) = struct.unpack_from('<I', blob, o)
    o += 4
    strokes = []
    for _ in range(count):
        head = 17 if version == 1 else 33
        if o + head > len(blob):
            raise ValueError('笔画二进制截断')
        tool = blob[o]; o += 1
        (color,) = struct.unpack_from('<I', blob, o); o += 4
        (width,) = struct.unpack_from('<f', blob, o); o += 4
        (page,) = struct.unpack_from('<I', blob, o); o += 4
        (npts,) = struct.unpack_from('<I', blob, o); o += 4
        if version == 2:
            x0, y0, w, h = struct.unpack_from('<ffff', blob, o); o += 16
        step = 12 if version == 1 else 20
        if o + npts * step > len(blob):
            raise ValueError('笔画二进制截断')
        points = []
        for _i in range(npts):
            if version == 1:
                x, y, p = struct.unpack_from('<fff', blob, o)
            else:
                nx, ny, p = struct.unpack_from('<fff', blob, o)
                x, y = x0 + nx * w, y0 + ny * h
            o += step
            points.append((x, y, p))
        strokes.append({'tool': tool, 'color': color, 'width': width,
                        'page': page, 'points': points})
    return strokes


# ── 矢量笔画提取 ──

def _flatten_items(items):
    """drawing items -> 点列（pt 坐标）。贝塞尔按控制多边形长细分，
    折线直连；re（矩形填充）不是中心线，返回 None。"""
    pts = []

    def add(x, y):
        if pts:
            dx, dy = x - pts[-1][0], y - pts[-1][1]
            if dx * dx + dy * dy < MIN_POINT_DIST_PT ** 2:
                return
        pts.append((x, y))

    for item in items:
        op = item[0]
        if op == 'l':
            p1, p2 = item[1], item[2]
            if not pts:
                add(p1.x, p1.y)
            add(p2.x, p2.y)
        elif op == 'c':
            p1, p2, p3, p4 = item[1], item[2], item[3], item[4]
            if not pts:
                add(p1.x, p1.y)
            approx = (abs(p2.x - p1.x) + abs(p2.y - p1.y)
                      + abs(p3.x - p2.x) + abs(p3.y - p2.y)
                      + abs(p4.x - p3.x) + abs(p4.y - p3.y))
            steps = max(3, min(16, int(approx / 6) + 1))
            for k in range(1, steps + 1):
                t = k / steps
                mt = 1 - t
                x = (mt ** 3 * p1.x + 3 * mt * mt * t * p2.x
                     + 3 * mt * t * t * p3.x + t ** 3 * p4.x)
                y = (mt ** 3 * p1.y + 3 * mt * mt * t * p2.y
                     + 3 * mt * t * t * p3.y + t ** 3 * p4.y)
                add(x, y)
        elif op == 're':
            return None
        # 'qu' 等其它算子忽略（手写导出用不到）
    return pts


def _argb(rgb, alpha=1.0):
    r, g, b = (max(0, min(255, round(c * 255))) for c in rgb[:3])
    a = max(0, min(255, round(alpha * 255)))
    return (a << 24) | (r << 16) | (g << 8) | b


def extract_vector_strokes(pdf_path):
    """逐页提取中心线笔画。返回 (pages, stats)：
    pages = [[stroke, ...], ...]，坐标 0-1 归一化（x/页宽 y/页高
    粗细/页宽，与纸墨迹存取口径一致）；stats 含 stroke/fill/image
    计数与 truncated 标记。读失败抛异常，调用方明说。"""
    doc = _pymupdf().open(pdf_path)
    pages = []
    stats = {'strokes': 0, 'fills': 0, 'images': 0, 'points': 0,
             'truncated': False}
    try:
        for page in doc:
            pw, ph = page.rect.width, page.rect.height
            x_off, y_off = page.rect.x0, page.rect.y0
            stats['images'] += len(page.get_images(full=True) or [])
            page_strokes = []
            if pw > 0 and ph > 0:
                for d in page.get_drawings():
                    if d.get('type') not in ('s', 'fs') or not d.get('color'):
                        if d.get('fill'):
                            stats['fills'] += 1
                        continue
                    if stats['strokes'] >= MAX_VECTOR_STROKES or \
                            stats['points'] >= MAX_VECTOR_POINTS:
                        stats['truncated'] = True
                        break
                    pts = _flatten_items(d.get('items') or [])
                    if not pts or len(pts) < 1:
                        continue
                    alpha = d.get('stroke_opacity')
                    if alpha is None:
                        alpha = 1.0
                    width_pt = d.get('width') or 1.0
                    page_strokes.append({
                        'tool': 0,
                        'color': _argb(d['color'], alpha),
                        'width': width_pt / pw,
                        'page': 0,
                        'points': [((x - x_off) / pw, (y - y_off) / ph, 1.0)
                                   for x, y in pts],
                    })
                    stats['strokes'] += 1
                    stats['points'] += len(pts)
            pages.append(page_strokes)
    finally:
        doc.close()
    return pages, stats


def build_residual_pdf(pdf_path):
    """残底 PDF：同页尺寸，只留背景填充/填充路径/内嵌图，去掉全部
    中心线笔画（解锁后原笔画改由可编辑层画，擦掉不露底）。返回 bytes。"""
    fitz = _pymupdf()
    src = fitz.open(pdf_path)
    out = fitz.open()
    try:
        for page in src:
            pw, ph = page.rect.width, page.rect.height
            new = out.new_page(width=pw, height=ph)
            shape = new.new_shape()
            # 背景：最大的整页填充色，没有就暖纸白
            bg = (0.988, 0.976, 0.949)
            for d in page.get_drawings():
                r = d.get('rect')
                if d.get('fill') and r and r.width >= pw * 0.95 \
                        and r.height >= ph * 0.95:
                    bg = d['fill'][:3]
                    break
            shape.draw_rect(fitz.Rect(0, 0, pw, ph))
            shape.finish(color=None, fill=bg, closePath=True)
            for d in page.get_drawings():
                if d.get('type') in ('s', 'fs') and d.get('color'):
                    continue  # 中心线笔画：解锁后走可编辑层
                if not d.get('fill'):
                    continue
                r = d.get('rect')
                if r and r.width >= pw * 0.95 and r.height >= ph * 0.95:
                    continue  # 整页背景已画
                pts = _flatten_items(d.get('items') or [])
                if pts is None:
                    # 矩形填充
                    for item in d.get('items') or []:
                        if item[0] == 're':
                            rect = item[1]
                            shape.draw_rect(fitz.Rect(
                                rect.x0 - page.rect.x0,
                                rect.y0 - page.rect.y0,
                                rect.x1 - page.rect.x0,
                                rect.y1 - page.rect.y0))
                            shape.finish(color=None,
                                         fill=d['fill'][:3],
                                         closePath=True)
                    continue
                if len(pts) >= 2:
                    shape.draw_polyline(
                        [fitz.Point(x - page.rect.x0, y - page.rect.y0)
                         for x, y in pts])
                    shape.finish(color=None, fill=d['fill'][:3],
                                 closePath=True)
            shape.commit()
            for info in page.get_images(full=True) or []:
                xref = info[0]
                try:
                    img = src.extract_image(xref)
                    raw = (img or {}).get('image')
                    if not raw:
                        continue
                    for rect in page.get_image_rects(xref):
                        new.insert_image(
                            fitz.Rect(rect.x0 - page.rect.x0,
                                      rect.y0 - page.rect.y0,
                                      rect.x1 - page.rect.x0,
                                      rect.y1 - page.rect.y0),
                            stream=raw)
                except Exception:
                    continue
        return out.tobytes()
    finally:
        out.close()
        src.close()


# ── 手写 PDF 识别（2026-12-30 导入分流）────────────────────────
# 普通导入入口此前不识别手写 PDF：享做导出被抽正文路线 OCR 成
# 文字笔记，笔迹排版全没。识别只认确凿特征自动分流，含糊的
# （扫描图）交给导入前选择页默认文字、不自动改道，免得把印刷
# 扫描件（《时政十页纸》）误导成手写。
HANDWRITING_MIN_STROKES_PER_PAGE = 80    # 中心线笔画密度下限
HANDWRITING_MAX_TEXT_PER_PAGE = 80       # 文字层字符上限（页码/水印量级）


def classify_pdf(pdf_path):
    """判一份 PDF 是手写/扫描/普通文档。返回 dict：
    kind: handwriting（矢量笔画确凿）/ scan（无文字层、整页图，
    手写照片与印刷扫描分不开）/ document（有文字层）；
    pages/text_chars/stroke_paths/fill_paths/images/page_sizes；
    default_mode: handwriting/text（导入前选择页的默认项）；
    reason: 给用户看的人话依据。读失败抛异常，调用方明说。"""
    doc = _pymupdf().open(pdf_path)
    try:
        pages = len(doc)
        text_chars = 0
        stroke_paths = 0
        fill_paths = 0
        images = 0
        image_cover_pages = 0
        page_sizes = []
        for page in doc:
            pw, ph = page.rect.width, page.rect.height
            page_sizes.append([round(pw, 2), round(ph, 2)])
            text_chars += len(''.join((page.get_text() or '').split()))
            for d in page.get_drawings():
                if d.get('type') in ('s', 'fs') and d.get('color'):
                    stroke_paths += 1
                elif d.get('fill'):
                    fill_paths += 1
            imgs = page.get_images(full=True) or []
            images += len(imgs)
            # 整页图（扫描件形态）：最大内嵌图覆盖页面六成以上
            if pw > 0 and ph > 0:
                for info in imgs:
                    try:
                        rects = page.get_image_rects(info[0])
                    except Exception:
                        rects = []
                    if any(r.width * r.height >= pw * ph * 0.6
                           for r in rects):
                        image_cover_pages += 1
                        break
    finally:
        doc.close()
    per_page_strokes = stroke_paths / pages if pages else 0
    per_page_text = text_chars / pages if pages else 0
    if pages and per_page_strokes >= HANDWRITING_MIN_STROKES_PER_PAGE \
            and per_page_text <= HANDWRITING_MAX_TEXT_PER_PAGE:
        kind = 'handwriting'
        reason = '这份 PDF 里是手写笔画（没有文字层），导成手写笔记能保留笔迹和排版'
    elif pages and per_page_text < 10 and image_cover_pages >= pages * 0.5:
        kind = 'scan'
        reason = '这份 PDF 没有文字层、是整页图片（扫描件或手写照片）'
    elif pages and per_page_text < 10 and stroke_paths >= 20:
        kind = 'handwriting'
        reason = '这份 PDF 里是手写笔画（没有文字层），导成手写笔记能保留笔迹和排版'
    else:
        kind = 'document'
        reason = '这份 PDF 有文字层，导成文字笔记可以编辑和搜索'
    return {
        'kind': kind,
        'pages': pages,
        'text_chars': text_chars,
        'stroke_paths': stroke_paths,
        'fill_paths': fill_paths,
        'images': images,
        'page_sizes': page_sizes,
        'default_mode': 'handwriting' if kind == 'handwriting' else 'text',
        'reason': reason,
    }
