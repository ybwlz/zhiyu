# -*- coding: utf-8 -*-
"""2026-12-29 真机：生产解析库全没装，PPTX 导入报「可能已损坏」。
解析组件缺失必须明说服务器的问题，不许伪装成文件损坏；
真实 PPTX/DOCX/XLSX/PDF 必须真能提取。"""
import os, sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
os.environ.setdefault('DB_HOST', '127.0.0.1')
from routes import import_routes as ir

class ParserMissingTest(unittest.TestCase):
    def test_pptx_parser_missing_not_damaged(self):
        with tempfile.NamedTemporaryFile(suffix='.pptx', delete=False) as f:
            f.write(b'PK\x03\x04' + b'\x00' * 100); path = f.name
        try:
            with mock.patch.object(ir, '_extract_markitdown',
                                   side_effect=ImportError('No module named markitdown')), \
                 mock.patch.dict(ir._FALLBACKS,
                                 {'pptx': mock.Mock(side_effect=ImportError('No module named pptx'))}):
                md, err = ir._extract(path, 'pptx')
            self.assertEqual(md, '')
            self.assertEqual(err, ir._ERR_PARSER_MISSING)
        finally:
            os.remove(path)

    def test_real_pptx_docx_xlsx_pdf_extract(self):
        from pptx import Presentation
        import docx, openpyxl, pymupdf
        d = tempfile.mkdtemp()
        p = Presentation(); s = p.slides.add_slide(p.slide_layouts[1])
        s.shapes.title.text = '透析原理'; s.placeholders[1].text = '半透膜交换'
        p.save(os.path.join(d, 't.pptx'))
        doc = docx.Document(); doc.add_heading('标题', 1); doc.add_paragraph('正文')
        doc.save(os.path.join(d, 't.docx'))
        wb = openpyxl.Workbook(); wb.active['A1'] = '分数'; wb.save(os.path.join(d, 't.xlsx'))
        pdf = pymupdf.open(); pdf.new_page().insert_text((72, 72), 'Hello PDF')
        pdf.save(os.path.join(d, 't.pdf'))
        for ext, needle in [('pptx', '透析原理'), ('docx', '正文'),
                            ('xlsx', '分数'), ('pdf', 'Hello PDF')]:
            md, err = ir._extract(os.path.join(d, 't.' + ext), ext)
            self.assertIsNone(err, ext)
            self.assertIn(needle, md, ext)

if __name__ == '__main__':
    unittest.main()
