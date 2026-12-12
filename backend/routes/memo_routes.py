# -*- coding: utf-8 -*-
"""随手记收件箱（30 步第 30 条三候选之备忘录，第一片）。

与草稿箱分工：草稿是没写完的笔记（进编辑器续编、点完成转正）；
随手记是碎片——想到什么一句话先扔进收件箱，不起标题、不进书房、
不进搜索，之后再决定归档、删掉，还是整理成一篇正式笔记。
整理成笔记口径同草稿转正：建私密正式笔记（发布广场是之后单独
动作），成功后删随手记行，重复整理回 404。
"""
from datetime import datetime

from flask import Blueprint, request, jsonify

from db import get_conn
from resource_sync import sync_doc
from resource_write import use_resources_write, insert_resource
from auth import require_login
from utils import make_slug, ensure_unique_slug, gen_public_id

bp = Blueprint('memos', __name__)

MAX_CONTENT = 5000
_STATUSES = ('inbox', 'archived')


def _row_json(row):
    return {
        'id': row['id'],
        'content': row['content'] or '',
        'status': row['status'] or 'inbox',
        'created_at': row['created_at'].strftime('%Y-%m-%d %H:%M:%S')
        if row.get('created_at') else '',
        'updated_at': row['updated_at'].strftime('%Y-%m-%d %H:%M:%S')
        if row.get('updated_at') else '',
    }


def _fetch_own(cur, memo_id, user_id):
    cur.execute("SELECT * FROM memo_items WHERE id=%s AND user_id=%s",
                (memo_id, user_id))
    return cur.fetchone()


def _clean_content(raw):
    content = (raw or '').strip() if isinstance(raw, str) else ''
    return content


@bp.route('/api/memos', methods=['POST'])
@require_login
def create_memo(user=None):
    data = request.get_json(silent=True) or {}
    content = _clean_content(data.get('content'))
    if not content:
        return jsonify({'error': '先写点什么再记下'}), 400
    if len(content) > MAX_CONTENT:
        return jsonify({'error': '随手记太长了，长文请写成笔记'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO memo_items (user_id, content, status) "
                "VALUES (%s, %s, 'inbox')", (user['id'], content))
            row = _fetch_own(cur, cur.lastrowid, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'memo': _row_json(row)})


@bp.route('/api/memos', methods=['GET'])
@require_login
def list_memos(user=None):
    status = request.args.get('status') or 'inbox'
    if status not in _STATUSES:
        return jsonify({'error': 'status 只能是 inbox 或 archived'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM memo_items WHERE user_id=%s AND status=%s "
                "ORDER BY created_at DESC, id DESC LIMIT 500",
                (user['id'], status))
            rows = cur.fetchall()
            cur.execute(
                "SELECT status, COUNT(*) AS n FROM memo_items "
                "WHERE user_id=%s GROUP BY status", (user['id'],))
            counts = {r['status']: int(r['n']) for r in cur.fetchall()}
    finally:
        conn.close()
    return jsonify({
        'memos': [_row_json(r) for r in rows],
        'inbox_count': counts.get('inbox', 0),
        'archived_count': counts.get('archived', 0),
    })


@bp.route('/api/memos/<int:memo_id>', methods=['PATCH'])
@require_login
def update_memo(memo_id: int, user=None):
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, memo_id, user['id'])
            if not row:
                return jsonify({'error': 'not_found'}), 404
            content = row['content']
            status = row['status']
            if 'content' in data:
                content = _clean_content(data.get('content'))
                if not content:
                    return jsonify({'error': '内容不能改成空的，不要了就删掉'}), 400
                if len(content) > MAX_CONTENT:
                    return jsonify({'error': '随手记太长了，长文请写成笔记'}), 400
            if 'status' in data:
                status = data.get('status')
                if status not in _STATUSES:
                    return jsonify({'error': 'status 只能是 inbox 或 archived'}), 400
            cur.execute(
                "UPDATE memo_items SET content=%s, status=%s WHERE id=%s",
                (content, status, memo_id))
            row = _fetch_own(cur, memo_id, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'memo': _row_json(row)})


@bp.route('/api/memos/<int:memo_id>', methods=['DELETE'])
@require_login
def delete_memo(memo_id: int, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM memo_items WHERE id=%s AND user_id=%s",
                        (memo_id, user['id']))
            n = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if not n:
        return jsonify({'error': 'not_found'}), 404
    return jsonify({'success': True})


@bp.route('/api/memos/<int:memo_id>/convert', methods=['POST'])
@require_login
def convert_memo(memo_id: int, user=None):
    """整理成笔记：碎片 -> 私密正式笔记，标题取第一行，随手记行删除。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, memo_id, user['id'])
            if not row:
                return jsonify({'error': 'not_found'}), 404
            content = (row['content'] or '').strip()
            if not content:
                return jsonify({'error': '这条是空的，整理不出笔记'}), 400
            title = content.splitlines()[0].strip().lstrip('#').strip()[:255]
            if not title:
                title = '随手记'
            base_slug = make_slug(title)
            slug_val = (ensure_unique_slug(conn, base_slug, table='resources')
                        if use_resources_write()
                        else ensure_unique_slug(conn, base_slug))
            pid_val = gen_public_id()
            now = datetime.now()
            if use_resources_write():
                new_id = insert_resource(
                    cur, user_id=user['id'], type='笔记', title=title,
                    slug=slug_val, public_id=pid_val, content=content,
                    visibility='private', audit_status='', format='md',
                    attachment=None, downloadable=1, price=0, preview_only=0,
                    folder_id=None, hide_annotations=0, cover=None,
                    created_at=now, updated_at=now)
            else:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, audit_status, format, attachment, "
                    "downloadable, price, preview_only, folder_id, "
                    "hide_annotations, cover, created_at, updated_at) "
                    "VALUES ('笔记', %s, %s, %s, %s, %s, 'private', '', 'md', "
                    "NULL, 1, 0, 0, NULL, 0, NULL, %s, %s)",
                    (title, slug_val, pid_val, content, user['id'], now, now))
                new_id = cur.lastrowid
                sync_doc(cur, new_id)
            cur.execute("DELETE FROM memo_items WHERE id=%s", (memo_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'id': new_id, 'public_id': pid_val, 'slug': slug_val})
