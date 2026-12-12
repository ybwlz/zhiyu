# -*- coding: utf-8 -*-
"""回收站（2026-12-11）：删笔记软删保留 30 天 / 恢复 / 彻底删 /
清空 / 过期懒清理 / 合集章节删-恢复-彻底删 / 越权隔离。

真实路径：走 HTTP 接口删 → 各列表不见 → 回收站可见 → 恢复回来；
彻底删后恢复 404。跑法（backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_recycle_bin.py -v
连本地 MariaDB（backend/.env 开发库），用完清理自己建的测试数据。
"""
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from resource_sync import sync_doc  # noqa: E402
from app import app  # noqa: E402


def _seed_users():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)",
                    ('recycle-' + name + '-' + suffix, '回收站' + name))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                ids[name] = (uid, tok)
        conn.commit()
    finally:
        conn.close()
    return ids


def _seed_doc(uid, title, visibility='public', content='正文内容'):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, "
                "user_id, visibility) VALUES ('笔记', %s, %s, %s, %s, %s, %s)",
                (title, 'recycle-doc-' + suffix, 'rb' + suffix,
                 content, uid, visibility))
            doc_id = cur.lastrowid
            sync_doc(cur, doc_id)  # resources 双写镜像（两态一致）
        conn.commit()
    finally:
        conn.close()
    return doc_id


def _sql(sql, params=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = list(cur.fetchall())
        conn.commit()
        return rows
    finally:
        conn.close()


class RecycleBinTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users = _seed_users()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']
        cls.tag = secrets.token_hex(4)
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        for did in cls.doc_ids:
            for tbl in ('note_series_items', 'note_likes', 'reading_list'):
                _sql(f"DELETE FROM {tbl} WHERE doc_id=%s", (did,))
            _sql("DELETE FROM docs WHERE id=%s", (did,))
            _sql("DELETE FROM resources WHERE id=%s", (did,))
        for uid in (cls.uid_a, cls.uid_b):
            _sql("DELETE FROM note_series_items WHERE series_id IN "
                 "(SELECT id FROM note_series WHERE user_id=%s)", (uid,))
            _sql("DELETE FROM note_series WHERE user_id=%s", (uid,))
            _sql("DELETE FROM tokens WHERE user_id=%s", (uid,))
            _sql("DELETE FROM users WHERE id=%s", (uid,))

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _doc(self, uid=None, title=None, visibility='public'):
        title = title or ('回收站笔记' + self.tag + secrets.token_hex(3))
        did = _seed_doc(uid or self.uid_a, title, visibility,
                        content='正文 ' + title)
        self.doc_ids.append(did)
        return did, title

    def _delete(self, did, tok=None, expect=200):
        r = self.client.delete('/api/docs/%d' % did,
                               headers=self._h(tok or self.tok_a))
        self.assertEqual(r.status_code, expect, r.get_data(as_text=True))
        return r

    def _recycle_items(self, tok=None):
        r = self.client.get('/api/recycle-bin',
                            headers=self._h(tok or self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['items']

    def _list_ids(self, path, tok=None):
        r = self.client.get(path, headers=self._h(tok or self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return [x['id'] for x in r.get_json()]

    # ── 删 → 各处不见 → 回收站可见 → 恢复回来 ──────────────────
    def test_delete_hide_and_restore(self):
        did, title = self._doc()
        self.assertIn(did, self._list_ids('/api/docs?scope=mine'))
        self.assertIn(did, self._list_ids('/api/docs?scope=public'))
        self._delete(did)
        # 书房 / 广场 / 搜索 / 他人主页 / 详情都不见
        self.assertNotIn(did, self._list_ids('/api/docs?scope=mine'))
        self.assertNotIn(did, self._list_ids('/api/docs?scope=public'))
        self.assertNotIn(
            did, self._list_ids('/api/docs?scope=public&search=' + title))
        self.assertNotIn(
            did, self._list_ids('/api/users/%d/notes' % self.uid_a,
                                tok=self.tok_b))
        r = self.client.get('/api/docs/%d' % did, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)
        # 回收站可见，字段齐全
        items = [x for x in self._recycle_items() if x['id'] == did]
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertEqual(item['title'], title)
        deleted = datetime.strptime(item['deleted_at'], '%Y-%m-%dT%H:%M:%S')
        expires = datetime.strptime(item['expires_at'], '%Y-%m-%dT%H:%M:%S')
        self.assertEqual(expires - deleted, timedelta(days=30))
        self.assertIn(item['days_left'], (29, 30))
        # 重复删 404（不续期）
        self._delete(did, expect=404)
        # 恢复 → 原样回来
        r = self.client.post('/api/recycle-bin/%d/restore' % did,
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn(did, self._list_ids('/api/docs?scope=mine'))
        self.assertIn(did, self._list_ids('/api/docs?scope=public'))
        r = self.client.get('/api/docs/%d' % did, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(did, [x['id'] for x in self._recycle_items()])
        # 不在回收站恢复 → 404
        r = self.client.post('/api/recycle-bin/%d/restore' % did,
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)

    def test_recycle_order_desc(self):
        d1, _ = self._doc()
        d2, _ = self._doc()
        self._delete(d1)
        self._delete(d2)
        ids = [x['id'] for x in self._recycle_items()]
        self.assertLess(ids.index(d2), ids.index(d1))
        self.client.delete('/api/recycle-bin', headers=self._h(self.tok_a))

    # ── 彻底删 / 清空 ──────────────────────────────────────────
    def test_purge_then_restore_404(self):
        did, _ = self._doc()
        _sql("INSERT INTO note_likes (user_id, doc_id) VALUES (%s, %s)",
             (self.uid_b, did))
        self._delete(did)
        # 软删不级联：点赞还在，恢复能原样回来
        self.assertEqual(
            len(_sql("SELECT id FROM note_likes WHERE doc_id=%s", (did,))), 1)
        r = self.client.delete('/api/recycle-bin/%d' % did,
                               headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post('/api/recycle-bin/%d/restore' % did,
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(_sql("SELECT id FROM docs WHERE id=%s", (did,)), [])
        self.assertEqual(
            _sql("SELECT id FROM resources WHERE id=%s", (did,)), [])
        self.assertEqual(
            _sql("SELECT id FROM note_likes WHERE doc_id=%s", (did,)), [])
        # 再彻底删 → 404
        r = self.client.delete('/api/recycle-bin/%d' % did,
                               headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)

    def test_clear_recycle_bin(self):
        d1, _ = self._doc()
        d2, _ = self._doc()
        keep, _ = self._doc()
        self._delete(d1)
        self._delete(d2)
        r = self.client.delete('/api/recycle-bin',
                               headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['deleted'], 2)
        self.assertEqual(self._recycle_items(), [])
        self.assertEqual(_sql("SELECT id FROM docs WHERE id=%s", (d1,)), [])
        self.assertEqual(_sql("SELECT id FROM docs WHERE id=%s", (d2,)), [])
        # 没删的笔记不受影响
        self.assertIn(keep, self._list_ids('/api/docs?scope=mine'))

    # ── 过期懒清理 ─────────────────────────────────────────────
    def test_expired_lazy_purge_on_list(self):
        did, _ = self._doc()
        self._delete(did)
        _sql("UPDATE docs SET trashed_at=NOW()-INTERVAL 31 DAY WHERE id=%s",
             (did,))
        _sql("UPDATE resources SET trashed_at=NOW()-INTERVAL 31 DAY, "
             "deleted_at=NOW()-INTERVAL 31 DAY WHERE id=%s", (did,))
        self.assertNotIn(did, [x['id'] for x in self._recycle_items()])
        self.assertEqual(_sql("SELECT id FROM docs WHERE id=%s", (did,)), [])

    def test_expired_cannot_restore(self):
        did, _ = self._doc()
        self._delete(did)
        _sql("UPDATE docs SET trashed_at=NOW()-INTERVAL 31 DAY WHERE id=%s",
             (did,))
        _sql("UPDATE resources SET trashed_at=NOW()-INTERVAL 31 DAY "
             "WHERE id=%s", (did,))
        r = self.client.post('/api/recycle-bin/%d/restore' % did,
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(_sql("SELECT id FROM docs WHERE id=%s", (did,)), [])

    # ── 合集章节：删隐藏 / 恢复原位 / 彻底删移除 ───────────────
    def test_series_chapter_trash_restore_purge(self):
        c1, _ = self._doc(title='合集章一' + self.tag)
        c2, _ = self._doc(title='合集章二' + self.tag)
        r = self.client.post('/api/series', json={'title': '回收站合集'},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        sid = r.get_json()['data']['id']
        r = self.client.put('/api/series/%d/items' % sid,
                            json={'doc_ids': [c1, c2]},
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

        def chapters(tok=None):
            h = self._h(tok) if tok else {}
            r = self.client.get('/api/series/%d' % sid, headers=h)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            d = r.get_json()['data']
            return [c['doc_id'] for c in d['chapters']], d['chapter_count']

        self.assertEqual(chapters(), ([c1, c2], 2))
        # 章节进回收站：合集不散，目录隐藏该章（作者与游客都隐藏）
        self._delete(c1)
        self.assertEqual(chapters(), ([c2], 1))
        self.assertEqual(chapters(self.tok_a), ([c2], 1))
        # 目录行还在（没被移除）
        self.assertEqual(
            len(_sql("SELECT id FROM note_series_items "
                     "WHERE series_id=%s AND doc_id=%s", (sid, c1))), 1)
        # 恢复：原位回来
        r = self.client.post('/api/recycle-bin/%d/restore' % c1,
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(chapters(), ([c1, c2], 2))
        # 再删 + 彻底删：从合集移除
        self._delete(c1)
        r = self.client.delete('/api/recycle-bin/%d' % c1,
                               headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(chapters(), ([c2], 1))
        self.assertEqual(
            _sql("SELECT id FROM note_series_items "
                 "WHERE series_id=%s AND doc_id=%s", (sid, c1)), [])

    # ── 越权隔离 ───────────────────────────────────────────────
    def test_cross_user_isolation(self):
        did, _ = self._doc()
        self._delete(did)
        # 别人回收站看不到
        self.assertNotIn(did, [x['id'] for x in self._recycle_items(self.tok_b)])
        # 别人恢复/彻底删一律 404，不露存在
        r = self.client.post('/api/recycle-bin/%d/restore' % did,
                             headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        r = self.client.delete('/api/recycle-bin/%d' % did,
                               headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        # 别人的清空不影响我的回收站
        r = self.client.delete('/api/recycle-bin', headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 200)
        self.assertIn(did, [x['id'] for x in self._recycle_items()])
        # 未登录 401
        self.assertEqual(self.client.get('/api/recycle-bin').status_code, 401)
        self.assertEqual(
            self.client.post('/api/recycle-bin/%d/restore' % did).status_code,
            401)
        self.assertEqual(
            self.client.delete('/api/recycle-bin').status_code, 401)
        # 收尾：自己彻底删掉
        r = self.client.delete('/api/recycle-bin/%d' % did,
                               headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)

    def test_delete_other_note_forbidden(self):
        did, _ = self._doc()
        self._delete(did, tok=self.tok_b, expect=403)
        self.assertIn(did, self._list_ids('/api/docs?scope=mine'))

    # ── 老归档软删行不进回收站 ─────────────────────────────────
    def test_legacy_archived_not_in_recycle(self):
        did, _ = self._doc()
        # 模拟回收站上线前的真删：docs 行没了，resources 只留
        # deleted_at 归档（trashed_at 为空）
        _sql("DELETE FROM docs WHERE id=%s", (did,))
        _sql("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (did,))
        self.assertNotIn(did, [x['id'] for x in self._recycle_items()])


if __name__ == '__main__':
    unittest.main()
