# -*- coding: utf-8 -*-
"""手写页（P2-25）：矢量墨迹页的增删改查 + 云端手写 OCR。

存储：墨迹只存矢量 JSON（归一化点列 + pressure），不存图片；OCR 文本存
每页的 transcribed_md，并同步进 docs.extracted_md 的手写区块，供 P2-24
全文检索复用（搜一个词可同时命中文字笔记与手写笔记）。
OCR 走 DeepSeek Chat Completions 视觉模型（deepseek-chat + 图片输入）；
key 未配时接口直接 503 降级，绝不造假数据。
"""
from flask import Blueprint, request, jsonify
import json
import re
import urllib.request
import urllib.error

from config import DEEPSEEK_API_KEY, DEEPSEEK_CHAT_URL, DEEPSEEK_VISION_MODEL
from db import get_conn
from auth import get_current_user, require_login
from utils import can_view_doc

bp = Blueprint('handwriting', __name__)

MAX_PAGES = 50                    # 每篇笔记最多手写页
MAX_STROKES_JSON = 2 * 1024 * 1024  # 单页墨迹 JSON 上限 2MB
MAX_POINTS_PER_STROKE = 2000
MAX_STROKES_PER_PAGE = 500
MAX_TRANSCRIBED = 20000           # 识别文本上限
MAX_IMAGE_CHARS = 8 * 1024 * 1024  # OCR 图片 dataURL 上限（约 6MB 图）

# 墨黑 / 铜棕 / 朱红（与前端 ink.js 的 INK_COLORS 保持一致）
ALLOWED_COLORS = {'#2b2620', '#9a6a35', '#b4442c'}

OCR_START = '<!-- handwriting-ocr-start -->'
OCR_END = '<!-- handwriting-ocr-end -->'


def _get_doc(cur, doc_id):
    cur.execute("SELECT id, user_id, visibility, extracted_md FROM docs WHERE id=%s", (doc_id,))
    return cur.fetchone()


def _validate_strokes(payload):
    """校验墨迹 JSON，返回 (ok, error)。点列为归一化坐标 [x, y, pressure]，x/y ∈ [0,1]。"""
    if not isinstance(payload, dict):
        return False, 'strokes 须为对象'
    strokes = payload.get('strokes')
    if not isinstance(strokes, list) or len(strokes) > MAX_STROKES_PER_PAGE:
        return False, '笔画数非法'
    for s in strokes:
        if not isinstance(s, dict):
            return False, '笔画须为对象'
        if s.get('tool', 'pen') not in ('pen',):
            return False, '未知画笔'
        color = str(s.get('color', '')).lower()
        if color not in ALLOWED_COLORS:
            return False, '笔色非法'
        try:
            w = float(s.get('width'))
        except (TypeError, ValueError):
            return False, '线宽非法'
        if not (0.5 <= w <= 20):
            return False, '线宽超出范围'
        pts = s.get('points')
        if not isinstance(pts, list) or not pts or len(pts) > MAX_POINTS_PER_STROKE:
            return False, '点列非法'
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) != 3:
                return False, '点须为 [x, y, pressure]'
            try:
                x, y, pr = float(p[0]), float(p[1]), float(p[2])
            except (TypeError, ValueError):
                return False, '点坐标非法'
            if not (0 <= x <= 1 and 0 <= y <= 1 and 0 <= pr <= 1):
                return False, '点坐标超出范围'
        if 'deleted' in s and not isinstance(s.get('deleted'), bool):
            return False, 'deleted 须为布尔值'
    return True, ''


def _page_out(row):
    try:
        strokes = json.loads(row.get('strokes') or '{}')
    except Exception:
        strokes = {'version': 1, 'w': 794, 'h': 1123, 'strokes': []}
    return {
        'page_no': row['page_no'],
        'strokes': strokes,
        'transcribed_md': row.get('transcribed_md') or '',
        'ocr_status': row.get('ocr_status') or 'none',
        'updated_at': str(row.get('updated_at') or ''),
    }


def _rebuild_extracted_md(cur, doc_id):
    """用全部手写页的识别文本重建 docs.extracted_md 里的手写区块（保留导入文本等其余内容）。"""
    cur.execute("SELECT page_no, transcribed_md FROM handwriting_pages WHERE doc_id=%s ORDER BY page_no",
                (doc_id,))
    parts = []
    for r in cur.fetchall():
        t = (r.get('transcribed_md') or '').strip()
        if t:
            parts.append('第 %d 页手写识别：\n%s' % (r['page_no'], t))
    cur.execute("SELECT extracted_md FROM docs WHERE id=%s", (doc_id,))
    row = cur.fetchone()
    old = (row.get('extracted_md') or '') if row else ''
    block = ''
    if parts:
        block = OCR_START + '\n' + '\n\n'.join(parts) + '\n' + OCR_END
    if OCR_START in old and OCR_END in old:
        new = re.sub(re.escape(OCR_START) + r'.*?' + re.escape(OCR_END), block, old,
                     count=1, flags=re.S)
    else:
        new = (old.rstrip() + '\n\n' + block) if block else old
        if not block:
            new = old
    # 无识别文本时把旧区块清掉（可能只剩空白）
    if not block and OCR_START in new:
        new = re.sub(re.escape(OCR_START) + r'.*?' + re.escape(OCR_END), '', new,
                     count=1, flags=re.S).strip()
    cur.execute("UPDATE docs SET extracted_md=%s WHERE id=%s", (new or None, doc_id))


@bp.route('/api/docs/<int:doc_id>/handwriting', methods=['GET'])
def list_pages(doc_id):
    user = get_current_user()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _get_doc(cur, doc_id)
            if not doc:
                return jsonify({'error': 'not_found'}), 404
            if not can_view_doc(user, doc):
                return jsonify({'error': 'forbidden'}), 403
            cur.execute("SELECT page_no, strokes, transcribed_md, ocr_status, updated_at "
                        "FROM handwriting_pages WHERE doc_id=%s ORDER BY page_no", (doc_id,))
            pages = [_page_out(r) for r in cur.fetchall()]
    finally:
        conn.close()
    return jsonify({'pages': pages, 'ocr_available': bool(DEEPSEEK_API_KEY)})


@bp.route('/api/docs/<int:doc_id>/handwriting', methods=['POST'])
@require_login
def create_page(doc_id, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _get_doc(cur, doc_id)
            if not doc:
                return jsonify({'error': 'not_found'}), 404
            if doc['user_id'] != user['id']:
                return jsonify({'error': 'forbidden'}), 403
            cur.execute("SELECT COUNT(*) AS c, COALESCE(MAX(page_no), 0) AS m "
                        "FROM handwriting_pages WHERE doc_id=%s", (doc_id,))
            r = cur.fetchone()
            if r['c'] >= MAX_PAGES:
                return jsonify({'error': '手写页已达上限（%d 页）' % MAX_PAGES}), 400
            page_no = r['m'] + 1
            empty = json.dumps({'version': 1, 'w': 794, 'h': 1123, 'strokes': []},
                               ensure_ascii=False, separators=(',', ':'))
            cur.execute("INSERT INTO handwriting_pages (doc_id, page_no, strokes) VALUES (%s, %s, %s)",
                        (doc_id, page_no, empty))
            conn.commit()
            cur.execute("SELECT page_no, strokes, transcribed_md, ocr_status, updated_at "
                        "FROM handwriting_pages WHERE doc_id=%s AND page_no=%s", (doc_id, page_no))
            return jsonify(_page_out(cur.fetchone())), 201
    finally:
        conn.close()


@bp.route('/api/docs/<int:doc_id>/handwriting/<int:page_no>', methods=['PUT'])
@require_login
def save_page(doc_id, page_no, user=None):
    body = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _get_doc(cur, doc_id)
            if not doc:
                return jsonify({'error': 'not_found'}), 404
            if doc['user_id'] != user['id']:
                return jsonify({'error': 'forbidden'}), 403
            cur.execute("SELECT id FROM handwriting_pages WHERE doc_id=%s AND page_no=%s",
                        (doc_id, page_no))
            if not cur.fetchone():
                return jsonify({'error': 'not_found'}), 404
            sets, params = [], []
            if 'strokes' in body:
                raw = json.dumps(body['strokes'], ensure_ascii=False, separators=(',', ':'))
                if len(raw) > MAX_STROKES_JSON:
                    return jsonify({'error': '单页墨迹过大（上限 2MB）'}), 400
                ok, err = _validate_strokes(body['strokes'])
                if not ok:
                    return jsonify({'error': err}), 400
                sets.append('strokes=%s')
                params.append(raw)
            if 'transcribed_md' in body:
                t = str(body['transcribed_md'] or '')[:MAX_TRANSCRIBED]
                sets.append('transcribed_md=%s')
                params.append(t or None)
                sets.append("ocr_status='done'")
            if not sets:
                return jsonify({'error': 'bad_request'}), 400
            params += [doc_id, page_no]
            cur.execute("UPDATE handwriting_pages SET %s WHERE doc_id=%%s AND page_no=%%s"
                        % ', '.join(sets), params)
            if 'transcribed_md' in body:
                _rebuild_extracted_md(cur, doc_id)
            conn.commit()
            cur.execute("SELECT page_no, strokes, transcribed_md, ocr_status, updated_at "
                        "FROM handwriting_pages WHERE doc_id=%s AND page_no=%s", (doc_id, page_no))
            return jsonify(_page_out(cur.fetchone()))
    finally:
        conn.close()


@bp.route('/api/docs/<int:doc_id>/handwriting/<int:page_no>', methods=['DELETE'])
@require_login
def delete_page(doc_id, page_no, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _get_doc(cur, doc_id)
            if not doc:
                return jsonify({'error': 'not_found'}), 404
            if doc['user_id'] != user['id']:
                return jsonify({'error': 'forbidden'}), 403
            cur.execute("DELETE FROM handwriting_pages WHERE doc_id=%s AND page_no=%s",
                        (doc_id, page_no))
            if cur.rowcount == 0:
                return jsonify({'error': 'not_found'}), 404
            _rebuild_extracted_md(cur, doc_id)
            conn.commit()
            return jsonify({'ok': True})
    finally:
        conn.close()


@bp.route('/api/docs/<int:doc_id>/handwriting/<int:page_no>/ocr', methods=['POST'])
@require_login
def ocr_page(doc_id, page_no, user=None):
    """手写转文字：前端把墨迹页渲染成 PNG（dataURL）发来，后端转调 DeepSeek 视觉模型识别。"""
    if not DEEPSEEK_API_KEY:
        return jsonify({'error': 'ocr_unavailable', 'message': '未配置识别服务'}), 503
    body = request.get_json(silent=True) or {}
    image = body.get('image') or ''
    if not isinstance(image, str) or not image.startswith('data:image/') or len(image) > MAX_IMAGE_CHARS:
        return jsonify({'error': '图片非法'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _get_doc(cur, doc_id)
            if not doc:
                return jsonify({'error': 'not_found'}), 404
            if doc['user_id'] != user['id']:
                return jsonify({'error': 'forbidden'}), 403
            cur.execute("SELECT id FROM handwriting_pages WHERE doc_id=%s AND page_no=%s",
                        (doc_id, page_no))
            if not cur.fetchone():
                return jsonify({'error': 'not_found'}), 404
    finally:
        conn.close()
    payload = json.dumps({
        'model': DEEPSEEK_VISION_MODEL,
        'messages': [{
            'role': 'user',
            'content': [
                {'type': 'text', 'text': '请识别这张手写笔记图片中的全部中文手写文字，按原有行列顺序输出，保持换行。只输出识别出的文字，不要加解释、不要加标题、不要用 Markdown 包裹。如果图片中没有文字，输出空字符串。'},
                {'type': 'image_url', 'image_url': {'url': image}},
            ],
        }],
        'max_tokens': 2000,
        'temperature': 0,
    }).encode('utf-8')
    req = urllib.request.Request(DEEPSEEK_CHAT_URL, data=payload, headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + DEEPSEEK_API_KEY,
    })
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        return jsonify({'error': 'ocr_failed', 'message': '识别服务返回 %s' % e.code}), 502
    except Exception:
        return jsonify({'error': 'ocr_failed', 'message': '识别服务连接失败'}), 502
    try:
        text = (data['choices'][0]['message']['content'] or '').strip()
    except (KeyError, IndexError, TypeError):
        return jsonify({'error': 'ocr_failed', 'message': '识别结果解析失败'}), 502
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE handwriting_pages SET transcribed_md=%s, ocr_status='done' "
                        "WHERE doc_id=%s AND page_no=%s", (text or None, doc_id, page_no))
            _rebuild_extracted_md(cur, doc_id)
            conn.commit()
            cur.execute("SELECT page_no, strokes, transcribed_md, ocr_status, updated_at "
                        "FROM handwriting_pages WHERE doc_id=%s AND page_no=%s", (doc_id, page_no))
            page = _page_out(cur.fetchone())
    finally:
        conn.close()
    return jsonify({'text': text, 'page': page})
