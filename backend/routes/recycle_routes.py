# -*- coding: utf-8 -*-
"""回收站（2026-12-11）：删笔记先软删保留 30 天，这里看/恢复/彻底删。

契约（前端按此对接）：
- GET    /api/recycle-bin            → {items:[{id,title,deleted_at,
                                       expires_at,days_left}]}
                                       仅本人，删除时间倒序；
                                       顺带懒清理过期真删。
- POST   /api/recycle-bin/<id>/restore → 恢复，回到原样。
- DELETE /api/recycle-bin/<id>       → 彻底删除（真删）。
- DELETE /api/recycle-bin            → 清空回收站（全部真删）。
越权/不存在/不在回收站一律 404，不泄露存在。核心逻辑在
recycle_bin.py（两表 trashed_at 同写同清）。
"""
from flask import Blueprint, jsonify

from db import get_conn
from auth import require_login
from recycle_bin import (fetch_note, item_payload, list_trashed,
                         purge_doc, purge_expired, release_files,
                         restore_doc)

bp = Blueprint('recycle_bin', __name__)


def _owned_trashed(cur, doc_id, user):
    """取一篇「在回收站里且归我」的笔记；不是就返回 None（调用方
    统一 404）。无主系统笔记（user_id 为空）仅 admin 能恢复/彻底删，
    与删笔记口径一致；普通用户的回收站列表也看不到它。"""
    note = fetch_note(cur, doc_id)
    if not note or not note['trashed_at']:
        return None
    if note['user_id'] is None:
        return note if user.get('role') == 'admin' else None
    return note if note['user_id'] == user['id'] else None


@bp.route('/api/recycle-bin', methods=['GET'])
@require_login
def list_recycle_bin(user=None):
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 懒清理：过期的先真删，再列剩下的
                _ids, doomed = purge_expired(cur, user['id'])
                rows = list_trashed(cur, user['id'])
            conn.commit()
        finally:
            conn.close()
        release_files(doomed)
        return jsonify({'items': [item_payload(r) for r in rows]})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/recycle-bin/<int:doc_id>/restore', methods=['POST'])
@require_login
def restore_recycle_bin(doc_id, user=None):
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 过期未清的先真删，过期了就不能再恢复
                _ids, doomed = purge_expired(cur, user['id'])
                note = _owned_trashed(cur, doc_id, user)
                if not note:
                    conn.commit()
                    release_files(doomed)
                    return jsonify({'error': 'not_found'}), 404
                restore_doc(cur, doc_id)
            conn.commit()
        finally:
            conn.close()
        release_files(doomed)
        return jsonify({'success': True, 'id': doc_id})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/recycle-bin/<int:doc_id>', methods=['DELETE'])
@require_login
def purge_recycle_bin(doc_id, user=None):
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                _ids, doomed = purge_expired(cur, user['id'])
                note = _owned_trashed(cur, doc_id, user)
                if not note:
                    conn.commit()
                    release_files(doomed)
                    return jsonify({'error': 'not_found'}), 404
                doomed += purge_doc(cur, doc_id)
            conn.commit()
        finally:
            conn.close()
        release_files(doomed)
        return jsonify({'success': True, 'id': doc_id})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/recycle-bin', methods=['DELETE'])
@require_login
def clear_recycle_bin(user=None):
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                rows = list_trashed(cur, user['id'])
                doomed = []
                for r in rows:
                    doomed += purge_doc(cur, r['id'])
            conn.commit()
        finally:
            conn.close()
        release_files(doomed)
        return jsonify({'success': True, 'deleted': len(rows)})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500
