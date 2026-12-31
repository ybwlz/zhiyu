# -*- coding: utf-8 -*-
"""AI 读文件（对账第 25 步切片 4）：/api/ai/chat 接受 file 字段，复用
import 解析链在内存里解析成文字喂模型，不建笔记草稿。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_read_file.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的
测试数据；不要在生产库上跑。DeepSeek 用假 urlopen，不出网。
"""
import io
import json
import os
import secrets
import sys
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_routes  # noqa: E402


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', 'AI读文件')",
                        ('ai-readfile-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'tok': tok}


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_chat_logs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM user_quota WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM docs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM users WHERE id=%s", (seed['uid'],))
        conn.commit()
    finally:
        conn.close()


def _make_app():
    app = Flask(__name__)
    app.register_blueprint(ai_routes.bp)
    return app


class _FakeOneShot:
    """假的 urlopen 一次返回响应：read() 返回整份 Responses API JSON。"""

    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self._payload).encode('utf-8')


def _fake_answer(text='已读完这份文件'):
    return {'status': 'completed',
            'output': [{'type': 'message',
                        'content': [{'type': 'output_text', 'text': text}]}]}


def _make_docx_bytes(marker):
    import docx
    d = docx.Document()
    d.add_paragraph(marker)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _make_pptx_bytes(marker):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])  # 空白版式
    box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text_frame.text = marker
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _make_pdf_bytes(text=None):
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((72, 72), text)
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


class TestAiReadFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.app = _make_app()
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def setUp(self):
        # 各测试共用同一个种子用户：配额测试会把限额改小，每测开始前复位，
        # 否则后面的测试先撞配额（413）而不是走到解析。
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO user_quota (user_id, used_bytes, limit_bytes) "
                            "VALUES (%s, 0, 10737418240) ON DUPLICATE KEY UPDATE "
                            "used_bytes=0, limit_bytes=10737418240", (self.seed['uid'],))
            conn.commit()
        finally:
            conn.close()

    def _auth(self):
        return {'Authorization': 'Bearer ' + self.seed['tok']}

    def _post(self, fields, file_tuple=None):
        """fields: 普通表单字段；file_tuple: (bytes, filename) 或 None。
        返回 (response, captured_request_data_list)。"""
        captured = []

        def _fake_urlopen(req, timeout=180):
            captured.append(req.data)
            return _FakeOneShot(_fake_answer())

        data = dict(fields)
        if file_tuple is not None:
            data['file'] = (io.BytesIO(file_tuple[0]), file_tuple[1])
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', side_effect=_fake_urlopen):
            r = self.client.post('/api/ai/chat', data=data,
                                 content_type='multipart/form-data',
                                 headers=self._auth())
        return r, captured

    def _model_input_text(self, captured):
        self.assertEqual(len(captured), 1, '应恰好调一次模型')
        payload = json.loads(captured[0].decode('utf-8'))
        items = payload['input']
        self.assertEqual(len(items), 1)
        return items[0]['content']

    def _doc_count(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM docs WHERE user_id=%s", (self.seed['uid'],))
                return cur.fetchone()['n']
        finally:
            conn.close()

    def test_md_file_text_reaches_model(self):
        marker = '读文件标记甲' + secrets.token_hex(4)
        before = self._doc_count()
        r, captured = self._post({'question': '把这份文件总结成三点'},
                                 (('## 标题\n\n' + marker + '\n正文第二行。').encode('utf-8'), 'notes.md'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn('已读完这份文件', r.get_json()['answer'])
        sent = self._model_input_text(captured)
        self.assertIn(marker, sent, '文件解析后的文字必须喂给模型')
        self.assertIn('notes.md', sent)
        self.assertEqual(self._doc_count(), before, '读文件不许为一次解析建笔记草稿')

    def test_docx_file_parsed(self):
        marker = '读文件标记乙' + secrets.token_hex(4)
        before = self._doc_count()
        r, captured = self._post({'question': '转成笔记'},
                                 (_make_docx_bytes(marker), 'report.docx'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        sent = self._model_input_text(captured)
        self.assertIn(marker, sent)
        self.assertEqual(self._doc_count(), before)

    def test_pdf_with_text_parsed(self):
        marker = 'ReadFileGamma' + secrets.token_hex(4)
        r, captured = self._post({'question': '总结'},
                                 (_make_pdf_bytes(marker), 'paper.pdf'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        sent = self._model_input_text(captured)
        self.assertIn(marker, sent)

    def test_pptx_file_parsed(self):
        marker = '读文件标记戊' + secrets.token_hex(4)
        before = self._doc_count()
        r, captured = self._post({'question': '总结这份演示'},
                                 (_make_pptx_bytes(marker), 'slides.pptx'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        sent = self._model_input_text(captured)
        self.assertIn(marker, sent, 'pptx 解析后的文字必须喂给模型')
        self.assertEqual(self._doc_count(), before)

    def test_scanned_pdf_rejected(self):
        # 扫描件已自动 OCR（2026-12-29）：无文字层先自动识别，
        # 识别不出才 400 并明说试过，不再赶用户去拍照扫描重拍。
        r, captured = self._post({'question': '读一下'},
                                 (_make_pdf_bytes(None), 'scan.pdf'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('没有文字层', r.get_json()['error'])
        self.assertIn('自动识别', r.get_json()['error'],
                      '提示要明说自动识别已试过')
        self.assertNotIn('拍照扫描', r.get_json()['error'],
                         '不许再赶用户去拍照扫描')
        self.assertEqual(captured, [], '扫描件报错时不许调模型')

    def test_corrupt_docx_human_error(self):
        # PK 魔数过关但内容是垃圾：错误须是人话，不许透原始异常
        r, captured = self._post({'question': '读一下'},
                                 (b'PK\x03\x04' + b'x' * 200, 'broken.docx'))
        self.assertEqual(r.status_code, 400)
        err = r.get_json()['error']
        self.assertEqual(err, '这个文件读不出来，可能已损坏，换一个试试')
        self.assertNotIn('Package not found', err)
        self.assertNotIn('Exception', err)
        self.assertEqual(captured, [], '损坏文件报错时不许调模型')

    def test_corrupt_pdf_human_error_no_raw_exception(self):
        # %PDF 魔数过关但内容是垃圾：原始异常（含临时文件路径）不许透出
        r, captured = self._post({'question': '读一下'},
                                 (b'%PDF-1.4 ' + b'x' * 100, 'broken.pdf'))
        self.assertEqual(r.status_code, 400)
        err = r.get_json()['error']
        self.assertEqual(err, '这个文件读不出来，可能已损坏，换一个试试')
        self.assertNotIn('Failed to open', err)
        self.assertNotIn('/tmp/', err)
        self.assertEqual(captured, [])

    def test_blank_docx_empty_human_error(self):
        # 文件没坏、只是没内容：与损坏区分，提示没读到文字
        r, captured = self._post({'question': '读一下'},
                                 (_make_docx_bytes(''), 'blank.docx'))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error'],
                         '这个文件里没读到文字内容，换一个试试')
        self.assertEqual(captured, [])

    def test_empty_md_human_error(self):
        r, captured = self._post({'question': '读一下'},
                                 (b'   \n\n  \n', 'empty.md'))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error'],
                         '这个文件里没读到文字内容，换一个试试')
        self.assertEqual(captured, [], '空文件不许把空内容喂给模型')

    def test_unsupported_type_rejected(self):
        r, captured = self._post({'question': '读一下'},
                                 (b'MZ fake exe', 'evil.exe'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('不支持的文件类型', r.get_json()['error'])
        self.assertEqual(captured, [])

    def test_oversize_rejected(self):
        r, captured = self._post({'question': '读一下'},
                                 (b'x' * (20 * 1024 * 1024 + 1), 'big.md'))
        self.assertEqual(r.status_code, 400)
        self.assertIn('20MB', r.get_json()['error'])
        self.assertEqual(captured, [])

    def test_file_without_question_uses_default(self):
        marker = '读文件标记丙' + secrets.token_hex(4)
        r, captured = self._post({}, (marker.encode('utf-8'), 'only.md'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        sent = self._model_input_text(captured)
        self.assertIn(marker, sent)
        self.assertIn('请阅读这份文件并总结要点', sent)

    def test_file_plus_image_both_reach_model(self):
        # 文件+图片同发：图片不能被静默丢掉（视觉描述失败时标“无法识别”，
        # 仍进上下文；文件文本也必须在）。假 urlopen 会被调两次
        # （先视觉描述、再主模型），只认带 instructions 的主请求。
        marker = '读文件标记丁' + secrets.token_hex(4)
        captured = []

        def _fake_urlopen(req, timeout=180):
            captured.append(req.data)
            return _FakeOneShot(_fake_answer())

        import base64
        img = 'data:image/png;base64,' + base64.b64encode(b'\x89PNG\r\n\x1a\n' + b'\x00' * 20).decode()
        data = {'question': '一起看',
                'images': [img],
                'file': (io.BytesIO(marker.encode('utf-8')), 'combo.md')}
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', side_effect=_fake_urlopen):
            r = self.client.post('/api/ai/chat', data=data,
                                 content_type='multipart/form-data',
                                 headers=self._auth())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        main = [json.loads(c.decode('utf-8')) for c in captured if b'instructions' in c]
        self.assertEqual(len(main), 1, '主模型应恰好调一次')
        sent = main[0]['input'][0]['content']
        self.assertIn(marker, sent)
        self.assertIn('第1张图', sent)

    def test_quota_blocks_large_file(self):
        # 配额只剩 100 字节：200 字节的文件应被配额拦截，不调模型
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO user_quota (user_id, used_bytes, limit_bytes) "
                            "VALUES (%s, 0, 100) ON DUPLICATE KEY UPDATE used_bytes=0, limit_bytes=100",
                            (self.seed['uid'],))
            conn.commit()
        finally:
            conn.close()
        r, captured = self._post({'question': '读一下'},
                                 (b'y' * 200, 'q.md'))
        self.assertEqual(r.status_code, 413)
        self.assertEqual(r.get_json()['error']['code'], 'quota_exceeded')
        self.assertEqual(captured, [])


if __name__ == '__main__':
    unittest.main()
