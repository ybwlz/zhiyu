# -*- coding: utf-8 -*-
"""后端盲区第五组（2026-12-29）：docs 其余路由核真 +
(data.get or '').strip() 非字符串 500 同型系统扫。

核真：未登录 401、他人私密不泄露、非字符串/超长参数不 500 不假成功、
不存在 id 404、历史版本回退不绕公开审核。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_docs_strip_1229.py -v
"""
import io
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

NONSTR = [123, 1.5, True, ['x'], {'x': 1}]


class DocsStripTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'b8' + secrets.token_hex(4)
        self.uids = []
        self.doc_ids = []
        self.author, self.ha = self._user()
        self.other, self.ho = self._user()
        self.admin, self.hadm = self._user(role='admin')

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if self.doc_ids:
                    ph = ','.join(['%s'] * len(self.doc_ids))
                    cur.execute(f"SELECT id FROM docs WHERE origin_id IN ({ph})",
                                tuple(self.doc_ids))
                    copies = [r['id'] for r in cur.fetchall()]
                    for did in copies + self.doc_ids:
                        for t in ('doc_subscriptions', 'reading_list',
                                  'doc_drafts', 'doc_versions',
                                  'note_annotations', 'doc_references'):
                            cur.execute(f"DELETE FROM {t} WHERE doc_id=%s"
                                        if t != 'doc_references' else
                                        "DELETE FROM doc_references "
                                        "WHERE from_doc_id=%s OR to_doc_id=%s",
                                        (did,) if t != 'doc_references'
                                        else (did, did))
                        cur.execute("DELETE FROM notifications WHERE doc_id=%s",
                                    (did,))
                    for did in copies + self.doc_ids:
                        cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                        cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                # 本批经接口新建的笔记/草稿/会话等按标题标记清
                cur.execute("SELECT id FROM docs WHERE title LIKE %s",
                            (self.tag + '%',))
                for r in cur.fetchall():
                    cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s",
                                (r['id'],))
                    cur.execute("DELETE FROM doc_versions WHERE doc_id=%s",
                                (r['id'],))
                    cur.execute("DELETE FROM docs WHERE id=%s", (r['id'],))
                    cur.execute("DELETE FROM resources WHERE id=%s", (r['id'],))
                for uid in self.uids:
                    for sql in (
                            "DELETE FROM ai_session_messages WHERE session_id IN "
                            "(SELECT id FROM ai_sessions WHERE user_id=%s)",
                            "DELETE FROM ai_sessions WHERE user_id=%s",
                            "DELETE FROM note_drafts WHERE user_id=%s",
                            "DELETE FROM folders WHERE user_id=%s",
                            "DELETE FROM tags WHERE user_id=%s",
                            "DELETE FROM plans WHERE user_id=%s",
                            "DELETE FROM chat_group_members WHERE user_id=%s",
                            "DELETE FROM chat_groups WHERE owner_id=%s",
                            "DELETE FROM notifications WHERE user_id=%s "
                            "OR actor_id=%s",
                            "DELETE FROM reading_progress WHERE user_id=%s",
                            "DELETE FROM tokens WHERE user_id=%s",
                            "DELETE FROM point_logs WHERE user_id=%s",
                            "DELETE FROM mcp_tokens WHERE user_id=%s"):
                        try:
                            cur.execute(sql, (uid,) * sql.count('%s'))
                        except Exception:
                            pass
                if self.uids:
                    cur.execute("DELETE FROM users WHERE id IN (%s)" %
                                ','.join(['%s'] * len(self.uids)),
                                tuple(self.uids))
            conn.commit()
        finally:
            conn.close()

    def _user(self, role='user'):
        name = self.tag + secrets.token_hex(3)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash, nickname,"
                    " public_id, role, bio) VALUES (%s,%s,'x',%s,%s,%s,%s)",
                    (name, name + '@t.local', name,
                     self.tag + secrets.token_hex(3), role, self.tag + 'bio'))
                uid = cur.lastrowid
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _exec(self, sql, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                lid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return lid

    def _one(self, sql, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                return cur.fetchone()
        finally:
            conn.close()

    def _doc(self, owner, visibility='public', **cols):
        slug = self.tag + secrets.token_hex(3)
        did = self._exec(
            "INSERT INTO docs (type, title, slug, public_id, content, user_id,"
            " visibility, version) VALUES ('笔记',%s,%s,%s,%s,%s,%s,1)",
            (self.tag + '题', slug, self.tag + secrets.token_hex(3),
             self.tag + '正文秘密', owner, visibility))
        for k, v in cols.items():
            self._exec(f"UPDATE docs SET {k}=%s WHERE id=%s", (v, did))
        self.doc_ids.append(did)
        return did

    # ── docs: 读面隐私 ──────────────────────────────────────
    def test_docs_read_privacy_and_missing(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        for path in (f'/api/docs/{priv}',):
            r = c.get(path, headers=self.ho)
            self.assertIn(r.status_code, (403, 404))
            self.assertNotIn('正文秘密', r.get_data(as_text=True))
            r = c.get(path)
            self.assertIn(r.status_code, (403, 404))
        row = self._one("SELECT public_id, slug FROM docs WHERE id=%s",
                        (priv,))
        for path in (f"/api/docs/by-key/{row['public_id']}",
                     f"/api/docs/by-slug/{row['slug']}"):
            r = c.get(path, headers=self.ho)
            self.assertIn(r.status_code, (403, 404), path)
            self.assertNotIn('正文秘密', r.get_data(as_text=True))
        self.assertEqual(c.get('/api/docs/999999999').status_code, 404)
        self.assertEqual(c.get(f'/api/docs/{pub}').status_code, 200)
        # 列表 mixed/public 不带他人私密；mine 未登录不泄露
        for q in ('scope=public', 'scope=mixed', 'scope=mine',
                  'scope=whatever'):
            r = c.get('/api/docs?' + q)
            self.assertEqual(r.status_code, 200, q)
            ids = [d['id'] for d in r.get_json()]
            self.assertNotIn(priv, ids, q)
        r = c.get('/api/docs?scope=mine', headers=self.ho)
        self.assertNotIn(priv, [d['id'] for d in r.get_json()])
        # 非法分页/sort 400 不 500
        for q in ('page=abc', 'limit=-1', 'sort=evil', 'folder_id=abc'):
            self.assertEqual(c.get('/api/docs?' + q).status_code, 400, q)
        self.assertEqual(c.get('/api/docs/types').status_code, 200)

    def test_docs_subscribe_flow(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.post(f'/api/docs/{pub}/subscribe').status_code, 401)
        self.assertEqual(
            c.post(f'/api/docs/{pub}/subscribe', headers=self.ha).status_code,
            400)  # 自己的不用订阅
        r = c.post(f'/api/docs/{priv}/subscribe', headers=self.ho)
        self.assertIn(r.status_code, (403, 404))
        self.assertEqual(
            c.post('/api/docs/999999999/subscribe',
                   headers=self.ho).status_code, 404)
        r = c.post(f'/api/docs/{pub}/subscribe', headers=self.ho)
        self.assertEqual(r.status_code, 200)
        r = c.get('/api/docs/subscriptions', headers=self.ho)
        self.assertIn(pub, [i['doc_id'] for i in r.get_json()['items']])
        # 转私密后订阅列表不再露
        self._exec("UPDATE docs SET visibility='private' WHERE id=%s", (pub,))
        r = c.get('/api/docs/subscriptions', headers=self.ho)
        self.assertNotIn(pub, [i['doc_id'] for i in r.get_json()['items']])
        self.assertEqual(c.get('/api/docs/subscriptions').status_code, 401)
        r = c.delete(f'/api/docs/{pub}/subscribe', headers=self.ho)
        self.assertEqual(r.status_code, 200)

    # ── docs: 创建/更新非字符串与超长 ────────────────────────
    def test_create_doc_non_string_and_overlong(self):
        c = self.client
        base = {'type': '笔记', 'title': self.tag + '新', 'content': '正文',
                'visibility': 'private'}
        self.assertEqual(c.post('/api/docs', json=base).status_code, 401)
        for field in ('type', 'title', 'visibility', 'content', 'format',
                      'attachment'):
            for v in NONSTR:
                body = dict(base, **{field: v})
                r = c.post('/api/docs', json=body, headers=self.ha)
                self.assertNotEqual(r.status_code, 500, (field, v))
                if field in ('type', 'title', 'content', 'format',
                             'attachment'):
                    self.assertEqual(r.status_code, 400, (field, v, r.data))
        for field, v in (('title', '题' * 300), ('type', '类' * 150)):
            r = c.post('/api/docs', json=dict(base, **{field: v}),
                       headers=self.ha)
            self.assertEqual(r.status_code, 400, (field, r.data))
        r = c.post('/api/docs', json=base, headers=self.ha)
        self.assertEqual(r.status_code, 200, r.data)
        self.doc_ids.append(r.get_json()['id'])

    def test_update_doc_non_string_overlong_empty(self):
        did = self._doc(self.author, 'private')
        c = self.client
        base = {'type': '笔记', 'title': self.tag + '改', 'content': '新正文'}
        self.assertEqual(c.put(f'/api/docs/{did}', json=base).status_code, 401)
        self.assertEqual(
            c.put(f'/api/docs/{did}', json=base, headers=self.ho).status_code,
            403)
        self.assertEqual(
            c.put('/api/docs/999999999', json=base,
                  headers=self.ha).status_code, 404)
        for field in ('type', 'title', 'content', 'cover'):
            for v in NONSTR:
                r = c.put(f'/api/docs/{did}', json=dict(base, **{field: v}),
                          headers=self.ha)
                self.assertEqual(r.status_code, 400, (field, v, r.data))
        for field, v in (('title', '题' * 300), ('type', '类' * 150),
                         ('title', '   '), ('type', ''), ('cover', 'x' * 300)):
            r = c.put(f'/api/docs/{did}', json=dict(base, **{field: v}),
                      headers=self.ha)
            self.assertEqual(r.status_code, 400, (field, r.data))
        # 上面全被拒，原文没被改坏
        row = self._one("SELECT title, content FROM docs WHERE id=%s", (did,))
        self.assertEqual(row['content'], self.tag + '正文秘密')
        r = c.put(f'/api/docs/{did}', json=base, headers=self.ha)
        self.assertEqual(r.status_code, 200, r.data)

    def test_doc_draft_non_string(self):
        did = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.get(f'/api/docs/{did}/draft').status_code, 401)
        self.assertEqual(
            c.get(f'/api/docs/{did}/draft', headers=self.ho).status_code, 403)
        for body in ({'content': 123}, {'content': ['x']},
                     {'content': 'ok', 'title': 123},
                     {'content': 'ok', 'title': ['x']},
                     {'content': 'ok', 'title': '题' * 300},
                     {'content': 'ok', 'base_version': 'abc'},
                     {'content': 'ok', 'base_version': [1]}):
            r = c.put(f'/api/docs/{did}/draft', json=body, headers=self.ha)
            self.assertEqual(r.status_code, 400, (body, r.data))
        r = c.put(f'/api/docs/{did}/draft',
                  json={'content': '草稿', 'title': self.tag + '草'},
                  headers=self.ha)
        self.assertEqual(r.status_code, 200, r.data)
        r = c.delete(f'/api/docs/{did}/draft', headers=self.ho)
        self.assertEqual(r.status_code, 403)
        r = c.delete(f'/api/docs/{did}/draft', headers=self.ha)
        self.assertEqual(r.status_code, 200)

    def test_copy_to_studio_bad_canvas(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(
            c.post(f'/api/docs/{pub}/copy-to-studio', json={}).status_code, 401)
        r = c.post(f'/api/docs/{priv}/copy-to-studio', json={},
                   headers=self.ho)
        self.assertIn(r.status_code, (403, 404))
        for body in ({'canvas_w': 'abc'}, {'canvas_w': [1]},
                     {'canvas_h': {'x': 1}}, {'canvas_w': 10 ** 30},
                     {'canvas_w': -5, 'strokes': [{'p': 1}]}):
            r = c.post(f'/api/docs/{pub}/copy-to-studio', json=body,
                       headers=self.ho)
            self.assertNotEqual(r.status_code, 500, (body, r.data))
        r = c.post(f'/api/docs/{pub}/copy-to-studio',
                   json={'canvas_w': 'abc'}, headers=self.ho)
        self.assertEqual(r.status_code, 400)

    def test_versions_restore_sensitive_and_owner(self):
        did = self._doc(self.author, 'public')
        vid = self._exec(
            "INSERT INTO doc_versions (doc_id, title, content) VALUES (%s,%s,%s)",
            (did, self.tag + '旧', '这里有赌博内容'))
        c = self.client
        self.assertEqual(c.get(f'/api/docs/{did}/versions').status_code, 401)
        self.assertEqual(
            c.get(f'/api/docs/{did}/versions', headers=self.ho).status_code,
            404)
        self.assertEqual(
            c.get(f'/api/docs/{did}/versions/{vid}',
                  headers=self.ho).status_code, 404)
        # 公开笔记回退到含敏感词的旧版：不许绕审核直接上线
        r = c.post(f'/api/docs/{did}/versions/{vid}/restore', headers=self.ha)
        self.assertEqual(r.status_code, 400, r.data)
        row = self._one("SELECT content FROM docs WHERE id=%s", (did,))
        self.assertNotIn('赌博', row['content'])
        # 转私密后回退可以（私密不审）
        self._exec("UPDATE docs SET visibility='private' WHERE id=%s", (did,))
        r = c.post(f'/api/docs/{did}/versions/{vid}/restore', headers=self.ha)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(
            c.post(f'/api/docs/{did}/versions/999999999/restore',
                   headers=self.ha).status_code, 404)

    def test_delete_doc_owner_only(self):
        did = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.delete(f'/api/docs/{did}').status_code, 401)
        self.assertEqual(
            c.delete(f'/api/docs/{did}', headers=self.ho).status_code, 403)
        self.assertEqual(
            c.delete('/api/docs/999999999', headers=self.ha).status_code, 404)
        self.assertEqual(
            c.delete(f'/api/docs/{did}', headers=self.ha).status_code, 200)
        self.assertEqual(
            c.delete(f'/api/docs/{did}', headers=self.ha).status_code, 404)

    def test_upload_image_guards(self):
        c = self.client
        png = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
        self.assertEqual(
            c.post('/api/upload/image',
                   data={'file': (io.BytesIO(png), 'a.png')},
                   content_type='multipart/form-data').status_code, 401)
        r = c.post('/api/upload/image',
                   data={'file': (io.BytesIO(b'not image'), 'a.png')},
                   content_type='multipart/form-data', headers=self.ha)
        self.assertEqual(r.status_code, 400)
        r = c.post('/api/upload/image', data={},
                   content_type='multipart/form-data', headers=self.ha)
        self.assertEqual(r.status_code, 400)

    # ── 非 dict JSON 体全局不 500（MCP 批量数组除外）──────────
    def test_non_dict_json_body_not_500(self):
        c = self.client
        cases = [
            ('post', '/api/docs', self.ha),
            ('post', '/api/folders', self.ha),
            ('post', '/api/tags', self.ha),
            ('post', '/api/plans', self.ha),
            ('put', '/api/user/profile', self.ha),
            ('post', '/api/messages', self.ha),
            ('post', '/api/groups', self.ha),
            ('post', '/api/drafts', self.ha),
            ('post', '/api/ai/sessions', self.ha),
            ('post', '/api/admin/notices', self.hadm),
        ]
        for method, path, headers in cases:
            for body in (['x'], 'x', 123, True):
                r = getattr(c, method)(path, json=body, headers=headers)
                self.assertEqual(r.status_code, 400, (path, body, r.data))

    # ── strip 同型代表路由：非字符串字段不 500 ────────────────
    def test_strip_siblings_not_500(self):
        c = self.client
        pub = self._doc(self.author, 'public')
        cases = [
            ('post', '/api/admin/coins/grant', self.hadm,
             {'user_id': self.other, 'amount': 1, 'note': ['x']}),
            ('post', '/api/admin/coins/deduct', self.hadm,
             {'user_id': self.other, 'amount': 1, 'note': 123}),
            ('post', '/api/admin/notices', self.hadm,
             {'target': [self.other], 'content': ['x'], 'title': 1}),
            ('post', '/api/ai/sessions', self.ha,
             {'title': ['x'], 'messages': []}),
            ('post', '/api/ai/save-note', self.ha,
             {'title': 123, 'content': 'x'}),
            ('post', '/api/ai/chat', self.ha, {'question': ['x']}),
            ('post', '/api/ai/edit-suggest', self.ha,
             {'instruction': ['x'], 'target': 1, 'context': 2}),
            ('post', '/api/ai/edit-suggest/stream', self.ha,
             {'instruction': 1, 'target': ['x'], 'context': ['y']}),
            ('post', '/api/drafts', self.ha,
             {'title': 123, 'content': 'x', 'type': ['y']}),
            ('post', '/api/flashcards/999999999/grade', self.ha,
             {'grade': ['x']}),
            ('post', '/api/folders', self.ha, {'name': ['x']}),
            ('post', '/api/messages', self.ha,
             {'to_user_id': self.other, 'content': ['x']}),
            ('post', '/api/groups', self.ha, {'name': 123}),
            ('post', f'/api/notes/{pub}/comments', self.ha,
             {'content': ['x'], 'anchor': 1}),
            ('post', '/api/plans', self.ha,
             {'title': ['x'], 'folder': 1}),
            ('post', '/api/focus/categories', self.ha, {'name': ['x']}),
            ('post', '/api/focus/finish', self.ha,
             {'interrupt_reason': ['x']}),
            ('post', '/api/tags', self.ha, {'name': {'x': 1}}),
            ('post', '/api/user/avatar/apply', self.ha, {'kind': ['x']}),
            ('delete', '/api/user/avatar/history', self.ha, {'kind': 1}),
            ('post', '/api/user/cancel-account', self.ha, {'code': ['x']}),
            ('post', '/api/reading-progress', self.ha,
             {'doc_id': pub, 'pct': 10, 'heading': 123}),
            ('post', f'/api/notes/{pub}/annotations', self.ha,
             {'kind': 123, 'strokes': []}),
        ]
        for method, path, headers, body in cases:
            r = getattr(c, method)(path, json=body, headers=headers)
            self.assertNotEqual(r.status_code, 500, (path, body, r.data))

    def test_strip_siblings_with_existing_rows(self):
        c = self.client
        fid = self._exec(
            "INSERT INTO folders (user_id, name) VALUES (%s,%s)",
            (self.author, self.tag + '夹'))
        pid = self._exec(
            "INSERT INTO plans (user_id, title) VALUES (%s,%s)",
            (self.author, self.tag + '计划'))
        gid = self._exec(
            "INSERT INTO chat_groups (name, owner_id) VALUES (%s,%s)",
            (self.tag + '群', self.author))
        self._exec("INSERT INTO chat_group_members (group_id, user_id) "
                   "VALUES (%s,%s)", (gid, self.author))
        did = self._exec(
            "INSERT INTO note_drafts (user_id, title, content) VALUES (%s,%s,%s)",
            (self.author, self.tag + '草', 'x'))
        cases = [
            ('patch', f'/api/folders/{fid}', {'name': ['x']}),
            ('put', f'/api/plans/{pid}', {'title': ['x'], 'folder': 1}),
            ('put', f'/api/drafts/{did}',
             {'title': 123, 'content': 'y', 'type': ['z']}),
            ('post', f'/api/groups/{gid}/messages', {'content': ['x']}),
        ]
        for method, path, body in cases:
            r = getattr(c, method)(path, json=body, headers=self.ha)
            self.assertNotEqual(r.status_code, 500, (path, r.data))
        self._exec("DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
        self._exec("DELETE FROM chat_groups WHERE id=%s", (gid,))
        self._exec("DELETE FROM folders WHERE id=%s", (fid,))

    def test_profile_non_string_not_500_and_no_clear(self):
        c = self.client
        for field in ('nickname', 'bio', 'home_signature', 'interests',
                      'avatar', 'gender', 'birthday', 'region'):
            r = c.put('/api/user/profile', json={field: ['x']},
                      headers=self.ha)
            self.assertEqual(r.status_code, 400, (field, r.data))
        row = self._one("SELECT bio FROM users WHERE id=%s", (self.author,))
        self.assertEqual(row['bio'], self.tag + 'bio')


if __name__ == '__main__':
    unittest.main()
