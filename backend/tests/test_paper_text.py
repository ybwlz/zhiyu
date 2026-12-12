# -*- coding: utf-8 -*-
"""PDF 精读第一片（后端）：GET /api/paper/<doc_id>/page/<n>/text
逐页提取 PDF 内嵌文字层，逐行文本 + 0–1 归一化行框。

契约：新信封 {ok, data:{text, lines:[{text, box:[x0,y0,x1,y1]}], source}}；
有文字层 source='embedded'，text 为行以 \\n 拼；无文字层（扫描件）
200 且 source='none'、text=''、lines=[]（前端回退 OCR）；页越界
404 not_found；未登录 401。行数上限 500，截断时 data.truncated=true。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_paper_text.py -v
连本地 MariaDB（backend/.env 里的开发库），用完清理自己建的测试
数据与文件；不要在生产库上跑。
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


def _make_pdf(path):
    """三页：第 1 页中文+英文两行文字层，第 2 页空白（模拟扫描件
    无文字层），第 3 页 501 行小字（验行数上限截断）。"""
    import pymupdf
    d = pymupdf.open()
    p1 = d.new_page(width=595, height=842)
    p1.insert_text((72, 100), '知屿精读第一行', fontname='china-s',
                   fontsize=20)
    p1.insert_text((72, 140), 'Hello close reading', fontsize=20)
    d.new_page(width=595, height=842)  # 空白页：无文字层
    p3 = d.new_page(width=595, height=842)
    for i in range(501):
        p3.insert_text((36, 36 + i * 1.6), 'line %d' % i, fontsize=1)
    d.save(path)
    d.close()


def _seed():
    suffix = secrets.token_hex(4)
    hexname = secrets.token_hex(8)  # 16 位 hex，对齐 imports/ 命名规则
    imp_dir = os.path.join(UPLOAD_FOLDER, 'imports')
    os.makedirs(imp_dir, exist_ok=True)
    pdf_name = hexname + '.pdf'
    pdf_path = os.path.join(imp_dir, pdf_name)
    _make_pdf(pdf_path)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '精读测试主')",
                        ('paper-text-a-' + suffix,))
            uid = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '精读测试客')",
                        ('paper-text-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_b = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok_b, uid_b))
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, attachment) "
                "VALUES ('笔记', '精读测试 PDF', %s, %s, '正文', %s, 'private', %s)",
                ('paper-text-doc-' + suffix, secrets.token_hex(8), uid,
                 'imports/' + pdf_name))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'uid_b': uid_b, 'tok': tok, 'tok_b': tok_b, 'doc_id': doc_id,
            'hexname': hexname, 'pdf_path': pdf_path}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM docs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
        conn.commit()
    finally:
        conn.close()
    try:
        os.remove(seed['pdf_path'])
    except OSError:
        pass
    shutil.rmtree(os.path.join(UPLOAD_FOLDER, 'previews', 'paper',
                               seed['hexname']), ignore_errors=True)


def _make_app():
    app = Flask(__name__)
    app.register_blueprint(paper_routes.bp)
    return app


class PaperTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        cls.client = _make_app().test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _url(self, page):
        return '/api/paper/%d/page/%d/text' % (self.seed['doc_id'], page)

    def _h(self):
        return {'Authorization': 'Bearer ' + self.seed['tok']}

    def test_unauthorized_401(self):
        r = self.client.get(self._url(1))
        self.assertEqual(r.status_code, 401, r.get_data(as_text=True))

    def test_other_user_private_doc_denied(self):
        # 他人的私密纸：文字层不许读（404/403 均可，不许 200 漏行）
        r = self.client.get(
            self._url(1),
            headers={'Authorization': 'Bearer ' + self.seed['tok_b']})
        self.assertIn(r.status_code, (403, 404), r.get_data(as_text=True))
        self.assertNotIn('知屿精读第一行', r.get_data(as_text=True))

    def test_embedded_text_lines_and_normalized_boxes(self):
        r = self.client.get(self._url(1), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertTrue(body['ok'])
        data = body['data']
        self.assertEqual(data['source'], 'embedded')
        self.assertFalse(data.get('truncated'))
        texts = [l['text'] for l in data['lines']]
        self.assertIn('知屿精读第一行', texts)
        self.assertIn('Hello close reading', texts)
        self.assertEqual(data['text'], '\n'.join(texts))
        for line in data['lines']:
            self.assertEqual(len(line['box']), 4)
            for v in line['box']:
                self.assertGreaterEqual(v, 0.0)
                self.assertLessEqual(v, 1.0)
            self.assertLess(line['box'][0], line['box'][2])
            self.assertLess(line['box'][1], line['box'][3])
        # 中文行在英文行上方（阅读顺序）
        self.assertLess(texts.index('知屿精读第一行'),
                        texts.index('Hello close reading'))

    def test_no_text_layer_source_none(self):
        r = self.client.get(self._url(2), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['source'], 'none')
        self.assertEqual(data['text'], '')
        self.assertEqual(data['lines'], [])

    def test_page_out_of_range_404(self):
        r = self.client.get(self._url(99), headers=self._h())
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['error']['code'], 'not_found')

    def test_lines_truncated_at_500(self):
        r = self.client.get(self._url(3), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['source'], 'embedded')
        self.assertEqual(len(data['lines']), 500)
        self.assertTrue(data.get('truncated'))


if __name__ == '__main__':
    unittest.main()
