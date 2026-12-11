# -*- coding: utf-8 -*-
"""MCP 扫码配对（2026-12-12）真实路径测试。

覆盖：未确认 poll 拿不到钥匙、确认后领取且能调工具、领取一次性、
过期码作废、拒绝后 403、只读领取的钥匙不能发布、撤销后失效、
skill 文件含 www 地址与配对步骤且无密钥、确认页须登录、
用户确认时可降档权限、审计有记录。
"""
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


class TestMcpPairing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcpp' + secrets.token_hex(4)
        self.codes = []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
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
                cur.execute("DELETE FROM mcp_audit_logs WHERE user_id=%s",
                            (self.u1,))
                cur.execute("DELETE FROM note_drafts WHERE user_id=%s",
                            (self.u1,))
                cur.execute("DELETE FROM mcp_tokens WHERE user_id=%s",
                            (self.u1,))
                cur.execute("DELETE FROM docs WHERE user_id=%s", (self.u1,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (self.u1,))
                cur.execute("DELETE FROM users WHERE id=%s", (self.u1,))
            conn.commit()
        finally:
            conn.close()

    def auth(self):
        return {'Authorization': 'Bearer ' + self.t1}

    def start(self, perms=None, name=None):
        r = self.client.post('/api/mcp/pairing/start', json={
            'client_name': name or (self.tag + '助手'),
            'permissions': perms or {'read': True}})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()
        self.codes.append(data['user_code'])
        return data

    def poll(self, secret):
        return self.client.post('/api/mcp/pairing/poll',
                                json={'device_secret': secret})

    def call_tool(self, name, args, token):
        return self.client.post(
            '/api/mcp', headers={'Authorization': 'Bearer ' + token}, json={
                'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                'params': {'name': name, 'arguments': args}})

    def test_unconfirmed_gets_no_key_then_approve_claim_use(self):
        p = self.start()
        self.assertIn('www.zhiyur.cn', p['qr_payload'])
        r = self.poll(p['device_secret'])
        self.assertEqual(r.status_code, 202)
        self.assertNotIn('token', r.get_json())
        # 确认页须登录
        r = self.client.get(f"/api/mcp/pairing/{p['user_code']}")
        self.assertEqual(r.status_code, 401)
        r = self.client.get(f"/api/mcp/pairing/{p['user_code']}",
                            headers=self.auth())
        self.assertEqual(r.status_code, 200)
        pairing = r.get_json()['pairing']
        self.assertEqual(pairing['client_name'], self.tag + '助手')
        self.assertTrue(pairing['permissions']['read'])
        self.assertFalse(pairing['permissions']['publish'])
        # 用户确认（输码容错：小写无横线也认）
        code = p['user_code'].replace('-', '').lower()
        r = self.client.post(f'/api/mcp/pairing/{code}/approve',
                             headers=self.auth(), json={})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.poll(p['device_secret'])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        token = r.get_json()['token']
        self.assertTrue(token.startswith('zhiyu_'))
        # 领取一次性：再 poll 拿不到第二把
        r = self.poll(p['device_secret'])
        self.assertEqual(r.status_code, 410)
        # 钥匙真能调工具
        r = self.call_tool('list_folders', {}, token)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()['result']['isError'])
        # 只读钥匙不能建草稿/发布
        r = self.call_tool('create_note',
                           {'title': 'x', 'content': 'y'}, token)
        self.assertTrue(r.get_json()['result']['isError'])
        # 撤销后立刻失效
        r = self.client.get('/api/mcp/clients', headers=self.auth())
        cid = r.get_json()['clients'][0]['id']
        r = self.client.post(f'/api/mcp/clients/{cid}/revoke',
                             headers=self.auth())
        self.assertEqual(r.status_code, 200)
        r = self.call_tool('list_folders', {}, token)
        self.assertEqual(r.status_code, 401)
        # 审计有配对记录
        r = self.client.get('/api/mcp/audit', headers=self.auth())
        tools = [x['tool_name'] for x in r.get_json()['logs']]
        self.assertIn('pairing_approved', tools)
        self.assertIn('pairing_claimed', tools)

    def test_deny_and_expired(self):
        p = self.start()
        r = self.client.post(f"/api/mcp/pairing/{p['user_code']}/deny",
                             headers=self.auth(), json={})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.poll(p['device_secret']).status_code, 403)
        # 过期：把 expires_at 拨到过去
        p2 = self.start()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE mcp_pairings SET expires_at=NOW()-INTERVAL 1 MINUTE "
                    "WHERE user_code=%s", (p2['user_code'],))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self.poll(p2['device_secret']).status_code, 410)
        r = self.client.post(f"/api/mcp/pairing/{p2['user_code']}/approve",
                             headers=self.auth(), json={})
        self.assertEqual(r.status_code, 410)

    def test_user_can_downgrade_permissions_at_approve(self):
        p = self.start(perms={'read': True, 'draft': True, 'publish': True})
        r = self.client.post(
            f"/api/mcp/pairing/{p['user_code']}/approve",
            headers=self.auth(),
            json={'permissions': {'read': True, 'draft': False,
                                  'publish': False}})
        self.assertEqual(r.status_code, 200)
        r = self.poll(p['device_secret'])
        self.assertEqual(r.status_code, 200)
        perms = r.get_json()['permissions']
        self.assertFalse(perms['draft'])
        self.assertFalse(perms['publish'])

    def test_skill_file(self):
        r = self.client.get('/api/mcp/skill')
        self.assertEqual(r.status_code, 200)
        text = r.get_data(as_text=True)
        self.assertIn('https://www.zhiyur.cn/api/mcp', text)
        self.assertIn('/pairing/start', text)
        self.assertIn('/pairing/poll', text)
        self.assertIn('search_notes', text)
        self.assertNotIn('zhiyu_', text.split('Bearer')[0][-20:])


if __name__ == '__main__':
    unittest.main()
