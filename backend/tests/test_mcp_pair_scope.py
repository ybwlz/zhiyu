# -*- coding: utf-8 -*-
"""MCP 配对/新建时选文件夹范围：建接入与配对确认当场限定。

口径与详情页一致：folder_ids 空 = 全部；非空只认勾选夹；
只能选自己的夹（别人/不存在 400 且不建/不批准）；未登录 401。
配对批准时选的范围须随领取发出的令牌生效（夹外读不到）。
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
    token = secrets.token_hex(16)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class TestMcpPairScope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mps' + secrets.token_hex(3)
        self.codes = []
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

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for code in self.codes:
                    cur.execute("DELETE FROM mcp_pairings WHERE user_code=%s",
                                (code,))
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

    def auth(self):
        return {'Authorization': 'Bearer ' + self.t1}

    def call(self, token, name, args):
        r = self.client.post(
            '/api/mcp', headers={'Authorization': 'Bearer ' + token},
            json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                  'params': {'name': name, 'arguments': args}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return json.loads(r.get_json()['result']['content'][0]['text'])

    def start_pairing(self):
        r = self.client.post('/api/mcp/pairing/start', json={
            'client_name': self.tag + '助手', 'permissions': {'read': True}})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()
        self.codes.append(data['user_code'])
        return data

    def test_create_with_folder_scope_takes_effect(self):
        r = self.client.post('/api/mcp/clients', headers=self.auth(),
                             json={'name': self.tag + '新建',
                                   'folder_ids': [self.fa]})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        body = r.get_json()
        self.assertEqual(body.get('folder_ids'), [self.fa])
        token = body['token']
        out = self.call(token, 'get_note', {'key': str(self.docs['a'])})
        self.assertIn(self.tag + '正文a', out.get('content') or '')
        out = self.call(token, 'get_note', {'key': str(self.docs['b'])})
        self.assertNotIn(self.tag + '正文b', json.dumps(out, ensure_ascii=False))

    def test_create_empty_scope_means_all(self):
        r = self.client.post('/api/mcp/clients', headers=self.auth(),
                             json={'name': self.tag + '全开', 'folder_ids': []})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.assertEqual(r.get_json().get('folder_ids'), [])
        out = self.call(r.get_json()['token'], 'get_note',
                        {'key': str(self.docs['b'])})
        self.assertIn(self.tag + '正文b', out.get('content') or '')

    def test_create_others_folder_400_and_not_created(self):
        r = self.client.post('/api/mcp/clients', headers=self.auth(),
                             json={'name': self.tag + '越权',
                                   'folder_ids': [self.fc]})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.get('/api/mcp/clients', headers=self.auth())
        names = [c['name'] for c in r.get_json()['clients']]
        self.assertNotIn(self.tag + '越权', names)

    def test_create_invalid_folder_ids_400(self):
        for bad in ('x', [0], ['a'], [self.fa, self.fa]):
            r = self.client.post('/api/mcp/clients', headers=self.auth(),
                                 json={'name': self.tag + '坏', 'folder_ids': bad})
            self.assertEqual(r.status_code, 400,
                             f'{bad}: {r.get_data(as_text=True)}')

    def test_create_unauthenticated_401(self):
        r = self.client.post('/api/mcp/clients',
                             json={'folder_ids': [self.fa]})
        self.assertEqual(r.status_code, 401)

    def test_pairing_approve_with_scope_claim_limited(self):
        p = self.start_pairing()
        r = self.client.post(f"/api/mcp/pairing/{p['user_code']}/approve",
                             headers=self.auth(),
                             json={'permissions': {'read': True},
                                   'folder_ids': [self.fa]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['pairing'].get('folder_ids'), [self.fa])
        r = self.client.post('/api/mcp/pairing/poll',
                             json={'device_secret': p['device_secret']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertEqual(body.get('folder_ids'), [self.fa])
        token = body['token']
        out = self.call(token, 'get_note', {'key': str(self.docs['a'])})
        self.assertIn(self.tag + '正文a', out.get('content') or '')
        out = self.call(token, 'get_note', {'key': str(self.docs['b'])})
        self.assertNotIn(self.tag + '正文b', json.dumps(out, ensure_ascii=False))
        # 列表里也能看到范围
        r = self.client.get('/api/mcp/clients', headers=self.auth())
        scopes = [c['folder_ids'] for c in r.get_json()['clients']]
        self.assertIn([self.fa], scopes)

    def test_pairing_approve_others_folder_400_stays_pending(self):
        p = self.start_pairing()
        r = self.client.post(f"/api/mcp/pairing/{p['user_code']}/approve",
                             headers=self.auth(),
                             json={'folder_ids': [self.fc]})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.post('/api/mcp/pairing/poll',
                             json={'device_secret': p['device_secret']})
        self.assertEqual(r.status_code, 202)
        # 改选自己的夹还能批
        r = self.client.post(f"/api/mcp/pairing/{p['user_code']}/approve",
                             headers=self.auth(),
                             json={'folder_ids': [self.fa]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_pairing_approve_no_scope_means_all(self):
        p = self.start_pairing()
        r = self.client.post(f"/api/mcp/pairing/{p['user_code']}/approve",
                             headers=self.auth(), json={})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/mcp/pairing/poll',
                             json={'device_secret': p['device_secret']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json().get('folder_ids'), [])
        out = self.call(r.get_json()['token'], 'get_note',
                        {'key': str(self.docs['b'])})
        self.assertIn(self.tag + '正文b', out.get('content') or '')
