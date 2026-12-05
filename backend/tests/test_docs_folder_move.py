# -*- coding: utf-8 -*-
"""PUT /api/docs/<id> 的 folder_id 字段（P1-39）：改文件夹、移回根目录、
不存在 400、不是本人的 403、非本人改 403、不带 folder_id 键不动。
跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_docs_folder_move.py -v
用本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据。
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import docs_routes  # noqa: E402


def _fetch_one(sql, params=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()
    finally:
        conn.close()


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', 'PUT文件夹测试')",
                ('put-folder-test-' + suffix,))
            uid1 = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', 'PUT文件夹测试2')",
                ('put-folder-test2-' + suffix,))
            uid2 = cur.lastrowid
            tok1 = secrets.token_hex(24)
            tok2 = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok1, uid1))
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok2, uid2))
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, 'A', 0)",
                        (uid1,))
            fid_a = cur.lastrowid
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, 'B', 0)",
                        (uid1,))
            fid_b = cur.lastrowid
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, 'C', 0)",
                        (uid2,))
            fid_c = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, audit_status, format, folder_id, created_at, updated_at) "
                "VALUES ('笔记', 'PUT文件夹测试笔记', %s, %s, '# 标题\\n正文', %s, 'private', '', 'markdown', %s, NOW(), NOW())",
                ('put-folder-test-' + suffix, 'pf' + suffix, uid1, fid_a))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid1': uid1, 'uid2': uid2, 'tok1': tok1, 'tok2': tok2,
            'fid_a': fid_a, 'fid_b': fid_b, 'fid_c': fid_c, 'doc_id': doc_id,
            'suffix': suffix}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM doc_versions WHERE doc_id=%s", (seed['doc_id'],))
            cur.execute("DELETE FROM docs WHERE id=%s", (seed['doc_id'],))
            cur.execute("DELETE FROM folders WHERE id IN (%s, %s, %s)",
                        (seed['fid_a'], seed['fid_b'], seed['fid_c']))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)", (seed['uid1'], seed['uid2']))
        conn.commit()
    finally:
        conn.close()


def _folder_of(doc_id):
    row = _fetch_one("SELECT folder_id FROM docs WHERE id=%s", (doc_id,))
    return (row or {}).get('folder_id')


class TestPutFolderId(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        app = Flask(__name__)
        app.register_blueprint(docs_routes.bp)
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def setUp(self):
        # 每测前把笔记移回文件夹 A
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE docs SET folder_id=%s WHERE id=%s",
                            (self.seed['fid_a'], self.seed['doc_id']))
            conn.commit()
        finally:
            conn.close()

    def _put(self, doc_id, body, tok):
        return self.client.put(
            f'/api/docs/{doc_id}',
            data=json.dumps(body),
            content_type='application/json',
            headers={'Authorization': 'Bearer ' + tok})

    def _base_body(self, **extra):
        body = {'type': '笔记', 'title': 'PUT文件夹测试笔记', 'content': '# 标题\n正文'}
        body.update(extra)
        return body

    def test_move_to_folder(self):
        r = self._put(self.seed['doc_id'],
                      self._base_body(folder_id=self.seed['fid_b']), self.seed['tok1'])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(_folder_of(self.seed['doc_id']), self.seed['fid_b'])

    def test_move_to_root(self):
        r = self._put(self.seed['doc_id'],
                      self._base_body(folder_id=None), self.seed['tok1'])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertIsNone(_folder_of(self.seed['doc_id']))

    def test_move_nonexistent_folder(self):
        r = self._put(self.seed['doc_id'],
                      self._base_body(folder_id=999999999), self.seed['tok1'])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json().get('error'), '文件夹不存在')
        self.assertEqual(_folder_of(self.seed['doc_id']), self.seed['fid_a'])

    def test_move_other_users_folder(self):
        r = self._put(self.seed['doc_id'],
                      self._base_body(folder_id=self.seed['fid_c']), self.seed['tok1'])
        self.assertEqual(r.status_code, 403)
        self.assertEqual(_folder_of(self.seed['doc_id']), self.seed['fid_a'])

    def test_move_by_non_owner(self):
        r = self._put(self.seed['doc_id'],
                      self._base_body(folder_id=self.seed['fid_b']), self.seed['tok2'])
        self.assertEqual(r.status_code, 403)
        self.assertEqual(_folder_of(self.seed['doc_id']), self.seed['fid_a'])

    def test_no_folder_key_keeps_folder(self):
        r = self._put(self.seed['doc_id'], self._base_body(), self.seed['tok1'])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(_folder_of(self.seed['doc_id']), self.seed['fid_a'])

    def test_bad_folder_id_type(self):
        r = self._put(self.seed['doc_id'],
                      self._base_body(folder_id='abc'), self.seed['tok1'])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(_folder_of(self.seed['doc_id']), self.seed['fid_a'])


if __name__ == '__main__':
    unittest.main()
