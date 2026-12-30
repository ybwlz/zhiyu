# -*- coding: utf-8 -*-
"""异步导入任务结果补字数/截断（2026-12-31）：App 遗留——任务不回
chars/truncated，成功提示只能报标题。本批钉死：单文件/批量整包/
合集整套/聊天存为笔记/手写文件/转换各入口的任务 result 与顶层
都带 chars（提取字数）、truncated（是否截断）、resultTitle；
旧任务行（只有 ocr_chars/vector_truncated）读时也归一。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest
tests/test_import_chars_1231.py -v
"""
import io
import json
import os
import secrets
import sys
import time
import unittest
import zipfile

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


def _png():
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (400, 600), (250, 250, 248)).save(buf, format='PNG')
    return buf.getvalue()


class ImportCharsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', '字数测试')", ('impchars-' + suffix,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()
        from routes import import_routes, ink_import_routes
        from routes import series_routes, ai_account_routes
        app = Flask(__name__)
        for mod in (import_routes, ink_import_routes, series_routes,
                    ai_account_routes):
            app.register_blueprint(mod.bp)
        cls.client = app.test_client()
        cls.doc_ids = []
        cls.series_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT doc_id FROM import_tasks WHERE user_id=%s "
                    "AND doc_id IS NOT NULL", (cls.uid,))
                cls.doc_ids += [r['doc_id'] for r in cur.fetchall()]
                for sid in cls.series_ids:
                    cur.execute(
                        "SELECT doc_id FROM note_series_items "
                        "WHERE series_id=%s", (sid,))
                    cls.doc_ids += [r['doc_id'] for r in cur.fetchall()]
                    cur.execute(
                        "DELETE FROM note_series_items WHERE series_id=%s",
                        (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s",
                                (sid,))
                paths = []
                for doc_id in set(cls.doc_ids):
                    for table in ('docs', 'resources'):
                        cur.execute(
                            "SELECT attachment FROM %s WHERE id=%%s" % table,
                            (doc_id,))
                        row = cur.fetchone()
                        if row and row.get('attachment'):
                            paths.append(row['attachment'])
                    cur.execute(
                        "DELETE FROM ink_strokes WHERE resource_id=%s",
                        (doc_id,))
                    cur.execute("DELETE FROM paper_ocr WHERE doc_id=%s",
                                (doc_id,))
                    cur.execute("DELETE FROM note_tags WHERE note_id=%s",
                                (doc_id,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
                    cur.execute("DELETE FROM resources WHERE id=%s",
                                (doc_id,))
                for p in set(paths):
                    cur.execute("DELETE FROM files WHERE storage_path=%s",
                                (p,))
                    try:
                        os.remove(os.path.join(UPLOAD_FOLDER, p))
                    except OSError:
                        pass
                cur.execute("DELETE FROM notifications WHERE user_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM import_tasks WHERE user_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _poll(self, task_id):
        task = None
        for _ in range(80):
            g = self.client.get('/api/import/tasks/%d' % task_id,
                                headers=self._h())
            self.assertEqual(g.status_code, 200)
            task = g.get_json()
            if task['status'] in ('done', 'failed'):
                break
            time.sleep(0.4)
        return task

    def _assert_chars(self, task, title_part=None):
        self.assertEqual(task['status'], 'done', task)
        self.assertIn('chars', task, '任务顶层要回 chars')
        self.assertIn('truncated', task, '任务顶层要回 truncated')
        self.assertIsInstance(task['chars'], int)
        self.assertIsInstance(task['truncated'], bool)
        result = task.get('result') or {}
        self.assertEqual(result.get('chars'), task['chars'])
        self.assertEqual(result.get('truncated'), task['truncated'])
        self.assertTrue(result.get('resultTitle'), 'result 要带 resultTitle')
        self.assertEqual(task.get('result_title'), result['resultTitle'])
        if title_part:
            self.assertIn(title_part, result['resultTitle'])

    def test_async_text_import_reports_chars(self):
        body = '微积分基本定理的证明思路如下。' * 40
        r = self.client.post(
            '/api/import/async',
            data={'file': (io.BytesIO(body.encode()), '微积分讲义.txt')},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        task = self._poll(r.get_json()['task_id'])
        self._assert_chars(task, '微积分讲义')
        self.assertGreater(task['chars'], 400)
        self.assertFalse(task['truncated'])

    def test_async_truncated_import_says_so(self):
        body = '长' * 210000
        r = self.client.post(
            '/api/import/async',
            data={'file': (io.BytesIO(body.encode()), '超长笔记.txt')},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        task = self._poll(r.get_json()['task_id'])
        self._assert_chars(task, '超长笔记')
        self.assertTrue(task['truncated'], '超 20 万字截断必须明说')
        self.assertGreaterEqual(task['chars'], 200000)

    def test_async_handwriting_reports_chars_truncated(self):
        r = self.client.post(
            '/api/import/async',
            data={'file': (io.BytesIO(_handwriting_pdf()), '手写课堂.pdf')},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        task = self._poll(r.get_json()['task_id'])
        self._assert_chars(task, '手写课堂')
        self.assertEqual(task['kind'], 'handwriting')

    def test_ink_import_image_reports_chars_truncated(self):
        r = self.client.post(
            '/api/ink-import',
            data={'file': (io.BytesIO(_png()), '手写照片.png')},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertIn('chars', data)
        self.assertIn('truncated', data)
        task = self._poll(data['task_id'])
        self._assert_chars(task, '手写照片')

    def test_archive_batch_task_totals(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('第一章.txt', '第一章正文内容，足够长。' * 20)
            zf.writestr('第二章.txt', '第二章正文内容，也足够长。' * 20)
        r = self.client.post(
            '/api/import/archive',
            data={'file': (io.BytesIO(buf.getvalue()), '整包笔记.zip'),
                  'destination': 'study'},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertEqual(body['ok_count'], 2)
        self.assertGreater(body.get('chars', 0), 400,
                           '整包响应要回总字数')
        self.assertFalse(body.get('truncated'))
        for item in body['results']:
            if item['status'] == 'ok':
                self.assertGreater(item['chars'], 0)
                self.assertIn('truncated', item)
        self.assertTrue(body.get('task_id'), '整包也要建导入任务对账')
        task = self._poll(body['task_id'])
        self._assert_chars(task)
        self.assertEqual(task['chars'], body['chars'])

    def test_archive_series_destination_task(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as zf:
            zf.writestr('合集篇一.txt', '合集第一篇正文。' * 30)
        r = self.client.post(
            '/api/import/archive',
            data={'file': (io.BytesIO(buf.getvalue()), '合集包.zip'),
                  'destination': 'series', 'series_title': '字数合集'},
            headers=self._h(), content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertTrue(body.get('series_id'))
        self.series_ids.append(body['series_id'])
        self.assertTrue(body.get('task_id'))
        task = self._poll(body['task_id'])
        self._assert_chars(task, '字数合集')
        self.assertGreater(task['chars'], 200)

    def test_series_batch_upload_reports_chars(self):
        r = self.client.post(
            '/api/series/batch-upload',
            data={'title': '整套字数合集',
                  'files': [(io.BytesIO(('整套第一篇正文。' * 30).encode()),
                             '整套一.txt'),
                            (io.BytesIO(('整套第二篇正文。' * 30).encode()),
                             '整套二.txt')]},
            headers=self._h(), content_type='multipart/form-data')
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        data = r.get_json().get('data') or r.get_json()
        series = data.get('series') or {}
        if series.get('id'):
            self.series_ids.append(series['id'])
        results = data.get('results') or []
        self.assertEqual(len(results), 2)
        for item in results:
            self.assertEqual(item['status'], 'created', item)
            self.assertGreater(item.get('chars', 0), 200,
                               '合集逐篇要回字数')
            self.assertIn('truncated', item)
        self.assertTrue(data.get('task_id'), '合集整套也要建导入任务')
        task = self._poll(data['task_id'])
        self._assert_chars(task, '整套字数合集')
        self.assertGreater(task['chars'], 400)

    def test_ai_save_note_reports_chars_and_task(self):
        content = '# 极限\n\n' + '极限的定义与性质。' * 30
        r = self.client.post('/api/ai/save-note',
                             json={'title': '极限小结', 'content': content},
                             headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.doc_ids.append(body['id'])
        self.assertEqual(body.get('chars'), len(content))
        self.assertFalse(body.get('truncated'))
        self.assertEqual(body.get('title'), '极限小结')
        self.assertTrue(body.get('task_id'), '聊天存为笔记也要建导入任务')
        task = self._poll(body['task_id'])
        self._assert_chars(task, '极限小结')
        self.assertEqual(task['chars'], len(content))

    def test_convert_to_text_reports_chars(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, "
                    "content, extracted_md, user_id, visibility, format) "
                    "VALUES ('手写', '待转文字', %s, %s, ':::ink-import v1', "
                    "%s, %s, 'private', 'md')",
                    ('conv-' + secrets.token_hex(4),
                     secrets.token_hex(8), '识别出的文字内容。' * 20,
                     self.uid))
                doc_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(doc_id)
        r = self.client.post('/api/import/%d/convert-to-text' % doc_id,
                             headers=self._h())
        self.assertEqual(r.status_code, 202, r.get_data(as_text=True))
        task = self._poll(r.get_json()['task_id'])
        self._assert_chars(task, '待转文字')
        self.assertGreater(task['chars'], 100)
        self.assertFalse(task['truncated'])

    def test_legacy_task_row_normalized_on_read(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO import_tasks (user_id, filename, title, "
                    "mode, kind, status, stage, progress, doc_id, result) "
                    "VALUES (%s, '旧手写.pdf', '旧手写', 'handwriting', "
                    "'handwriting', 'done', 'done', 100, NULL, %s)",
                    (self.uid, json.dumps(
                        {'id': 1, 'title': '旧手写', 'kind': 'handwriting',
                         'ocr_chars': 4790, 'vector_truncated': True})))
                task_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        task = self._poll(task_id)
        self._assert_chars(task, '旧手写')
        self.assertEqual(task['chars'], 4790)
        self.assertTrue(task['truncated'])


if __name__ == '__main__':
    unittest.main()
