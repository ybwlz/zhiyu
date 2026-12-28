# -*- coding: utf-8 -*-
"""纸第一片（00 §6.2）：GET /api/paper/<doc_id> 纸信息 +
GET /api/paper/<doc_id>/page/<n> 逐页渲染图。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_paper_routes.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的
测试数据与文件；不要在生产库上跑。
"""
import os
import secrets
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn  # noqa: E402
from routes import paper_routes  # noqa: E402


def _make_pdf(path, page_sizes):
    import pymupdf
    d = pymupdf.open()
    for (w, h) in page_sizes:
        page = d.new_page(width=w, height=h)
        page.insert_text((72, 72), 'paper test', fontsize=20)
    d.save(path)
    d.close()


def _seed():
    suffix = secrets.token_hex(4)
    hexname = secrets.token_hex(8)  # 16 位 hex，对齐 imports/ 命名规则
    imp_dir = os.path.join(UPLOAD_FOLDER, 'imports')
    os.makedirs(imp_dir, exist_ok=True)
    pdf_name = hexname + '.pdf'
    pdf_path = os.path.join(imp_dir, pdf_name)
    _make_pdf(pdf_path, [(595, 842), (420, 595)])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '纸测试主')",
                        ('paper-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '纸测试客')",
                        ('paper-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                            (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, attachment) "
                "VALUES ('笔记', '纸测试 PDF', %s, %s, '正文', %s, 'private', %s)",
                ('paper-doc-' + suffix, secrets.token_hex(8), uid_a,
                 'imports/' + pdf_name))
            doc_id = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('笔记', '无原文件笔记', %s, %s, '正文', %s, 'private')",
                ('paper-nofile-' + suffix, secrets.token_hex(8), uid_a))
            doc_nofile = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, attachment) "
                "VALUES ('笔记', '纯文本笔记', %s, %s, '正文', %s, 'private', %s)",
                ('paper-md-' + suffix, secrets.token_hex(8), uid_a,
                 'imports/' + hexname + '.md'))
            doc_md = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    with open(os.path.join(imp_dir, hexname + '.md'), 'w', encoding='utf-8') as f:
        f.write('# 文本')
    return {'uid_a': uid_a, 'uid_b': uid_b, 'tok_a': tok_a, 'tok_b': tok_b,
            'doc_id': doc_id, 'doc_nofile': doc_nofile, 'doc_md': doc_md,
            'hexname': hexname, 'pdf_path': pdf_path}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM docs WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
        conn.commit()
    finally:
        conn.close()
    for p in (seed['pdf_path'],
              os.path.join(UPLOAD_FOLDER, 'imports', seed['hexname'] + '.md')):
        try:
            os.remove(p)
        except OSError:
            pass
    shutil.rmtree(os.path.join(UPLOAD_FOLDER, 'previews', 'paper',
                               seed['hexname']), ignore_errors=True)


def _make_app():
    app = Flask(__name__)
    app.register_blueprint(paper_routes.bp)
    return app


class PaperRoutesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        cls.client = _make_app().test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _h(self, who='a'):
        return {'Authorization': 'Bearer ' + self.seed['tok_' + who]}

    def test_info_pages_and_sizes(self):
        r = self.client.get('/api/paper/%d' % self.seed['doc_id'],
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['pages'], 2)
        self.assertEqual(data['source_ext'], 'pdf')
        self.assertEqual(data['page_sizes'][0], [595.0, 842.0])
        self.assertEqual(data['page_sizes'][1], [420.0, 595.0])
        self.assertEqual(data['user_id'], self.seed['uid_a'])

    def test_page_png_and_cache(self):
        for page in (1, 2):
            r = self.client.get(
                '/api/paper/%d/page/%d' % (self.seed['doc_id'], page),
                headers=self._h())
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.mimetype, 'image/png')
            body = r.get_data()
            self.assertTrue(body.startswith(b'\x89PNG'), '不是 PNG')
            # 144dpi 渲染：595pt × 2 = 1190 宽，PNG IHDR 宽高在 16..24 字节
            import struct
            w, h = struct.unpack('>II', body[16:24])
            self.assertEqual((w, h), (1190, 1684) if page == 1 else (840, 1190))
        cache = os.path.join(UPLOAD_FOLDER, 'previews', 'paper',
                             self.seed['hexname'], 'p1-z2.0.png')
        self.assertTrue(os.path.isfile(cache), '渲染缓存没落盘')

    def test_page_out_of_range_404(self):
        r = self.client.get('/api/paper/%d/page/3' % self.seed['doc_id'],
                            headers=self._h())
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()['error']['code'], 'not_found')

    def test_other_user_forbidden(self):
        # 私密纸对无权者一律 404（与不存在同形，不泄露存在性；blind5 口径）
        r = self.client.get('/api/paper/%d' % self.seed['doc_id'],
                            headers=self._h('b'))
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/paper/%d/page/1' % self.seed['doc_id'],
                            headers=self._h('b'))
        self.assertEqual(r.status_code, 404)

    def test_no_source_file_404(self):
        r = self.client.get('/api/paper/%d' % self.seed['doc_nofile'],
                            headers=self._h())
        self.assertEqual(r.status_code, 404)

    def test_markdown_doc_is_not_paper(self):
        r = self.client.get('/api/paper/%d' % self.seed['doc_md'],
                            headers=self._h())
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'not_paper')


if __name__ == '__main__':
    unittest.main()
