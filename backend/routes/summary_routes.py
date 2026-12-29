# -*- coding: utf-8 -*-
"""AI 总结缓存：读 / 存（2026-12-02，阅读器批遗留第 7 项）。
阅读器打开时先 GET 读缓存，有旧的直接显示；点“重新生成”调模型
生成完再 POST 存回来覆盖。一文一人一行，不随笔记公开。"""
from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login
from shared import fetch_doc_visible

bp = Blueprint('summaries', __name__)

MAX_SUMMARY_LEN = 20000

@bp.route('/api/notes/<int:doc_id>/summary', methods=['GET'])
@require_login
def note_summary_get(doc_id, user=None):
    """读自己给这篇笔记存过的 AI 总结；没存过返回 404，
    App 端按“没总结过”显示入口卡片。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT summary, CAST(updated_at AS CHAR) AS updated_at
                FROM note_summaries WHERE doc_id=%s AND user_id=%s""",
                (doc_id, user['id']))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return jsonify({'error': 'not_found'}), 404
    return jsonify({'summary': row['summary'], 'updated_at': row['updated_at']})

@bp.route('/api/notes/<int:doc_id>/summary', methods=['POST'])
@require_login
def note_summary_save(doc_id, user=None):
    """存一份 AI 总结（生成完 / 重新生成后调）；一文一人一行，
    重复存是覆盖。只能给自己看得见的笔记存总结。"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) \
            or not isinstance(data.get('summary'), str):
        return jsonify({'error': 'bad_request'}), 400
    summary = data['summary'].strip()
    if not summary:
        return jsonify({'error': 'bad_request'}), 400
    if len(summary) > MAX_SUMMARY_LEN:
        return jsonify({'error': '总结过长'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO note_summaries (doc_id, user_id, summary)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE summary=VALUES(summary), updated_at=CURRENT_TIMESTAMP""",
                (doc_id, user['id'], summary))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})
