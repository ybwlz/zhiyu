# -*- coding: utf-8 -*-
"""纸第四片「OCR 取 PDF 内嵌原图」（根治渲染失真）：

第三片走 PDF→2 倍渲染管线，64pt「知屿学习笔记」会被 eng 模型读成
`US JE`（2026-12-09 审计实测）；直接 OCR 原图则全对。本片改取图路径：
优先从 PDF 页内嵌图片直接取原图（PyMuPDF extract_image），取不到
（矢量文字页、空白页）时回退现有 2 倍渲染。

口径：
- 页内多图取面积最大、宽高都不小于 50px 的那张（正文图；小图标/装饰图排除）。
- 内嵌图只占页一部分时，OCR 框按图在页内的落位矩形换算回页坐标；
  整页图时落位为 (0,0,1,1)，框不变。响应字段形状不变，Flutter 不用改。
- 64pt 夹具配方不动（第三片审计配方 40pt/4 行仍在 test_paper_ocr.py 里回归）。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_paper_ocr_embedded.py -v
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

# 根治验证配方：64pt、2 行——走渲染管线会被读成 `US JE`，
# 取内嵌原图才能读对。40pt/4 行配方见 test_paper_ocr.py（不动）。
LINES_64PT = ['知屿学习笔记', '好好学习天天向上']
LINES_40PT = ['知屿学习笔记', '好好学习天天向上',
              '春江潮水连海平', '海上明月共潮生']


def _make_text_png(lines, font_size, step=None):
    """一张含中文印刷字的测试图（PIL + Noto Serif CJK 现画）。"""
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (1200, 1600), 'white')
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, font_size, index=FONT_INDEX)
    y = 150
    for line in lines:
        draw.text((100, y), line, fill='black', font=font)
        y += step or int(font_size * 2.5)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _make_solid_png(w, h, color):
    from PIL import Image
    img = Image.new('RGB', (w, h), color)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


def _make_pdf_with_image(path, png_bytes, rect=None, extra_images=()):
    """一图一页拼 PDF（与 paper_routes._build_scan_pdf 同口径：
    页长边 842pt，等比不拉伸）。rect 为 None 时图铺满整页；
    extra_images 是 [(png_bytes, (x0, y0, x1, y1))]，再叠几张小图。"""
    import pymupdf
    from PIL import Image
    with Image.open(io.BytesIO(png_bytes)) as im:
        w, h = im.size
    scale = 842.0 / max(w, h)
    d = pymupdf.open()
    try:
        page = d.new_page(width=round(w * scale, 2),
                          height=round(h * scale, 2))
        page.insert_image(rect or page.rect, stream=png_bytes)
        for extra_png, extra_rect in extra_images:
            page.insert_image(extra_rect, stream=extra_png)
        d.save(path)
    finally:
        d.close()


def _make_vector_pdf(path):
    """纯矢量文字 PDF（无内嵌图）：走回退渲染路径。"""
    import pymupdf
    d = pymupdf.open()
    try:
        page = d.new_page(width=595, height=842)
        page.insert_text((72, 200), 'Hello OCR world', fontsize=40)
        page.insert_text((72, 280), 'Zhiyu notes 2026', fontsize=40)
        d.save(path)
    finally:
        d.close()


def _seed_doc(pdf_name, pdf_path):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, attachment) "
                "VALUES ('笔记', 'OCR内嵌图测试 PDF', %s, %s, '正文', %s, 'private', %s)",
                ('ocr-emb-' + secrets.token_hex(4), secrets.token_hex(8),
                 _seed_doc.uid, 'imports/' + pdf_name))
            return cur.lastrowid
    finally:
        conn.commit()
        conn.close()


class PaperOcrEmbeddedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        imp_dir = os.path.join(UPLOAD_FOLDER, 'imports')
        os.makedirs(imp_dir, exist_ok=True)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', 'OCR内嵌测试主')",
                            ('ocr-emb-a-' + secrets.token_hex(4),))
                _seed_doc.uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                            (tok, _seed_doc.uid))
        finally:
            conn.commit()
            conn.close()
        cls.tok = tok
        cls.docs = {}   # key -> (doc_id, hexname, pdf_path)
        specs = {
            # 64pt 内嵌图：渲染管线读错、原图读对的根治验证
            'big64': lambda p: _make_pdf_with_image(
                p, _make_text_png(LINES_64PT, 64)),
            # 多图：正文大图 + 角落 100x100 红色小图，须挑大图
            'multi': lambda p: _make_pdf_with_image(
                p, _make_text_png(LINES_40PT, 40),
                extra_images=[(_make_solid_png(100, 100, 'red'),
                               (10, 10, 110, 110))]),
            # 矢量文字页：无内嵌图，回退渲染
            'vector': _make_vector_pdf,
            # 图只占页上半：框须换算回页坐标（行框 y1 应 < 0.6）
            'half': lambda p: _make_pdf_with_image(
                p, _make_text_png(LINES_40PT, 40),
                rect=(0, 0, 631.5, 421)),
        }
        for key, make in specs.items():
            hexname = secrets.token_hex(8)
            pdf_path = os.path.join(imp_dir, hexname + '.pdf')
            make(pdf_path)
            doc_id = _seed_doc(hexname + '.pdf', pdf_path)
            cls.docs[key] = (doc_id, hexname, pdf_path)
        cls.client = _make_app().test_client()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for doc_id, _, _ in cls.docs.values():
                    cur.execute("DELETE FROM paper_ocr WHERE doc_id=%s",
                                (doc_id,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s",
                            (_seed_doc.uid,))
                cur.execute("DELETE FROM users WHERE id=%s",
                            (_seed_doc.uid,))
            conn.commit()
        finally:
            conn.close()
        for _, hexname, pdf_path in cls.docs.values():
            try:
                os.remove(pdf_path)
            except OSError:
                pass
            shutil.rmtree(os.path.join(UPLOAD_FOLDER, 'previews', 'paper',
                                       hexname), ignore_errors=True)

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _url(self, key, page=1):
        return '/api/paper/%d/page/%d/ocr' % (self.docs[key][0], page)

    def test_embedded_64pt_reads_correctly(self):
        """64pt「知屿学习笔记」：渲染管线读成 US JE，内嵌原图须读对。"""
        r = self.client.post(self._url('big64'), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        text = r.get_json()['data']['text']
        self.assertIn('知屿', text, text)
        self.assertIn('学习', text, text)

    def test_multi_image_picks_largest(self):
        """页内多图取最大那张：小红图不是正文，须读出 40pt 四行文字。"""
        r = self.client.post(self._url('multi'), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        text = r.get_json()['data']['text']
        self.assertIn('知屿', text, text)
        self.assertIn('春江', text, text)

    def test_vector_pdf_falls_back_to_render(self):
        """无内嵌图（矢量文字页）回退 2 倍渲染路径，仍能识别。"""
        r = self.client.post(self._url('vector'), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        text = r.get_json()['data']['text']
        self.assertIn('Hello', text, text)

    def test_partial_image_boxes_remapped_to_page(self):
        """图只占页上半：行框须换算回页坐标（不许出现整页高度的框）。"""
        r = self.client.post(self._url('half'), headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertIn('知屿', data['text'], data['text'])
        self.assertGreaterEqual(len(data['lines']), 2, data['lines'])
        for line in data['lines']:
            x0, y0, x1, y1 = line['box']
            self.assertLess(y1, 0.6, line['box'])
            self.assertGreaterEqual(x0, 0.0, line['box'])
            self.assertLessEqual(x1, 1.0, line['box'])
            for w in line['words']:
                self.assertLess(w['box'][3], 0.6, w['box'])


def _make_app():
    app = Flask(__name__)
    app.register_blueprint(paper_routes.bp)
    return app


if __name__ == '__main__':
    unittest.main()
