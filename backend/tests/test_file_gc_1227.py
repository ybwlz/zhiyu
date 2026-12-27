# -*- coding: utf-8 -*-
"""文件孤儿 GC 核真（2026-12-27）：头像/封面等引用盘点 + 安全回收。

口径：
- 已登记 ref=0 且释放超宽限期且全库无引用 → 删文件+行；
- ref=0 但仍被引用（头像历史等）→ 绝不删（引用计数算错也不能删活文件）；
- 未登记物理文件（历史遗留头像/封面）：无引用也要先标记、过宽限期才删，
  被引用/年轻的一律保留；干跑只列清单不动手；
- ref>0 但全库无引用（泄漏，如旧删用户没释放头像）：同样标记+宽限后删，
  并把 owner used_bytes 扣回；
- 删用户（user_purge）当场释放头像/封面/历史/合集封面/聊天附件(JSON)引用。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_file_gc_1227.py -v
连本地开发库，用完清理自己建的数据；物理文件造在临时目录，不碰真 uploads。
"""
import hashlib
import importlib.util
import json
import os
import secrets
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402

OLD = time.time() - 40 * 86400  # 超 30 天宽限期


def _load_gc():
    path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), 'scripts', 'quota_gc.py')
    spec = importlib.util.spec_from_file_location('quota_gc_1227', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class FileGcTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.gc = _load_gc()
        cls.root = tempfile.mkdtemp(prefix='gc1227-')
        cls.sfx = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username, password_hash, nickname) "
                            "VALUES (%s, 'x', 'GC甲')", ('gc1227-' + cls.sfx,))
                cls.uid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        cls.rows = []       # files.id 清理用
        cls.extra_users = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for fid in cls.rows:
                    cur.execute("DELETE FROM files WHERE id=%s", (fid,))
                cur.execute("DELETE FROM user_avatars WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM user_quota WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
                for uid in cls.extra_users:
                    cur.execute("DELETE FROM user_quota WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()
        shutil.rmtree(cls.root, ignore_errors=True)

    # ── 造文件/登记行 ──
    def _physical(self, rel, mtime=OLD, data=b'x' * 64):
        full = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as f:
            f.write(data)
        os.utime(full, (mtime, mtime))
        return full

    def _register(self, rel, ref, owner=None, size=64):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO files (sha256, size_bytes, mime, owner_user_id, "
                    "ref_count, storage_path, created_at) VALUES (%s,%s,'image/png',%s,%s,%s,NOW())",
                    (hashlib.sha256((rel + self.sfx).encode()).hexdigest(),
                     size, owner or self.uid, ref, rel))
                fid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.rows.append(fid)
        return fid

    def _scan(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                return self.gc.scan(cur, self.root)
        finally:
            conn.close()

    def _apply(self, res):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                out = self.gc.apply_gc(cur, self.root, res)
            conn.commit()
            return out
        finally:
            conn.close()

    def test_registered_zero_ref_old_unreferenced_deleted(self):
        rel = 'avatars/gc-old-%s.png' % self.sfx
        full = self._physical(rel)
        self._register(rel, ref=0)
        res = self._scan()
        self.assertIn(rel, [r['storage_path'] for r in res['gc_candidates']])
        out = self._apply(res)
        self.assertGreaterEqual(out['deleted_registered'], 1)
        self.assertFalse(os.path.exists(full))

    def test_zero_ref_but_avatar_history_referenced_never_deleted(self):
        rel = 'avatars/gc-hist-%s.png' % self.sfx
        full = self._physical(rel)
        self._register(rel, ref=0)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO user_avatars (user_id, kind, value) "
                            "VALUES (%s, 'url', %s)", (self.uid, '/uploads/' + rel))
            conn.commit()
        finally:
            conn.close()
        res = self._scan()
        self.assertNotIn(rel, [r['storage_path'] for r in res['gc_candidates']],
                         '头像历史还引用着，ref=0 也不许进回收清单')
        self._apply(res)
        self.assertTrue(os.path.exists(full), '被引用文件绝不能删')

    def test_unregistered_orphan_marked_first_then_deleted_after_grace(self):
        rel = 'covers/gc-unreg-%s.png' % self.sfx
        full = self._physical(rel)  # 未登记、旧、无引用
        res = self._scan()
        self.assertIn(rel, res['unregistered_pending'],
                      '未登记孤儿先列待标记清单')
        self.assertNotIn(rel, res['unregistered_deletable'],
                         '第一次见到不许直接删（宽限从标记起算）')
        out = self._apply(res)
        self.assertTrue(os.path.exists(full), '标记轮不删文件')
        self.assertGreaterEqual(out['marked'], 1)
        # 把标记时间改到宽限期之前，模拟 30 天后
        marks_path = os.path.join(self.root, '.quota_gc_marks.json')
        with open(marks_path) as f:
            marks = json.load(f)
        self.assertIn(rel, marks)
        marks[rel] = time.time() - 31 * 86400
        with open(marks_path, 'w') as f:
            json.dump(marks, f)
        res2 = self._scan()
        self.assertIn(rel, res2['unregistered_deletable'])
        self._apply(res2)
        self.assertFalse(os.path.exists(full), '过宽限期仍无引用才删')

    def test_unregistered_referenced_and_young_kept(self):
        rel_ref = 'avatars/gc-unreg-ref-%s.png' % self.sfx
        full_ref = self._physical(rel_ref)
        rel_young = 'avatars/gc-unreg-young-%s.png' % self.sfx
        full_young = self._physical(rel_young, mtime=time.time())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET avatar=%s WHERE id=%s",
                            ('/uploads/' + rel_ref, self.uid))
            conn.commit()
        finally:
            conn.close()
        try:
            res = self._scan()
            self.assertIn(rel_ref, res['unregistered_referenced'])
            self.assertNotIn(rel_ref, res['unregistered_pending'])
            self.assertNotIn(rel_young, res['unregistered_pending'],
                             '年轻文件不进孤儿清单（可能刚上传还没登记完）')
            self._apply(res)
            self.assertTrue(os.path.exists(full_ref))
            self.assertTrue(os.path.exists(full_young))
        finally:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("UPDATE users SET avatar=NULL WHERE id=%s",
                                (self.uid,))
                conn.commit()
            finally:
                conn.close()

    def test_leak_ref_positive_unreferenced_marked_then_deleted_quota_back(self):
        rel = 'images/gc-leak-%s.png' % self.sfx
        full = self._physical(rel)
        self._register(rel, ref=2, size=100)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO user_quota (user_id, used_bytes, limit_bytes) "
                            "VALUES (%s, 100, 5368709120) "
                            "ON DUPLICATE KEY UPDATE used_bytes=100", (self.uid,))
            conn.commit()
        finally:
            conn.close()
        res = self._scan()
        self.assertIn(rel, [r['storage_path'] for r in res['leak_pending']])
        self._apply(res)
        self.assertTrue(os.path.exists(full), '泄漏行第一次见到只标记不删')
        marks_path = os.path.join(self.root, '.quota_gc_marks.json')
        with open(marks_path) as f:
            marks = json.load(f)
        marks[rel] = time.time() - 31 * 86400
        with open(marks_path, 'w') as f:
            json.dump(marks, f)
        res2 = self._scan()
        self.assertIn(rel, [r['storage_path'] for r in res2['leak_deletable']])
        self._apply(res2)
        self.assertFalse(os.path.exists(full))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT used_bytes FROM user_quota WHERE user_id=%s",
                            (self.uid,))
                self.assertEqual(int(cur.fetchone()['used_bytes']), 0,
                                 '删泄漏行要把 used_bytes 扣回')
                cur.execute("SELECT id FROM files WHERE storage_path=%s", (rel,))
                self.assertIsNone(cur.fetchone())
        finally:
            conn.close()

    def test_purge_user_releases_avatar_cover_series_chat(self):
        from user_purge import purge_user
        sfx = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username, password_hash, nickname) "
                            "VALUES (%s, 'x', 'GC待删')", ('gc-victim-' + sfx,))
                victim = cur.lastrowid
                cur.execute("INSERT INTO users (username, password_hash, nickname) "
                            "VALUES (%s, 'x', 'GC对方')", ('gc-peer-' + sfx,))
                peer = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.extra_users.append(peer)
        rels = {
            'avatar': 'avatars/gc-v-%s.png' % sfx,
            'avatar_hist': 'avatars/gc-vh-%s.png' % sfx,
            'cover': 'covers/gc-v-%s.png' % sfx,
            'series': 'images/gc-vs-%s.png' % sfx,
            'chat': 'chat/gc-v-%s.png' % sfx,
        }
        for rel in rels.values():
            self._register(rel, ref=1, owner=victim)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET avatar=%s, cover=%s WHERE id=%s",
                            ('/uploads/' + rels['avatar'],
                             '/uploads/' + rels['cover'], victim))
                cur.execute("INSERT INTO user_avatars (user_id, kind, value) "
                            "VALUES (%s,'url',%s),(%s,'url',%s)",
                            (victim, '/uploads/' + rels['avatar'],
                             victim, '/uploads/' + rels['avatar_hist']))
                cur.execute("INSERT INTO user_covers (user_id, cover) VALUES (%s,%s)",
                            (victim, '/uploads/' + rels['cover']))
                cur.execute("INSERT INTO note_series (user_id, title, cover) "
                            "VALUES (%s, 'gc合集', %s)",
                            (victim, '/uploads/' + rels['series']))
                cur.execute(
                    "INSERT INTO messages (sender_id, receiver_id, content, kind, attachment) "
                    "VALUES (%s,%s,'','file',%s)",
                    (victim, peer, json.dumps(
                        {'url': '/uploads/' + rels['chat'], 'name': 'x.png'})))
                purge_user(cur, victim)
            conn.commit()
        finally:
            conn.close()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for name, rel in rels.items():
                    cur.execute("SELECT ref_count FROM files WHERE storage_path=%s",
                                (rel,))
                    row = cur.fetchone()
                    self.assertIsNotNone(row, name)
                    self.assertEqual(int(row['ref_count']), 0,
                                     '删用户后 %s 引用应释放归零' % name)
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
