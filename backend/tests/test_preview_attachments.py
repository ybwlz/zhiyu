# -*- coding: utf-8 -*-
"""附件预览覆盖：attachments/ 下 PDF/Office 也能走 /api/preview 解析，
路径遍历/外链一律拒绝。跑法：venv/bin/python -m pytest tests/test_preview_attachments.py -v（不连 DB）"""
import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from flask import Flask
from routes import preview_routes as pr
_app = Flask(__name__)

class ResolveSourceTest(unittest.TestCase):
    def setUp(self):
        self.ctx = _app.app_context(); self.ctx.push()
        self.tmp = tempfile.TemporaryDirectory()
        self.old = pr.UPLOAD_FOLDER
        pr.UPLOAD_FOLDER = self.tmp.name
        for d in ('imports', 'attachments'):
            os.makedirs(os.path.join(self.tmp.name, d))
            with open(os.path.join(self.tmp.name, d, '0123456789abcdef.pdf'), 'wb') as f:
                f.write(b'%PDF-fake')
    def tearDown(self):
        self.ctx.pop()
        pr.UPLOAD_FOLDER = self.old
        self.tmp.cleanup()
    def test_imports_and_attachments_both_resolve(self):
        for att in ('imports/0123456789abcdef.pdf', 'attachments/0123456789abcdef.pdf'):
            res, err = pr._resolve_source({'attachment': att})
            self.assertIsNone(err, att)
            self.assertEqual(res[0], 'pdf')
            self.assertTrue(os.path.isfile(res[1]))
    def test_traversal_and_foreign_rejected(self):
        for att in ('../0123456789abcdef.pdf', 'attachments/../../etc/passwd',
                    'https://evil.example/x.pdf', 'attachments/nothex.pdf', ''):
            res, err = pr._resolve_source({'attachment': att})
            self.assertIsNone(res, att)
            self.assertIsNotNone(err, att)

if __name__ == '__main__':
    unittest.main()
