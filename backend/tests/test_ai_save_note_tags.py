# -*- coding: utf-8 -*-
"""AI 存为笔记（/api/ai/save-note）的 tags 参数：带标签落库
（不存在自动建、去重）、不带标签照常存、tags 非数组 400。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_ai_save_note_tags.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed_user():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '存笔记标签测试')", ('sn-a-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return {'suffix': suffix, 'uid': uid, 'tok': tok}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_tags WHERE note_id IN "
                        "(SELECT id FROM docs WHERE user_id=%s)", (seed['uid'],))
            cur.execute("DELETE FROM tags WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM resources WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM docs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM users WHERE id=%s", (seed['uid'],))
        conn.commit()
    finally:
        conn.close()


def _doc_tag_names(doc_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT t.name FROM note_tags nt JOIN tags t "
                        "ON t.id=nt.tag_id WHERE nt.note_id=%s ORDER BY t.name",
                        (doc_id,))
            return [r['name'] for r in cur.fetchall()]
    finally:
        conn.close()


class SaveNoteTagsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.seed = _seed_user()
        cls.client = app.test_client()
        cls.h = {'Authorization': 'Bearer ' + cls.seed['tok']}

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def test_save_with_tags_creates_and_links(self):
        """带 tags 存笔记：标签自动建、挂到新笔记上、去重保序"""
        r = self.client.post('/api/ai/save-note', headers=self.h, json={
            'title': '标签落库测试',
            'content': '# 标签落库测试\n正文。',
            'tags': ['深度学习', 'AI', '深度学习', '  '],
        })
        self.assertEqual(r.status_code, 200, r.data[:300])
        doc_id = r.get_json()['id']
        self.assertEqual(sorted(_doc_tag_names(doc_id)), ['AI', '深度学习'])

    def test_save_without_tags_still_works(self):
        """不带 tags：照常存，笔记无标签（向后兼容）"""
        r = self.client.post('/api/ai/save-note', headers=self.h, json={
            'title': '无标签测试',
            'content': '正文。',
        })
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(_doc_tag_names(r.get_json()['id']), [])

    def test_tags_not_a_list_is_400(self):
        """tags 不是数组 → 400，不建笔记"""
        r = self.client.post('/api/ai/save-note', headers=self.h, json={
            'title': '坏标签测试',
            'content': '正文。',
            'tags': '深度学习',
        })
        self.assertEqual(r.status_code, 400, r.data[:300])


if __name__ == '__main__':
    unittest.main()
