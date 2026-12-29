# -*- coding: utf-8 -*-
"""转手写导入：PDF/图片 -> 手写笔记（底图锁定+续写层+OCR可搜+矢量解锁）。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ink_import_1229.py -v
OCR 用环境开关关掉（识别质量不在本测），OCR 文本落库/出题取字用注入文本验。
"""
import io
import os
import secrets
import shutil
import sys
import unittest

os.environ['ZHIYU_INK_IMPORT_OCR'] = '0'
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn  # noqa: E402


def _make_long_vector_pdf():
    """享做式长页：1524x4584pt，矢量中心线笔画 + 一张内嵌图 + 填充块。"""
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=1524, height=4584.5)
    shape = page.new_shape()
    shape.draw_rect(pymupdf.Rect(0, 0, 1524, 4584.5))
    shape.finish(color=None, fill=(0.988, 0.976, 0.949), closePath=True)
    # 黑色手写笔画（贝塞尔）
    shape.draw_bezier(pymupdf.Point(200, 300), pymupdf.Point(400, 200),
                      pymupdf.Point(600, 500), pymupdf.Point(900, 350))
    shape.finish(color=(0.19, 0.19, 0.19), width=1.02, closePath=False)
    # 绿色笔画（折线）
    shape.draw_polyline([pymupdf.Point(200, 4200), pymupdf.Point(700, 4300),
                         pymupdf.Point(1200, 4150)])
    shape.finish(color=(0, 0.44, 0.08), width=1.02, closePath=False)
    # 填充小块（非中心线，解锁后应留在残底里）
    shape.draw_rect(pymupdf.Rect(300, 800, 360, 860))
    shape.finish(color=None, fill=(0, 0, 0), closePath=True)
    shape.commit()
    # 内嵌图片
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (200, 150), (40, 90, 200)).save(buf, format='PNG')
    page.insert_image(pymupdf.Rect(200, 2000, 700, 2375),
                      stream=buf.getvalue())
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_png(w=800, h=2400):
    from PIL import Image, ImageDraw
    img = Image.new('RGB', (w, h), (252, 250, 242))
    d = ImageDraw.Draw(img)
    d.line([(80, 200), (700, 500)], fill=(30, 30, 30), width=6)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    return buf.getvalue()


class InkImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', '转手写测试')", ('inkimp-' + suffix,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()
        from routes import ink_import_routes, paper_routes
        app = Flask(__name__)
        app.register_blueprint(ink_import_routes.bp)
        app.register_blueprint(paper_routes.bp)
        cls.client = app.test_client()
        cls.doc_ids = []
        cls.paths = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for doc_id in cls.doc_ids:
                    cur.execute("DELETE FROM ink_strokes WHERE resource_id=%s",
                                (doc_id,))
                    cur.execute("DELETE FROM paper_ocr WHERE doc_id=%s",
                                (doc_id,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
                    cur.execute("DELETE FROM resources WHERE id=%s",
                                (doc_id,))
                for p in cls.paths:
                    cur.execute("DELETE FROM files WHERE storage_path=%s",
                                (p,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()
        for p in cls.paths:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, p))
            except OSError:
                pass
            base = os.path.splitext(os.path.basename(p))[0]
            shutil.rmtree(os.path.join(UPLOAD_FOLDER, 'previews', 'paper',
                                       base), ignore_errors=True)
            try:
                os.remove(os.path.join(
                    UPLOAD_FOLDER, 'imports', base + '-residual.pdf'))
            except OSError:
                pass

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _track(self, doc_id):
        self.doc_ids.append(doc_id)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for table in ('docs', 'resources'):
                    cur.execute("SELECT attachment FROM %s WHERE id=%%s"
                                % table, (doc_id,))
                    row = cur.fetchone()
                    if row and row.get('attachment'):
                        self.paths.append(row['attachment'])
                        break
        finally:
            conn.close()

    def _import(self, raw, name, **form):
        data = dict(form)
        data['file'] = (io.BytesIO(raw), name)
        return self.client.post('/api/ink-import', data=data,
                                headers=self._h(),
                                content_type='multipart/form-data')

    def test_long_vector_pdf_imports_as_handwriting_with_base_layer(self):
        r = self._import(_make_long_vector_pdf(), '雅可比换元.pdf',
                         title='雅可比换元')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()['data']
        self._track(data['id'])
        self.assertEqual(data['pages'], 1)
        self.assertEqual(data['vector_strokes'], 2)
        self.assertIn(data['mode'], ('vector', 'mixed'))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT type, content, attachment FROM docs "
                            "WHERE id=%s", (data['id'],))
                doc = cur.fetchone()
                if not doc:  # resources 写模式
                    cur.execute("SELECT type, content, attachment FROM "
                                "resources WHERE id=%s", (data['id'],))
                    doc = cur.fetchone()
                self.assertEqual(doc['type'], '手写')
                self.assertIn('ink-import', doc['content'])
                cur.execute("SELECT block_id, kind, LENGTH(strokes) AS n "
                            "FROM ink_strokes WHERE resource_id=%s",
                            (data['id'],))
                rows = cur.fetchall()
        finally:
            conn.close()
        # 2026-12-30 起默认转矢量：笔画直接进可编辑层，
        # 不再锁定底图套壳。
        base = [x for x in rows if x['block_id'].startswith('ink-import-base:')]
        self.assertEqual(len(base), 0)
        paper = [x for x in rows if x['block_id'].startswith('paper:')]
        self.assertEqual(len(paper), 1)
        self.assertGreater(paper[0]['n'], 100)
        self.assertIn('unlocked', doc['content'])
        # 纸信息：长页尺寸原样
        r2 = self.client.get('/api/paper/%d' % data['id'], headers=self._h())
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        info = r2.get_json()['data']
        self.assertEqual(info['page_sizes'][0], [1524.0, 4584.5])
        # 瓦片：只渲染一段，高度受控（不是整页 4584pt 高清图）
        r3 = self.client.get(
            '/api/paper/%d/page/1/tile?y0=0&y1=1524' % data['id'],
            headers=self._h())
        self.assertEqual(r3.status_code, 200, r3.status_code)
        from PIL import Image
        img = Image.open(io.BytesIO(r3.data))
        # 2026-12-30 清晰度：瓦片宽封顶 2400（放大不糊）
        self.assertLessEqual(img.width, 2500)
        self.assertLessEqual(img.height, 2500)
        self.assertGreater(img.height, 800)

    def test_image_imports_as_handwriting_one_page(self):
        r = self._import(_make_png(), '手写照片.png', title='照片手写')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()['data']
        self._track(data['id'])
        self.assertEqual(data['pages'], 1)
        self.assertEqual(data['vector_strokes'], 0)
        self.assertEqual(data['mode'], 'image')

    def test_unlock_base_merges_strokes_into_editable_layer(self):
        r = self._import(_make_long_vector_pdf(), '解锁.pdf', title='解锁')
        data = r.get_json()['data']
        self._track(data['id'])
        r2 = self.client.post('/api/ink-import/%d/unlock-base' % data['id'],
                              headers=self._h())
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        out = r2.get_json()['data']
        self.assertTrue(out['unlocked'])
        # 导入已默认转矢量，再调解锁是幂等 already。
        self.assertTrue(out.get('already'))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT block_id FROM ink_strokes "
                            "WHERE resource_id=%s", (data['id'],))
                blocks = [x['block_id'] for x in cur.fetchall()]
                cur.execute("SELECT content FROM docs WHERE id=%s",
                            (data['id'],))
                row = cur.fetchone()
                if not row:
                    cur.execute("SELECT content FROM resources WHERE id=%s",
                                (data['id'],))
                    row = cur.fetchone()
        finally:
            conn.close()
        self.assertIn('paper:%d:1' % data['id'], blocks)
        self.assertFalse(any(b.startswith('ink-import-base:')
                             for b in blocks))
        self.assertIn('unlocked', row['content'])
        # 解锁后瓦片走残底（填充块+图片还在、原笔画不在）仍能出图
        r3 = self.client.get(
            '/api/paper/%d/page/1/tile?y0=0&y1=1524' % data['id'],
            headers=self._h())
        self.assertEqual(r3.status_code, 200)

    def test_ocr_text_searchable_and_quiz_source(self):
        """OCR 文字存 extracted_md（搜索字段）+ 出题取字能拿到。"""
        r = self._import(_make_png(), 'ocr.png', title='OCR手写')
        data = r.get_json()['data']
        self._track(data['id'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for table in ('docs', 'resources'):
                    cur.execute(
                        "UPDATE %s SET extracted_md=%%s WHERE id=%%s" % table,
                        ('雅可比行列式换元积分', data['id']))
            conn.commit()
            with conn.cursor() as cur:
                from routes.question_routes import _fetch_note_for_generate
                row, err = _fetch_note_for_generate(
                    cur, data['id'], {'id': self.uid, 'role': 'user'})
        finally:
            conn.close()
        self.assertIsNone(err)
        self.assertIn('雅可比行列式', row['content'])

    def test_rejects_bad_file(self):
        r = self._import(b'not a pdf', 'x.pdf')
        self.assertEqual(r.status_code, 400)
        r = self._import(b'hello', 'x.docx')
        self.assertEqual(r.status_code, 400)


if __name__ == '__main__':
    unittest.main()
