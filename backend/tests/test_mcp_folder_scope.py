# -*- coding: utf-8 -*-
"""MCP 令牌文件夹作用域：限定后只能碰选定文件夹里的笔记。

口径：folder_ids 为空/null = 全部（存量令牌不变）；限定后
get/update/move/delete/search/list_folders/create 都只认选定
文件夹，夹外笔记一律 not_found（不漏存在），新建必须落选定夹；
PATCH 只能选自己的文件夹，传别人的 400；未登录 401。
"""
import json
import secrets
import unittest

from db import get_conn, init_db


def _mk_user(cur, name):
    cur.execute(
        "INSERT INTO users (username, email, password_hash, nickname, role, points) "
        "VALUES (%s, %s, 'x', %s, 'user', 0)",
        (name, f'{name}@t.local', name))
    uid = cur.lastrowid
    token = secrets.token_hex(24)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class TestMcpFolderScope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mf' + secrets.token_hex(3)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
                self.u2, self.t2 = _mk_user(cur, self.tag + 'b')
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s,%s)",
                            (self.u1, self.tag + '允许夹'))
                self.fa = cur.lastrowid
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s,%s)",
                            (self.u1, self.tag + '禁区夹'))
                self.fb = cur.lastrowid
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s,%s)",
                            (self.u2, self.tag + '别人的夹'))
                self.fc = cur.lastrowid
                self.docs = {}
                for key, fid in (('a', self.fa), ('b', self.fb)):
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, content, "
                        "user_id, visibility, version, folder_id) VALUES "
                        "('笔记', %s, %s, %s, %s, %s, 'private', 1, %s)",
                        (self.tag + key + '笔记', self.tag + '-' + key,
                         self.tag + 'pid' + key, self.tag + '正文' + key,
                         self.u1, fid))
                    self.docs[key] = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/mcp/clients',
                             headers={'Authorization': 'Bearer ' + self.t1},
                             json={'name': self.tag + '助手'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        body = r.get_json()
        self.mcp_token = body['token']
        self.client_id = body['id']

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (self.u1, self.u2):
                    for sql in (
                        "DELETE FROM mcp_confirmations WHERE user_id=%s",
                        "DELETE FROM mcp_audit_logs WHERE user_id=%s",
                        "DELETE FROM mcp_tokens WHERE user_id=%s",
                        "DELETE FROM note_drafts WHERE user_id=%s",
                        "DELETE FROM tokens WHERE user_id=%s",
                    ):
                        cur.execute(sql, (uid,))
                cur.execute("DELETE FROM docs WHERE user_id=%s", (self.u1,))
                cur.execute("DELETE FROM resources WHERE user_id=%s", (self.u1,))
                cur.execute("DELETE FROM folders WHERE user_id IN (%s,%s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    def call(self, name, args):
        r = self.client.post(
            '/api/mcp',
            headers={'Authorization': 'Bearer ' + self.mcp_token},
            json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                  'params': {'name': name, 'arguments': args}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return json.loads(r.get_json()['result']['content'][0]['text'])

    def limit_to_a(self):
        r = self.client.patch(
            f'/api/mcp/clients/{self.client_id}',
            headers={'Authorization': 'Bearer ' + self.t1},
            json={'folder_ids': [self.fa]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['client']['folder_ids'], [self.fa])

    def test_unlimited_by_default_then_limited(self):
        out = self.call('get_note', {'key': str(self.docs['b'])})
        self.assertIn(self.tag + '正文b', out.get('content') or '')
        self.limit_to_a()
        out = self.call('get_note', {'key': str(self.docs['a'])})
        self.assertIn(self.tag + '正文a', out.get('content') or '')
        out = self.call('get_note', {'key': str(self.docs['b'])})
        self.assertEqual(out.get('error'), 'not_found')

    def test_write_paths_blocked_outside(self):
        self.limit_to_a()
        out = self.call('update_note', {'doc_id': self.docs['b'],
                                        'content': '改掉'})
        self.assertEqual(out.get('error'), 'not_found')
        out = self.call('move_note', {'doc_id': self.docs['a'],
                                      'folder_id': self.fb})
        self.assertIn('error', out)
        out = self.call('delete_note', {'doc_id': self.docs['b']})
        self.assertEqual(out.get('error'), 'not_found')
        out = self.call('create_note', {'title': 'x', 'content': 'y',
                                        'folder_id': self.fb})
        self.assertIn('error', out)
        out = self.call('create_note', {'title': 'x', 'content': 'y'})
        self.assertIn('error', out)
        out = self.call('create_note', {'title': self.tag + '新',
                                        'content': 'y',
                                        'folder_id': self.fa})
        self.assertIn('draft_id', out)

    def test_search_and_folders_filtered(self):
        self.limit_to_a()
        out = self.call('search_notes', {'query': self.tag, 'scope': 'mine'})
        ids = [r['id'] for r in out.get('results') or []]
        self.assertIn(self.docs['a'], ids)
        self.assertNotIn(self.docs['b'], ids)
        out = self.call('list_folders', {})
        names = json.dumps(out, ensure_ascii=False)
        self.assertIn(self.tag + '允许夹', names)
        self.assertNotIn(self.tag + '禁区夹', names)

    def test_patch_validation_and_clear(self):
        r = self.client.patch(
            f'/api/mcp/clients/{self.client_id}',
            headers={'Authorization': 'Bearer ' + self.t1},
            json={'folder_ids': [self.fc]})
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(f'/api/mcp/clients/{self.client_id}',
                              json={'folder_ids': [self.fa]})
        self.assertEqual(r.status_code, 401)
        self.limit_to_a()
        r = self.client.patch(
            f'/api/mcp/clients/{self.client_id}',
            headers={'Authorization': 'Bearer ' + self.t1},
            json={'folder_ids': []})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['client']['folder_ids'], [])
        out = self.call('get_note', {'key': str(self.docs['b'])})
        self.assertIn(self.tag + '正文b', out.get('content') or '')


if __name__ == '__main__':
    unittest.main()
