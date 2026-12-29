# -*- coding: utf-8 -*-
"""2026-12-29 yao 真机两件：
① 扫描件 PDF（无文字层）导入被赶去拍照扫描——应自动 OCR 进正文；
② docs 上传 PDF/PPTX 只写附件占位正文——应走同一抽取链进正文。
真实文件端到端：造扫描件/文字层 PDF、PPTX、DOCX 走抽取链断言正文。"""
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DB_HOST', '127.0.0.1')

FONT = '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc'
LINES = ['知屿学习笔记', '好好学习天天向上', '春江潮水连海平', '海上明月共潮生']


def _text_png():
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (1200, 1600), 'white')
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 40, index=2)
    y = 150
    for line in LINES:
        draw.text((100, y), line, fill='black', font=font)
        y += 110
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _scanned_pdf(path, pages=1):
    import pymupdf
    from PIL import Image
    buf = io.BytesIO()
    Image.open(io.BytesIO(_text_png())).save(buf, format='JPEG', quality=85)
    jpg = buf.getvalue()  # 真实扫描件是 JPEG 压缩，别造 5MB+ 的假文件
    doc = pymupdf.open()
    for _ in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=jpg)
    doc.save(path)
    doc.close()


class ScannedPdfOcrTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_scanned_pdf_auto_ocr(self):
        from routes import import_routes as ir
        path = os.path.join(self.dir, 'scan.pdf')
        _scanned_pdf(path)
        meta = {}
        md, err = ir._extract(path, 'pdf', meta=meta)
        self.assertIsNone(err)
        self.assertIn('知屿学习笔记', md.replace(' ', ''))
        self.assertIn('好好学习', md.replace(' ', ''))
        self.assertEqual(meta.get('method'), 'ocr')
        self.assertEqual(meta.get('ocr_pages'), [1])

    def test_mixed_pdf_text_and_scanned_pages(self):
        import pymupdf
        from routes import import_routes as ir
        path = os.path.join(self.dir, 'mixed.pdf')
        doc = pymupdf.open()
        p1 = doc.new_page()
        p1.insert_text((72, 72), 'Electronic page text here')
        p2 = doc.new_page(width=595, height=842)
        p2.insert_image(p2.rect, stream=_text_png())
        doc.save(path)
        doc.close()
        meta = {}
        md, err = ir._extract(path, 'pdf', meta=meta)
        self.assertIsNone(err)
        self.assertIn('Electronic page', md)
        self.assertIn('知屿学习笔记', md.replace(' ', ''))
        self.assertEqual(meta.get('method'), 'mixed')

    def test_blank_pdf_error_is_honest_not_photo_scan(self):
        import pymupdf
        from routes import import_routes as ir
        path = os.path.join(self.dir, 'blank.pdf')
        doc = pymupdf.open()
        doc.new_page()
        doc.save(path)
        doc.close()
        md, err = ir._extract(path, 'pdf')
        self.assertEqual(md, '')
        self.assertTrue(err)
        self.assertNotIn('拍照扫描', err)


class AttachmentExtractTest(unittest.TestCase):
    """docs 上传入口的附件正文生成：可抽取格式进正文，不再占位。"""

    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_pptx_attachment_content_has_text(self):
        from pptx import Presentation
        from routes import docs_routes as dr
        path = os.path.join(self.dir, 't.pptx')
        p = Presentation()
        s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text = '透析原理'
        s.placeholders[1].text = '半透膜交换溶质'
        p.save(path)
        content, fmt, extracted, meta = dr._attachment_content(
            'pptx', path, 'attachments/x.pptx', user_id=None)
        self.assertIn('透析原理', content)
        self.assertIn('半透膜', content)
        self.assertNotIn('这是一篇', content)
        self.assertEqual(fmt, 'md')
        self.assertIn('透析原理', extracted)

    def test_scanned_pdf_attachment_content_ocr(self):
        from routes import docs_routes as dr
        path = os.path.join(self.dir, 'scan.pdf')
        _scanned_pdf(path)
        content, fmt, extracted, meta = dr._attachment_content(
            'pdf', path, 'attachments/x.pdf', user_id=None)
        self.assertIn('知屿学习笔记', content.replace(' ', ''))
        self.assertEqual(fmt, 'md')
        self.assertEqual(meta.get('method'), 'ocr')

    def test_docx_attachment_headings_and_image(self):
        import docx
        from PIL import Image
        from routes import docs_routes as dr
        img_path = os.path.join(self.dir, 'red.png')
        Image.new('RGB', (200, 100), (255, 0, 0)).save(img_path)
        path = os.path.join(self.dir, 't.docx')
        d = docx.Document()
        d.add_heading('章节标题', 1)
        d.add_paragraph('正文段落内容')
        d.add_picture(img_path)
        d.save(path)
        content, fmt, extracted, meta = dr._attachment_content(
            'docx', path, 'attachments/x.docx', user_id=None)
        self.assertIn('章节标题', content)
        self.assertIn('正文段落内容', content)
        # 图片进正文（站内地址），不是占位说明
        self.assertIn('![', content)
        self.assertIn('/uploads/', content)

    def test_zip_attachment_placeholder_honest(self):
        from routes import docs_routes as dr
        path = os.path.join(self.dir, 't.zip')
        with open(path, 'wb') as f:
            f.write(b'PK\x03\x04' + b'\x00' * 50)
        content, fmt, extracted, meta = dr._attachment_content(
            'zip', path, 'attachments/x.zip', user_id=None)
        self.assertEqual(fmt, 'zip')
        self.assertIn('附件', content)


if __name__ == '__main__':
    unittest.main()


class BackfillScriptTest(unittest.TestCase):
    def test_update_sql_like_percent_escaped(self):
        # 首跑生产实测：谓词 LIKE % 与 %s 占位符打架，两表更新全失败
        import importlib.util
        import io as _io
        from routes import docs_routes as dr
        spec = importlib.util.spec_from_file_location(
            'backfill_placeholder',
            os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))),
                'scripts', 'backfill_attachment_placeholder.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        orig = dr._attachment_content
        dr._attachment_content = lambda *a, **k: (
            '正文', 'md', '正文', {'method': 'ocr'})
        # 附件文件要真存在
        with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as f:
            f.write(b'%PDF-fake')
            att_path = f.name
        import config
        rel = os.path.relpath(att_path, config.UPLOAD_FOLDER)
        calls = []

        class FakeCur:
            rowcount = 1

            def execute(self, sql, params):
                # pymysql 会按 %s 数参数：这里模拟其格式化校验
                sql % tuple('x' for _ in params)
                calls.append(sql)

        try:
            row = {'id': 1, 'user_id': 1, 'title': 't', 'content': '占位',
                   'extracted_md': None, 'format': 'pdf', 'attachment': rel}
            ok, msg = mod.backfill_one(FakeCur(), row, _io.StringIO())
        finally:
            dr._attachment_content = orig
            os.remove(att_path)
        self.assertTrue(ok, msg)
        self.assertEqual(len(calls), 2)


class OcrQualityGateTest(unittest.TestCase):
    def test_handwriting_garbage_suspect_print_not(self):
        from routes import import_routes as ir
        garbage = ('AEA (tka, A REAR Mea 7 dy Be, ya3y , BARRA = 46 EMR '
                   'BORA F BIR UR 4 x=] PYebB | y=27 Yo20_ $ = ; 2 AP UR AY')
        self.assertTrue(ir._ocr_suspect(garbage))
        printed = '知屿学习笔记好好学习天天向上春江潮水连海平海上明月共潮生' * 3
        self.assertFalse(ir._ocr_suspect(printed))
        english = ('The quick brown fox jumps over the lazy dog and '
                   'runs through the forest every morning ') * 2
        self.assertFalse(ir._ocr_suspect(english))
