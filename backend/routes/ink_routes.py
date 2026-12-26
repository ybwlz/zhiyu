# -*- coding: utf-8 -*-
"""墨迹块（v2.4 编辑器 + 手写）：列表 / 新建 / 更新 / 删除。

墨迹块是编辑器正文流里的手写内容块（公式/草图/涂鸦），矢量点 JSON
存 note_inks，不污染 docs.content。鉴权与可见性照抄 annotation_routes：
公开笔记人人可见作者那层墨迹，未登录也能看；私密笔记仅本人可见；
写操作只有笔记作者能做。

【DEPRECATED，待删除（2026-12-07）】正文墨迹块的客户端已切断本
模块的全部读写（只走 ink_api_routes.py 的统一接口，旧表数据不再
读）；本模块现在只剩阅读页「草稿」还在用（客户端 api.dart 的
「草稿旧接口隔离区」：建/改/删/列表）。删除条件（缺一不可）：
① 新客户端 build 已上 yao 手机；② 草稿已切换到新接口
（GET /api/inks?note_id= 列表端点已随本批补上，等它部署后客户端
再切）。两个条件齐了的下一次部署，连同 PUT/DELETE /api/inks/<id>
转调本模块 handler 的分发一起删。在此之前不许删：yao 现在装的
build 76 还在用本模块的端点读写正文墨迹与草稿，删了他的手写
立刻全坏——这是发布顺序问题，不是保留旧接口的意愿。
"""
from flask import Blueprint, request, jsonify
import json

from db import get_conn
from resource_read import use_resources
from auth import require_login, get_current_user
from shared import fetch_doc_visible
from privacy import annotations_public

bp = Blueprint('inks', __name__)

MAX_STROKES = 200
MAX_STROKES_JSON = 200000  # 200KB


def _parse_strokes(data):
    """校验 strokes：必须是 list，条数 ≤200，JSON ≤200KB。返回 (strokes, error_resp)。"""
    strokes = data.get('strokes')
    if not isinstance(strokes, list):
        return None, (jsonify({'error': 'bad_request'}), 400)
    if len(strokes) > MAX_STROKES or len(json.dumps(strokes)) > MAX_STROKES_JSON:
        return None, (jsonify({'error': '墨迹过大'}), 400)
    return strokes, None


def _ink_row(r):
    try:
        r['strokes'] = json.loads(r['strokes'])
    except Exception:
        r['strokes'] = []
    return r


@bp.route('/api/notes/<int:doc_id>/inks', methods=['GET'])
def note_inks_get(doc_id):
    """墨迹块列表。公开笔记：返回笔记作者的墨迹块，人人可见，未登录也能看；
    私密笔记：仅本人可见（返回自己的墨迹块）。
    分歧 #9 防线 2（片 B1）：公开笔记 + hide_annotations 开 + 非作者
    （含未登录）+ 非管理员 → 返回空数组；作者本人与管理员不受影响
    （与片 A ink_api_routes._hide_annotations_applies 同口径）。"""
    user = get_current_user()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 墨迹可见性取笔记（resources 切读：纯元数据）
            if use_resources():
                cur.execute("SELECT user_id, visibility, hide_annotations FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
            else:
                cur.execute("SELECT user_id, visibility, hide_annotations FROM docs WHERE id=%s AND trashed_at IS NULL", (doc_id,))
            d = cur.fetchone()
            if not d:
                return jsonify({'error': 'not_found'}), 404
            if d.get('visibility') == 'public':
                is_author = bool(user) and user['id'] == d['user_id']
                is_admin = bool(user) and user.get('role') == 'admin'
                if (d.get('hide_annotations') or not annotations_public(cur, d['user_id'])) and not is_author and not is_admin:
                    # 防线 2：公开时隐藏墨迹（作者本人与管理员不受影响）
                    rows = []
                else:
                    # 公开笔记：墨迹层随笔记公开（作者那层）
                    cur.execute("""SELECT id, note_id, block_id, strokes, color, width, order_idx,
                                          CAST(created_at AS CHAR) AS created_at,
                                          CAST(updated_at AS CHAR) AS updated_at
                        FROM note_inks WHERE note_id=%s AND user_id=%s ORDER BY order_idx ASC, created_at ASC""",
                        (doc_id, d['user_id']))
                    rows = cur.fetchall()
            else:
                if not user:
                    return jsonify({'error': 'unauthorized'}), 401
                cur.execute("""SELECT id, note_id, block_id, strokes, color, width, order_idx,
                                      CAST(created_at AS CHAR) AS created_at,
                                      CAST(updated_at AS CHAR) AS updated_at
                    FROM note_inks WHERE note_id=%s AND user_id=%s ORDER BY order_idx ASC, created_at ASC""",
                    (doc_id, user['id']))
                rows = cur.fetchall()
    finally:
        conn.close()
    return jsonify([_ink_row(r) for r in rows])


@bp.route('/api/notes/<int:doc_id>/inks', methods=['POST'])
@require_login
def note_inks_create(doc_id, user=None):
    """新建墨迹块。strokes 为 [{points: [[x, y, pressure], ...], color, width, tool}]，
    最多 200 条、JSON 不超过 200KB；block_id 是 Flutter 端墨迹块 id，同一笔记内唯一，
    重复建同一 block_id 报 409（改已有块用 PUT /api/inks/<id>）。"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    if row.get('user_id') != user['id']:
        # 只有笔记作者能添加墨迹块（否则会混进公开笔记的墨迹层）
        return jsonify({'error': '只能在自己的笔记上添加墨迹'}), 403
    data = request.get_json(silent=True) or {}
    block_id = str(data.get('block_id') or '')[:64]
    if not block_id:
        return jsonify({'error': 'bad_request'}), 400
    strokes, err = _parse_strokes(data)
    if err:
        return err
    color = str(data.get('color') or '')[:16] or None
    try:
        width = float(data.get('width')) if data.get('width') is not None else None
    except (TypeError, ValueError):
        width = None
    try:
        order_idx = int(data.get('order_idx') or 0)
    except (TypeError, ValueError):
        order_idx = 0
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            try:
                cur.execute("""INSERT INTO note_inks (note_id, user_id, block_id, strokes, color, width, order_idx)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (doc_id, user['id'], block_id, json.dumps(strokes, ensure_ascii=False),
                     color, width, order_idx))
            except Exception as e:
                # 唯一键 (note_id, block_id) 冲突：同一块已存在
                if 'uq_inks_block' in str(e) or 'Duplicate entry' in str(e):
                    return jsonify({'error': 'block_exists'}), 409
                raise
            ink_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': ink_id})


@bp.route('/api/inks/<int:ink_id>', methods=['PUT'])
@require_login
def note_ink_update(ink_id, user=None):
    """更新墨迹块：strokes / order_idx / color / width，只改自己的。"""
    data = request.get_json(silent=True) or {}
    sets, vals = [], []
    if 'strokes' in data:
        strokes, err = _parse_strokes(data)
        if err:
            return err
        sets.append('strokes=%s'); vals.append(json.dumps(strokes, ensure_ascii=False))
    if 'order_idx' in data:
        try:
            order_idx = int(data.get('order_idx') or 0)
        except (TypeError, ValueError):
            order_idx = 0
        sets.append('order_idx=%s'); vals.append(order_idx)
    if 'color' in data:
        sets.append('color=%s'); vals.append(str(data.get('color') or '')[:16] or None)
    if 'width' in data:
        try:
            width = float(data.get('width')) if data.get('width') is not None else None
        except (TypeError, ValueError):
            width = None
        sets.append('width=%s'); vals.append(width)
    if not sets:
        return jsonify({'error': 'nothing_to_update'}), 400
    vals.append(ink_id); vals.append(user['id'])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE note_inks SET " + ', '.join(sets) + " WHERE id=%s AND user_id=%s", vals)
            affected = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if affected == 0:
        return jsonify({'error': 'not_found'}), 404
    return jsonify({'success': True})


@bp.route('/api/inks/<int:ink_id>', methods=['DELETE'])
@require_login
def note_ink_delete(ink_id, user=None):
    """删除自己的墨迹块"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_inks WHERE id=%s AND user_id=%s", (ink_id, user['id']))
            affected = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if affected == 0:
        return jsonify({'error': 'not_found'}), 404
    return jsonify({'success': True})
