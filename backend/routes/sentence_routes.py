# -*- coding: utf-8 -*-
"""句子收藏：从笔记里收藏一句话，书房「收藏的句子」用。
表 sentence_favorites：id / user_id / doc_id / sentence / sentence_hash / created_at，
同一用户对同一篇笔记的同一句话只存一条（sentence_hash 去重）。"""
import hashlib
from flask import Blueprint, request, jsonify

from db import get_conn
from resource_read import use_resources
from auth import require_login
from shared import fetch_doc_visible

bp = Blueprint('sentence', __name__)


def _hash(sentence):
    return hashlib.sha256(sentence.encode('utf-8')).hexdigest()


@bp.route('/api/sentence-favorites', methods=['GET'])
@require_login
def list_sentence_favorites(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 句子收藏附带的笔记标题/public_id（resources 切读：JOIN 过渡形态）
            if use_resources():
                cur.execute(
                    """SELECT sf.id, sf.doc_id, sf.sentence, CAST(sf.created_at AS CHAR) AS created_at,
                              r.title, d.public_id
                       FROM sentence_favorites sf JOIN resources r ON r.id = sf.doc_id
                       JOIN docs d ON d.id = r.id
                       WHERE sf.user_id=%s AND r.deleted_at IS NULL ORDER BY sf.created_at DESC, sf.id DESC""",
                    (user['id'],))
            else:
                cur.execute(
                    """SELECT sf.id, sf.doc_id, sf.sentence, CAST(sf.created_at AS CHAR) AS created_at,
                              d.title, d.public_id
                       FROM sentence_favorites sf JOIN docs d ON d.id = sf.doc_id
                       WHERE sf.user_id=%s ORDER BY sf.created_at DESC, sf.id DESC""",
                    (user['id'],))
            return jsonify(cur.fetchall())
    finally:
        conn.close()


@bp.route('/api/sentence-favorites', methods=['POST'])
@require_login
def add_sentence_favorite(user=None):
    data = request.get_json(silent=True) or {}
    try:
        doc_id = int(data.get('doc_id') or 0)
    except (TypeError, ValueError):
        doc_id = 0
    sentence = data.get('sentence')
    sentence = sentence.strip() if isinstance(sentence, str) else ''
    if not doc_id:
        return jsonify({'error': '缺少笔记'}), 400
    if not sentence:
        return jsonify({'error': '句子不能为空'}), 400
    if len(sentence) > 2000:
        return jsonify({'error': '句子不能超过 2000 字'}), 400
    # 只能收藏自己看得到的笔记的句子（自己的笔记，或公开笔记）
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    h = _hash(sentence)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM sentence_favorites WHERE user_id=%s AND doc_id=%s AND sentence_hash=%s",
                        (user['id'], doc_id, h))
            ex = cur.fetchone()
            if ex:
                return jsonify({'id': ex['id'], 'duplicated': True})
            cur.execute("INSERT INTO sentence_favorites (user_id, doc_id, sentence, sentence_hash) VALUES (%s, %s, %s, %s)",
                        (user['id'], doc_id, sentence, h))
            nid = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return jsonify({'id': nid})


@bp.route('/api/sentence-favorites/<int:fid>', methods=['DELETE'])
@require_login
def remove_sentence_favorite(fid, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM sentence_favorites WHERE id=%s AND user_id=%s", (fid, user['id']))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})
