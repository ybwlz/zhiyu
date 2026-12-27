# -*- coding: utf-8 -*-
"""2026-12-27 整库备份一键恢复核真补齐。

核真（origin/main 1de11b8）：整库只读备份 manifest 是裸数组，只有
file/title/type/visibility/folder_id/时间——无标签、无文件夹名、无合集、
无封面；无恢复接口，任务中心明说「可用导入导回」。
本批：导出 manifest 升 v2（文件夹路径/标签/合集/封面），恢复兼容旧包
并明说旧包缺什么；预览→整页确认→恢复前自动快照→逐项结果。
只连本地 MariaDB 造测试用户，绝不在生产真账号试恢复。用完清理。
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
                ('br1227-' + tag + '-' + suffix, '恢复测试' + tag))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _seed_doc(uid, title, content, visibility='private', folder_id=None):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility,folder_id) "
                "VALUES ('笔记',%s,%s,%s,%s,%s,%s,%s)",
                (title, 'br1227-' + suffix, 'br' + suffix, content, uid, visibility, folder_id))
            did = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return did


def _cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM note_series_items WHERE series_id IN "
                            "(SELECT id FROM note_series WHERE user_id=%s)", (uid,))
                cur.execute("DELETE FROM note_series WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM note_tags WHERE note_id IN "
                            "(SELECT id FROM docs WHERE user_id=%s)", (uid,))
                cur.execute("DELETE FROM tags WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM doc_versions WHERE doc_id IN "
                            "(SELECT id FROM docs WHERE user_id=%s)", (uid,))
                cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM folders WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


def _docs_of(uid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id,title,content,visibility,folder_id FROM docs "
                        "WHERE user_id=%s AND trashed_at IS NULL ORDER BY id", (uid,))
            return cur.fetchall()
    finally:
        conn.close()


class BackupRestoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.a_id, cls.a_tok = _seed_user('a')
        cls.b_id, cls.b_tok = _seed_user('b')

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.a_id, cls.b_id])

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _export(self, tok):
        r = self.client.post('/api/export/backup', headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.data[:200])
        return r.data

    def _preview(self, tok, raw, name='知屿备份.zip'):
        return self.client.post(
            '/api/backup/restore/preview', headers=self._h(tok),
            data={'file': (io.BytesIO(raw), name)},
            content_type='multipart/form-data')

    def _restore(self, tok, raw, strategy='skip', confirm='1'):
        return self.client.post(
            '/api/backup/restore', headers=self._h(tok),
            data={'file': (io.BytesIO(raw), '知屿备份.zip'),
                  'strategy': strategy, 'confirm': confirm},
            content_type='multipart/form-data')

    def test_01_unauthenticated_401_not_404(self):
        for path in ('/api/backup/restore/preview', '/api/backup/restore',
                     '/api/backup/snapshots'):
            r = self.client.post(path) if 'snapshots' not in path else self.client.get(path)
            self.assertEqual(r.status_code, 401, path)

    def test_02_export_manifest_v2_has_folders_tags_series(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO folders (user_id,name) VALUES (%s,'恢复夹')",
                            (self.a_id,))
                fid = cur.lastrowid
                cur.execute("INSERT INTO tags (user_id,name) VALUES (%s,'恢复签')",
                            (self.a_id,))
                tid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        d = _seed_doc(self.a_id, '甲篇恢复', '甲正文', folder_id=fid)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_tags (note_id,tag_id) VALUES (%s,%s)", (d, tid))
                cur.execute("INSERT INTO note_series (user_id,title,description) "
                            "VALUES (%s,'恢复合集','合集说明')", (self.a_id,))
                sid = cur.lastrowid
                cur.execute("INSERT INTO note_series_items (series_id,doc_id,sort_order) "
                            "VALUES (%s,%s,0)", (sid, d))
            conn.commit()
        finally:
            conn.close()
        raw = self._export(self.a_tok)
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            manifest = json.loads(zf.read('manifest.json').decode('utf-8'))
            readme = zf.read('说明.md').decode('utf-8')
        self.assertEqual(manifest['version'], 2)
        note = [n for n in manifest['notes'] if n['title'] == '甲篇恢复'][0]
        self.assertEqual(note['folder_path'], ['恢复夹'])
        self.assertIn('恢复签', note['tags'])
        self.assertEqual(note['series'][0]['title'], '恢复合集')
        self.assertIn('一键恢复', readme)
        self.assertNotIn('还不能一键恢复', readme)
        self.__class__.backup_raw = raw
        self.__class__.doc_a = d

    def test_03_preview_counts_and_unsupported(self):
        # 删掉甲篇后再预览：应算新增；同名同内容算相同跳过
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_tags WHERE note_id=%s", (self.doc_a,))
                cur.execute("DELETE FROM note_series_items WHERE doc_id=%s", (self.doc_a,))
                cur.execute("DELETE FROM docs WHERE id=%s", (self.doc_a,))
            conn.commit()
        finally:
            conn.close()
        r = self._preview(self.a_tok, self.backup_raw)
        self.assertEqual(r.status_code, 200, r.data[:300])
        data = r.get_json()
        self.assertGreaterEqual(data['counts']['new'], 1)
        self.assertIn('回收站', ''.join(data['unsupported']))
        item = [i for i in data['items'] if i['title'] == '甲篇恢复'][0]
        self.assertEqual(item['action'], 'new')
        # 预览不许落任何数据
        self.assertNotIn('甲篇恢复', [d['title'] for d in _docs_of(self.a_id)])

    def test_04_restore_skip_default_snapshot_and_structure(self):
        r = self._restore(self.a_tok, self.backup_raw)
        self.assertEqual(r.status_code, 200, r.data[:400])
        data = r.get_json()
        self.assertTrue(data['snapshot']['name'], '恢复前必须留快照')
        self.assertGreaterEqual(data['counts']['created'], 1)
        docs = _docs_of(self.a_id)
        restored = [d for d in docs if d['title'] == '甲篇恢复']
        self.assertEqual(len(restored), 1)
        self.assertIn('甲正文', restored[0]['content'])
        self.assertEqual(restored[0]['visibility'], 'private')
        self.assertTrue(restored[0]['folder_id'], '文件夹应恢复')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT t.name FROM note_tags nt JOIN tags t ON t.id=nt.tag_id "
                            "WHERE nt.note_id=%s", (restored[0]['id'],))
                self.assertIn('恢复签', [x['name'] for x in cur.fetchall()])
                cur.execute("SELECT COUNT(*) AS c FROM note_series_items nsi "
                            "JOIN note_series ns ON ns.id=nsi.series_id "
                            "WHERE ns.user_id=%s AND ns.title='恢复合集' AND nsi.doc_id=%s",
                            (self.a_id, restored[0]['id']))
                self.assertEqual(cur.fetchone()['c'], 1)
        finally:
            conn.close()
        # 快照可下载且只限本人
        name = data['snapshot']['name']
        ok = self.client.get('/api/backup/snapshots/' + name, headers=self._h(self.a_tok))
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(ok.data)))
        other = self.client.get('/api/backup/snapshots/' + name, headers=self._h(self.b_tok))
        self.assertIn(other.status_code, (403, 404))
        # 再恢复一次默认跳过同名，不重复建
        r2 = self._restore(self.a_tok, self.backup_raw)
        self.assertEqual(r2.status_code, 200, r2.data[:300])
        self.assertEqual(len([d for d in _docs_of(self.a_id)
                              if d['title'] == '甲篇恢复']), 1)

    def test_05_conflict_strategies_copy_and_overwrite(self):
        # 改掉现有甲篇正文制造冲突
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE docs SET content='改过的正文' WHERE user_id=%s AND title='甲篇恢复'",
                            (self.a_id,))
            conn.commit()
        finally:
            conn.close()
        r = self._preview(self.a_tok, self.backup_raw)
        item = [i for i in r.get_json()['items'] if i['title'] == '甲篇恢复'][0]
        self.assertEqual(item['action'], 'conflict')
        # 默认 skip：不动现有
        self._restore(self.a_tok, self.backup_raw, strategy='skip')
        cur_docs = [d for d in _docs_of(self.a_id) if d['title'] == '甲篇恢复']
        self.assertEqual(cur_docs[0]['content'], '改过的正文')
        # overwrite：覆盖且旧版进 doc_versions
        r = self._restore(self.a_tok, self.backup_raw, strategy='overwrite')
        self.assertEqual(r.status_code, 200, r.data[:300])
        cur_docs = [d for d in _docs_of(self.a_id) if d['title'] == '甲篇恢复']
        self.assertIn('甲正文', cur_docs[0]['content'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT content FROM doc_versions WHERE doc_id=%s",
                            (cur_docs[0]['id'],))
                self.assertIn('改过的正文', [x['content'] for x in cur.fetchall()])
        finally:
            conn.close()
        # copy：另存副本
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE docs SET content='又改了' WHERE id=%s", (cur_docs[0]['id'],))
            conn.commit()
        finally:
            conn.close()
        r = self._restore(self.a_tok, self.backup_raw, strategy='copy')
        self.assertEqual(r.status_code, 200, r.data[:300])
        titles = [d['title'] for d in _docs_of(self.a_id)]
        self.assertTrue(any('恢复副本' in t for t in titles), titles)

    def test_06_bad_packages_rejected_human_400(self):
        cases = []
        cases.append(b'not a zip')
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('随便.md', 'hi')
        cases.append(buf.getvalue())  # 无 manifest
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('manifest.json', '{"version":2,"notes":[{"file":"../evil.md","title":"x"}]}')
            z.writestr('../evil.md', 'x')
        cases.append(buf.getvalue())  # 穿越
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('manifest.json', '不是json')
        cases.append(buf.getvalue())
        for raw in cases:
            r = self._preview(self.a_tok, raw)
            self.assertEqual(r.status_code, 400, r.data[:200])
            self.assertTrue(r.get_json().get('error'))
        # 没确认不许执行
        r = self._restore(self.a_tok, self.backup_raw, confirm='')
        self.assertEqual(r.status_code, 400)

    def test_07_old_v1_package_and_other_user_no_impersonation(self):
        buf = io.BytesIO()
        manifest = [{'file': '笔记/001-旧包篇.md', 'title': '旧包篇', 'type': '笔记',
                     'visibility': 'public', 'folder_id': 999,
                     'author': '别人', 'user_id': self.a_id}]
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
            z.writestr('笔记/001-旧包篇.md', '# 旧包篇\n\n旧包正文')
        raw = buf.getvalue()
        r = self._preview(self.b_tok, raw)
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertIn('旧版备份', ''.join(r.get_json()['unsupported']))
        r = self._restore(self.b_tok, raw)
        self.assertEqual(r.status_code, 200, r.data[:300])
        docs = [d for d in _docs_of(self.b_id) if d['title'] == '旧包篇']
        self.assertEqual(len(docs), 1)
        # 公开也先落私密，不冒充原作者、不进 a 的账号
        self.assertEqual(docs[0]['visibility'], 'private')
        self.assertNotIn('旧包篇', [d['title'] for d in _docs_of(self.a_id)])

    def test_08_images_follow_restore(self):
        png = bytes.fromhex(
            '89504e470d0a1a0a0000000d4948445200000001000000010806000000'
            '1f15c4890000000a49444154789c6360000000020001e221bc3300000000'
            '49454e44ae426082')
        buf = io.BytesIO()
        manifest = {'version': 2, 'notes': [
            {'file': '笔记/001-图篇.md', 'title': '图篇恢复', 'type': '笔记',
             'visibility': 'private', 'folder_path': [], 'tags': [], 'series': []}]}
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
            z.writestr('笔记/001-图篇.md', '# 图篇恢复\n\n![图](../images/pic.png)')
            z.writestr('images/pic.png', png)
        r = self._restore(self.b_tok, buf.getvalue())
        self.assertEqual(r.status_code, 200, r.data[:300])
        docs = [d for d in _docs_of(self.b_id) if d['title'] == '图篇恢复']
        self.assertEqual(len(docs), 1)
        self.assertIn('/uploads/', docs[0]['content'])
        self.assertNotIn('../images/', docs[0]['content'])


if __name__ == '__main__':
    unittest.main()
