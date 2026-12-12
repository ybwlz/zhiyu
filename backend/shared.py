# -*- coding: utf-8 -*-
"""路由间共享的业务函数（依赖 db/auth/utils，避免 routes 互相 import 形成环）。"""
from flask import jsonify

from db import get_conn
from auth import get_current_user
from resource_read import use_resources
from utils import DOC_SELECT, RES_DOC_SELECT, can_view_doc

def fetch_doc_visible(doc_id=None, slug=None, key=None):
    """取文档并按可见性过滤，返回 (doc, error_resp)。key 兼容 public_id / 明文 slug / 数字 id。"""
    user = get_current_user()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if doc_id is not None:
                if use_resources():
                    # 切读（过渡形态）：行集/可见性以 resources 为准，docs 只补 content 与遗留列。
                    # resources 软删的行（docs 已删）在 resources 模式下不存在 → 404。
                    cur.execute(RES_DOC_SELECT + ", d.content FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON r.user_id=u.id WHERE r.deleted_at IS NULL AND d.trashed_at IS NULL AND r.id=%s", (doc_id,))
                else:
                    cur.execute(DOC_SELECT + ", d.content FROM docs d LEFT JOIN users u ON d.user_id=u.id WHERE d.id=%s AND d.trashed_at IS NULL", (doc_id,))
            elif key is not None:
                # 未切：slug/public_id 只在 docs 有，resources 无此二列（见 resource_sync.py 再裁决）。
                cur.execute(DOC_SELECT + ", d.content FROM docs d LEFT JOIN users u ON d.user_id=u.id WHERE (d.public_id=%s OR d.slug=%s OR CAST(d.id AS CHAR)=%s) AND d.trashed_at IS NULL", (key, key, key))
            else:
                cur.execute(DOC_SELECT + ", d.content FROM docs d LEFT JOIN users u ON d.user_id=u.id WHERE d.slug=%s AND d.trashed_at IS NULL", (slug,))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return None, (jsonify({'error': 'not_found'}), 404)
    if not can_view_doc(user, row):
        return None, (jsonify({'error': 'forbidden'}), 403)
    return row, None
