# -*- coding: utf-8 -*-
"""导出打印三模式的手写侧（00 §5.7）：笔画解码 + SVG 渲染 + 分栏组装。

三模式：article（仅文章，旧行为）/ split（文章+手写分栏，A4 横向
康奈尔式）/ ink（仅手写，错题本）。本模块只管手写侧：
- 数据来源 ink_strokes（ZYIK v1/v2 二进制，格式见 Flutter
  lib/editor/ink_binary.dart）+ note_annotations 的书签/便签文字。
- 只带作者与导出者本人的墨迹/书签，第三人的阅读草稿不进文件；
  hide_annotations 生效时（与 /api/inks 同口径）作者的对非作者隐藏。
- 笔画渲染成 SVG 矢量图（白底纸面），pandoc 嵌入 docx，soffice 转 PDF。
"""
import html as _html
import re
import struct

from db import get_conn
from privacy import annotations_public

EXPORT_MODES = ('article', 'split', 'ink')

# 正文里的手写锚点行：分栏模式下手写去右栏，锚点原文不许漏进左栏。
_INK_ANCHOR_RE = re.compile(r'^\s*:::ink\s+\S+\s*$', re.M)


def strip_ink_anchors(content):
    return _INK_ANCHOR_RE.sub('', content or '')


def decode_zyik(blob):
    """ZYIK v1/v2 本体 → 笔画列表 [{tool, argb, width, page, points}]。
    坏数据/未知版本返回空列表，不抛错挡导出。"""
    try:
        if not blob or len(blob) < 9 or blob[:4] != b'ZYIK':
            return []
        version = blob[4]
        (count,) = struct.unpack_from('<I', blob, 5)
        o = 9
        strokes = []
        for _ in range(count):
            if version == 2:
                tool = blob[o]
                o += 1
                (argb,) = struct.unpack_from('<I', blob, o)
                o += 4
                (width,) = struct.unpack_from('<f', blob, o)
                o += 4
                (page,) = struct.unpack_from('<I', blob, o)
                o += 4
                (n,) = struct.unpack_from('<I', blob, o)
                o += 4
                x0, y0, w, h = struct.unpack_from('<ffff', blob, o)
                o += 16
                points = []
                for _i in range(n):
                    nx, ny, _p, _t, _ms = struct.unpack_from('<ffffI', blob, o)
                    o += 20
                    points.append((x0 + nx * w, y0 + ny * h))
            elif version == 1:
                # v1：每点 f32 绝对坐标 x/y/pressure（12 字节），无包围盒。
                tool = blob[o]
                o += 1
                (argb,) = struct.unpack_from('<I', blob, o)
                o += 4
                (width,) = struct.unpack_from('<f', blob, o)
                o += 4
                (page,) = struct.unpack_from('<I', blob, o)
                o += 4
                (n,) = struct.unpack_from('<I', blob, o)
                o += 4
                points = []
                for _i in range(n):
                    x, y, _p = struct.unpack_from('<fff', blob, o)
                    o += 12
                    points.append((x, y))
            else:
                return []
            if points and tool != 2:  # 橡皮不落笔画，混进来也不画
                strokes.append({'tool': tool, 'argb': argb, 'width': width,
                                'page': page, 'points': points})
        return strokes
    except (struct.error, IndexError):
        return []


def _stroke_svg(stroke, y_offset):
    argb = stroke['argb']
    alpha = ((argb >> 24) & 0xFF) / 255.0
    if stroke['tool'] == 1:  # 荧光笔
        alpha *= 0.35
    color = '#%06x' % (argb & 0xFFFFFF)
    width = max(0.5, float(stroke['width'] or 2.0))
    pts = stroke['points']
    opacity = ' stroke-opacity="%.3f"' % alpha if alpha < 0.999 else ''
    if len(pts) == 1:
        return ('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="%s"%s/>'
                % (pts[0][0], pts[0][1] + y_offset, width / 2, color,
                   opacity.replace('stroke-opacity', 'fill-opacity')))
    points = ' '.join('%.1f,%.1f' % (x, y + y_offset) for x, y in pts)
    return ('<polyline points="%s" fill="none" stroke="%s" '
            'stroke-width="%.1f" stroke-linecap="round" '
            'stroke-linejoin="round"%s/>'
            % (points, color, width, opacity))


def ink_row_to_svg(row, display_width):
    """一条 ink_strokes 行 → (svg 文本, 显示高) 或 (None, 0)（无笔画）。
    多页按 page 纵向叠放；画布尺寸缺失时按笔画包围盒。"""
    strokes = decode_zyik(row.get('strokes'))
    if not strokes:
        return None, 0
    xs = [x for s in strokes for x, _y in s['points']]
    ys = [y for s in strokes for _x, y in s['points']]
    canvas_w = row.get('canvas_w') or 0
    canvas_h = row.get('canvas_h') or 0
    if canvas_w > 0 and canvas_h > 0:
        vx, vy, vw, vh = 0.0, 0.0, float(canvas_w), float(canvas_h)
    else:
        pad = 12.0
        vx, vy = min(xs) - pad, min(ys) - pad
        vw = max(xs) - min(xs) + pad * 2
        vh = max(ys) - min(ys) + pad * 2
    pages = sorted({s['page'] for s in strokes})
    page_gap = 24.0
    total_h = vh * len(pages) + page_gap * (len(pages) - 1)
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'viewBox="%.1f %.1f %.1f %.1f" width="%d" height="%d">'
        % (vx, vy, vw, total_h, display_width,
           max(1, round(display_width * total_h / vw))),
        '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#ffffff"/>'
        % (vx, vy, vw, total_h),
    ]
    for idx, page in enumerate(pages):
        offset = idx * (vh + page_gap)
        for s in strokes:
            if s['page'] == page:
                parts.append(_stroke_svg(s, offset))
    parts.append('</svg>')
    return '\n'.join(parts), max(1, round(display_width * total_h / vw))


def fetch_export_ink(doc_id, author_id, user):
    """取可进导出文件的手写侧：(ink 行列表, 书签文字列表)。
    只含作者与导出者本人的；hide_annotations 生效时去掉作者的。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT visibility, hide_annotations FROM docs WHERE id=%s",
                (doc_id,))
            doc = cur.fetchone() or {}
            hide = False
            if (doc.get('visibility') == 'public'
                    and user['id'] != author_id
                    and user.get('role') != 'admin'):
                if doc.get('hide_annotations') or not annotations_public(
                        cur, author_id):
                    hide = True
            owners = [user['id']] if hide else list({author_id, user['id']})
            marks = ','.join(['%s'] * len(owners))
            cur.execute(
                "SELECT id, kind, block_id, owner_user_id, strokes,"
                " canvas_w, canvas_h FROM ink_strokes"
                " WHERE resource_id=%s AND owner_user_id IN (" + marks + ")"
                " ORDER BY id ASC",
                tuple([doc_id] + owners))
            ink_rows = cur.fetchall()
            cur.execute(
                "SELECT note_text FROM note_annotations"
                " WHERE doc_id=%s AND kind IN ('bookmark', 'note')"
                " AND note_text IS NOT NULL AND note_text <> ''"
                " AND user_id IN (" + marks + ") ORDER BY id ASC",
                tuple([doc_id] + owners))
            bookmarks = [r['note_text'] for r in cur.fetchall()]
    finally:
        conn.close()
    return ink_rows, bookmarks


def ink_side_html(ink_rows, bookmarks, display_width, asset_prefix='ink'):
    """手写侧 HTML 片段 + {文件名: svg 字节}。无内容返回 ('', {})。"""
    assets = {}
    parts = []
    for i, row in enumerate(ink_rows):
        svg, _h = ink_row_to_svg(row, display_width)
        if svg is None:
            continue
        name = '%s-%d.svg' % (asset_prefix, i)
        assets[name] = svg.encode('utf-8')
        parts.append('<p><img src="%s" width="%d"/></p>' % (name, display_width))
    if bookmarks:
        parts.append('<h3>书签</h3>')
        for text in bookmarks:
            parts.append('<p>%s</p>' % _html.escape(text).replace('\n', '<br/>'))
    return '\n'.join(parts), assets


def split_html(title, article_html, ink_html):
    """康奈尔式分栏：左文章右手写，表格两栏（pandoc 转 docx 表格）。"""
    return (
        '<h1>%s</h1>\n'
        '<table><tr>'
        '<td valign="top" width="50%%">%s</td>'
        '<td valign="top" width="50%%">%s</td>'
        '</tr></table>'
        % (_html.escape(title or '未命名笔记'), article_html, ink_html))


def ink_only_html(title, ink_html):
    return '<h1>%s</h1>\n%s' % (_html.escape(title or '未命名笔记'), ink_html)
