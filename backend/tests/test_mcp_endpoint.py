# -*- coding: utf-8 -*-
"""MCP 工具集第一版（2026-12-11）定向测试：真实 JSON-RPC 调用路径。

覆盖：initialize → tools/list → tools/call（搜/读/建草稿/文件夹/合集/简报）、
未登录 401、越权读他人私密笔记被拒（not_found 不泄露存在）、
只读 MCP token 建不了笔记、notes:write token 能建草稿且只进草稿箱、
登录 token 可直接调用、未知方法 -32601、通知 202。
"""
import json
import secrets
import unittest

from db import get_conn


def _mk_user(cur, name):
    cur.execute(
        "INSERT INTO users (username, email, password_hash, nickname, role, points) "
        "VALUES (%s, %s, 'x', %s, 'user', 0)",
        (name, f'{name}@t.local', name))
    uid = cur.lastrowid
    token = secrets.token_hex(16)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


def _mk_doc(cur, uid, title, content, visibility='private'):
    cur.execute(
        "INSERT INTO docs (user_id, title, content, type, visibility, slug, public_id) "
        "VALUES (%s, %s, %s, '笔记', %s, %s, %s)",
        (uid, title, content, visibility,
         'mcp-' + secrets.token_hex(6), secrets.token_hex(8)))
    return cur.lastrowid


class TestMcpEndpoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcp' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
                self.u2, self.t2 = _mk_user(cur, self.tag + 'b')
                self.doc1 = _mk_doc(cur, self.u1, self.tag + ' 我的笔记',
                                    '正文含关键词' + self.tag + '甲')
                self.doc2 = _mk_doc(cur, self.u2, self.tag + ' 他人私密',
                                    '秘密' + self.tag + '乙')
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s, %s)",
                            (self.u1, self.tag + '文件夹'))
                self.folder1 = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (self.u1, self.u2):
                    cur.execute("DELETE FROM note_drafts WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM mcp_tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM folders WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    # ── JSON-RPC 辅助 ──
    def rpc(self, method, params=None, token=None, rid=1):
        headers = {'Authorization': 'Bearer ' + token} if token else {}
        return self.client.post('/api/mcp', headers=headers, json={
            'jsonrpc': '2.0', 'id': rid, 'method': method,
            'params': params or {}})

    def call_tool(self, name, args=None, token=None):
        r = self.rpc('tools/call', {'name': name, 'arguments': args or {}},
                     token=token or self.t1)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        result = r.get_json()['result']
        payload = json.loads(result['content'][0]['text'])
        return result, payload

    def issue_mcp_token(self, scopes):
        r = self.client.post('/api/mcp/tokens',
                             headers={'Authorization': 'Bearer ' + self.t1},
                             json={'name': '测试', 'scopes': scopes})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['token']

    # ── 用例 ──
    def test_unauthorized_401(self):
        r = self.rpc('initialize')
        self.assertEqual(r.status_code, 401)
        r = self.rpc('tools/list', token='bogus-token')
        self.assertEqual(r.status_code, 401)

    def test_initialize_and_tools_list(self):
        r = self.rpc('initialize', {'protocolVersion': '2025-03-26',
                                    'capabilities': {},
                                    'clientInfo': {'name': 't', 'version': '1'}},
                     token=self.t1)
        self.assertEqual(r.status_code, 200)
        result = r.get_json()['result']
        self.assertEqual(result['serverInfo']['name'], 'zhiyu-mcp')
        self.assertIn('tools', result['capabilities'])
        r = self.rpc('tools/list', token=self.t1)
        names = [t['name'] for t in r.get_json()['result']['tools']]
        for expected in ('search_notes', 'get_note', 'create_note',
                         'list_folders', 'list_series', 'get_daily_digest'):
            self.assertIn(expected, names)
        for t in r.get_json()['result']['tools']:
            self.assertIn('inputSchema', t)

    def test_notification_202_and_unknown_method(self):
        r = self.client.post('/api/mcp',
                             headers={'Authorization': 'Bearer ' + self.t1},
                             json={'jsonrpc': '2.0',
                                   'method': 'notifications/initialized'})
        self.assertEqual(r.status_code, 202)
        r = self.rpc('no/such', token=self.t1)
        self.assertEqual(r.get_json()['error']['code'], -32601)

    def test_search_and_get_own_note(self):
        _, payload = self.call_tool('search_notes',
                                    {'query': self.tag, 'scope': 'mine'})
        ids = [x['id'] for x in payload['results']]
        self.assertIn(self.doc1, ids)
        self.assertNotIn(self.doc2, ids)
        _, payload = self.call_tool('get_note', {'key': str(self.doc1)})
        self.assertIn('甲', payload['content'])
        self.assertIn('notice', payload)

    def test_get_others_private_note_denied(self):
        result, payload = self.call_tool('get_note', {'key': str(self.doc2)})
        self.assertTrue(result.get('isError'))
        self.assertEqual(payload.get('error'), 'not_found')
        self.assertNotIn('秘密', json.dumps(payload, ensure_ascii=False))

    def test_create_note_lands_in_drafts_only(self):
        _, payload = self.call_tool('create_note', {
            'title': self.tag + ' agent 建的', 'content': '草稿正文',
            'folder_id': self.folder1})
        self.assertTrue(payload.get('draft_id'))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT user_id, title FROM note_drafts WHERE id=%s",
                            (payload['draft_id'],))
                row = cur.fetchone()
                self.assertEqual(row['user_id'], self.u1)
                cur.execute("SELECT COUNT(*) AS c FROM docs WHERE title=%s",
                            (self.tag + ' agent 建的',))
                self.assertEqual(cur.fetchone()['c'], 0)  # 不直接成正式笔记
        finally:
            conn.close()

    def test_create_note_empty_and_foreign_folder_rejected(self):
        result, payload = self.call_tool('create_note',
                                         {'title': '', 'content': '  '})
        self.assertTrue(result.get('isError'))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s, 'x')",
                            (self.u2,))
                foreign = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        result, _ = self.call_tool('create_note', {
            'title': 't', 'content': 'c', 'folder_id': foreign})
        self.assertTrue(result.get('isError'))

    def test_readonly_mcp_token_cannot_create_but_write_token_can(self):
        ro = self.issue_mcp_token(['notes:read', 'folders:read'])
        _, payload = self.call_tool('search_notes', {'query': self.tag},
                                    token=ro)
        self.assertIn('results', payload)
        result, payload = self.call_tool(
            'create_note', {'title': 'x', 'content': 'y'}, token=ro)
        self.assertTrue(result.get('isError'))
        self.assertIn('notes:write', payload.get('error', ''))
        rw = self.issue_mcp_token(['notes:read', 'folders:read', 'notes:write'])
        _, payload = self.call_tool(
            'create_note', {'title': self.tag + ' 写token', 'content': 'c'},
            token=rw)
        self.assertTrue(payload.get('draft_id'))

    def test_list_folders_series_digest(self):
        _, payload = self.call_tool('list_folders')
        names = [f['name'] for f in payload['folders']]
        self.assertIn(self.tag + '文件夹', names)
        _, payload = self.call_tool('list_series')
        self.assertIn('series', payload)  # 表未上线时空列表+说明，不报错
        _, payload = self.call_tool('get_daily_digest')
        self.assertIn('digest', payload)
        self.assertIn('review_due', payload)
        self.assertIn('recent_notes', payload)

    def test_search_mixed_no_leak_other_private(self):
        _, payload = self.call_tool('search_notes',
                                    {'query': self.tag, 'scope': 'mixed'})
        ids = [x['id'] for x in payload['results']]
        self.assertIn(self.doc1, ids)
        self.assertNotIn(self.doc2, ids)
        self.assertNotIn('秘密', json.dumps(payload, ensure_ascii=False))

    def test_banned_user_mcp_token_401(self):
        tok = self.issue_mcp_token(['notes:read', 'folders:read'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET banned=1 WHERE id=%s", (self.u1,))
            conn.commit()
        finally:
            conn.close()
        r = self.rpc('tools/list', token=tok)
        self.assertEqual(r.status_code, 401)

    def test_daily_question_no_future_leak_and_review_stats(self):
        conn = get_conn()
        future_id = None
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO daily_questions (qdate, title, body, reference_answer) "
                    "VALUES (CURDATE() + INTERVAL 30 DAY, %s, '未来题', %s) "
                    "ON DUPLICATE KEY UPDATE title=VALUES(title), "
                    "reference_answer=VALUES(reference_answer)",
                    (self.tag + '未来题', self.tag + '未来答案'))
                future_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        try:
            _, payload = self.call_tool('get_daily_question')
            blob = json.dumps(payload, ensure_ascii=False)
            self.assertNotIn(self.tag + '未来题', blob)
            self.assertNotIn(self.tag + '未来答案', blob)
            _, payload = self.call_tool('get_daily_digest')
            self.assertNotIn(self.tag + '未来题',
                             json.dumps(payload, ensure_ascii=False))
        finally:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM daily_questions "
                                "WHERE qdate = CURDATE() + INTERVAL 30 DAY "
                                "AND title=%s", (self.tag + '未来题',))
                conn.commit()
            finally:
                conn.close()
        _, payload = self.call_tool('get_review_stats')
        for k in ('due', 'done_today', 'streak', 'reviewed_total'):
            self.assertIn(k, payload)

    def test_list_series_own_only(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = DATABASE() "
                    "AND TABLE_NAME = 'note_series'")
                if not cur.fetchone()['c']:
                    self.skipTest('note_series 表未上线')
                cur.execute("INSERT INTO note_series (user_id, title) "
                            "VALUES (%s, %s)", (self.u1, self.tag + '我的合集'))
                mine = cur.lastrowid
                cur.execute("INSERT INTO note_series_items "
                            "(series_id, doc_id, sort_order) VALUES (%s, %s, 0)",
                            (mine, self.doc1))
                cur.execute("INSERT INTO note_series (user_id, title) "
                            "VALUES (%s, %s)", (self.u2, self.tag + '他人合集'))
            conn.commit()
        finally:
            conn.close()
        try:
            _, payload = self.call_tool('list_series')
            titles = [s['title'] for s in payload['series']]
            self.assertIn(self.tag + '我的合集', titles)
            self.assertNotIn(self.tag + '他人合集', titles)
            mine_row = [s for s in payload['series']
                        if s['title'] == self.tag + '我的合集'][0]
            self.assertEqual(mine_row['chapter_count'], 1)
        finally:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("DELETE i FROM note_series_items i "
                                "JOIN note_series s ON s.id=i.series_id "
                                "WHERE s.user_id IN (%s, %s)",
                                (self.u1, self.u2))
                    cur.execute("DELETE FROM note_series "
                                "WHERE user_id IN (%s, %s)",
                                (self.u1, self.u2))
                conn.commit()
            finally:
                conn.close()

    def test_batch_cap_and_bad_arg_types(self):
        r = self.client.post(
            '/api/mcp', headers={'Authorization': 'Bearer ' + self.t1},
            json=[{'jsonrpc': '2.0', 'id': i, 'method': 'ping'}
                  for i in range(21)])
        self.assertEqual(r.status_code, 400)
        result, payload = self.call_tool(
            'create_note', {'title': 123, 'content': 'c'})
        self.assertTrue(result.get('isError'))
        result, payload = self.call_tool('search_notes', {'query': 123})
        self.assertTrue(result.get('isError'))

    def test_status_lists_new_tools(self):
        r = self.client.get('/api/mcp/status')
        data = r.get_json()
        self.assertIn('create_note', data['tools'])
        self.assertEqual(data['endpoint'], '/api/mcp')


if __name__ == '__main__':
    unittest.main()
