# -*- coding: utf-8 -*-
"""配对二维码服务器直接出图（2026-12-14 yao 实测反馈）。

对方 agent 不该为展示二维码去装 qrcode 库：start 响应带
qr_image_url，服务器生成黑点白底 PNG；只对有效未过期配对码出图，
过期/不存在 404；skill 与 instructions 明说不用装任何库。
"""
import io
import secrets
import unittest

from db import get_conn


class TestMcpPairingQrImage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcpqr' + secrets.token_hex(4)
        self.codes = []

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for code in self.codes:
                    cur.execute(
                        "DELETE FROM mcp_pairings WHERE user_code=%s",
                        (code,))
            conn.commit()
        finally:
            conn.close()

    def start(self):
        r = self.client.post('/api/mcp/pairing/start', json={
            'client_name': self.tag + '助手',
            'permissions': {'read': True}})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()
        self.codes.append(data['user_code'])
        return data

    def test_start_returns_qr_image_url_and_png_scannable_shape(self):
        p = self.start()
        self.assertIn('qr_image_url', p)
        self.assertTrue(
            p['qr_image_url'].endswith(
                f"/api/mcp/pairing/{p['user_code']}/qr.png"),
            p['qr_image_url'])
        self.assertIn('不用装', p.get('instructions', ''))
        # 免登录取图
        path = p['qr_image_url'].split('www.zhiyur.cn', 1)[-1]
        r = self.client.get(path)
        self.assertEqual(r.status_code, 200)
        self.assertIn('image/png', r.content_type)
        body = r.get_data()
        self.assertTrue(body.startswith(b'\x89PNG\r\n\x1a\n'))
        from PIL import Image
        img = Image.open(io.BytesIO(body)).convert('L')
        self.assertGreaterEqual(img.width, 200)
        self.assertEqual(img.width, img.height)
        # 黑点白底：四角静区为白，图中有足够黑模块
        self.assertGreater(img.getpixel((2, 2)), 200)
        # Pillow 13 起 getdata 已弃用（14 移除），用新名、旧版回退
        pixels = (img.get_flattened_data()
                  if hasattr(img, 'get_flattened_data') else img.getdata())
        dark = sum(1 for px in pixels if px < 80)
        self.assertGreater(dark / (img.width * img.height), 0.15)
        # 图里不许带 device_secret（响应体是图片，天然不带；再核头）
        self.assertNotIn(p['device_secret'].encode(), body)

    def test_expired_and_missing_code_404(self):
        p = self.start()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE mcp_pairings SET expires_at="
                    "NOW() - INTERVAL 1 MINUTE WHERE user_code=%s",
                    (p['user_code'],))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get(f"/api/mcp/pairing/{p['user_code']}/qr.png")
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/mcp/pairing/ZZZZ-ZZZZ/qr.png')
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/mcp/pairing/not-a-code/qr.png')
        self.assertEqual(r.status_code, 404)

    def test_skill_says_no_qr_library_needed(self):
        r = self.client.get('/skill/zhiyu-skill.md')
        self.assertEqual(r.status_code, 200)
        md = r.get_data(as_text=True)
        self.assertIn('qr_image_url', md)
        self.assertIn('不用装', md)
        self.assertIn('verify_url', md)
        self.assertIn('user_code', md)


if __name__ == '__main__':
    unittest.main()
