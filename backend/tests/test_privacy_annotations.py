# -*- coding: utf-8 -*-
"""分歧 #9 隐私三道防线（00 §9.3，2026-12-07）。

公开批注读的三层：① 公开读只返回过审行（敏感词命中 = blocked 不返回，
pending 按 docs 口径先上架+待审仍返回）；② docs.hide_annotations=1
时公开读返回空数组；③ 作者本人读返回全部行（含 blocked，带 audit_status）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_privacy_annotations.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建
的测试数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

# SENSITIVE_WORDS（utils.py）里的词，写进批注正文即命中。
SENSITIVE_TEXT = '这句心得里有 赌博 两个字'
CLEAN_TEXT = '这句心得很干净，讲的是复习方法'


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '隐私甲')", ('priv-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '隐私乙')", ('priv-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '隐私测试公开笔记', %s, %s, '# 公\\n正文。', %s, 'public')",
                ('priv-doc-pub-' + suffix, secrets.token_hex(8), uid_a))
            doc_pub = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '隐私测试私密笔记', %s, %s, '# 私\\n正文。', %s, 'private')",
                ('priv-doc-priv-' + suffix, secrets.token_hex(8), uid_a))
            doc_priv = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {
        'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b,
        'tok_a': tok_a, 'tok_b': tok_b,
        'doc_pub': doc_pub, 'doc_priv': doc_priv,
    }


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for doc_id in (seed['doc_pub'], seed['doc_priv']):
                cur.execute("DELETE FROM note_inks WHERE note_id=%s", (doc_id,))
                cur.execute("DELETE FROM note_annotations WHERE doc_id=%s", (doc_id,))
                cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class PrivacyAnnotationsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()  # 建 docs.hide_annotations / note_annotations.audit_status（幂等）
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    # ── 帮手 ──

    def _create_note_ann(self, doc_id, text, headers=None):
        r = self.client.post(f'/api/notes/{doc_id}/annotations', json={
            'kind': 'note', 'note_text': text,
        }, headers=headers or self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()['id']

    def _get_anns(self, doc_id, headers=None):
        r = self.client.get(f'/api/notes/{doc_id}/annotations',
                            headers=headers) if headers else \
            self.client.get(f'/api/notes/{doc_id}/annotations')
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()

    def _set_hide(self, doc_id, hide, headers=None):
        # PUT /api/docs 要求 type/title/content 全传（07 契约）；hide 只在
        # body 里显式带了时才改。
        r = self.client.put(f'/api/docs/{doc_id}', json={
            'type': '笔记', 'title': '隐私测试公开笔记',
            'content': '# 公\n正文。', 'visibility': 'public',
            'hide_annotations': 1 if hide else 0,
        }, headers=headers or self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])

    # ── 防线 3：公开读过审 ──

    def test_public_get_anonymous_excludes_blocked(self):
        """未登录读公开笔记：干净批注可见，敏感词批注（blocked）不返回。

        注意口径（00 §9.3 + 07 #9）：防线是加审核/开关，不是把公开读
        关掉——广场批注互动形态保留；默认开关关时过审行仍公开可见。
        """
        ok_id = self._create_note_ann(self.seed['doc_pub'], CLEAN_TEXT)
        bad_id = self._create_note_ann(self.seed['doc_pub'], SENSITIVE_TEXT)
        rows = self._get_anns(self.seed['doc_pub'])
        ids = [x['id'] for x in rows]
        self.assertIn(ok_id, ids)
        self.assertNotIn(bad_id, ids)
        # 过审行带 audit_status，作者侧能看到状态
        mine = [x for x in rows if x['id'] == ok_id][0]
        self.assertIn(mine.get('audit_status'), ('pending', 'approved'))

    def test_public_get_other_user_excludes_blocked(self):
        """登录的非作者读公开笔记：同样看不到 blocked 行。"""
        bad_id = self._create_note_ann(self.seed['doc_pub'], SENSITIVE_TEXT)
        rows = self._get_anns(self.seed['doc_pub'], headers=self.h_b)
        self.assertNotIn(bad_id, [x['id'] for x in rows])

    def test_author_get_sees_blocked_with_status(self):
        """作者本人读自己公开笔记的批注：全部行可见，blocked 行带状态、可改。"""
        bad_id = self._create_note_ann(self.seed['doc_pub'], SENSITIVE_TEXT)
        rows = self._get_anns(self.seed['doc_pub'], headers=self.h_a)
        mine = [x for x in rows if x['id'] == bad_id]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0].get('audit_status'), 'blocked')

    def test_post_sensitive_marks_blocked(self):
        """新建含敏感词的批注：保存成功（作者侧可见、可改），状态记为 blocked。"""
        aid = self._create_note_ann(self.seed['doc_pub'], SENSITIVE_TEXT)
        rows = self._get_anns(self.seed['doc_pub'], headers=self.h_a)
        mine = [x for x in rows if x['id'] == aid]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0].get('audit_status'), 'blocked')

    def test_post_clean_text_is_pending_in_test_env(self):
        """干净文本的批注：测试库无 AI 审核可用时记 pending（docs 口径：
        AI 不可用先上架+待审），公开读仍返回。"""
        aid = self._create_note_ann(self.seed['doc_pub'], CLEAN_TEXT)
        rows = self._get_anns(self.seed['doc_pub'])
        mine = [x for x in rows if x['id'] == aid]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0].get('audit_status'), 'pending')

    def test_put_note_text_reaudits(self):
        """改批注文字重过审：改成敏感词 → blocked；改回干净 → 不再 blocked。"""
        aid = self._create_note_ann(self.seed['doc_pub'], CLEAN_TEXT)
        r = self.client.put(f'/api/annotations/{aid}',
                            json={'note_text': SENSITIVE_TEXT},
                            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = self._get_anns(self.seed['doc_pub'], headers=self.h_a)
        self.assertEqual(
            [x for x in rows if x['id'] == aid][0].get('audit_status'),
            'blocked')
        r = self.client.put(f'/api/annotations/{aid}',
                            json={'note_text': CLEAN_TEXT},
                            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = self._get_anns(self.seed['doc_pub'], headers=self.h_a)
        self.assertNotEqual(
            [x for x in rows if x['id'] == aid][0].get('audit_status'),
            'blocked')

    # ── 防线 2：隐藏开关 ──

    def test_hide_switch_hides_public_annotations(self):
        """hide_annotations=1：未登录与非作者公开读都返回空数组。"""
        ok_id = self._create_note_ann(self.seed['doc_pub'], CLEAN_TEXT)
        self._set_hide(self.seed['doc_pub'], True)
        try:
            self.assertEqual(self._get_anns(self.seed['doc_pub']), [])
            self.assertEqual(
                self._get_anns(self.seed['doc_pub'], headers=self.h_b), [])
        finally:
            self._set_hide(self.seed['doc_pub'], False)
        # 开关关回去后公开读恢复
        rows = self._get_anns(self.seed['doc_pub'])
        self.assertIn(ok_id, [x['id'] for x in rows])

    def test_hide_switch_does_not_hide_from_author(self):
        """开关开时作者本人仍可见自己的全部批注。"""
        ok_id = self._create_note_ann(self.seed['doc_pub'], CLEAN_TEXT)
        self._set_hide(self.seed['doc_pub'], True)
        try:
            rows = self._get_anns(self.seed['doc_pub'], headers=self.h_a)
            self.assertIn(ok_id, [x['id'] for x in rows])
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_switch_roundtrip_via_doc_api(self):
        """开关随笔记保存往返不丢：PUT hide_annotations 后 GET /api/docs 回显。"""
        self._set_hide(self.seed['doc_pub'], True)
        r = self.client.get(f"/api/docs/{self.seed['doc_pub']}")
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json().get('hide_annotations'), 1)
        self._set_hide(self.seed['doc_pub'], False)
        r = self.client.get(f"/api/docs/{self.seed['doc_pub']}")
        self.assertEqual(r.get_json().get('hide_annotations'), 0)

    def test_create_doc_with_hide_annotations(self):
        """新建笔记可直接带 hide_annotations=1。"""
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': '隐私开关新建',
            'content': '# 正文', 'visibility': 'public',
            'hide_annotations': 1,
        }, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:500])
        doc_id = r.get_json()['id']
        try:
            r = self.client.get(f'/api/docs/{doc_id}')
            self.assertEqual(r.get_json().get('hide_annotations'), 1)
        finally:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
                conn.commit()
            finally:
                conn.close()

    def _create_ink(self, doc_id, block_id, headers=None):
        r = self.client.post(f'/api/notes/{doc_id}/inks', json={
            'block_id': block_id,
            'strokes': [{'points': [[0, 0, 0.5], [10, 10, 0.5]],
                         'color': '#000000', 'width': 2}],
        }, headers=headers or self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()['id']

    def _get_inks(self, doc_id, headers=None):
        r = self.client.get(f'/api/notes/{doc_id}/inks',
                            headers=headers) if headers else \
            self.client.get(f'/api/notes/{doc_id}/inks')
        self.assertEqual(r.status_code, 200, r.data[:300])
        return r.get_json()

    def _delete_ink_row(self, ink_id):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_inks WHERE id=%s", (ink_id,))
            conn.commit()
        finally:
            conn.close()

    # ── 既有行为锁定 ──

    def test_private_get_anonymous_401(self):
        """私密笔记未登录读批注仍 401（既有行为不变）。"""
        r = self.client.get(f"/api/notes/{self.seed['doc_priv']}/annotations")
        self.assertEqual(r.status_code, 401)

    # ── 旧墨迹路由防线 2（片 B1，G2 小修）──

    def test_legacy_inks_hide_switch_hides_from_non_author(self):
        """hide_annotations=1：未登录与非作者读旧墨迹端点都返回空数组。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'legacy-hide-a')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            self.assertEqual(self._get_inks(self.seed['doc_pub']), [])
            self.assertEqual(
                self._get_inks(self.seed['doc_pub'], headers=self.h_b), [])
        finally:
            self._set_hide(self.seed['doc_pub'], False)
            self._delete_ink_row(ink_id)

    def test_legacy_inks_hide_switch_does_not_hide_from_author(self):
        """开关开时作者本人读旧墨迹端点仍可见自己的墨迹。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'legacy-hide-b')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            rows = self._get_inks(self.seed['doc_pub'], headers=self.h_a)
            self.assertIn(ink_id, [x['id'] for x in rows])
        finally:
            self._set_hide(self.seed['doc_pub'], False)
            self._delete_ink_row(ink_id)

    def test_legacy_inks_hide_off_visible_to_non_author(self):
        """开关关时非作者读旧墨迹端点可见（默认公开口径不变）。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'legacy-hide-c')
        try:
            rows = self._get_inks(self.seed['doc_pub'])
            self.assertIn(ink_id, [x['id'] for x in rows])
            rows_b = self._get_inks(self.seed['doc_pub'], headers=self.h_b)
            self.assertIn(ink_id, [x['id'] for x in rows_b])
        finally:
            self._delete_ink_row(ink_id)

    def test_private_get_other_user_404(self):
        """私密笔记非作者读批注 404，不确认这篇存在（2026-12-27）。"""
        r = self.client.get(f"/api/notes/{self.seed['doc_priv']}/annotations",
                            headers=self.h_b)
        self.assertEqual(r.status_code, 404)

    def test_comment_parent_must_belong_to_same_doc(self):
        """回复的父评论必须属于同一篇，跨篇挂回复 400（2026-12-27）。"""
        r = self.client.post(f"/api/notes/{self.seed['doc_pub']}/comments",
                             json={'content': '父评论'}, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        cid = r.get_json()['id']
        try:
            r2 = self.client.post(
                f"/api/notes/{self.seed['doc_priv']}/comments",
                json={'content': '跨篇回复', 'parent_id': cid},
                headers=self.h_a)
            self.assertEqual(r2.status_code, 400, r2.data[:300])
            r3 = self.client.post(
                f"/api/notes/{self.seed['doc_pub']}/comments",
                json={'content': '同篇回复', 'parent_id': cid},
                headers=self.h_b)
            self.assertEqual(r3.status_code, 200, r3.data[:300])
            self.client.delete(
                f"/api/notes/{self.seed['doc_pub']}/comments/{r3.get_json()['id']}",
                headers=self.h_b)
        finally:
            self.client.delete(
                f"/api/notes/{self.seed['doc_pub']}/comments/{cid}",
                headers=self.h_a)


if __name__ == '__main__':
    unittest.main()
