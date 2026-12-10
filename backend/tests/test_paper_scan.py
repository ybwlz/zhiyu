# -*- coding: utf-8 -*-
"""纸第二片「扫描成纸」（00 §6.4）：POST /api/paper/scan。

手机拍照/选图 → 后端收图 → Pillow 校验/旋正/限宽 → PyMuPDF 一图一页
拼 PDF → 建私密 doc（attachment = imports/<16hex>.pdf）→ 复用纸第一片
的 GET /api/paper/<id> + 逐页渲染 + 墨迹层。OCR 不在本片。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_paper_scan.py -v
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


def _make_png(width, height, color):
    """一张纯色 PNG 字节（Pillow 生成，模拟手机照片）。"""
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (width, height), color).save(buf, format='PNG')
    return buf.getvalue()


class PaperScanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', '扫描测试')", ('scan-a-' + suffix,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()
        cls.client = Flask(__name__)
        cls.client.register_blueprint(paper_routes.bp)
        cls.client = cls.client.test_client()
        cls.created_doc_ids = []
        cls.created_paths = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for doc_id in cls.created_doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
                    cur.execute("DELETE FROM resources WHERE id=%s",
                                (doc_id,))
                for p in cls.created_paths:
                    cur.execute(
                        "DELETE FROM files WHERE storage_path=%s", (p,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()
        for p in cls.created_paths:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, p))
            except OSError:
                pass
            base = os.path.splitext(os.path.basename(p))[0]
            shutil.rmtree(
                os.path.join(UPLOAD_FOLDER, 'previews', 'paper', base),
                ignore_errors=True)

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _scan(self, files, **form):
        data = dict(form)
        if files is not None:
            data['images'] = files
        return self.client.post('/api/paper/scan', data=data,
                                headers=self._h(),
                                content_type='multipart/form-data')

    def _track(self, doc_id):
        self.created_doc_ids.append(doc_id)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for table in ('docs', 'resources'):
                    cur.execute(
                        "SELECT attachment FROM %s WHERE id=%%s" % table,
                        (doc_id,))
                    row = cur.fetchone()
                    if row and row.get('attachment'):
                        self.created_paths.append(row['attachment'])
                        break
        finally:
            conn.close()

    def test_scan_two_images_creates_paper(self):
        png1 = _make_png(400, 600, (200, 30, 30))
        png2 = _make_png(600, 400, (30, 60, 200))
        r = self._scan([(io.BytesIO(png1), 'page1.png'),
                        (io.BytesIO(png2), 'page2.png')],
                       title='扫描测试讲义')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['title'], '扫描测试讲义')
        self.assertEqual(data['pages'], 2)
        doc_id = data['id']
        self.assertGreater(doc_id, 0)
        self._track(doc_id)
        # 落成的 doc 直接就是纸：信息 + 逐页渲染都走第一片的链路。
        r = self.client.get('/api/paper/%d' % doc_id, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        info = r.get_json()['data']
        self.assertEqual(info['pages'], 2)
        self.assertEqual(info['source_ext'], 'pdf')
        r = self.client.get('/api/paper/%d/page/1' % doc_id,
                            headers=self._h())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, 'image/png')
        self.assertTrue(r.get_data().startswith(b'\x89PNG'), '不是 PNG')

    def test_scan_default_title(self):
        r = self._scan([(io.BytesIO(_make_png(300, 400, (0, 120, 0))),
                         'a.jpg')])
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertTrue(data['title'].startswith('扫描文档 '), data['title'])
        self.assertEqual(data['pages'], 1)
        self._track(data['id'])

    def test_scan_avif_and_heic_named_images(self):
        # 手机照片新格式：AVIF 内容、.heic 扩展名都不许再 400。
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', (300, 400), (90, 90, 160)).save(buf, format='AVIF')
        r = self._scan([(io.BytesIO(buf.getvalue()), 'photo.avif')],
                       title='avif 扫描')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self._track(r.get_json()['data']['id'])
        # 扩展名 .heic、内容可解码时按实际格式认，不看名字拦。
        r = self._scan([(io.BytesIO(_make_png(300, 400, (10, 10, 10))),
                         'IMG_0001.heic')], title='heic 扫描')
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self._track(r.get_json()['data']['id'])

    def test_scan_requires_login(self):
        r = self.client.post(
            '/api/paper/scan',
            data={'images': [(io.BytesIO(_make_png(10, 10, (1, 1, 1))),
                              'a.png')]},
            content_type='multipart/form-data')
        self.assertEqual(r.status_code, 401)

    def test_scan_no_images_400(self):
        r = self._scan([])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'no_images')

    def test_scan_too_many_images_400(self):
        files = [(io.BytesIO(_make_png(10, 10, (1, 1, 1))), 'p%d.png' % i)
                 for i in range(21)]
        r = self._scan(files)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'too_many_images')

    def test_scan_non_image_400(self):
        r = self._scan([(io.BytesIO(b'not an image at all'), 'evil.png')])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'bad_image')

    def test_scan_oversize_single_image_400(self):
        big = b'\x00' * (10 * 1024 * 1024 + 1)
        r = self._scan([(io.BytesIO(big), 'huge.jpg')])
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'image_too_large')


if __name__ == '__main__':
    unittest.main()
