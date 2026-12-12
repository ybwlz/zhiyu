# -*- coding: utf-8 -*-
"""克隆三规矩 + allow_clone 入口（00 §3.4/§9.2，2026-12-12）。

三条硬规矩：①不带原批注（批注表/墨迹/正文批注锚点都不进副本）；
②显示来源署名 + 原文链接（副本带 origin 快照，原文删/转私密后仍署名、
链接失效明说）；③原文更新只提示不自动同步（origin_has_update）。
作者可关闭「允许克隆」：关了读者克隆被拒并明说，作者自己不受限。

跑法（backend 目录）：venv/bin/python -m pytest tests/test_clone_rules.py -v
连本地 MariaDB（.env 开发库），用完清理自己建的数据。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

CONTENT = '# 原文\n正文第一段。\n\n:::annotation 7\n作者私人批注\n:::\n\n:::ink blk-abc\n\n结尾段。'


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', '克隆作者')", ('clone-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', '克隆读者')", ('clone-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a, tok_b = secrets.token_hex(24), secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('笔记', '克隆原作', %s, %s, %s, %s, 'public')",
                ('clone-doc-' + suffix, secrets.token_hex(8), CONTENT, uid_a))
            doc = cur.lastrowid
            # 作者的批注（文字批注 + 涂鸦），克隆不许带走
            cur.execute("INSERT INTO note_annotations (doc_id, user_id, kind, note_text, strokes, canvas_w, canvas_h) "
                        "VALUES (%s, %s, 'note', '作者的私人心得', '[]', 0, 0)", (doc, uid_a))
        conn.commit()
    finally:
        conn.close()
    return {'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b,
            'tok_a': tok_a, 'tok_b': tok_b, 'doc': doc}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM docs WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            ids = [r['id'] for r in cur.fetchall()]
            for did in ids:
                cur.execute("DELETE FROM note_annotations WHERE doc_id=%s", (did,))
                cur.execute("DELETE FROM reading_list WHERE doc_id=%s", (did,))
                cur.execute("DELETE FROM doc_versions WHERE doc_id=%s", (did,))
                cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                cur.execute("DELETE FROM docs WHERE id=%s", (did,))
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class CloneRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.seed = _seed()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _set_allow_clone(self, allow, content=CONTENT, title='克隆原作'):
        r = self.client.put(f"/api/docs/{self.seed['doc']}", json={
            'type': '笔记', 'title': title, 'content': content,
            'visibility': 'public', 'allow_clone': 1 if allow else 0,
        }, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])

    def _get(self, doc_id, headers):
        r = self.client.get(f'/api/docs/{doc_id}', headers=headers)
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()

    def test_author_closes_clone_reader_rejected_then_reopens(self):
        """真实路径：作者关克隆→读者克隆被拒明说→作者打开→克隆成功。"""
        self._set_allow_clone(False)
        doc = self._get(self.seed['doc'], self.h_a)
        self.assertEqual(doc.get('allow_clone'), 0)
        r = self.client.post(f"/api/docs/{self.seed['doc']}/collect",
                             headers=self.h_b)
        self.assertEqual(r.status_code, 403, r.data[:300])
        self.assertIn('克隆', r.get_json().get('error', ''))
        # 作者自己不受限（复制自己的笔记照常）
        r = self.client.post(f"/api/docs/{self.seed['doc']}/copy-to-studio",
                             json={}, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        # 打开后读者克隆成功，副本在书房（私有、属读者）
        self._set_allow_clone(True)
        r = self.client.post(f"/api/docs/{self.seed['doc']}/collect",
                             headers=self.h_b)
        self.assertEqual(r.status_code, 200, r.data[:300])
        copy_id = r.get_json()['id']
        self.assertTrue(r.get_json()['copied'])
        copy = self._get(copy_id, self.h_b)
        self.assertEqual(copy['user_id'], self.seed['uid_b'])
        self.assertEqual(copy['visibility'], 'private')
        type(self).copy_id = copy_id

    def test_clone_no_annotations_and_source_attribution(self):
        """规矩①不带批注 ②署名+原文链接。"""
        copy_id = getattr(type(self), 'copy_id', None)
        if not copy_id:
            self._set_allow_clone(True)
            r = self.client.post(f"/api/docs/{self.seed['doc']}/collect",
                                 headers=self.h_b)
            copy_id = r.get_json()['id']
            type(self).copy_id = copy_id
        copy = self._get(copy_id, self.h_b)
        self.assertNotIn(':::annotation', copy['content'])
        self.assertNotIn('作者私人批注', copy['content'])
        self.assertNotIn(':::ink', copy['content'])
        self.assertIn('正文第一段', copy['content'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM note_annotations WHERE doc_id=%s",
                            (copy_id,))
                self.assertEqual(cur.fetchone()['n'], 0)
        finally:
            conn.close()
        self.assertEqual(copy.get('origin_id'), self.seed['doc'])
        self.assertEqual(copy.get('origin_title'), '克隆原作')
        self.assertEqual(copy.get('origin_author'), '克隆作者')
        self.assertTrue(copy.get('origin_available'))
        self.assertFalse(copy.get('origin_has_update'))

    def test_origin_update_only_hint_not_synced(self):
        """规矩③：原文更新后副本只提示，副本正文不变。"""
        copy_id = type(self).copy_id
        before = self._get(copy_id, self.h_b)['content']
        self._set_allow_clone(True, content=CONTENT + '\n\n原文新增段。')
        copy = self._get(copy_id, self.h_b)
        self.assertTrue(copy.get('origin_has_update'))
        self.assertEqual(copy['content'], before)
        self.assertNotIn('原文新增段', copy['content'])

    def test_origin_private_keeps_attribution_copy_unaffected(self):
        """原文转私密：副本不受影响，署名保留，原文链接明说不可见。"""
        copy_id = type(self).copy_id
        r = self.client.put(f"/api/docs/{self.seed['doc']}", json={
            'type': '笔记', 'title': '克隆原作', 'content': CONTENT,
            'visibility': 'private',
        }, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        copy = self._get(copy_id, self.h_b)
        self.assertEqual(copy.get('origin_author'), '克隆作者')
        self.assertFalse(copy.get('origin_available'))
        self.assertIn('正文第一段', copy['content'])
        # 恢复公开，不影响其他用例顺序
        self._set_allow_clone(True)

    def test_create_doc_with_allow_clone_off(self):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': '新建不许克隆', 'content': '正文',
            'visibility': 'public', 'allow_clone': 0,
        }, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        doc = self._get(r.get_json()['id'], self.h_a)
        self.assertEqual(doc.get('allow_clone'), 0)


if __name__ == '__main__':
    unittest.main()
