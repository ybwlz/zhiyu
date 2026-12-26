# -*- coding: utf-8 -*-
"""2026-12-26 网页导入导出二轮：导出图片跟随/导入结构保真（纯单元，不连库）。

核真发现：
- 笔记正文里的站内图片是 /uploads/... 形态，pandoc 在临时目录里按
  绝对路径找不到，整篇导出 docx/pdf/pptx 直接失败且英文报错透给用户。
- markitdown 没装 docx 附件依赖，实际走 python-docx 兜底：标题层级、
  表格结构全丢（表格拼成竖线文本行）。
- HTML 导入的相对路径图片（a.png）在笔记里是死链，没明说。
"""
import io
import os
import struct
import sys
import unittest
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _png_bytes():
    raw = b'\x00\xff\x00\x00'
    def chunk(t, d):
        c = t + d
        return struct.pack('>I', len(d)) + c + struct.pack('>I', zlib.crc32(c) & 0xffffffff)
    ihdr = struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr)
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


class ExportImageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from config import UPLOAD_FOLDER
        cls.img_dir = os.path.join(UPLOAD_FOLDER, 'images')
        os.makedirs(cls.img_dir, exist_ok=True)
        cls.img_name = 'test-import2-exp.png'
        with open(os.path.join(cls.img_dir, cls.img_name), 'wb') as f:
            f.write(_png_bytes())

    @classmethod
    def tearDownClass(cls):
        try:
            os.remove(os.path.join(cls.img_dir, cls.img_name))
        except OSError:
            pass

    def test_site_image_embedded_in_docx(self):
        from routes.notes_routes import _convert_markdown
        md = '# 题\n\n![图](/uploads/images/%s)\n\n正文\n' % self.img_name
        data, err = _convert_markdown(md, 'docx')
        self.assertIsNone(err)
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertTrue([n for n in names if 'word/media/' in n],
                        '站内图片应嵌进 docx: %s' % names)

    def test_signed_site_image_embedded(self):
        from routes.notes_routes import _convert_markdown
        md = '![图](/uploads/images/%s?exp=9999999999&sig=abc)\n\n正文\n' % self.img_name
        data, err = _convert_markdown(md, 'docx')
        self.assertIsNone(err)
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        self.assertTrue([n for n in names if 'word/media/' in n])

    def test_missing_image_does_not_kill_export(self):
        from routes.notes_routes import _convert_markdown
        md = '# 题\n\n![失效图](/uploads/images/no-such-xyz.png)\n\n正文还在\n'
        data, err = _convert_markdown(md, 'docx')
        self.assertIsNone(err, '图片失效不能让整篇导不出: %s' % err)
        xml = zipfile.ZipFile(io.BytesIO(data)).read('word/document.xml').decode('utf-8')
        self.assertIn('正文还在', xml)
        self.assertIn('失效图', xml, '失效图片要留占位说明')

    def test_convert_error_is_human(self):
        # pandoc 报错不许把英文/路径透给用户
        from routes.notes_routes import _convert_markdown
        import routes.notes_routes as nr
        orig = nr._pandoc_bin
        nr._pandoc_bin = lambda: '/bin/false'
        try:
            # _convert_markdown 内部直接取 pandoc 路径，改 env 模拟失败
            os.environ['PANDOC_BIN'] = '/bin/false'
            data, err = _convert_markdown('# 题\n\n正文\n', 'docx')
        finally:
            os.environ.pop('PANDOC_BIN', None)
            nr._pandoc_bin = orig
        self.assertIsNone(data)
        self.assertNotIn('/bin/false', err or '')
        self.assertNotIn('pandoc:', err or '')


class ImportStructureTest(unittest.TestCase):
    def test_docx_fallback_keeps_headings_and_table(self):
        import docx
        from routes.import_routes import extract_file_bytes
        d = docx.Document()
        d.add_heading('大标题', 1)
        d.add_heading('小节', 2)
        d.add_paragraph('正文段落')
        t = d.add_table(rows=2, cols=2)
        t.cell(0, 0).text = '甲'
        t.cell(0, 1).text = '乙'
        t.cell(1, 0).text = '1'
        t.cell(1, 1).text = '2'
        buf = io.BytesIO()
        d.save(buf)
        md, err = extract_file_bytes(buf.getvalue(), '讲义.docx')
        self.assertIsNone(err)
        self.assertIn('# 大标题', md)
        self.assertIn('## 小节', md)
        self.assertIn('| 甲 | 乙 |', md)
        self.assertIn('| --- | --- |', md)

    def test_html_relative_image_not_dead_link(self):
        from routes.import_routes import extract_file_bytes
        html = '<html><body><h1>题</h1><img src="a.png" alt="示意图"><p>文</p></body></html>'
        md, err = extract_file_bytes(html.encode(), '页.html')
        self.assertIsNone(err)
        self.assertNotIn('](a.png)', md, '相对路径图片在笔记里是死链')
        self.assertIn('示意图', md)


if __name__ == '__main__':
    unittest.main()
