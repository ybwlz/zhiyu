# -*- coding: utf-8 -*-
"""导入分流（2026-12-30）：手写 PDF 自动转手写、普通文档抽正文、
导入前预检、公式定界不漏源码。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ink_route_1230.py -v
"""
import io
import os
import secrets
import sys
import tempfile
import unittest

os.environ['ZHIYU_INK_IMPORT_OCR'] = '0'
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn  # noqa: E402


def _handwriting_pdf(strokes=160):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=1200)
    shape = page.new_shape()
    for i in range(strokes):
        y = 60 + i * 6
        shape.draw_polyline([pymupdf.Point(80, y), pymupdf.Point(300, y + 3),
                             pymupdf.Point(560, y - 2)])
        shape.finish(color=(0.1, 0.1, 0.1), width=1.2, closePath=False)
    shape.commit()
    raw = doc.tobytes()
    doc.close()
    return raw


def _text_pdf():
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 100), 'Hello document body text for import. ' * 8)
    raw = doc.tobytes()
    doc.close()
    return raw


def _scan_pdf():
    import pymupdf
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (800, 1100), (250, 250, 248)).save(buf, format='PNG')
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(0, 0, 595, 842), stream=buf.getvalue())
    raw = doc.tobytes()
    doc.close()
    return raw


class FormulaTest(unittest.TestCase):
    def test_normalize(self):
        from formula_text import normalize_formula_delimiters as n
        self.assertEqual(n(r'x \to 0 时 \sin x'), r'x $\to$ 0 时 $\sin$ x')
        self.assertEqual(n(r'\(\frac{a}{b}\)'), r'$\frac{a}{b}$')
        self.assertEqual(n(r'\[\int_0^1 x\]'), r'$$\int_0^1 x$$')
        self.assertEqual(n(r'已有 $\sin x$ 不动'), r'已有 $\sin x$ 不动')
        self.assertEqual(n('```\\sin``` 代码'), '```\\sin``` 代码')
        self.assertEqual(n(r'普通 \unknown 不动'), r'普通 \unknown 不动')
        self.assertEqual(n(n(r'\alpha+\beta')), n(r'\alpha+\beta'))

    def test_ocr_clean_normalizes(self):
        from ink_ocr import _clean_ocr_text
        self.assertIn(r'$\sin$', _clean_ocr_text(r'当 \sin x 时'))


class ClassifyTest(unittest.TestCase):
    def _classify(self, raw):
        import ink_import
        fd, path = tempfile.mkstemp(suffix='.pdf')
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(raw)
            return ink_import.classify_pdf(path)
        finally:
            os.remove(path)

    def test_kinds(self):
        hw = self._classify(_handwriting_pdf())
        self.assertEqual(hw['kind'], 'handwriting')
        self.assertEqual(hw['default_mode'], 'handwriting')
        self.assertGreaterEqual(hw['stroke_paths'], 160)
        tx = self._classify(_text_pdf())
        self.assertEqual(tx['kind'], 'document')
        self.assertEqual(tx['default_mode'], 'text')
        sc = self._classify(_scan_pdf())
        self.assertEqual(sc['kind'], 'scan')
        self.assertEqual(sc['default_mode'], 'text')


class ImportRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', '分流测试')", ('inkroute-' + suffix,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()
        from routes import import_routes
        app = Flask(__name__)
        app.register_blueprint(import_routes.bp)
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

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _track(self, doc_id):
        self.doc_ids.append(doc_id)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for table in ('docs', 'resources'):
                    cur.execute("SELECT attachment, type, content FROM %s "
                                "WHERE id=%%s" % table, (doc_id,))
                    row = cur.fetchone()
                    if row:
                        if row.get('attachment'):
                            self.paths.append(row['attachment'])
                        return row
        finally:
            conn.close()
        return {}

    def _import(self, raw, name, mode=None):
        data = {'file': (io.BytesIO(raw), name)}
        if mode:
            data['mode'] = mode
        return self.client.post('/api/import', data=data, headers=self._h(),
                                content_type='multipart/form-data')

    def test_classify_endpoint(self):
        r = self.client.post(
            '/api/import/classify',
            data={'file': (io.BytesIO(_handwriting_pdf()), '手写.pdf')},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body['kind'], 'handwriting')
        self.assertEqual(body['default_mode'], 'handwriting')

    def test_auto_handwriting_pdf_becomes_ink_note(self):
        r = self._import(_handwriting_pdf(), '雅可比换元.pdf')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertEqual(body['kind'], 'handwriting')
        self.assertGreaterEqual(body['vector_strokes'], 160)
        row = self._track(body['id'])
        self.assertEqual(row.get('type'), '手写')
        self.assertIn(':::ink-import', row.get('content') or '')

    def test_auto_text_pdf_stays_text(self):
        r = self._import(_text_pdf(), '讲义.pdf')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertEqual(body['kind'], 'text')
        self.assertGreater(body['chars'], 50)
        self._track(body['id'])

    def test_explicit_handwriting_mode(self):
        r = self._import(_text_pdf(), '讲义转手写.pdf', mode='handwriting')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertEqual(body['kind'], 'handwriting')
        self._track(body['id'])


if __name__ == '__main__':
    unittest.main()


class ImportTaskTest(ImportRouteTest):
    def test_async_task_lifecycle_and_notification(self):
        import time as _time
        r = self.client.post(
            '/api/import/async',
            data={'file': (io.BytesIO(_handwriting_pdf()), '异步手写.pdf')},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        task_id = r.get_json()['task_id']
        task = None
        for _ in range(60):
            g = self.client.get('/api/import/tasks/%d' % task_id,
                                headers=self._h())
            self.assertEqual(g.status_code, 200)
            task = g.get_json()
            if task['status'] in ('done', 'failed'):
                break
            _time.sleep(0.5)
        self.assertEqual(task['status'], 'done', task)
        self.assertEqual(task['progress'], 100)
        self.assertEqual(task['kind'], 'handwriting')
        self.assertTrue(task['doc_id'])
        self._track(task['doc_id'])
        lst = self.client.get('/api/import/tasks', headers=self._h())
        self.assertEqual(lst.status_code, 200)
        self.assertTrue(any(t['id'] == task_id
                            for t in lst.get_json()['tasks']))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT type, doc_id FROM notifications "
                    "WHERE user_id=%s AND type='import_done' "
                    "ORDER BY id DESC LIMIT 1", (self.uid,))
                noti = cur.fetchone()
                cur.execute("DELETE FROM notifications WHERE user_id=%s",
                            (self.uid,))
                cur.execute("DELETE FROM import_tasks WHERE user_id=%s",
                            (self.uid,))
            conn.commit()
        finally:
            conn.close()
        self.assertIsNotNone(noti)
        self.assertEqual(noti['doc_id'], task['doc_id'])


class OcrLinesAndVectorDefaultTest(unittest.TestCase):
    def test_ocr_row_lines_synthesized_from_text(self):
        from routes.paper_routes import _ocr_row_to_data
        data = _ocr_row_to_data({
            'page': 1, 'text': '第一行 \\to 0\n第二行 \\sin x',
            'words': '[]', 'engine': 'vision', 'created_at': None})
        self.assertEqual(len(data['lines']), 2)
        self.assertIn('$\\to$', data['text'])
        self.assertIn('$\\sin$', data['lines'][1]['text'])

    def test_long_page_ocr_slices(self):
        from routes.ink_import_routes import _ocr_slice_pngs
        import fitz
        import os
        import tempfile
        doc = fitz.open()
        page = doc.new_page(width=1524, height=4584)
        page.draw_line(fitz.Point(10, 10), fitz.Point(100, 100))
        fd, path = tempfile.mkstemp(suffix='.pdf')
        os.close(fd)
        doc.save(path)
        doc.close()
        try:
            slices = _ocr_slice_pngs(path, 1)
        finally:
            os.unlink(path)
        self.assertEqual(len(slices), 4)


class VectorDefaultImportTest(ImportRouteTest):
    def test_handwriting_import_unlocked_by_default(self):
        r = self._import(_handwriting_pdf(), '默认矢量.pdf')
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        data = r.get_json()
        self._track(data['id'])
        self.assertEqual(data['kind'], 'handwriting')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT content FROM docs WHERE id=%s",
                            (data['id'],))
                row = cur.fetchone()
                if not row:
                    cur.execute("SELECT content FROM resources WHERE id=%s",
                                (data['id'],))
                    row = cur.fetchone()
                cur.execute(
                    "SELECT COUNT(*) AS c FROM ink_strokes "
                    "WHERE resource_id=%s AND block_id LIKE 'paper:%%'",
                    (data['id'],))
                paper_rows = cur.fetchone()['c']
                cur.execute(
                    "SELECT COUNT(*) AS c FROM ink_strokes "
                    "WHERE resource_id=%s AND "
                    "block_id LIKE 'ink-import-base:%%'", (data['id'],))
                base_rows = cur.fetchone()['c']
        finally:
            conn.close()
        self.assertIn('unlocked', row['content'])
        self.assertGreater(paper_rows, 0)
        self.assertEqual(base_rows, 0)


class ConvertAfterImportTest(ImportRouteTest):
    def _wait_task(self, task_id):
        import time as _time
        for _ in range(60):
            g = self.client.get('/api/import/tasks/%d' % task_id,
                                headers=self._h())
            task = g.get_json()
            if task['status'] in ('done', 'failed'):
                return task
            _time.sleep(0.5)
        return task

    def test_convert_text_import_to_handwriting_and_back(self):
        # 文字导入后转为手写，再转回文字
        r = self._import(_text_pdf(), '转换.pdf')
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        doc_id = r.get_json()['id']
        self._track(doc_id)
        # convert 端点在 import_routes bp（本测试 client 已注册）
        r2 = self.client.post(
            '/api/import/%d/convert-to-handwriting' % doc_id,
            headers=self._h())
        self.assertEqual(r2.status_code, 202, r2.get_data(as_text=True))
        task = self._wait_task(r2.get_json()['task_id'])
        self.assertEqual(task['status'], 'done', task)
        self.assertEqual(task['kind'], 'handwriting')
        hw_id = task['doc_id']
        self._track(hw_id)
        # 手写条目识别文字为空（本地 OCR 关）时转文字明说失败；
        # 先塞识别文字再转（模拟生产 OCR 已识别）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for table in ('docs', 'resources'):
                    cur.execute(
                        "UPDATE %s SET extracted_md=%%s WHERE id=%%s"
                        % table, ('当 x \\to 0 时 \\sin x', hw_id))
            conn.commit()
        finally:
            conn.close()
        r3 = self.client.post('/api/import/%d/convert-to-text' % hw_id,
                              headers=self._h())
        self.assertEqual(r3.status_code, 202, r3.get_data(as_text=True))
        task3 = self._wait_task(r3.get_json()['task_id'])
        self.assertEqual(task3['status'], 'done', task3)
        self.assertEqual(task3['kind'], 'text')
        self._track(task3['doc_id'])
        row = self._track(task3['doc_id'])
        self.assertIn('$\\to$', row['content'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM import_tasks WHERE user_id=%s",
                            (self.uid,))
                cur.execute("DELETE FROM notifications WHERE user_id=%s",
                            (self.uid,))
            conn.commit()
        finally:
            conn.close()

    def test_convert_word_to_handwriting_rejected(self):
        r = self._import(b'not a docx', '讲义.docx', mode='text')
        # 假 docx 可能导入失败；失败就不测拒绝路径
        if r.status_code not in (200, 201):
            self.skipTest('fake docx import failed locally')
        doc_id = r.get_json()['id']
        self._track(doc_id)
        r2 = self.client.post(
            '/api/import/%d/convert-to-handwriting' % doc_id,
            headers=self._h())
        self.assertEqual(r2.status_code, 400)
        self.assertIn('没有手写笔迹', r2.get_data(as_text=True))
