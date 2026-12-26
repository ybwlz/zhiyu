# -*- coding: utf-8 -*-
"""统一手写接口（07 §3.2 目标契约，2026-12-06 第二批）。

与旧 ink_routes.py 的分工：
- 旧接口 /api/notes/<doc_id>/inks（JSON 笔画，note_inks 表）一行未动，
  已标 DEPRECATED（只剩阅读草稿在用），删除条件见 ink_routes.py 头部；
- 本模块是新接口：笔画以二进制本体存 ink_strokes.strokes（LONGBLOB），
  按 block_id 锚定，响应一律走 §1.6 新信封 {ok, data/error} + 机器错误码。

PUT/DELETE /api/inks/<id> 路径与旧模块的同名路由重合（旧的动 note_inks），
本模块注册在旧模块之前，handler 先查 ink_strokes：命中走新逻辑，未命中
原样转调旧 handler（含其自带的旧式鉴权与响应），旧行为字节级不变。
ink_strokes 的 AUTO_INCREMENT 已在建表时抬到 1e9，两套 id 空间不重叠，
分发无歧义。
"""
from flask import Blueprint, request, jsonify, Response
import json
from datetime import datetime

from db import get_conn
from resource_read import use_resources
from auth import get_current_user
from utils import can_view_doc
from privacy import annotations_public
from routes import ink_routes as _legacy_inks
import ink_ocr

bp = Blueprint('ink_api', __name__)

MAX_STROKES_BYTES = 10 * 1024 * 1024  # 二进制笔画上限 10MB
KINDS = ('block', 'layer', 'annotation')


def _ok(data, status=200):
    return jsonify({'ok': True, 'data': data}), status


def _err(code, message, status):
    return jsonify({'ok': False, 'error': {'code': code, 'message': message}}), status


def _unix(dt):
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return int(dt.timestamp())
    return dt


def _auth_user():
    """新接口手动鉴权（不用 require_login，它的 401 是旧式 {error} 形态）。"""
    user = get_current_user()
    if not user:
        return None, _err('unauthorized', '未登录或登录已过期', 401)
    if user.get('banned'):
        return None, _err('forbidden', '账号已被封禁', 403)
    return user, None


def _fetch_doc(cur, doc_id):
    # 手写鉴权取笔记（resources 切读：纯元数据；hide_annotations 供防线 2 用）
    if use_resources():
        cur.execute("SELECT id, user_id, visibility, hide_annotations FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
    else:
        cur.execute("SELECT id, user_id, visibility, hide_annotations FROM docs WHERE id=%s AND trashed_at IS NULL", (doc_id,))
    return cur.fetchone()


def _hide_annotations_applies(cur, user, doc):
    """分歧 #9 防线 2（00 §9.3）：公开笔记 + 非作者 + 非管理员 +
    hide_annotations 开 → 墨迹层隐藏。作者本人与管理员不受影响；
    私密笔记本就仅作者/管理员可见，can_view_doc 已挡，无需再判。"""
    if doc.get('visibility') != 'public':
        return False
    if not doc.get('hide_annotations') and annotations_public(cur, doc['user_id']):
        return False
    if user['id'] == doc['user_id']:
        return False
    if user.get('role') == 'admin':
        return False
    return True


def _fetch_ink(cur, ink_id):
    cur.execute("""SELECT id, resource_id, kind, block_id, page_id, owner_user_id,
                          bbox_x, bbox_y, bbox_w, bbox_h, canvas_w, canvas_h,
                          source_version, created_at, updated_at
                   FROM ink_strokes WHERE id=%s""", (ink_id,))
    return cur.fetchone()


def _ink_data(r):
    bbox = None
    if any(r.get(k) is not None for k in ('bbox_x', 'bbox_y', 'bbox_w', 'bbox_h')):
        bbox = [r.get('bbox_x'), r.get('bbox_y'), r.get('bbox_w'), r.get('bbox_h')]
    canvas = None
    if r.get('canvas_w') is not None or r.get('canvas_h') is not None:
        canvas = [r.get('canvas_w'), r.get('canvas_h')]
    return {
        'id': r['id'],
        'resource_id': r['resource_id'],
        'block_id': r['block_id'],
        'kind': r['kind'],
        'page_id': r.get('page_id'),
        'strokes_url': '/api/inks/%d/strokes' % r['id'],
        'bbox': bbox,
        'canvas': canvas,
        'source_version': r.get('source_version'),
        'created_at': _unix(r.get('created_at')),
        'updated_at': _unix(r.get('updated_at')),
    }


def _parse_form(require_strokes):
    """解析 multipart 字段，返回 (fields, error_resp)。
    fields: resource_id/block_id/kind/page_id/bbox(4 元组或 None)/
            canvas(2 元组或 None)/source_version/strokes(bytes 或 None)"""
    form = request.form
    out = {}
    rid = form.get('resource_id')
    if rid is not None and rid != '':
        try:
            out['resource_id'] = int(rid)
        except (TypeError, ValueError):
            return None, _err('validation_error', 'resource_id 必须是整数', 400)
    block_id = (form.get('block_id') or '').strip()
    if block_id:
        out['block_id'] = block_id[:64]
    kind = (form.get('kind') or '').strip()
    if kind:
        if kind not in KINDS:
            return None, _err('validation_error', 'kind 不合法', 400)
        out['kind'] = kind
    pid = form.get('page_id')
    if pid is not None and pid != '':
        try:
            out['page_id'] = int(pid)
        except (TypeError, ValueError):
            return None, _err('validation_error', 'page_id 必须是整数', 400)
    if form.get('bbox'):
        try:
            bbox = json.loads(form['bbox'])
            if (not isinstance(bbox, list) or len(bbox) != 4
                    or any(not isinstance(v, (int, float)) for v in bbox)):
                raise ValueError()
            out['bbox'] = tuple(float(v) for v in bbox)
        except Exception:
            return None, _err('validation_error', 'bbox 必须是 [x,y,w,h] 数字数组', 400)
    if form.get('canvas'):
        try:
            canvas = json.loads(form['canvas'])
            if (not isinstance(canvas, list) or len(canvas) != 2
                    or any(not isinstance(v, (int, float)) for v in canvas)):
                raise ValueError()
            out['canvas'] = (int(canvas[0]), int(canvas[1]))
        except Exception:
            return None, _err('validation_error', 'canvas 必须是 [w,h] 数字数组', 400)
    sv = form.get('source_version')
    if sv is not None and sv != '':
        try:
            out['source_version'] = int(sv)
        except (TypeError, ValueError):
            return None, _err('validation_error', 'source_version 必须是整数', 400)
    f = request.files.get('strokes')
    if f is not None and f.filename != '':
        blob = f.read()
        if len(blob) > MAX_STROKES_BYTES:
            return None, _err('validation_error', '笔画数据过大', 400)
        out['strokes'] = blob
    elif f is not None:
        # 文件部分存在但为空文件
        blob = f.read()
        if blob:
            out['strokes'] = blob
    if require_strokes and not out.get('strokes'):
        return None, _err('validation_error', '缺少 strokes 笔画文件', 400)
    return out, None


@bp.route('/api/inks', methods=['POST'])
def inks_create():
    """新建手写数据（multipart）。只有笔记作者能写（沿用旧 inks 归属规则）。"""
    user, err = _auth_user()
    if err:
        return err
    fields, err = _parse_form(require_strokes=True)
    if err:
        return err
    if 'resource_id' not in fields:
        return _err('validation_error', '缺少 resource_id', 400)
    if 'block_id' not in fields:
        return _err('validation_error', '缺少 block_id', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _fetch_doc(cur, fields['resource_id'])
            if not doc:
                return _err('not_found', '笔记不存在', 404)
            if doc['user_id'] != user['id']:
                return _err('forbidden', '只能在自己的笔记上添加手写', 403)
            bbox = fields.get('bbox') or (None, None, None, None)
            canvas = fields.get('canvas') or (None, None)
            cur.execute("""INSERT INTO ink_strokes
                (resource_id, kind, block_id, page_id, owner_user_id, strokes,
                 bbox_x, bbox_y, bbox_w, bbox_h, canvas_w, canvas_h,
                 source_version, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW(), NOW())""",
                (fields['resource_id'], fields.get('kind', 'block'), fields['block_id'],
                 fields.get('page_id'), user['id'], fields['strokes'],
                 bbox[0], bbox[1], bbox[2], bbox[3], canvas[0], canvas[1],
                 fields.get('source_version')))
            ink_id = cur.lastrowid
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_ink(cur, ink_id)
    finally:
        conn.close()
    ink_ocr.schedule_ink_ocr(ink_id)  # 后台识别进搜索索引，不挡保存
    return _ok(_ink_data(row))


def _inks_list_by_note(user, note_id_raw):
    """按笔记列出全部墨迹（GET /api/inks?note_id=）。

    草稿切换的前置端点（2026-12-07）：阅读页「草稿」不在正文里、
    没有 :::ink 锚点，只能按笔记列；本端点返回该笔记在 ink_strokes
    里的全部行（含 block_id 带 reader-draft- 前缀的草稿），客户端
    按前缀过滤。等它部署后，草稿的建/改/删/列表从旧 JSON 接口
    （ink_routes.py）切过来，旧接口才许删（删除条件见 ink_routes.py
    头部注释）。鉴权与单查一致：需登录，owner 或笔记公开可读。
    """
    try:
        note_id = int(note_id_raw)
    except (TypeError, ValueError):
        return _err('validation_error', 'note_id 必须是整数', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _fetch_doc(cur, note_id)
            if not doc:
                return _err('not_found', '笔记不存在', 404)
            if not can_view_doc(user, doc):
                return _err('forbidden', '无权查看该笔记的手写数据', 403)
            if _hide_annotations_applies(cur, user, doc):
                # 防线 2：公开时隐藏批注（与批注 GET 返回空数组同口径）
                return _ok({'items': []})
            cur.execute("""SELECT id, resource_id, kind, block_id, page_id, owner_user_id,
                                  bbox_x, bbox_y, bbox_w, bbox_h, canvas_w, canvas_h,
                                  source_version, created_at, updated_at
                           FROM ink_strokes WHERE resource_id=%s ORDER BY id ASC""",
                        (note_id,))
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [_ink_data(r) for r in rows]})


@bp.route('/api/inks', methods=['GET'])
def inks_get_by_block():
    """两种读法（都需登录；owner 或笔记公开可读）：
    - 带 note_id：按笔记列全部墨迹，见 _inks_list_by_note；
    - 带 block_id：取最新一条手写数据（原行为）。"""
    user, err = _auth_user()
    if err:
        return err
    note_id = request.args.get('note_id')
    if note_id is not None and note_id != '':
        return _inks_list_by_note(user, note_id)
    block_id = (request.args.get('block_id') or '').strip()
    if not block_id:
        return _err('validation_error', '缺少 block_id 参数', 400)
    rid = request.args.get('resource_id')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if rid:
                try:
                    rid = int(rid)
                except (TypeError, ValueError):
                    return _err('validation_error', 'resource_id 必须是整数', 400)
                cur.execute("""SELECT * FROM ink_strokes WHERE block_id=%s AND resource_id=%s
                               ORDER BY updated_at DESC, id DESC LIMIT 1""", (block_id, rid))
            else:
                cur.execute("""SELECT * FROM ink_strokes WHERE block_id=%s
                               ORDER BY updated_at DESC, id DESC LIMIT 1""", (block_id,))
            row = cur.fetchone()
            if not row:
                return _err('not_found', '手写数据不存在', 404)
            doc = _fetch_doc(cur, row['resource_id'])
            if not doc:
                return _err('not_found', '笔记不存在', 404)
            if not can_view_doc(user, doc):
                return _err('forbidden', '无权查看该笔记的手写数据', 403)
            if _hide_annotations_applies(cur, user, doc):
                # 防线 2：公开时隐藏批注（单查按列表口径返回空 items；
                # 片 A2，见 tests/test_privacy_ink_hide.py）
                return _ok({'items': []})
    finally:
        conn.close()
    return _ok(_ink_data(row))


@bp.route('/api/inks/<int:ink_id>/strokes', methods=['GET'])
def inks_strokes_binary(ink_id):
    """取笔画二进制本体（需登录；可见性同 GET /api/inks）。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, resource_id, strokes FROM ink_strokes WHERE id=%s", (ink_id,))
            row = cur.fetchone()
            if not row:
                return _err('not_found', '手写数据不存在', 404)
            doc = _fetch_doc(cur, row['resource_id'])
            if not doc:
                return _err('not_found', '笔记不存在', 404)
            if not can_view_doc(user, doc):
                return _err('forbidden', '无权查看该笔记的手写数据', 403)
            if _hide_annotations_applies(cur, user, doc):
                # 防线 2：二进制无数组可返，与批注 GET「返回空数组」口径
                # 对齐后用 403（列表端点仍返回空 items，见片 A 方案）。
                return _err('forbidden', '无权查看该笔记的手写数据', 403)
            blob = row['strokes']
    finally:
        conn.close()
    if isinstance(blob, str):
        blob = blob.encode('utf-8')
    return Response(blob, mimetype='application/octet-stream')


def _exists_in_new_table(ink_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM ink_strokes WHERE id=%s", (ink_id,))
            return cur.fetchone() is not None
    finally:
        conn.close()


@bp.route('/api/inks/<int:ink_id>', methods=['PUT'])
def inks_put_dispatch(ink_id):
    """新旧分发：id 在 ink_strokes 走新逻辑，否则原样转调旧 handler。"""
    if not _exists_in_new_table(ink_id):
        return _legacy_inks.note_ink_update(ink_id)
    user, err = _auth_user()
    if err:
        return err
    fields, err = _parse_form(require_strokes=False)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_ink(cur, ink_id)
            if row['owner_user_id'] != user['id']:
                return _err('forbidden', '只能修改自己的手写数据', 403)
            sets, vals = [], []
            if 'strokes' in fields:
                sets.append('strokes=%s'); vals.append(fields['strokes'])
            if 'bbox' in fields:
                sets += ['bbox_x=%s', 'bbox_y=%s', 'bbox_w=%s', 'bbox_h=%s']
                vals += list(fields['bbox'])
            if 'canvas' in fields:
                sets += ['canvas_w=%s', 'canvas_h=%s']; vals += list(fields['canvas'])
            if 'source_version' in fields:
                sets.append('source_version=%s'); vals.append(fields['source_version'])
            if not sets:
                return _err('validation_error', '没有要更新的内容', 400)
            sets.append('updated_at=NOW()')
            vals.append(ink_id)
            cur.execute("UPDATE ink_strokes SET " + ', '.join(sets) + " WHERE id=%s", vals)
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_ink(cur, ink_id)
    finally:
        conn.close()
    if 'strokes' in fields:
        ink_ocr.schedule_ink_ocr(ink_id)  # 笔画变了后台重识别（哈希缓存兜底）
    return _ok(_ink_data(row))


@bp.route('/api/inks/<int:ink_id>', methods=['DELETE'])
def inks_delete_dispatch(ink_id):
    """新旧分发：id 在 ink_strokes 走新逻辑，否则原样转调旧 handler。"""
    if not _exists_in_new_table(ink_id):
        return _legacy_inks.note_ink_delete(ink_id)
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_ink(cur, ink_id)
            if row['owner_user_id'] != user['id']:
                return _err('forbidden', '只能删除自己的手写数据', 403)
            cur.execute("DELETE FROM ink_strokes WHERE id=%s", (ink_id,))
            ink_ocr.ensure_ink_ocr_table(cur)
            cur.execute("DELETE FROM ink_ocr WHERE ink_id=%s", (ink_id,))
        conn.commit()
    finally:
        conn.close()
    return _ok({'deleted': True})


def _own_ink_or_err(user, ink_id):
    """OCR 端点门禁：墨迹须存在且是自己的（识别文本只给作者，搜索也只
    匹配自己的手写，公开笔记的批注不进别人搜索）。返回 (row, err)。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_ink(cur, ink_id)
    finally:
        conn.close()
    if not row:
        return None, _err('not_found', '手写数据不存在', 404)
    if row['owner_user_id'] != user['id']:
        return None, _err('forbidden', '只能识别自己的手写数据', 403)
    return row, None


@bp.route('/api/inks/<int:ink_id>/ocr', methods=['POST'])
def inks_ocr_run(ink_id):
    """识别一块手写存进搜索索引（作者本人；笔画没变回缓存不重跑）。
    认不出字 status='empty' 照样 200；引擎缺失 503 ocr_unavailable。"""
    user, err = _auth_user()
    if err:
        return err
    _row, err = _own_ink_or_err(user, ink_id)
    if err:
        return err
    result = ink_ocr.process_ink(ink_id, prefer_vision=True)
    if result is None:
        return _err('not_found', '手写数据不存在', 404)
    if result.get('error') == 'ocr_unavailable':
        return _err('ocr_unavailable', '服务器暂未安装文字识别服务', 503)
    if result.get('error') == 'bad_strokes':
        return _err('validation_error', '笔画数据读不出来', 400)
    result.pop('error', None)
    return _ok(result)


@bp.route('/api/inks/<int:ink_id>/ocr', methods=['GET'])
def inks_ocr_get(ink_id):
    """读已识别文本（作者本人）；还没识别过 404 no_ocr。"""
    user, err = _auth_user()
    if err:
        return err
    _row, err = _own_ink_or_err(user, ink_id)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ink_ocr.ensure_ink_ocr_table(cur)
            cur.execute("SELECT text, status, updated_at FROM ink_ocr "
                        "WHERE ink_id=%s", (ink_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return _err('no_ocr', '这块手写还没识别过', 404)
    return _ok({'ink_id': ink_id, 'text': row['text'] or '',
                'status': row['status'],
                'updated_at': _unix(row.get('updated_at'))})
