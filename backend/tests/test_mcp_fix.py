# -*- coding: utf-8 -*-
"""MCP 接入修复定向测试（yao 实测反馈四条，真实 HTTP 路径）。

1. 接入地址带 www（证书只有 www，裸域 TLS 主机名不匹配）；
2. CORS 按 Origin 动态校验：正式域名通、本机任意端口通、陌生站不通；
3. GET /api/mcp 不再 405：带钥匙开 SSE 流，没钥匙 401；
4. Accept 头缺失/不规范不 406，POST 照常通；只要 SSE 的回 SSE 帧。
"""
import json
import os
import secrets
import unittest

from db import get_conn


class TestMcpFix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        from cors_policy import apply_cors
        app = Flask(__name__)
        apply_cors(app)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcpfix' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash, "
                    "nickname, role, points) VALUES (%s, %s, 'x', %s, "
                    "'user', 0)",
                    (self.tag, f'{self.tag}@t.local', self.tag))
                self.uid = cur.lastrowid
                self.token = 'tok_' + secrets.token_hex(16)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (self.token, self.uid))
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (self.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (self.uid,))
            conn.commit()
        finally:
            conn.close()

    def _init_body(self):
        return {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                'params': {'protocolVersion': '2025-03-26',
                           'capabilities': {},
                           'clientInfo': {'name': 't', 'version': '1'}}}

    # 1. 文档/页面地址带 www
    def test_docs_address_has_www(self):
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, '..', '..', 'docs', 'mcp.md'),
                  encoding='utf-8') as f:
            doc = f.read()
        self.assertIn('https://www.zhiyur.cn/api/mcp', doc)
        self.assertNotIn('https://zhiyur.cn/api/mcp', doc)

    # 2. CORS 动态校验
    def test_cors_official_and_local_any_port(self):
        for origin in ('https://www.zhiyur.cn', 'https://zhiyur.cn',
                       'http://127.0.0.1:5173', 'http://127.0.0.1:9999',
                       'http://localhost:3000'):
            r = self.client.options('/api/mcp', headers={
                'Origin': origin,
                'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'authorization,content-type'})
            self.assertEqual(
                r.headers.get('Access-Control-Allow-Origin'), origin, origin)

    def test_cors_stranger_rejected(self):
        for origin in ('https://evil.example', 'https://www.zhiyur.cn.evil.example',
                       'http://zhiyur.cn.evil.example'):
            r = self.client.options('/api/mcp', headers={
                'Origin': origin,
                'Access-Control-Request-Method': 'POST',
                'Access-Control-Request-Headers': 'authorization'})
            self.assertIsNone(
                r.headers.get('Access-Control-Allow-Origin'), origin)

    # 3. GET 开 SSE 流，不再 405
    def test_get_opens_sse_stream(self):
        r = self.client.get(
            '/api/mcp', buffered=False,
            headers={'Authorization': 'Bearer ' + self.token,
                     'Accept': 'text/event-stream'})
        try:
            self.assertEqual(r.status_code, 200)
            self.assertIn('text/event-stream', r.content_type)
            first = next(iter(r.response)).decode()
            self.assertIn('zhiyu-mcp stream open', first)
        finally:
            r.close()

    def test_get_without_token_401_not_405(self):
        r = self.client.get('/api/mcp',
                            headers={'Accept': 'text/event-stream'})
        self.assertEqual(r.status_code, 401)

    # 4. Accept 缺失/不规范不 406
    def test_post_without_accept_header(self):
        r = self.client.post(
            '/api/mcp', json=self._init_body(),
            headers={'Authorization': 'Bearer ' + self.token, 'Accept': ''})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['result']['serverInfo']['name'],
                         'zhiyu-mcp')

    def test_post_with_odd_accept_header(self):
        r = self.client.post(
            '/api/mcp', json=self._init_body(),
            headers={'Authorization': 'Bearer ' + self.token,
                     'Accept': 'text/html'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_post_sse_only_accept_gets_sse_frame(self):
        r = self.client.post(
            '/api/mcp', json=self._init_body(),
            headers={'Authorization': 'Bearer ' + self.token,
                     'Accept': 'text/event-stream'})
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/event-stream', r.content_type)
        data = [ln for ln in r.get_data(as_text=True).splitlines()
                if ln.startswith('data: ')][0][6:]
        self.assertEqual(json.loads(data)['result']['serverInfo']['name'],
                         'zhiyu-mcp')

    def test_post_without_json_content_type(self):
        r = self.client.post(
            '/api/mcp', data=json.dumps(self._init_body()),
            content_type='text/plain',
            headers={'Authorization': 'Bearer ' + self.token})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
