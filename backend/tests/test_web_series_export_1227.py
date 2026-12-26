# -*- coding: utf-8 -*-
"""2026-12-27 网页合集整本导出 + zip/文件夹导入 + 整库只读备份。

核真（origin/main 9292a9b）：合集页/任务中心无整本导出入口、后端无接口；
导入 accept 与后端 ALLOWED_EXT 都不含 zip，无文件夹导入；整库备份无入口。
本文件先写失败测试再修。连本地 MariaDB，用完清理自己建的测试数据。
"""
import io
import json
import os
import secrets
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed_user(tag):
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) VALUES (%s,'x',%s)",
                ('se1227-' + tag + '-' + suffix, '导出测试' + tag))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _seed_doc(uid, title, content, visibility='public', downloadable=1):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility,downloadable) "
                "VALUES ('笔记',%s,%s,%s,%s,%s,%s,%s)",
                (title, 'se1227-' + suffix, 'se' + suffix, content, uid, visibility, downloadable))
            did = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return did


def _seed_series(uid, title, doc_ids, description='合集简介文字', cover=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO note_series (user_id,title,description,cover) VALUES (%s,%s,%s,%s)",
                (uid, title, description, cover))
            sid = cur.lastrowid
            for i, did in enumerate(doc_ids):
                cur.execute(
                    "INSERT INTO note_series_items (series_id,doc_id,sort_order) VALUES (%s,%s,%s)",
                    (sid, did, i))
        conn.commit()
    finally:
        conn.close()
    return sid


def _cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM note_series_items WHERE series_id IN "
                            "(SELECT id FROM note_series WHERE user_id=%s)", (uid,))
                cur.execute("DELETE FROM note_series WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


def _zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in entries:
            z.writestr(name, data)
    return buf.getvalue()


class SeriesExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.a_id, cls.a_tok = _seed_user('a')
        cls.b_id, cls.b_tok = _seed_user('b')
        cls.d1 = _seed_doc(cls.a_id, '第一章 入门', '# 入门\n\n第一章正文甲')
        cls.d2 = _seed_doc(cls.a_id, '第二章 私密稿', '私密章节正文乙', visibility='private')
        cls.d3 = _seed_doc(cls.a_id, '第三章 不开放下载', '不开放下载正文丙', downloadable=0)
        cls.sid = _seed_series(cls.a_id, '整本导出测试集', [cls.d1, cls.d2, cls.d3])
        cls.empty_sid = _seed_series(cls.a_id, '只有私密的集',
                                     [_seed_doc(cls.a_id, '藏起来的章', '藏正文', 'private')])

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.a_id, cls.b_id])

    def _export(self, sid, tok=None):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        return self.client.post('/api/series/%s/export' % sid, headers=headers)

    def test_owner_export_zip_order_and_private_included(self):
        r = self._export(self.sid, self.a_tok)
        self.assertEqual(r.status_code, 200, r.data[:300])
        z = zipfile.ZipFile(io.BytesIO(r.data))
        names = z.namelist()
        toc = [n for n in names if '目录' in n]
        self.assertTrue(toc, names)
        toc_text = z.read(toc[0]).decode('utf-8')
        self.assertIn('合集简介文字', toc_text)
        self.assertLess(toc_text.index('第一章'), toc_text.index('第二章'))
        self.assertLess(toc_text.index('第二章'), toc_text.index('第三章'))
        chapter_files = [n for n in names if n.endswith('.md') and '目录' not in n and '合并' not in n]
        self.assertEqual(len(chapter_files), 3, names)
        joined = '\n'.join(z.read(n).decode('utf-8') for n in sorted(chapter_files))
        self.assertIn('第一章正文甲', joined)
        self.assertIn('私密章节正文乙', joined, '作者本人整本导出应含自己的未公开章节')
        merged = [n for n in names if '合并' in n]
        self.assertTrue(merged, names)
        m = z.read(merged[0]).decode('utf-8')
        self.assertLess(m.index('第一章正文甲'), m.index('私密章节正文乙'))

    def test_other_user_export_public_only_and_downloadable_respected(self):
        r = self._export(self.sid, self.b_tok)
        self.assertEqual(r.status_code, 200, r.data[:300])
        z = zipfile.ZipFile(io.BytesIO(r.data))
        everything = '\n'.join(z.read(n).decode('utf-8', 'ignore')
                               for n in z.namelist() if n.endswith('.md'))
        self.assertIn('第一章正文甲', everything)
        self.assertNotIn('私密章节正文乙', everything, '他人私密章节正文不能泄露')
        self.assertNotIn('第二章 私密稿', everything, '他人私密章节标题不能泄露')
        self.assertNotIn('不开放下载正文丙', everything, '作者未开放下载的章节正文不能进整本导出')

    def test_guest_401_and_hidden_series_404(self):
        self.assertEqual(self._export(self.sid).status_code, 401)
        self.assertEqual(self._export(self.empty_sid, self.b_tok).status_code, 404,
                         '一篇公开章节都没有的合集对他人当不存在')
        self.assertEqual(self._export(99999999, self.a_tok).status_code, 404)


class ArchiveImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.a_id, cls.a_tok = _seed_user('imp')

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.a_id])

    def _import_zip(self, data, tok=None, **form):
        headers = {'Authorization': 'Bearer ' + (tok or self.a_tok)}
        payload = {'file': (io.BytesIO(data), '包.zip')}
        payload.update(form)
        return self.client.post('/api/import/archive', data=payload,
                                headers=headers, content_type='multipart/form-data')

    def test_zip_import_md_txt_image_follow_and_per_entry_results(self):
        png = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
        data = _zip_bytes([
            ('讲义/01-入门.md', '# 入门\n\n正文一\n\n![示意图](images/pic.png)'),
            ('讲义/02-进阶.txt', '进阶正文二'),
            ('讲义/images/pic.png', png),
            ('讲义/说明.exe', b'MZ'),
            ('讲义/03-重复.md', '# 入门\n\n正文一\n\n![示意图](images/pic.png)'),
            ('../evil.md', '不该进来'),
        ])
        r = self._import_zip(data, destination='series', series_title='导入成集测试')
        self.assertEqual(r.status_code, 200, r.data[:500])
        body = r.get_json()
        results = {x['name']: x for x in body['results']}
        self.assertEqual(results['讲义/01-入门.md']['status'], 'ok', body)
        self.assertEqual(results['讲义/02-进阶.txt']['status'], 'ok', body)
        self.assertEqual(results['讲义/说明.exe']['status'], 'skipped', body)
        self.assertEqual(results['讲义/03-重复.md']['status'], 'skipped', '同内容去重')
        self.assertIn(results['../evil.md']['status'], ('skipped', 'failed'))
        self.assertTrue(body.get('series_id'), '选了导入成合集应回 series_id')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT content, visibility FROM docs WHERE id=%s",
                            (results['讲义/01-入门.md']['doc_id'],))
                row = cur.fetchone()
                self.assertIn('/uploads/', row['content'], '相对图片应跟随导入换成站内地址')
                self.assertNotIn('](images/pic.png)', row['content'])
                cur.execute("SELECT COUNT(*) AS c FROM note_series_items WHERE series_id=%s",
                            (body['series_id'],))
                self.assertEqual(cur.fetchone()['c'], 2)
        finally:
            conn.close()

    def test_zip_import_to_study_and_bad_zip_and_guest(self):
        data = _zip_bytes([('a.md', '书房导入正文')])
        r = self._import_zip(data, destination='study')
        self.assertEqual(r.status_code, 200, r.data[:300])
        body = r.get_json()
        self.assertEqual(body['ok_count'], 1)
        self.assertFalse(body.get('series_id'))
        bad = self._import_zip(b'not a zip at all')
        self.assertEqual(bad.status_code, 400)
        guest = self.client.post(
            '/api/import/archive',
            data={'file': (io.BytesIO(data), '包.zip')},
            content_type='multipart/form-data')
        self.assertEqual(guest.status_code, 401)

    def test_folder_files_import_with_relative_paths(self):
        png = b'\x89PNG\r\n\x1a\n' + b'\x00' * 32
        r = self.client.post(
            '/api/import/archive',
            data={
                'files': [(io.BytesIO('# 文件夹章\n\n![图](img/p.png)'.encode()), '01.md'),
                          (io.BytesIO(png), 'p.png')],
                'paths': json.dumps(['我的夹/01.md', '我的夹/img/p.png']),
                'destination': 'study',
            },
            headers={'Authorization': 'Bearer ' + self.a_tok},
            content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.data[:500])
        body = r.get_json()
        self.assertEqual(body['ok_count'], 1, body)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT content FROM docs WHERE id=%s",
                            (body['results'][0]['doc_id'],))
                self.assertIn('/uploads/', cur.fetchone()['content'])
        finally:
            conn.close()


class BackupExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.a_id, cls.a_tok = _seed_user('bk')
        cls.b_id, cls.b_tok = _seed_user('bk2')
        _seed_doc(cls.a_id, '我的备份篇', '备份正文甲', visibility='private')
        _seed_doc(cls.b_id, '别人的篇', '别人正文乙', visibility='private')

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.a_id, cls.b_id])

    def test_backup_only_own_notes(self):
        r = self.client.post('/api/export/backup',
                             headers={'Authorization': 'Bearer ' + self.a_tok})
        self.assertEqual(r.status_code, 200, r.data[:300])
        z = zipfile.ZipFile(io.BytesIO(r.data))
        everything = '\n'.join(z.read(n).decode('utf-8', 'ignore')
                               for n in z.namelist() if n.endswith(('.md', '.json')))
        self.assertIn('备份正文甲', everything)
        self.assertNotIn('别人正文乙', everything)
        guest = self.client.post('/api/export/backup')
        self.assertEqual(guest.status_code, 401)


if __name__ == '__main__':
    unittest.main()
