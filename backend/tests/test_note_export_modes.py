# -*- coding: utf-8 -*-
"""导出打印三模式（00 §5.7）：文章+手写分栏 / 仅文章 / 仅手写。

POST /api/notes/<id>/export?format=docx|pdf&mode=article|split|ink
- 不传 mode / mode=article：旧行为不变（仅文章）。
- mode=split：A4 横向分栏，左文章右手写（笔画渲染成图）+ 书签文字。
- mode=ink：只要手写那一侧（错题本），正文不进文件。
- 手写来源 ink_strokes（ZYIK 二进制）+ note_annotations 书签/便签文字；
  只带作者与导出者本人的，第三人的草稿不进文件；hide_annotations
  生效时作者的墨迹/书签对非作者隐藏（与 /api/inks 同口径）。
- 没手写也没书签时 split/ink 明说 400，不硬编空文件；
  pptx 不支持分栏/仅手写，400 明说。

断言查文件内容（docx 解 zip 看 document.xml 与 media），不只看 200。
跑法（backend 目录下）：
    PANDOC_BIN=... DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_note_export_modes.py -v
"""
import io
import os
import secrets
import shutil
import struct
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

ARTICLE_MARK = '文章独有标记甲乙丙'
BOOKMARK_MARK = '书签独有标记丁戊己'
CONTENT = '# 分栏测试\n\n%s，这是正文。\n' % ARTICLE_MARK


def _zyik_v2(strokes):
    """按 ink_binary.dart 的 ZYIK v2 格式拼笔画本体（测试夹具）。"""
    out = bytearray(b'ZYIK')
    out.append(2)
    out += struct.pack('<I', len(strokes))
    for tool, argb, width, page, points in strokes:
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x0, y0 = min(xs), min(ys)
        w, h = max(xs) - x0, max(ys) - y0
        out.append(tool)
        out += struct.pack('<I', argb)
        out += struct.pack('<f', width)
        out += struct.pack('<I', page)
        out += struct.pack('<I', len(points))
        out += struct.pack('<ffff', x0, y0, w, h)
        for x, y in points:
            nx = (x - x0) / w if w else 0.0
            ny = (y - y0) / h if h else 0.0
            out += struct.pack('<ffffI', nx, ny, 1.0, 0.0, 0)
    return bytes(out)


INK_BLOB = _zyik_v2([
    (0, 0xFF9A6A35, 3.0, 0, [(10, 10), (60, 40), (110, 15), (160, 60)]),
    (1, 0xFFFFD54F, 14.0, 0, [(10, 90), (160, 90)]),
])


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for key, nick in (('a', '分栏甲'), ('b', '分栏乙'), ('c', '分栏丙')):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)", ('expm-%s-%s' % (key, suffix), nick))
                ids['uid_' + key] = cur.lastrowid
                tok = secrets.token_hex(24)
                ids['tok_' + key] = tok
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (tok, ids['uid_' + key]))

            def doc(title, content, hide=0):
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content,"
                    " user_id, visibility, downloadable, preview_only, price,"
                    " hide_annotations) VALUES ('note', %s, %s, %s, %s, %s,"
                    " 'public', 1, 0, 0, %s)",
                    (title, 'expm-' + secrets.token_hex(6),
                     secrets.token_hex(8), content, ids['uid_a'], hide))
                return cur.lastrowid

            ids['doc'] = doc('分栏笔记', CONTENT)
            ids['doc_plain'] = doc('没手写笔记', CONTENT)
            ids['doc_hide'] = doc('隐藏批注笔记', CONTENT, hide=1)
            # 作者甲的手写块 + 书签文字
            for doc_id in (ids['doc'], ids['doc_hide']):
                cur.execute(
                    "INSERT INTO ink_strokes (resource_id, kind, block_id,"
                    " owner_user_id, strokes, canvas_w, canvas_h)"
                    " VALUES (%s, 'block', 'blk-1', %s, %s, 200, 120)",
                    (doc_id, ids['uid_a'], INK_BLOB))
            cur.execute(
                "INSERT INTO note_annotations (doc_id, user_id, strokes, kind,"
                " note_text) VALUES (%s, %s, '', 'bookmark', %s)",
                (ids['doc'], ids['uid_a'], BOOKMARK_MARK))
            # 第三人丙在甲笔记上的阅读草稿：谁导出都不许带出去
            cur.execute(
                "INSERT INTO ink_strokes (resource_id, kind, block_id,"
                " owner_user_id, strokes, canvas_w, canvas_h)"
                " VALUES (%s, 'annotation', 'reader-draft-c', %s, %s, 200, 120)",
                (ids['doc_plain'], ids['uid_c'], INK_BLOB))
        conn.commit()
    finally:
        conn.close()
    ids['suffix'] = suffix
    return ids


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for doc_id in (seed['doc'], seed['doc_plain'], seed['doc_hide']):
                cur.execute("DELETE FROM ink_strokes WHERE resource_id=%s", (doc_id,))
                cur.execute("DELETE FROM note_annotations WHERE doc_id=%s", (doc_id,))
                cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
            for key in ('a', 'b', 'c'):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (seed['uid_' + key],))
                cur.execute("DELETE FROM users WHERE id=%s", (seed['uid_' + key],))
        conn.commit()
    finally:
        conn.close()


def _docx_parts(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    xml = z.read('word/document.xml').decode('utf-8')
    media = [n for n in z.namelist() if n.startswith('word/media/')]
    return xml, media


@unittest.skipUnless(os.environ.get('PANDOC_BIN') or shutil.which('pandoc'),
                     'pandoc 不在 PATH 上，跳过真转换')
class NoteExportModesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.seed = _seed()
        cls.client = app.test_client()
        cls.h = {k: {'Authorization': 'Bearer ' + cls.seed['tok_' + k]}
                 for k in ('a', 'b', 'c')}

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _export(self, doc, who='a', fmt='docx', mode=None):
        url = '/api/notes/%d/export?format=%s' % (doc, fmt)
        if mode is not None:
            url += '&mode=' + mode
        return self.client.post(url, headers=self.h[who])

    def test_no_mode_is_old_article_only(self):
        r = self._export(self.seed['doc'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        xml, media = _docx_parts(r.data)
        self.assertIn(ARTICLE_MARK, xml)
        self.assertNotIn(BOOKMARK_MARK, xml)
        self.assertEqual(media, [])

    def test_mode_article_same_as_old(self):
        r = self._export(self.seed['doc'], mode='article')
        self.assertEqual(r.status_code, 200, r.data[:300])
        xml, media = _docx_parts(r.data)
        self.assertIn(ARTICLE_MARK, xml)
        self.assertEqual(media, [])

    def test_mode_split_has_article_ink_and_bookmark_landscape(self):
        r = self._export(self.seed['doc'], mode='split')
        self.assertEqual(r.status_code, 200, r.data[:300])
        xml, media = _docx_parts(r.data)
        self.assertIn(ARTICLE_MARK, xml)
        self.assertIn(BOOKMARK_MARK, xml)
        self.assertTrue(media, '分栏右栏应有手写渲染图')
        self.assertIn('landscape', xml, '分栏应是 A4 横向')

    def test_mode_ink_excludes_article(self):
        r = self._export(self.seed['doc'], mode='ink')
        self.assertEqual(r.status_code, 200, r.data[:300])
        xml, media = _docx_parts(r.data)
        self.assertNotIn(ARTICLE_MARK, xml)
        self.assertIn(BOOKMARK_MARK, xml)
        self.assertTrue(media, '仅手写应有手写渲染图')

    def test_mode_split_pdf(self):
        r = self._export(self.seed['doc'], fmt='pdf', mode='split')
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertTrue(r.data[:5] == b'%PDF-')

    def test_mode_ink_pdf(self):
        r = self._export(self.seed['doc'], fmt='pdf', mode='ink')
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertTrue(r.data[:5] == b'%PDF-')

    def test_invalid_mode_400(self):
        r = self._export(self.seed['doc'], mode='everything')
        self.assertEqual(r.status_code, 400)

    def test_pptx_split_400(self):
        r = self._export(self.seed['doc'], fmt='pptx', mode='split')
        self.assertEqual(r.status_code, 400)

    def test_ink_mode_without_ink_400(self):
        r = self._export(self.seed['doc_plain'], mode='ink')
        self.assertEqual(r.status_code, 400)
        self.assertIn('手写', r.get_json()['error'])

    def test_split_without_ink_400(self):
        r = self._export(self.seed['doc_plain'], mode='split')
        self.assertEqual(r.status_code, 400)

    def test_third_party_draft_not_exported(self):
        """丙的草稿在甲的笔记上：甲导出仅手写也不能把丙的带出去。"""
        r = self._export(self.seed['doc_plain'], who='a', mode='ink')
        self.assertEqual(r.status_code, 400)

    def test_hide_annotations_blocks_author_ink_for_others(self):
        r = self._export(self.seed['doc_hide'], who='b', mode='ink')
        self.assertEqual(r.status_code, 400)
        # 作者本人不受隐藏影响
        r2 = self._export(self.seed['doc_hide'], who='a', mode='ink')
        self.assertEqual(r2.status_code, 200, r2.data[:300])


if __name__ == '__main__':
    unittest.main()
