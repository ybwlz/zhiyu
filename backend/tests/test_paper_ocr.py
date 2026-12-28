# -*- coding: utf-8 -*-
"""纸第三片「扫描件 OCR 转可编辑」（00 §6.5）：POST/GET/PUT
/api/paper/<doc_id>/page/<n>/ocr。

本地 tesseract 识别（chi_sim+eng），逐词 TSV 框归一化 0–1，
结果存 paper_ocr 表（doc_id, page 唯一键），二次识别读缓存；
PUT 只改用户校对后的 text，框不动。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_paper_ocr.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的
测试数据与文件；不要在生产库上跑。
"""
import io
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

FONT = '/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc'
FONT_INDEX = 2  # TTC 里 SC 的序号（fc-match 核对过）
# 审计实测过的配方：40pt、4 行——chi_sim+eng 走 PDF 渲染管线后仍能
# 读准（含英文词 CPU/TCP/IP 与「知屿」这类生僻字）。64pt、2 行时
# 「知屿学习笔记」会被 eng 模型抢成拉丁串（US JE），属 tesseract
# 多语言 LSTM 的已知毛病，与实现无关；不要把字号改回 64pt。
TEST_LINES = ['知屿学习笔记', '好好学习天天向上',
              '春江潮水连海平', '海上明月共潮生']


def _clear_ocr(doc_id):
    """删掉一页/整篇的 OCR 缓存行（让 no_cache 类断言不依赖用例执行顺序：
    同一个 doc 的 POST 会在别的用例里先建缓存）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM paper_ocr WHERE doc_id=%s", (doc_id,))
        conn.commit()
    finally:
        conn.close()


def _make_text_png():
    """一张含中文印刷字的测试图（PIL + Noto Serif CJK 现画）。"""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (1200, 1600), 'white')
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 40, index=FONT_INDEX)
    y = 150
    for line in TEST_LINES:
        draw.text((100, y), line, fill='black', font=font)
        y += 110
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _make_pdf_from_png(path, png_bytes):
    """一图一页拼 PDF（与 paper_routes._build_scan_pdf 同口径：
    页长边 842pt，等比不拉伸）。"""
    import pymupdf
    from PIL import Image
    with Image.open(io.BytesIO(png_bytes)) as im:
        w, h = im.size
    scale = 842.0 / max(w, h)
    d = pymupdf.open()
    try:
        page = d.new_page(width=round(w * scale, 2),
                          height=round(h * scale, 2))
        page.insert_image(page.rect, stream=png_bytes)
        d.save(path)
    finally:
        d.close()


def _seed():
    suffix = secrets.token_hex(4)
    hexname = secrets.token_hex(8)
    imp_dir = os.path.join(UPLOAD_FOLDER, 'imports')
    os.makedirs(imp_dir, exist_ok=True)
    pdf_name = hexname + '.pdf'
    pdf_path = os.path.join(imp_dir, pdf_name)
    _make_pdf_from_png(pdf_path, _make_text_png())
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', 'OCR测试主')",
                        ('ocr-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', 'OCR测试客')",
                        ('ocr-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                            (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, attachment) "
                "VALUES ('笔记', 'OCR测试 PDF', %s, %s, '正文', %s, 'private', %s)",
                ('ocr-doc-' + suffix, secrets.token_hex(8), uid_a,
                 'imports/' + pdf_name))
            doc_id = cur.lastrowid
    finally:
        conn.commit()
        conn.close()
    return {'uid_a': uid_a, 'uid_b': uid_b, 'tok_a': tok_a, 'tok_b': tok_b,
            'doc_id': doc_id, 'hexname': hexname, 'pdf_path': pdf_path}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM paper_ocr WHERE doc_id=%s",
                        (seed['doc_id'],))
            cur.execute("DELETE FROM docs WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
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


def _box_ok(box):
    assert isinstance(box, list) and len(box) == 4, box
    x0, y0, x1, y1 = box
    assert 0.0 <= x0 < x1 <= 1.0, box
    assert 0.0 <= y0 < y1 <= 1.0, box


class PaperOcrTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        cls.client = _make_app().test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _h(self, who='a'):
        return {'Authorization': 'Bearer ' + self.seed['tok_' + who]}

    def _url(self, page=1):
        return '/api/paper/%d/page/%d/ocr' % (self.seed['doc_id'], page)

    def test_post_requires_login(self):
        r = self.client.post(self._url())
        self.assertEqual(r.status_code, 401, r.get_data(as_text=True))

    def test_get_requires_login(self):
        r = self.client.get(self._url())
        self.assertEqual(r.status_code, 401, r.get_data(as_text=True))

    def test_other_user_forbidden(self):
        # 私密纸对无权者一律 404（与不存在同形，不泄露存在性；blind5 口径）
        r = self.client.post(self._url(), headers=self._h('b'))
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))

    def test_page_out_of_range_404(self):
        r = self.client.post(self._url(page=2), headers=self._h())
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))

    def test_get_no_cache_404(self):
        _clear_ocr(self.seed['doc_id'])
        r = self.client.get(self._url(), headers=self._h())
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['error']['code'], 'no_ocr')

    def test_put_no_cache_404(self):
        _clear_ocr(self.seed['doc_id'])
        r = self.client.put(self._url(), json={'text': '校对'},
                            headers=self._h())
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['error']['code'], 'no_ocr')

    def test_post_ocr_reads_text_and_boxes(self):
        r = self.client.post(self._url(), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        text = data['text']
        # 印刷中文应被识别出来（允许个别字误差，只认整词）
        self.assertIn('知屿', text, text)
        self.assertIn('学习', text, text)
        lines = data['lines']
        self.assertGreaterEqual(len(lines), 2, lines)
        for line in lines:
            self.assertTrue(line['text'].strip(), line)
            _box_ok(line['box'])
            self.assertGreaterEqual(len(line['words']), 1)
            for w in line['words']:
                self.assertTrue(w['text'].strip(), w)
                _box_ok(w['box'])
                self.assertIsInstance(w['conf'], (int, float))
        # 行文本拼起来就是全文
        self.assertEqual(text, '\n'.join(l['text'] for l in lines))

    def test_post_second_time_uses_cache(self):
        r1 = self.client.post(self._url(), headers=self._h())
        self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
        r2 = self.client.post(self._url(), headers=self._h())
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        self.assertEqual(r2.get_json()['data'], r1.get_json()['data'])

    def test_put_saves_proofread_text(self):
        r = self.client.post(self._url(), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        before = r.get_json()['data']
        r = self.client.put(self._url(), json={'text': '校对后的文本\n第二行'},
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['text'], '校对后的文本\n第二行')
        # 框不动：行框与词框与识别时一致
        self.assertEqual(data['lines'], before['lines'])
        r = self.client.get(self._url(), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data']['text'], '校对后的文本\n第二行')

    def test_put_empty_text_allowed(self):
        r = self.client.post(self._url(), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.put(self._url(), json={'text': ''}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data']['text'], '')
        r = self.client.get(self._url(), headers=self._h())
        self.assertEqual(r.get_json()['data']['text'], '')


if __name__ == '__main__':
    unittest.main()
