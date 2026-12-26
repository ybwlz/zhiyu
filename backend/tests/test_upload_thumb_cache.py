# -*- coding: utf-8 -*-
"""缩略图与缓存口径（2026-12-27 网页性能批）真实路径测试。

列表页此前拉原图当缩略图：/uploads/<rel>?w=96 应按显示尺寸封顶生成
缩略图并缓存；权限口径不变（私有图加 w 也不能绕过签名）；公开图长缓存；
/api/ 动态数据默认 no-store（此前名单外接口落 public, max-age=600，
私有消息/通知可能进共享缓存且浏览器 10 分钟不更新）。
"""
import io
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402


class UploadThumbCacheTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        cls.files = []

    @classmethod
    def tearDownClass(cls):
        for rel in cls.files:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, rel))
            except OSError:
                pass

    def _write_big_png(self, rel):
        from PIL import Image
        full = os.path.join(UPLOAD_FOLDER, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        # 噪点图保证原图体积明显大于缩略图
        img = Image.effect_noise((1200, 900), 80).convert('RGB')
        img.save(full, 'PNG')
        self.files.append(rel)
        return os.path.getsize(full)

    def test_public_avatar_thumb_capped_and_long_cache(self):
        rel = 'avatars/thumb-%s.png' % self.suffix
        orig_size = self._write_big_png(rel)
        r = self.client.get('/uploads/%s?w=96' % rel)
        self.assertEqual(r.status_code, 200)
        self.assertLess(len(r.data), orig_size // 4)
        from PIL import Image
        img = Image.open(io.BytesIO(r.data))
        self.assertLessEqual(img.width, 96)
        cc = r.headers.get('Cache-Control', '')
        self.assertIn('public', cc)
        self.assertIn('max-age=604800', cc)
        # 第二次命中缓存文件，结果一致
        r2 = self.client.get('/uploads/%s?w=96' % rel)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(len(r2.data), len(r.data))
        # 非法 w 回原图口径（不报错）
        r3 = self.client.get('/uploads/%s?w=99999' % rel)
        self.assertEqual(r3.status_code, 200)

    def test_thumb_does_not_bypass_private(self):
        rel = 'images/thumb-priv-%s.png' % self.suffix
        self._write_big_png(rel)
        r = self.client.get('/uploads/%s?w=96' % rel)
        self.assertEqual(r.status_code, 403)

    def test_api_default_no_store(self):
        r = self.client.get('/api/docs/types')
        self.assertEqual(r.status_code, 200)
        self.assertIn('no-store', r.headers.get('Cache-Control', ''))
        self.assertNotIn('public', r.headers.get('Cache-Control', ''))


if __name__ == '__main__':
    unittest.main()
