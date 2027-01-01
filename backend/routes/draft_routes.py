# -*- coding: utf-8 -*-
"""草稿箱（2026-12-08 定案）：新建笔记先进草稿，点「完成」才转正。

与 docs 完全隔离：草稿只落 note_drafts，不进书房列表 / 搜索 / 计数，
不走 resources 双写；转正（publish）单事务按 create_doc 的 JSON 插入
口径建正式笔记（visibility 固定 private，发布到广场是转正后的单独
动作），成功后删草稿行。

空草稿不留痕（服务端兜底）：建草稿时标题与正文皆空 → 400；
自动保存把标题正文全删空 → 直接删行回 {deleted: true}。
"""
import json
from datetime import datetime

from flask import Blueprint, request, jsonify

from db import get_conn
from resource_sync import sync_doc
from resource_write import use_resources_write, insert_resource
from auth import require_login
from utils import make_slug, ensure_unique_slug, gen_public_id, text_field
from signed_uploads import rewrite_content, sign_url, strip_signatures

bp = Blueprint('drafts', __name__)


def _is_empty(title, content):
    return not (title or '').strip() and not (content or '').strip()


def _check_folder(cur, folder_id, user_id):
    """文件夹归属校验（同 create_doc 口径）：不存在/非本人 → 错误串。"""
    cur.execute("SELECT id FROM folders WHERE id=%s AND user_id=%s",
                (folder_id, user_id))
    return None if cur.fetchone() else '目标文件夹不存在'


def _draft_row_json(row, full=False):
    out = {
        'id': row['id'],
        'title': row['title'] or '',
        'type': row['type'] or '笔记',
        'folder_id': row['folder_id'],
        'cover': sign_url(row['cover']) if row['cover'] else '',
        'visibility': row.get('visibility') or 'private',
        'updated_at': row['updated_at'].strftime('%Y-%m-%d %H:%M:%S')
        if row.get('updated_at') else '',
        'created_at': row['created_at'].strftime('%Y-%m-%d %H:%M:%S')
        if row.get('created_at') else '',
    }
    if row.get('word_count') is not None:
        out['word_count'] = int(row['word_count'])
    content = row['content'] or ''
    if full:
        out['content'] = rewrite_content(content)
        try:
            out['tags'] = json.loads(row['tags']) if row.get('tags') else []
        except Exception:
            out['tags'] = []
    else:
        out['excerpt'] = content[:300]
    return out


def _fetch_own(cur, draft_id, user_id):
    cur.execute("SELECT * FROM note_drafts WHERE id=%s AND user_id=%s",
                (draft_id, user_id))
    return cur.fetchone()


@bp.route('/api/drafts', methods=['POST'])
@require_login
def create_draft(user=None):
    data = request.get_json(silent=True) or {}
    title = text_field(data, 'title')[:255]
    content = strip_signatures(data.get('content') or '')
    if _is_empty(title, content):
        return jsonify({'error': 'empty_draft'}), 400
    type_val = text_field(data, 'type').strip() or '笔记'
    folder_id = data.get('folder_id')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if folder_id is not None:
                try:
                    folder_id = int(folder_id)
                except (TypeError, ValueError):
                    return jsonify({'error': 'folder_id 非法'}), 400
                err = _check_folder(cur, folder_id, user['id'])
                if err:
                    return jsonify({'error': err}), 400
            tags = data.get('tags')
            vis = data.get('visibility') if data.get('visibility') in ('public', 'private') else 'private'
            cur.execute(
                "INSERT INTO note_drafts (user_id, title, content, type, folder_id, cover, tags, visibility) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (user['id'], title, content, type_val, folder_id,
                 (strip_signatures(data.get('cover')) or None),
                 json.dumps(tags, ensure_ascii=False) if isinstance(tags, list) else None, vis))
            draft_id = cur.lastrowid
            row = _fetch_own(cur, draft_id, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'id': draft_id, 'draft': _draft_row_json(row, full=True)})


@bp.route('/api/drafts', methods=['GET'])
@require_login
def list_drafts(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, user_id, title, LEFT(content, 300) AS content, type, visibility, "
                "folder_id, cover, tags, created_at, updated_at, "
                "CHAR_LENGTH(content) AS word_count FROM note_drafts "
                "WHERE user_id=%s ORDER BY updated_at DESC, id DESC",
                (user['id'],))
            rows = cur.fetchall()
            # 改已发布笔记的草稿副本（doc_drafts，base_version 非空才是
            # 用户编辑草稿，AI 草稿不进草稿箱）：一并列出，前端标来源。
            cur.execute(
                "SELECT dd.doc_id, "
                "COALESCE(dd.title, d.title, r.title) AS title, "
                "LEFT(dd.content, 300) AS excerpt, "
                "CHAR_LENGTH(dd.content) AS word_count, dd.updated_at "
                "FROM doc_drafts dd "
                "LEFT JOIN docs d ON d.id = dd.doc_id "
                "LEFT JOIN resources r ON r.id = dd.doc_id "
                "AND r.deleted_at IS NULL "
                "WHERE COALESCE(d.user_id, r.user_id)=%s "
                "AND d.trashed_at IS NULL "
                "AND dd.base_version IS NOT NULL "
                "ORDER BY dd.updated_at DESC",
                (user['id'],))
            doc_rows = cur.fetchall()
    finally:
        conn.close()
    doc_drafts = [{
        'doc_id': r['doc_id'],
        'title': r['title'] or '',
        'excerpt': r['excerpt'] or '',
        'word_count': int(r['word_count'] or 0),
        'updated_at': r['updated_at'].strftime('%Y-%m-%d %H:%M:%S')
        if r.get('updated_at') else '',
    } for r in doc_rows]
    return jsonify({'drafts': [_draft_row_json(r) for r in rows],
                    'doc_drafts': doc_drafts})


@bp.route('/api/drafts/<int:draft_id>', methods=['GET'])
@require_login
def get_draft(draft_id: int, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, draft_id, user['id'])
    finally:
        conn.close()
    if not row:
        return jsonify({'error': 'not_found'}), 404
    return jsonify({'draft': _draft_row_json(row, full=True)})


@bp.route('/api/drafts/<int:draft_id>', methods=['PUT'])
@require_login
def update_draft(draft_id: int, user=None):
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, draft_id, user['id'])
            if not row:
                return jsonify({'error': 'not_found'}), 404
            title = (text_field(data, 'title')[:255] if 'title' in data
                     else (row['title'] or ''))
            content = strip_signatures(data['content']) if 'content' in data else (row['content'] or '')
            # 全删空 = 空草稿：直接删行，不留痕（定案兜底）
            if _is_empty(title, content):
                cur.execute("DELETE FROM note_drafts WHERE id=%s", (draft_id,))
                conn.commit()
                return jsonify({'deleted': True})
            type_val = (text_field(data, 'type').strip() or row['type'] or '笔记')
            folder_id = row['folder_id']
            if 'folder_id' in data:
                folder_id = data.get('folder_id')
                if folder_id is not None:
                    try:
                        folder_id = int(folder_id)
                    except (TypeError, ValueError):
                        return jsonify({'error': 'folder_id 非法'}), 400
                    err = _check_folder(cur, folder_id, user['id'])
                    if err:
                        return jsonify({'error': err}), 400
            cover = (strip_signatures(data['cover']) if isinstance(data['cover'], str) else data['cover']) if 'cover' in data else row['cover']
            tags = row['tags']
            if isinstance(data.get('tags'), list):
                tags = json.dumps(data['tags'], ensure_ascii=False)
            vis = (data.get('visibility') if data.get('visibility') in ('public', 'private')
                   else (row.get('visibility') or 'private'))
            cur.execute(
                "UPDATE note_drafts SET title=%s, content=%s, type=%s, "
                "folder_id=%s, cover=%s, tags=%s, visibility=%s WHERE id=%s",
                (title, content, type_val, folder_id,
                 (cover or None) if cover is not None else None, tags, vis, draft_id))
            row = _fetch_own(cur, draft_id, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'draft': _draft_row_json(row, full=True)})


@bp.route('/api/drafts/<int:draft_id>', methods=['DELETE'])
@require_login
def delete_draft(draft_id: int, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_drafts WHERE id=%s AND user_id=%s",
                        (draft_id, user['id']))
            n = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if not n:
        return jsonify({'error': 'not_found'}), 404
    return jsonify({'success': True})


@bp.route('/api/drafts', methods=['DELETE'])
@require_login
def clear_drafts(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_drafts WHERE user_id=%s", (user['id'],))
            n = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'deleted': n})


@bp.route('/api/drafts/<int:draft_id>/publish', methods=['POST'])
@require_login
def publish_draft(draft_id: int, user=None):
    """完成 / 转正：草稿 → 正式笔记（单事务，口径同 create_doc 的 JSON 路）。"""
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, draft_id, user['id'])
            if not row:
                return jsonify({'error': 'not_found'}), 404
            title = (row['title'] or '').strip()
            content = row['content'] or ''
            if not title:
                # 标题兜底（同编辑器口径）：取正文第一行非空文本
                for line in content.splitlines():
                    if line.strip():
                        title = line.strip().lstrip('#').strip()[:255]
                        break
            if not title or _is_empty(title, content):
                return jsonify({'error': 'empty_draft'}), 400
            type_val = (row['type'] or '笔记').strip() or '笔记'
            folder_id = row['folder_id']
            if 'folder_id' in data:
                folder_id = data.get('folder_id')
            if folder_id is not None:
                try:
                    folder_id = int(folder_id)
                except (TypeError, ValueError):
                    return jsonify({'error': 'folder_id 非法'}), 400
                err = _check_folder(cur, folder_id, user['id'])
                if err:
                    return jsonify({'error': err}), 400
            base_slug = make_slug(title)
            slug_val = (ensure_unique_slug(conn, base_slug, table='resources')
                        if use_resources_write() else ensure_unique_slug(conn, base_slug))
            pid_val = gen_public_id()
            now = datetime.now()
            if use_resources_write():
                new_id = insert_resource(
                    cur, user_id=user['id'], type=type_val, title=title,
                    slug=slug_val, public_id=pid_val, content=content,
                    visibility='private', audit_status='', format='md',
                    attachment=None, downloadable=1, price=0, preview_only=0,
                    folder_id=folder_id, hide_annotations=0,
                    cover=(row['cover'] or None),
                    created_at=now, updated_at=now)
            else:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                    "visibility, audit_status, format, attachment, downloadable, price, "
                    "preview_only, folder_id, hide_annotations, cover, created_at, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 'private', '', 'md', NULL, 1, 0, 0, "
                    "%s, 0, %s, %s, %s)",
                    (type_val, title, slug_val, pid_val, content, user['id'],
                     folder_id, (row['cover'] or None), now, now))
                new_id = cur.lastrowid
                sync_doc(cur, new_id)  # resources 双写（失败不阻断主写）
            cur.execute("DELETE FROM note_drafts WHERE id=%s", (draft_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'id': new_id, 'slug': slug_val, 'public_id': pid_val})
