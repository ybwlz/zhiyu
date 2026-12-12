# -*- coding: utf-8 -*-
"""配额接线（对账第 21 步）：files 注册表 + user_quota 读写 + 上传前拦截 + 孤儿回收。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_quota.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。上传产生的文件落在 backend/uploads/ 下，tearDown 会删掉。
"""
import base64
import importlib.util
import io
import os
import secrets
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402

# 最小合法 PNG（仅魔数须真，其余随机填充——每测一个唯一内容，
# 避免跨测试的 sha256 去重互相干扰 delta 断言）
def _png(n=100):
    return b'\x89PNG\r\n\x1a\n' + secrets.token_bytes(n)


# 假 PDF（附件口只验扩展名白名单，不验魔数）
def _pdf(n=50):
    return b'%PDF-1.4 fake content for quota test\n' + secrets.token_bytes(n)


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '配额甲')", ('quota-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '配额乙')", ('quota-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '配额测试私密笔记', %s, %s, '# 私\\n正文。', %s, 'private')",
                ('quota-doc-priv-' + suffix, secrets.token_hex(8), uid_a))
            doc_priv = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b,
            'tok_a': tok_a, 'tok_b': tok_b, 'doc_priv': doc_priv}


def _cleanup_all(seed, created_paths):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for p in created_paths:
                p = p.split('?')[0]
                rel = p[9:] if p.startswith('/uploads/') else p
                cur.execute("DELETE FROM files WHERE storage_path=%s", (rel,))
                full = os.path.join(UPLOAD_FOLDER, rel)
                try:
                    if os.path.isfile(full):
                        os.remove(full)
                except Exception:
                    pass
            cur.execute("DELETE FROM docs WHERE id=%s", (seed['doc_priv'],))
            cur.execute("DELETE FROM docs WHERE user_id=%s", (seed['uid_a'],))
            cur.execute("DELETE FROM user_quota WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


def _files_row(storage_path):
    # 上传返回签名 URL（?exp&sig）：查 files 前剥掉签名
    storage_path = storage_path.split('?')[0]
    rel = storage_path[9:] if storage_path.startswith('/uploads/') else storage_path
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, sha256, size_bytes, ref_count, owner_user_id, "
                        "storage_path FROM files WHERE storage_path=%s", (rel,))
            return cur.fetchone()
    finally:
        conn.close()


def _used_bytes(uid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT used_bytes, limit_bytes FROM user_quota WHERE user_id=%s", (uid,))
            row = cur.fetchone()
            return (int(row['used_bytes']), int(row['limit_bytes'])) if row else (0, 5368709120)
    finally:
        conn.close()


def _set_limit(uid, limit):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO user_quota (user_id, used_bytes, limit_bytes) "
                        "VALUES (%s, 0, %s) ON DUPLICATE KEY UPDATE limit_bytes=%s",
                        (uid, limit, limit))
        conn.commit()
    finally:
        conn.close()


def _load_gc_module():
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        'scripts', 'quota_gc.py')
    spec = importlib.util.spec_from_file_location('quota_gc', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class QuotaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()  # 建 files / user_quota 表（幂等）
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}
        cls.created_paths = []

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed, cls.created_paths)

    # ── 建表 ──
    def test_tables_exist(self):
        """files / user_quota 表存在，默认限额 5GB"""
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.TABLES "
                            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('files', 'user_quota')")
                self.assertEqual(cur.fetchone()['c'], 2)
                cur.execute("SELECT COLUMN_DEFAULT AS d FROM INFORMATION_SCHEMA.COLUMNS "
                            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='user_quota' "
                            "AND COLUMN_NAME='limit_bytes'")
                self.assertEqual(int(cur.fetchone()['d']), 5368709120)
        finally:
            conn.close()

    # ── 笔记图片：登记 + 配额计数 + 去重 ──
    def test_upload_image_registers_and_counts(self):
        """限额内上传：files 行 + used_bytes 正确增加"""
        before, _ = _used_bytes(self.seed['uid_a'])
        r = self.client.post('/api/upload/image', headers=self.h_a,
                             data={'file': (io.BytesIO(_png(100)), 'a.png')},
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        url = r.get_json()['url']
        self.__class__.created_paths.append(url)
        row = _files_row(url)
        self.assertIsNotNone(row, 'files 表应有登记行')
        self.assertEqual(row['size_bytes'], 108)
        self.assertEqual(row['ref_count'], 1)
        self.assertEqual(row['owner_user_id'], self.seed['uid_a'])
        after, _ = _used_bytes(self.seed['uid_a'])
        self.assertEqual(after - before, 108)

    def test_upload_image_dedup(self):
        """同一内容再传：复用已有路径、ref_count+1、used_bytes 不变"""
        payload = _png(200)
        r1 = self.client.post('/api/upload/image', headers=self.h_a,
                              data={'file': (io.BytesIO(payload), 'b.png')},
                              content_type='multipart/form-data')
        self.assertEqual(r1.status_code, 200)
        url1 = r1.get_json()['url']
        self.__class__.created_paths.append(url1)
        before, _ = _used_bytes(self.seed['uid_a'])
        r2 = self.client.post('/api/upload/image', headers=self.h_a,
                              data={'file': (io.BytesIO(payload), 'b2.png')},
                              content_type='multipart/form-data')
        self.assertEqual(r2.status_code, 200)
        # 上传返回签名 URL：去重同一文件，剥签名后路径应一致
        self.assertEqual(r2.get_json()['url'].split('?')[0],
                         url1.split('?')[0], '去重应返回同一文件路径')
        row = _files_row(url1)
        self.assertEqual(row['ref_count'], 2)
        after, _ = _used_bytes(self.seed['uid_a'])
        self.assertEqual(after, before, '去重不产生新字节，不应计费')

    def test_upload_image_quota_exceeded(self):
        """超额上传被拒：413 + 07 纪律信封 + 机器码 quota_exceeded，不落盘不登记"""
        _set_limit(self.seed['uid_a'], 10)
        try:
            before, _ = _used_bytes(self.seed['uid_a'])
            r = self.client.post('/api/upload/image', headers=self.h_a,
                                 data={'file': (io.BytesIO(_png(100)), 'c.png')},
                                 content_type='multipart/form-data')
            self.assertEqual(r.status_code, 413, r.get_data(as_text=True))
            body = r.get_json()
            self.assertFalse(body['ok'])
            self.assertEqual(body['error']['code'], 'quota_exceeded')
            self.assertIn('used_bytes', body['error'])
            self.assertIn('limit_bytes', body['error'])
            after, _ = _used_bytes(self.seed['uid_a'])
            self.assertEqual(after, before, '被拒上传不应计费')
        finally:
            _set_limit(self.seed['uid_a'], 5368709120)

    # ── 头像：替换后旧图进历史、引用保留 ──
    def test_avatar_replace_releases_old(self):
        """换头像（头像历史定案后口径）：旧图进 user_avatars 历史，
        引用由历史持有不归零、used_bytes 两个都算；旧图被挤出历史
        （上限 12）时才释放——口径同 user_covers 不释放旧封面。
        历史本身的行为见 tests/test_avatar_history.py。"""
        pay_a, pay_b = _png(100), _png(200)
        r1 = self.client.post('/api/user/avatar', headers=self.h_a,
                              data={'avatar': (io.BytesIO(pay_a), 'av1.png')},
                              content_type='multipart/form-data')
        self.assertEqual(r1.status_code, 200, r1.get_data(as_text=True))
        url1 = r1.get_json()['avatar']
        self.__class__.created_paths.append(url1)
        used1, _ = _used_bytes(self.seed['uid_a'])
        r2 = self.client.post('/api/user/avatar', headers=self.h_a,
                              data={'avatar': (io.BytesIO(pay_b), 'av2.png')},
                              content_type='multipart/form-data')
        self.assertEqual(r2.status_code, 200)
        url2 = r2.get_json()['avatar']
        self.__class__.created_paths.append(url2)
        row1 = _files_row(url1)
        self.assertIsNotNone(row1)
        self.assertEqual(row1['ref_count'], 1, '旧头像进历史后引用应由历史持有')
        used2, _ = _used_bytes(self.seed['uid_a'])
        self.assertEqual(used2 - used1, len(pay_b))
        row2 = _files_row(url2)
        self.assertEqual(row2['ref_count'], 1)

    # ── 文档附件：登记 + 删文释放 ──
    def test_doc_attachment_register_and_release_on_delete(self):
        """带附件建笔记：files 行 + used_bytes 增加；软删进回收站不释放，彻底删后引用归零、配额回落"""
        before, _ = _used_bytes(self.seed['uid_a'])
        pdf_payload = _pdf(50)
        r = self.client.post('/api/docs', headers=self.h_a,
                             data={'file': (io.BytesIO(pdf_payload), 'att.pdf'),
                                   'type': '笔记', 'title': '配额附件测试'},
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        doc_id = r.get_json()['id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT attachment FROM docs WHERE id=%s", (doc_id,))
                att = cur.fetchone()['attachment']
        finally:
            conn.close()
        self.assertTrue(att.startswith('attachments/'))
        url = '/uploads/' + att
        self.__class__.created_paths.append(url)
        row = _files_row(url)
        self.assertIsNotNone(row)
        self.assertEqual(row['ref_count'], 1)
        mid, _ = _used_bytes(self.seed['uid_a'])
        self.assertEqual(mid - before, len(pdf_payload))
        # 2026-12-11 起删笔记是软删进回收站：附件引用不释放
        # （恢复要原样回来），彻底删才释放、配额回落。
        r = self.client.delete(f'/api/docs/{doc_id}', headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        row = _files_row(url)
        self.assertEqual(row['ref_count'], 1, '进回收站后附件引用应保留')
        r = self.client.delete(f'/api/recycle-bin/{doc_id}', headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        row = _files_row(url)
        self.assertEqual(row['ref_count'], 0, '彻底删后附件引用应归零')
        after, _ = _used_bytes(self.seed['uid_a'])
        self.assertEqual(after, before, '彻底删后配额应回落')

    # ── 聊天文件：上传登记 + 清空释放 ──
    def test_chat_upload_and_clear_release(self):
        """聊天文件上传登记；清空私信后引用归零"""
        r = self.client.post('/api/messages/upload', headers=self.h_a,
                             data={'file': (io.BytesIO(_png(100)), 'chat.png')},
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        meta = r.get_json()
        url = meta['url']
        self.__class__.created_paths.append(url)
        row = _files_row(url)
        self.assertIsNotNone(row)
        refs_before = row['ref_count']
        r = self.client.post('/api/messages', headers=self.h_a, json={
            'to_user_id': str(self.seed['uid_b']), 'kind': 'file',
            'attachment': {'url': url, 'name': 'chat.png', 'size': meta['size']}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/messages/clear', headers=self.h_a,
                             json={'to_user_id': self.seed['uid_b']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        row = _files_row(url)
        self.assertEqual(row['ref_count'], refs_before - 1, '清空后聊天文件引用应减 1')

    # ── 批注贴图：登记 + 删批注释放 ──
    def test_annotation_img_register_and_delete(self):
        """批注贴图上传登记；删批注后引用归零"""
        b64 = 'data:image/png;base64,' + base64.b64encode(_png(100)).decode()
        r = self.client.post('/api/annotations/upload-img', headers=self.h_a,
                             json={'img': b64})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        path = r.get_json()['path']
        url = '/uploads/' + path
        self.__class__.created_paths.append(url)
        row = _files_row(url)
        self.assertIsNotNone(row)
        self.assertEqual(row['ref_count'], 1)
        r = self.client.post(f"/api/notes/{self.seed['doc_priv']}/annotations",
                             headers=self.h_a,
                             json={'kind': 'image', 'para_idx': 0, 'img_path': path,
                                   'note_text': '配额贴图批注'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        aid = r.get_json()['id']
        r = self.client.delete(f'/api/annotations/{aid}', headers=self.h_a)
        self.assertEqual(r.status_code, 200)
        row = _files_row(url)
        self.assertEqual(row['ref_count'], 0, '删批注后贴图引用应归零')

    # ── 导入：原文件登记 ──
    def test_import_registers_file(self):
        """导入 md：原文件登记进 files，docs.attachment 指向它"""
        md_bytes = '# 导入测试\n\n正文内容。\n'.encode('utf-8')
        r = self.client.post('/api/import', headers=self.h_a,
                             data={'file': (io.BytesIO(md_bytes), 'imp.md')},
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        doc_id = r.get_json()['id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT attachment FROM docs WHERE id=%s", (doc_id,))
                att = cur.fetchone()['attachment']
        finally:
            conn.close()
        self.assertTrue(att.startswith('imports/'))
        url = '/uploads/' + att
        self.__class__.created_paths.append(url)
        row = _files_row(url)
        self.assertIsNotNone(row)
        self.assertEqual(row['size_bytes'], len(md_bytes))

    # ── 孤儿扫描脚本 ──
    def test_gc_script(self):
        """孤儿扫描：ref=0 且 mtime 超 30 天的进回收清单并可删；保留期内的不动；
        --fix-quota 能把改错的 used_bytes 纠回来"""
        gc = _load_gc_module()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 造一个可回收孤儿：物理文件 mtime 打到 40 天前
                old_dir = os.path.join(UPLOAD_FOLDER, 'images')
                os.makedirs(old_dir, exist_ok=True)
                old_path = os.path.join(old_dir, 'quota-gc-old.png')
                with open(old_path, 'wb') as f:
                    f.write(_png(100))
                old_mtime = time.time() - 40 * 86400
                os.utime(old_path, (old_mtime, old_mtime))
                cur.execute(
                    "INSERT INTO files (sha256, size_bytes, mime, owner_user_id, "
                    "ref_count, storage_path, created_at) VALUES (%s, %s, 'image/png', %s, 0, %s, NOW())",
                    ('gc-old-' + self.seed['suffix'], 108,
                     self.seed['uid_a'], 'images/quota-gc-old.png'))
                # 造一个保留期内孤儿：mtime 就是现在
                young_path = os.path.join(old_dir, 'quota-gc-young.png')
                with open(young_path, 'wb') as f:
                    f.write(_png(200))
                cur.execute(
                    "INSERT INTO files (sha256, size_bytes, mime, owner_user_id, "
                    "ref_count, storage_path, created_at) VALUES (%s, %s, 'image/png', %s, 0, %s, NOW())",
                    ('gc-young-' + self.seed['suffix'], 208,
                     self.seed['uid_a'], 'images/quota-gc-young.png'))
            conn.commit()
            with conn.cursor() as cur:
                res = gc.scan(cur, UPLOAD_FOLDER)
            paths = [r['storage_path'] for r in res['gc_candidates']]
            self.assertIn('images/quota-gc-old.png', paths)
            young = [r['storage_path'] for r in res['young_zero_ref']]
            self.assertIn('images/quota-gc-young.png', young)
            # 真回收旧的
            with conn.cursor() as cur:
                gf, gr = gc.run_gc(cur, UPLOAD_FOLDER, res['gc_candidates'])
            conn.commit()
            self.assertEqual(gf, 1)
            self.assertEqual(gr, 1)
            self.assertFalse(os.path.exists(old_path))
            self.assertTrue(os.path.exists(young_path))
            # fix-quota：先改错，再纠回
            with conn.cursor() as cur:
                cur.execute("UPDATE user_quota SET used_bytes=999999 WHERE user_id=%s",
                            (self.seed['uid_a'],))
            conn.commit()
            with conn.cursor() as cur:
                changed = gc.fix_quota(cur)
            conn.commit()
            self.assertTrue(any(uid == self.seed['uid_a'] for uid, _, _ in changed))
            used, _ = _used_bytes(self.seed['uid_a'])
            self.assertNotEqual(used, 999999)
        finally:
            conn.close()
            for p in ('images/quota-gc-old.png', 'images/quota-gc-young.png'):
                full = os.path.join(UPLOAD_FOLDER, p)
                try:
                    if os.path.isfile(full):
                        os.remove(full)
                except Exception:
                    pass
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    cur.execute("DELETE FROM files WHERE storage_path IN (%s, %s)",
                                ('images/quota-gc-old.png', 'images/quota-gc-young.png'))
                conn2.commit()
            finally:
                conn2.close()


if __name__ == '__main__':
    unittest.main()
