# -*- coding: utf-8 -*-
"""网页书房/编辑器五走后端两件（2027-01-01）：
①合集里一章转私密后目录仍可排序/移出其他章（公开校验只对新增章）；
  新增私密章仍拒绝。
②笔记进回收站后其修改稿不出现在草稿箱（恢复后回来）。
本地 MariaDB 跑，用完清理。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class StudyEditor5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()

    def setUp(self):
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, role) "
                    "VALUES (%s, 'x', '五走', 'user')", ('se5-' + suffix,))
                self.uid = cur.lastrowid
                self.tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (self.tok, self.uid))
            conn.commit()
        finally:
            conn.close()
        self.doc_ids = []
        self.series_ids = []

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for sid in self.series_ids:
                    cur.execute("DELETE FROM note_series_items WHERE series_id=%s", (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                for did in self.doc_ids:
                    cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (self.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (self.uid,))
            conn.commit()
        finally:
            conn.close()

    def _hdr(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _doc(self, title, visibility='public'):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': title, 'content': '正文',
            'visibility': visibility}, headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.doc_ids.append(did)
        return did

    def _sql(self, q, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(q, args)
                rows = list(cur.fetchall())
            conn.commit()
            return rows
        finally:
            conn.close()

    def test_series_private_chapter_does_not_freeze_catalog(self):
        a = self._doc('章A')
        b = self._doc('章B')
        r = self.client.post('/api/series', json={'title': '五走合集'},
                             headers=self._hdr())
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        sid = r.get_json()['data']['id']
        self.series_ids.append(sid)
        r = self.client.put(f'/api/series/{sid}/items',
                            json={'doc_ids': [a, b]}, headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        # A 转私密后仍可排序（整单含私密的 A）
        self._sql("UPDATE docs SET visibility='private' WHERE id=%s", (a,))
        r = self.client.put(f'/api/series/{sid}/items',
                            json={'doc_ids': [b, a]}, headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        # 新增私密章仍拒绝
        c = self._doc('私密章', visibility='private')
        r = self.client.put(f'/api/series/{sid}/items',
                            json={'doc_ids': [b, a, c]}, headers=self._hdr())
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_trashed_doc_draft_not_in_draftbox(self):
        did = self._doc('有修改稿的笔记')
        r = self.client.put(f'/api/docs/{did}/draft', json={
            'content': '修改稿正文', 'title': '有修改稿的笔记',
            'type': '笔记', 'visibility': 'public', 'base_version': 1},
            headers=self._hdr())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get('/api/drafts', headers=self._hdr())
        self.assertIn(did, [d['doc_id'] for d in r.get_json()['doc_drafts']])
        self._sql("UPDATE docs SET trashed_at=NOW() WHERE id=%s", (did,))
        r = self.client.get('/api/drafts', headers=self._hdr())
        self.assertNotIn(did, [d['doc_id'] for d in r.get_json()['doc_drafts']])
        self._sql("UPDATE docs SET trashed_at=NULL WHERE id=%s", (did,))
        r = self.client.get('/api/drafts', headers=self._hdr())
        self.assertIn(did, [d['doc_id'] for d in r.get_json()['doc_drafts']])


if __name__ == '__main__':
    unittest.main()
