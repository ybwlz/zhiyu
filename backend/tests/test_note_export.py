# -*- coding: utf-8 -*-
"""对账第 25 步切片 3：笔记导出 docx/pdf（服务端转换）——失败测试先行。

POST /api/notes/<id>/export?format=docx|pdf：复用 /download 的权限/购买
校验；取原文 Markdown → pandoc 转 docx，pdf 再经 soffice 转；流式回
文件下载；转换失败原样透传错误；不落永久文件、不走配额、不动生产库。

覆盖：docx/pdf 各一真笔记导出成功（真转换链：pandoc + soffice 均须在
PATH 上）、未登录 401、不存在 404、私密他人 403、未开放下载 403、
仅预览未购买 402、格式非法/缺失 400、空正文 400、转换失败透传 502、
下载计数 +1。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_note_export.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建
的测试数据；不要在生产库上跑。
"""
import os
import secrets
import shutil
import sys
import unittest
import unittest.mock
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

CONTENT = '# 导出测试\n\n正文第一段 **加粗**。\n\n- 列表一项\n- 列表二项\n'


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '导出甲')", ('exp-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '导出乙')", ('exp-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                "visibility, downloadable, preview_only, price) "
                "VALUES ('note', '导出测试笔记', %s, %s, %s, %s, 'public', 1, 0, 0)",
                ('exp-doc-' + suffix, secrets.token_hex(8), CONTENT, uid_a))
            doc_pub = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                "visibility, downloadable, preview_only, price) "
                "VALUES ('note', '导出私密笔记', %s, %s, %s, %s, 'private', 1, 0, 0)",
                ('exp-doc-priv-' + suffix, secrets.token_hex(8), CONTENT, uid_a))
            doc_priv = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                "visibility, downloadable, preview_only, price) "
                "VALUES ('note', '导出未开放笔记', %s, %s, %s, %s, 'public', 0, 0, 0)",
                ('exp-doc-nodl-' + suffix, secrets.token_hex(8), CONTENT, uid_a))
            doc_nodl = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                "visibility, downloadable, preview_only, price) "
                "VALUES ('note', '导出收费笔记', %s, %s, %s, %s, 'public', 1, 1, 5)",
                ('exp-doc-pay-' + suffix, secrets.token_hex(8), CONTENT, uid_a))
            doc_pay = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                "visibility, downloadable, preview_only, price) "
                "VALUES ('note', '导出空笔记', %s, %s, %s, %s, 'public', 1, 0, 0)",
                ('exp-doc-empty-' + suffix, secrets.token_hex(8), '', uid_a))
            doc_empty = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                "visibility, downloadable, preview_only, price) "
                "VALUES ('note', '导出无标题笔记', %s, %s, %s, %s, 'public', 1, 0, 0)",
                ('exp-doc-plain-' + suffix, secrets.token_hex(8),
                 '没有标题的正文一段。\n\n第二段文字。\n', uid_a))
            doc_plain = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {
        'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b,
        'tok_a': tok_a, 'tok_b': tok_b,
        'doc_pub': doc_pub, 'doc_priv': doc_priv, 'doc_nodl': doc_nodl,
        'doc_pay': doc_pay, 'doc_empty': doc_empty, 'doc_plain': doc_plain,
    }


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for doc_id in (seed['doc_pub'], seed['doc_priv'], seed['doc_nodl'],
                           seed['doc_pay'], seed['doc_empty'], seed['doc_plain']):
                cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


def _downloads_count(doc_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT downloads_count FROM docs WHERE id=%s", (doc_id,))
            row = cur.fetchone()
            return row['downloads_count'] if row else None
    finally:
        conn.close()


class NoteExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    @unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                         'pandoc 不在 PATH 上，跳过真转换（环境缺件不是代码红）')
    def test_docx_success_real_conversion(self):
        """真笔记导出 docx 成功：真 pandoc 转换，zip 里 document.xml 含正文。"""
        before = _downloads_count(self.seed['doc_pub'])
        r = self.client.post(
            '/api/notes/%d/export?format=docx' % self.seed['doc_pub'],
            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertIn('application/vnd.openxmlformats-officedocument',
                      r.content_type)
        self.assertIn('.docx', r.headers.get('Content-Disposition', ''))
        self.assertTrue(r.data[:4] == b'PK\x03\x04', 'docx 应是 zip 魔数开头')
        import io
        z = zipfile.ZipFile(io.BytesIO(r.data))
        xml = z.read('word/document.xml').decode('utf-8')
        self.assertIn('正文第一段', xml)
        self.assertIn('列表一项', xml)
        self.assertEqual(_downloads_count(self.seed['doc_pub']), before + 1)

    @unittest.skipUnless(
        (os.environ.get('PANDOC_BIN') or shutil.which('pandoc'))
        and (os.environ.get('SOFFICE_BIN') or shutil.which('soffice')),
        'pandoc/soffice 不在 PATH 上，跳过真转换（pdf 需 pandoc→docx→soffice，环境缺件不是代码红）')
    def test_pdf_success_real_conversion(self):
        """真笔记导出 pdf 成功：pandoc→docx→soffice 真链，%PDF 魔数开头。"""
        r = self.client.post(
            '/api/notes/%d/export?format=pdf' % self.seed['doc_pub'],
            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertIn('application/pdf', r.content_type)
        self.assertIn('.pdf', r.headers.get('Content-Disposition', ''))
        self.assertTrue(r.data[:5] == b'%PDF-', 'pdf 应是 %PDF- 魔数开头')

    @unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                         'pandoc 不在 PATH 上，跳过真转换')
    def test_pptx_success_real_conversion(self):
        """真笔记导出 pptx 成功：pandoc 按标题分 slide，slide 里含正文。"""
        before = _downloads_count(self.seed['doc_pub'])
        r = self.client.post(
            '/api/notes/%d/export?format=pptx' % self.seed['doc_pub'],
            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertIn('application/vnd.openxmlformats-officedocument.'
                      'presentationml.presentation', r.content_type)
        self.assertIn('.pptx', r.headers.get('Content-Disposition', ''))
        self.assertTrue(r.data[:4] == b'PK\x03\x04', 'pptx 应是 zip 魔数开头')
        import io
        z = zipfile.ZipFile(io.BytesIO(r.data))
        slides = [n for n in z.namelist()
                  if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
        self.assertTrue(slides, 'pptx 应至少有一页 slide')
        xml = ''.join(z.read(n).decode('utf-8') for n in slides)
        self.assertIn('导出测试', xml)
        self.assertIn('正文第一段', xml)
        self.assertIn('列表一项', xml)
        self.assertEqual(_downloads_count(self.seed['doc_pub']), before + 1)

    @unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                         'pandoc 不在 PATH 上，跳过真转换')
    def test_pptx_no_heading_still_exports(self):
        """正文没有标题也能导出 pptx，不许因为没标题分不了片而失败。"""
        r = self.client.post(
            '/api/notes/%d/export?format=pptx' % self.seed['doc_plain'],
            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        import io
        z = zipfile.ZipFile(io.BytesIO(r.data))
        slides = [n for n in z.namelist()
                  if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
        self.assertTrue(slides)
        xml = ''.join(z.read(n).decode('utf-8') for n in slides)
        self.assertIn('没有标题的正文一段', xml)

    @unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                         'pandoc 不在 PATH 上，跳过真转换（环境缺件不是代码红）')
    def test_pptx_former_paywall_now_free(self):
        """付费文档已下线（2026-12-12）：原收费仅预览笔记他人也能导出。"""
        r = self.client.post(
            '/api/notes/%d/export?format=pptx' % self.seed['doc_pay'],
            headers=self.h_b)
        self.assertEqual(r.status_code, 200, r.data[:300])

    def test_unauthorized_401(self):
        r = self.client.post(
            '/api/notes/%d/export?format=docx' % self.seed['doc_pub'])
        self.assertEqual(r.status_code, 401)

    def test_not_found_404(self):
        r = self.client.post('/api/notes/999999999/export?format=docx',
                             headers=self.h_a)
        self.assertEqual(r.status_code, 404)

    def test_private_other_user_403(self):
        """私密笔记他人不可见：fetch_doc_visible 直接 403。"""
        r = self.client.post(
            '/api/notes/%d/export?format=docx' % self.seed['doc_priv'],
            headers=self.h_b)
        self.assertEqual(r.status_code, 403)

    def test_not_downloadable_403(self):
        """作者未开放下载：非作者 403，原话透传。"""
        r = self.client.post(
            '/api/notes/%d/export?format=pdf' % self.seed['doc_nodl'],
            headers=self.h_b)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()['error'], '作者未开放下载')

    @unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                         'pandoc 不在 PATH 上，跳过真转换（环境缺件不是代码红）')
    def test_former_paywall_now_free(self):
        """付费文档已下线（2026-12-12）：原收费仅预览笔记他人也能导出。"""
        r = self.client.post(
            '/api/notes/%d/export?format=docx' % self.seed['doc_pay'],
            headers=self.h_b)
        self.assertEqual(r.status_code, 200, r.data[:300])

    @unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                         'pandoc 不在 PATH 上，跳过真转换（环境缺件不是代码红）')
    def test_author_can_export_own_paywalled(self):
        """作者本人可导出自己的收费仅预览笔记。"""
        r = self.client.post(
            '/api/notes/%d/export?format=docx' % self.seed['doc_pay'],
            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])

    def test_invalid_format_400(self):
        r = self.client.post(
            '/api/notes/%d/export?format=txt' % self.seed['doc_pub'],
            headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error'],
                         'format 参数须为 docx、pdf 或 pptx')

    def test_missing_format_400(self):
        r = self.client.post(
            '/api/notes/%d/export' % self.seed['doc_pub'], headers=self.h_a)
        self.assertEqual(r.status_code, 400)

    def test_empty_content_400(self):
        """无正文/空笔记：400，不硬编空文件。"""
        r = self.client.post(
            '/api/notes/%d/export?format=docx' % self.seed['doc_empty'],
            headers=self.h_a)
        self.assertEqual(r.status_code, 400)

    def test_conversion_failure_passthrough(self):
        """pandoc 失败原样透传：PANDOC_BIN 指向 /bin/false，502 且含转换失败。"""
        env = dict(os.environ)
        env['PANDOC_BIN'] = '/bin/false'
        with unittest.mock.patch.dict(os.environ, env):
            r = self.client.post(
                '/api/notes/%d/export?format=docx' % self.seed['doc_pub'],
                headers=self.h_a)
        self.assertEqual(r.status_code, 502)
        self.assertIn('转换失败', r.get_json()['error'])

    @unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                         'pandoc 不在 PATH 上，跳过真转换（环境缺件不是代码红）')
    def test_pdf_soffice_failure_passthrough(self):
        """soffice 失败原样透传：SOFFICE_BIN 指向 /bin/false，502。"""
        env = dict(os.environ)
        env['SOFFICE_BIN'] = '/bin/false'
        with unittest.mock.patch.dict(os.environ, env):
            r = self.client.post(
                '/api/notes/%d/export?format=pdf' % self.seed['doc_pub'],
                headers=self.h_a)
        self.assertEqual(r.status_code, 502)
        self.assertIn('转换失败', r.get_json()['error'])


if __name__ == '__main__':
    unittest.main()
