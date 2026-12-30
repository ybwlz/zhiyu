# -*- coding: utf-8 -*-
"""封禁隐藏次要入口同口径（2026-12-31）：上批只盖笔记直达/列表/搜索，
合集公开列表、作者主页（公开笔记/合集/统计）、广场信息流/排行榜/
合集栏、关注动态里被封禁用户的公开内容对游客与普通用户仍露。
口径：游客/普通用户隐藏，本人/站长仍可看，解封恢复。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ban_secondary_1231.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class BanSecondary1231Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.doc_ids = []
        cls.admin_id, cls.admin_tok = cls._mkuser('admin')
        cls.author_id, cls.author_tok = cls._mkuser('user')
        cls.other_id, cls.other_tok = cls._mkuser('user')
        cls.uniq = secrets.token_hex(4)
        cls.doc_type = '封禁次要-' + cls.uniq
        cls.doc = cls._mkdoc('封禁次要公开笔记-' + cls.uniq, cls.doc_type)
        cls.chapter = cls._mkdoc('封禁次要章节-' + cls.uniq, 'note')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO note_series (user_id, title, description)"
                    " VALUES (%s,%s,'简介')",
                    (cls.author_id, '封禁次要合集-' + cls.uniq))
                cls.series_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO note_series_items (series_id, doc_id, sort_order)"
                    " VALUES (%s,%s,1)", (cls.series_id, cls.chapter))
                cur.execute(
                    "INSERT INTO follows (follower_id, followee_id) VALUES (%s,%s)",
                    (cls.other_id, cls.author_id))
                cur.execute(
                    "INSERT INTO note_likes (user_id, doc_id) VALUES (%s,%s)",
                    (cls.other_id, cls.doc))
                cur.execute("UPDATE docs SET likes_count=5 WHERE id=%s", (cls.doc,))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_series_items WHERE series_id=%s",
                            (cls.series_id,))
                cur.execute("DELETE FROM note_series WHERE id=%s", (cls.series_id,))
                cur.execute("DELETE FROM follows WHERE followee_id=%s OR follower_id=%s",
                            (cls.author_id, cls.author_id))
                cur.execute("DELETE FROM note_likes WHERE doc_id IN (%s,%s)",
                            (cls.doc, cls.chapter))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM admin_logs WHERE admin_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def _mkuser(cls, role):
        username = 'ban2-%s-%s' % (role, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, role, points)"
                    " VALUES (%s,'x',%s,%s,5000)", (username, username, role))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at)"
                            " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok

    @classmethod
    def _mkdoc(cls, title, dtype):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (title, content, user_id, visibility,"
                    " audit_status, type, public_id, slug)"
                    " VALUES (%s,'正文',%s,'public','approved',%s,%s,%s)",
                    (title, cls.author_id, dtype,
                     secrets.token_hex(8), secrets.token_hex(6)))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        cls.doc_ids.append(did)
        return did

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def test_banned_secondary_entries_hidden(self):
        c = self.client
        ha, ho, hau = self._h(self.admin_tok), self._h(self.other_tok), self._h(self.author_tok)
        # 封禁前游客可见（合集列表/主页笔记/统计）
        items = c.get('/api/series?limit=100').get_json()['data']['items']
        self.assertIn(self.series_id, [s['id'] for s in items])
        self.assertIn(self.doc, [d['id'] for d in
                                 c.get(f'/api/users/{self.author_id}/notes').get_json()])
        self.assertGreater(c.get(f'/api/users/{self.author_id}').get_json()['public_notes'], 0)

        r = c.post(f'/api/admin/users/{self.author_id}/ban', headers=ha, json={})
        self.assertEqual(r.status_code, 200)
        try:
            for headers in (None, ho):
                kw = {'headers': headers} if headers else {}
                # 合集公开列表 / 按作者 / 搜索合集
                items = c.get('/api/series?limit=100', **kw).get_json()['data']['items']
                self.assertNotIn(self.series_id, [s['id'] for s in items])
                items = c.get(f'/api/series?author_id={self.author_id}', **kw).get_json()['data']['items']
                self.assertEqual(items, [])
                items = c.get('/api/series?q=封禁次要合集-' + self.uniq, **kw).get_json()['data']['items']
                self.assertNotIn(self.series_id, [s['id'] for s in items])
                # 合集详情 / 批量 / 按章反查
                self.assertEqual(c.get(f'/api/series/{self.series_id}', **kw).status_code, 404)
                batch = c.post('/api/series/batch', json={'ids': [self.series_id]}, **kw).get_json()
                self.assertNotIn(str(self.series_id), batch['data']['items'])
                bydoc = c.get(f'/api/series/by-doc/{self.chapter}', **kw).get_json()
                self.assertEqual(bydoc['data']['items'], [])
                # 作者主页公开笔记 + 统计
                self.assertEqual(c.get(f'/api/users/{self.author_id}/notes', **kw).get_json(), [])
                prof = c.get(f'/api/users/{self.author_id}', **kw).get_json()
                self.assertEqual(prof['public_notes'], 0)
                self.assertEqual(prof['received_likes'], 0)
                # 广场排行榜 / 信息流分类计数 / 动态流
                ranks = c.get('/api/rankings?type=likes&limit=50', **kw).get_json()['rankings']
                self.assertNotIn(self.doc, [x['doc_id'] for x in ranks])
                types = c.get('/api/docs/types', **kw).get_json()
                self.assertNotIn(self.doc_type, [t['type'] for t in types])
                feed = c.get('/api/feed', **kw).get_json()
                self.assertNotIn(self.doc, [x.get('doc_id') for x in feed])
                self.assertNotIn(self.chapter, [x.get('doc_id') for x in feed])
            # 关注动态（other 已关注 author）
            rows = c.get('/api/docs?scope=public&following=1', headers=ho).get_json()
            self.assertNotIn(self.doc, [d['id'] for d in rows])
            # 本人 / 站长仍可看
            for headers in (ha, hau):
                self.assertEqual(c.get(f'/api/series/{self.series_id}',
                                       headers=headers).status_code, 200)
                notes = c.get(f'/api/users/{self.author_id}/notes', headers=headers).get_json()
                self.assertIn(self.doc, [d['id'] for d in notes])
                prof = c.get(f'/api/users/{self.author_id}', headers=headers).get_json()
                self.assertGreater(prof['public_notes'], 0)
            items = c.get(f'/api/series?author_id={self.author_id}',
                          headers=ha).get_json()['data']['items']
            self.assertIn(self.series_id, [s['id'] for s in items])
        finally:
            c.post(f'/api/admin/users/{self.author_id}/unban', headers=ha, json={})
        # 解封恢复
        items = c.get('/api/series?limit=100').get_json()['data']['items']
        self.assertIn(self.series_id, [s['id'] for s in items])
        self.assertIn(self.doc, [d['id'] for d in
                                 c.get(f'/api/users/{self.author_id}/notes').get_json()])


if __name__ == '__main__':
    unittest.main()
