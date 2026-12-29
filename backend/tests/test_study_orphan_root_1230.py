# -*- coding: utf-8 -*-
"""网页书房三走（2026-12-30）：未分类孤儿笔记（folder_id 指向已删/不存在
文件夹）书房列表里归「未分类」，后端按 root 过滤（/api/docs?folder_id=root
与 /api/search?folder_id=root）也必须含孤儿，否则列表看得见、搜不到、
按未分类拉也拉不到。别人的文件夹 id 同样算孤儿（不属于本人文件夹树）。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest
tests/test_study_orphan_root_1230.py -v（本地 MariaDB，用完清理）。"""
import os
import secrets
import sys
import unittest
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

TAG = 'orphan' + secrets.token_hex(3)


class OrphanRootTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids, cls.doc_ids, cls.folder_ids = [], [], []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                def user(name):
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)", (TAG + '-' + name, TAG + name))
                    uid = cur.lastrowid
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.uids.append(uid)
                    return uid, tok

                def folder(uid, name):
                    cur.execute(
                        "INSERT INTO folders (user_id, name) VALUES (%s, %s)",
                        (uid, name))
                    fid = cur.lastrowid
                    cls.folder_ids.append(fid)
                    return fid

                def doc(uid, title, folder_id):
                    sfx = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility, folder_id) "
                        "VALUES ('笔记', %s, %s, %s, %s, %s, 'private', %s)",
                        (title, TAG + '-' + sfx, 'o' + sfx,
                         TAG + ' 正文', uid, folder_id))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    return did

                cls.uid_a, cls.tok_a = user('a')
                cls.uid_b, cls.tok_b = user('b')
                cls.folder_a = folder(cls.uid_a, TAG + '甲夹')
                cls.folder_b = folder(cls.uid_b, TAG + '乙夹')
                # 孤儿：folder_id 指向不存在的文件夹（已删残留）
                cls.orphan = doc(cls.uid_a, TAG + '孤儿篇', 999999001)
                # 指向别人文件夹的也算孤儿（不在本人树里）
                cls.foreign = doc(cls.uid_a, TAG + '串夹篇', cls.folder_b)
                cls.root_doc = doc(cls.uid_a, TAG + '根目录篇', None)
                cls.in_folder = doc(cls.uid_a, TAG + '夹内篇', cls.folder_a)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for fid in cls.folder_ids:
                    cur.execute("DELETE FROM folders WHERE id=%s", (fid,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _get(self, path):
        r = self.client.get(path, headers={
            'Authorization': 'Bearer ' + self.tok_a})
        self.assertEqual(r.status_code, 200, r.data[:200])
        return r.get_json()

    def test_docs_root_includes_orphans(self):
        rows = self._get('/api/docs?scope=mine&folder_id=root')
        ids = {r['id'] for r in rows}
        self.assertIn(self.orphan, ids, '孤儿要在未分类列表里')
        self.assertIn(self.foreign, ids, '指向别人文件夹的也要归未分类')
        self.assertIn(self.root_doc, ids)
        self.assertNotIn(self.in_folder, ids, '夹内笔记不许串进未分类')

    def test_search_root_includes_orphans(self):
        q = urllib.parse.quote(TAG)
        data = self._get(
            '/api/search?q=%s&scope=mine&folder_id=root&limit=50' % q)
        rows = data.get('results', data) if isinstance(data, dict) else data
        ids = {r['id'] for r in rows}
        self.assertIn(self.orphan, ids, '孤儿要在未分类搜索里搜得到')
        self.assertIn(self.foreign, ids)
        self.assertIn(self.root_doc, ids)
        self.assertNotIn(self.in_folder, ids)


if __name__ == '__main__':
    unittest.main()
