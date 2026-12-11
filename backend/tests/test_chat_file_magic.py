# -*- coding: utf-8 -*-
"""聊天文件上传的魔数校验（messages_routes._save_chat_file）。

只测纯函数，不连数据库、不起服务：
    cd backend && venv/bin/python -m pytest tests/test_chat_file_magic.py -v

背景（2026-12-02，yao 实报）：群设置页换头像时，相册选图经
pickImage(imageQuality: 70) 重压成 JPEG，但文件名仍保留原 .png
后缀；旧逻辑以后缀验魔数，后缀 png + JPEG 内容直接报
“文件损坏或不是真正的 png 文件”。修法：图片按魔数识别真实格式，
保存后缀以内容为准；内容完全不认时才报损坏。
"""
import io
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import routes.messages_routes as mr  # noqa: E402


class _FakeFile:
    """werkzeug FileStorage 的最小替身：filename/stream/save/mimetype。"""

    def __init__(self, filename, data, mimetype=''):
        self.filename = filename
        self.stream = io.BytesIO(data)
        self.mimetype = mimetype
        self.saved_path = None

    def save(self, dst):
        with open(dst, 'wb') as f:
            f.write(self.stream.getvalue())
        self.saved_path = dst


# 各格式的真实文件头（只验前 12 字节，内容体用 0 填充即可）。
PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 100
JPG = b'\xff\xd8\xff\xe0' + b'\x00' * 100
GIF = b'GIF89a' + b'\x00' * 100
WEBP = b'RIFF\x64\x00\x00\x00WEBP' + b'\x00' * 100
PDF = b'%PDF-1.7\n' + b'\x00' * 100
ZIP = b'PK\x03\x04' + b'\x00' * 100
GARBAGE = b'this is not an image at all........'


class TestChatFileMagic(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._real_upload = mr.UPLOAD_FOLDER
        mr.UPLOAD_FOLDER = self.tmp

    def tearDown(self):
        mr.UPLOAD_FOLDER = self._real_upload
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _save(self, filename, data):
        return mr._save_chat_file(_FakeFile(filename, data))

    def test_png_name_jpeg_content_saves_as_jpg(self):
        """yao 的原案：.png 文件名 + JPEG 内容 → 存成 .jpg，不报错。"""
        meta, err = self._save('screenshot.png', JPG)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.jpg'), meta['url'])
        self.assertEqual(meta['name'], 'screenshot.png')
        self.assertTrue(os.path.exists(
            os.path.join(self.tmp, 'chat', meta['url'].split('?')[0].rsplit('/', 1)[-1])))

    def test_real_png_stays_png(self):
        meta, err = self._save('a.png', PNG)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.png'))

    def test_real_jpg_stays_jpg(self):
        meta, err = self._save('b.jpg', JPG)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.jpg'))

    def test_jpg_name_png_content_saves_as_png(self):
        meta, err = self._save('c.jpg', PNG)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.png'))

    def test_gif_and_webp_detected(self):
        meta, err = self._save('d.png', GIF)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.gif'))
        meta, err = self._save('e.jpg', WEBP)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.webp'))

    def test_garbage_content_still_rejected(self):
        """内容完全不认、确实损坏时，才报那句错。"""
        meta, err = self._save('f.png', GARBAGE)
        self.assertIsNone(meta)
        self.assertEqual(err, '文件损坏或不是真正的 png 文件')

    def test_pdf_named_png_rejected(self):
        """内容是 PDF、后缀是 png：不是图片，照样拒。"""
        meta, err = self._save('g.png', PDF)
        self.assertIsNone(meta)
        self.assertEqual(err, '文件损坏或不是真正的 png 文件')

    def test_non_image_paths_unchanged(self):
        """非图片走老路：PDF/ZIP 魔数对上就过，对不上就拒。"""
        meta, err = self._save('h.pdf', PDF)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.pdf'))
        meta, err = self._save('i.docx', ZIP)
        self.assertIsNone(err)
        self.assertTrue(meta['url'].split('?')[0].endswith('.docx'))
        meta, err = self._save('j.pdf', GARBAGE)
        self.assertIsNone(meta)
        self.assertEqual(err, '文件损坏或不是真正的 pdf 文件')


if __name__ == '__main__':
    unittest.main()
