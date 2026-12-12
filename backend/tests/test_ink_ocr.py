# -*- coding: utf-8 -*-
"""手写 OCR 可搜第一片（2026-12-12）：笔画解码/渲染、识别端点存索引、
搜索只命中自己的手写、删墨迹清索引。

视觉模型在测试里打桩（ink_ocr._vision_ocr），不花 API 钱；
本地 tesseract 真跑只验不崩（手写识别率不在本测断言）。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ink_ocr.py -v
连本地 MariaDB 开发库，用完清理自建数据；不要在生产库跑。
"""
import io
import os
import secrets
import struct
import sys
import unittest

os.environ['ZHIYU_INK_OCR_AUTO'] = '0'  # 保存不触发后台识别，测试自己调端点
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
import ink_ocr  # noqa: E402
from search import run_search  # noqa: E402


def encode_v2(strokes):
    """照 Flutter ink_binary.dart ZYIK v2 编码（测试造笔画用）。"""
    out = bytearray(b'ZYIK')
    out.append(2)
    out += struct.pack('<I', len(strokes))
    for tool, width, points in strokes:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x0, y0 = min(xs), min(ys)
        w, h = max(xs) - x0, max(ys) - y0
        out.append(tool)
        out += struct.pack('<I', 0xFF000000)
        out += struct.pack('<f', width)
        out += struct.pack('<I', 0)
        out += struct.pack('<I', len(points))
        out += struct.pack('<ffff', x0, y0, w, h)
        for x, y, pr in points:
            out += struct.pack('<ffffI',
                               (x - x0) / w if w else 0,
                               (y - y0) / h if h else 0, pr, 0.0, 0)
    return bytes(out)


def sample_blob():
    pts = [(10.0 + i * 5, 20.0 + (i % 3) * 8, 0.8) for i in range(20)]
    return encode_v2([(0, 3.0, pts), (2, 10.0, pts)])  # 钢笔 + 橡皮


class DecodeRenderTest(unittest.TestCase):
    def test_decode_v2_skips_eraser_and_renders(self):
        strokes = ink_ocr.decode_strokes(sample_blob())
        self.assertEqual(len(strokes), 1)
        self.assertEqual(strokes[0]['tool'], 0)
        self.assertEqual(len(strokes[0]['points']), 20)
        png = ink_ocr.render_png(strokes)
        self.assertTrue(png.startswith(b'\x89PNG'))

    def test_decode_bad_magic(self):
        with self.assertRaises(ValueError):
            ink_ocr.decode_strokes(b'\x01\x02\x03\x04' * 4)
        text, err, _engine = ink_ocr.ocr_blob(b'nope')
        self.assertEqual(err, 'bad_strokes')

    def test_clean_text_joins_cjk(self):
        self.assertEqual(ink_ocr._clean_ocr_text('手 写 笔 记\nhello world'),
                         '手写笔记\nhello world')


class InkOcrFlowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 确定性（2026-12-12 全量红过一次：GET 期望 404 实际 200）：
        # 模块顶部关 ZHIYU_INK_OCR_AUTO 只在 import 时生效，全量跑时
        # 环境可能被别的用例改动/还原，后台自动识别线程抢先建了索引，
        # 「还没识别 404」就成了竞态。这里在类里再钉死关开关，并把
        # schedule_ink_ocr 打桩成空操作——本类只验手动识别端点，
        # 保存后自动识别不在本类断言范围，不许它抢跑。
        os.environ['ZHIYU_INK_OCR_AUTO'] = '0'
        cls._orig_schedule = ink_ocr.schedule_ink_ocr
        ink_ocr.schedule_ink_ocr = lambda ink_id: None
        init_db()
        suffix = secrets.token_hex(4)
        cls.suffix = suffix
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username, password_hash, nickname) "
                            "VALUES (%s,'x','识别甲')", ('inkocr-a-' + suffix,))
                cls.uid_a = cur.lastrowid
                cur.execute("INSERT INTO users (username, password_hash, nickname) "
                            "VALUES (%s,'x','识别乙')", ('inkocr-b-' + suffix,))
                cls.uid_b = cur.lastrowid
                cls.tok_a, cls.tok_b = secrets.token_hex(24), secrets.token_hex(24)
                for tok, uid in ((cls.tok_a, cls.uid_a), (cls.tok_b, cls.uid_b)):
                    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                                "VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, uid))
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) "
                    "VALUES ('note','识别测试笔记',%s,%s,'# 正文\\n没有那个词。',%s,'private')",
                    ('inkocr-doc-' + suffix, secrets.token_hex(8), cls.uid_a))
                cls.doc = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.tok_a}
        cls.h_b = {'Authorization': 'Bearer ' + cls.tok_b}
        cls.vision_calls = 0
        cls._orig_vision = ink_ocr._vision_ocr

        def fake_vision(png):
            cls.vision_calls += 1
            assert png.startswith(b'\x89PNG')
            return '手写里的秘密词' + suffix
        ink_ocr._vision_ocr = fake_vision

    @classmethod
    def tearDownClass(cls):
        ink_ocr._vision_ocr = cls._orig_vision
        ink_ocr.schedule_ink_ocr = cls._orig_schedule
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE io FROM ink_ocr io JOIN ink_strokes i "
                            "ON io.ink_id=i.id WHERE i.resource_id=%s", (cls.doc,))
                cur.execute("DELETE FROM ink_strokes WHERE resource_id=%s", (cls.doc,))
                cur.execute("DELETE FROM docs WHERE id=%s", (cls.doc,))
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _create_ink(self, block_id):
        r = self.client.post('/api/inks', data={
            'resource_id': str(self.doc), 'block_id': block_id, 'kind': 'block',
            'strokes': (io.BytesIO(sample_blob()), 'strokes.bin'),
        }, content_type='multipart/form-data', headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        ink_id = r.get_json()['data']['id']
        # 清掉同 id 可能残留的旧索引行（旧墨迹删了但索引没清、id 又被
        # 复用时，新墨迹会「一出生就有识别结果」）；本类要验的是手动
        # 识别前确实没有索引，起点必须干净。
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ink_ocr.ensure_ink_ocr_table(cur)
                cur.execute("DELETE FROM ink_ocr WHERE ink_id=%s", (ink_id,))
            conn.commit()
        finally:
            conn.close()
        return ink_id

    def test_ocr_endpoint_cache_auth_and_search(self):
        ink_id = self._create_ink('blk-ocr-1')
        # 还没识别：GET 404 no_ocr；未登录 401；别人 403
        r = self.client.get(f'/api/inks/{ink_id}/ocr', headers=self.h_a)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()['error']['code'], 'no_ocr')
        self.assertEqual(self.client.post(f'/api/inks/{ink_id}/ocr').status_code, 401)
        self.assertEqual(self.client.post(f'/api/inks/{ink_id}/ocr',
                                          headers=self.h_b).status_code, 403)
        # 作者识别：文本存索引
        r = self.client.post(f'/api/inks/{ink_id}/ocr', headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        data = r.get_json()['data']
        self.assertEqual(data['status'], 'done')
        self.assertIn('秘密词' + self.suffix, data['text'])
        self.assertFalse(data['cached'])
        # 再识别走缓存，视觉模型不重复调用
        calls = self.vision_calls
        r = self.client.post(f'/api/inks/{ink_id}/ocr', headers=self.h_a)
        self.assertTrue(r.get_json()['data']['cached'])
        self.assertEqual(self.vision_calls, calls)
        # GET 读回
        r = self.client.get(f'/api/inks/{ink_id}/ocr', headers=self.h_a)
        self.assertIn('秘密词' + self.suffix, r.get_json()['data']['text'])
        # 搜索：作者搜得到（matched_in=ink），别人与游客搜不到
        conn = get_conn()
        try:
            rows, _e, _t, total = run_search(
                conn, '秘密词' + self.suffix, user={'id': self.uid_a})
            self.assertEqual([x['id'] for x in rows], [self.doc])
            self.assertEqual(rows[0]['matched_in'], 'ink')
            self.assertGreaterEqual(total, 1)
            rows_b, _e, _t, _total = run_search(
                conn, '秘密词' + self.suffix, user={'id': self.uid_b})
            self.assertNotIn(self.doc, [x['id'] for x in rows_b])
            rows_g, _e, _t, _total = run_search(conn, '秘密词' + self.suffix)
            self.assertNotIn(self.doc, [x['id'] for x in rows_g])
        finally:
            conn.close()

    def test_delete_ink_clears_ocr_row(self):
        ink_id = self._create_ink('blk-ocr-del')
        r = self.client.post(f'/api/inks/{ink_id}/ocr', headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        r = self.client.delete(f'/api/inks/{ink_id}', headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM ink_ocr WHERE ink_id=%s",
                            (ink_id,))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
