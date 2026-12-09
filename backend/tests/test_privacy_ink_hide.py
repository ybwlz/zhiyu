# -*- coding: utf-8 -*-
"""分歧 #9 片 A：统一墨迹接口补隐藏开关（G1，2026-12-09）。

GET /api/inks?note_id= 与 GET /api/inks/<id>/strokes 执行
docs.hide_annotations：公开笔记 + 非作者 + 开关开 → 列表返回空 items、
二进制返回 403（与批注 GET「返回空数组」口径对齐，二进制无数组可返，
用 403）。作者本人与管理员不受影响；草稿行仅作者可见的现有逻辑不动。

片 A2（2026-12-09）：单查 GET /api/inks?block_id=&resource_id= 同样
执行开关——开关开时非作者返回空 items（按列表口径走，不另创新口径），
开关关时照常返回单条墨迹；作者本人与管理员不受影响。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_privacy_ink_hide.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建
的测试数据；不要在生产库上跑。
"""
import io
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import resource_read  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '墨迹甲')", ('inkhide-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '墨迹乙')", ('inkhide-b-' + suffix,))
            uid_b = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, role) "
                "VALUES (%s, 'x', '墨迹管', 'admin')", ('inkhide-c-' + suffix,))
            uid_c = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            tok_c = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b), (tok_c, uid_c)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '墨迹测试公开笔记', %s, %s, '# 公\\n正文。', %s, 'public')",
                ('inkhide-doc-pub-' + suffix, secrets.token_hex(8), uid_a))
            doc_pub = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '墨迹测试私密笔记', %s, %s, '# 私\\n正文。', %s, 'private')",
                ('inkhide-doc-priv-' + suffix, secrets.token_hex(8), uid_a))
            doc_priv = cur.lastrowid
            # resources 镜像行（供 resources 切读分支测试用；双写路径会
            # 随 PUT /api/docs 同步 hide_annotations）。
            for doc_id, vis, tag in ((doc_pub, 'public', 'pub'), (doc_priv, 'private', 'priv')):
                cur.execute(
                    "INSERT INTO resources (id, user_id, kind, type, slug, content, title, visibility, hide_annotations) "
                    "VALUES (%s, %s, 'note', 'note', %s, '# 公\\n正文。', '墨迹测试', %s, 0)",
                    (doc_id, uid_a, 'inkhide-res-' + tag + '-' + suffix, vis))
        conn.commit()
    finally:
        conn.close()
    return {
        'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b, 'uid_c': uid_c,
        'tok_a': tok_a, 'tok_b': tok_b, 'tok_c': tok_c,
        'doc_pub': doc_pub, 'doc_priv': doc_priv,
    }


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for doc_id in (seed['doc_pub'], seed['doc_priv']):
                cur.execute("DELETE FROM ink_strokes WHERE resource_id=%s", (doc_id,))
                cur.execute("DELETE FROM resources WHERE id=%s", (doc_id,))
                cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
            for uid in (seed['uid_a'], seed['uid_b'], seed['uid_c']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class PrivacyInkHideTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()  # 建 ink_strokes 表与 hide_annotations 列（幂等）
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}
        cls.h_c = {'Authorization': 'Bearer ' + cls.seed['tok_c']}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    # ── 帮手 ──

    def _create_ink(self, doc_id, block_id, headers=None):
        r = self.client.post('/api/inks', data={
            'resource_id': str(doc_id),
            'block_id': block_id,
            'kind': 'block',
            'strokes': (io.BytesIO(b'\x01\x02\x03\x04'), 'strokes.bin'),
        }, content_type='multipart/form-data', headers=headers or self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        body = r.get_json()
        self.assertTrue(body['ok'])
        return body['data']['id']

    def _set_hide(self, doc_id, hide, headers=None):
        r = self.client.put(f'/api/docs/{doc_id}', json={
            'type': '笔记', 'title': '墨迹测试公开笔记',
            'content': '# 公\n正文。', 'visibility': 'public',
            'hide_annotations': 1 if hide else 0,
        }, headers=headers or self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])

    def _list(self, doc_id, headers):
        return self.client.get(f'/api/inks?note_id={doc_id}', headers=headers)

    def _strokes(self, ink_id, headers):
        return self.client.get(f'/api/inks/{ink_id}/strokes', headers=headers)

    def _single(self, block_id, headers, resource_id=None):
        q = f'/api/inks?block_id={block_id}'
        if resource_id is not None:
            q += f'&resource_id={resource_id}'
        return self.client.get(q, headers=headers)

    # ── 片 A：开关开时非作者看不到墨迹 ──

    def test_hide_on_list_empty_for_other_user(self):
        """开关开：登录非作者按笔记列墨迹 → 空 items。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-hide-1')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._list(self.seed['doc_pub'], self.h_b)
            self.assertEqual(r.status_code, 200, r.data[:300])
            body = r.get_json()
            self.assertTrue(body['ok'])
            self.assertEqual(body['data']['items'], [])
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_on_binary_403_for_other_user(self):
        """开关开：登录非作者取二进制笔画 → 403（无数组可返，与批注
        GET「返回空数组」口径对齐后二进制用 403）。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-hide-2')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._strokes(ink_id, self.h_b)
            self.assertEqual(r.status_code, 403, r.data[:300])
            self.assertEqual(r.get_json()['error']['code'], 'forbidden')
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_off_other_user_can_see(self):
        """开关关：非作者列表可见、二进制可取（默认行为不变）。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-hide-3')
        r = self._list(self.seed['doc_pub'], self.h_b)
        self.assertEqual(r.status_code, 200, r.data[:300])
        ids = [x['id'] for x in r.get_json()['data']['items']]
        self.assertIn(ink_id, ids)
        r = self._strokes(ink_id, self.h_b)
        self.assertEqual(r.status_code, 200, r.data[:100])
        self.assertEqual(r.data, b'\x01\x02\x03\x04')

    def test_hide_on_author_still_sees(self):
        """开关开：作者本人列表与二进制都不受影响。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-hide-4')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._list(self.seed['doc_pub'], self.h_a)
            self.assertEqual(r.status_code, 200, r.data[:300])
            ids = [x['id'] for x in r.get_json()['data']['items']]
            self.assertIn(ink_id, ids)
            r = self._strokes(ink_id, self.h_a)
            self.assertEqual(r.status_code, 200, r.data[:100])
            self.assertEqual(r.data, b'\x01\x02\x03\x04')
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_on_admin_still_sees(self):
        """开关开：管理员列表与二进制都不受影响。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-hide-5')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._list(self.seed['doc_pub'], self.h_c)
            self.assertEqual(r.status_code, 200, r.data[:300])
            ids = [x['id'] for x in r.get_json()['data']['items']]
            self.assertIn(ink_id, ids)
            r = self._strokes(ink_id, self.h_c)
            self.assertEqual(r.status_code, 200, r.data[:100])
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_draft_row_visible_to_author_when_hide_on(self):
        """开关开：作者本人列表里草稿行（reader-draft- 前缀）仍可见；
        非作者列表为空，草稿也不漏。"""
        draft_id = self._create_ink(
            self.seed['doc_pub'], 'reader-draft-1700000000002')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._list(self.seed['doc_pub'], self.h_a)
            self.assertEqual(r.status_code, 200, r.data[:300])
            ids = [x['id'] for x in r.get_json()['data']['items']]
            self.assertIn(draft_id, ids)
            r = self._list(self.seed['doc_pub'], self.h_b)
            self.assertEqual(r.get_json()['data']['items'], [])
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_on_via_resources_branch(self):
        """resources 切读分支：_fetch_doc 读 resources 表时开关同样生效。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-hide-6')
        self._set_hide(self.seed['doc_pub'], True)
        old = resource_read.USE_RESOURCES
        resource_read.USE_RESOURCES = True
        try:
            r = self._list(self.seed['doc_pub'], self.h_b)
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertEqual(r.get_json()['data']['items'], [])
            r = self._list(self.seed['doc_pub'], self.h_a)
            ids = [x['id'] for x in r.get_json()['data']['items']]
            self.assertIn(ink_id, ids)
        finally:
            resource_read.USE_RESOURCES = old
            self._set_hide(self.seed['doc_pub'], False)

    # ── 片 A2：单查 block_id 同样执行开关 ──

    def test_hide_on_single_empty_for_other_user(self):
        """开关开：登录非作者 block_id 单查（带 resource_id）→ 空 items
       （按列表口径走，不另创新口径）。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-single-1')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._single('blk-single-1', self.h_b,
                             resource_id=self.seed['doc_pub'])
            self.assertEqual(r.status_code, 200, r.data[:300])
            body = r.get_json()
            self.assertTrue(body['ok'])
            self.assertEqual(body['data'], {'items': []})
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_on_single_empty_without_resource_id(self):
        """开关开：不带 resource_id 的单查同样对非作者返回空 items。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-single-2')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._single('blk-single-2', self.h_b)
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertEqual(r.get_json()['data'], {'items': []})
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_off_single_visible_for_other_user(self):
        """开关关：非作者单查照常返回单条墨迹（默认行为不变）。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-single-3')
        r = self._single('blk-single-3', self.h_b,
                         resource_id=self.seed['doc_pub'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['data']['id'], ink_id)
        r = self._single('blk-single-3', self.h_b)
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['data']['id'], ink_id)

    def test_hide_on_single_visible_for_author(self):
        """开关开：作者本人单查不受影响。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-single-4')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._single('blk-single-4', self.h_a,
                             resource_id=self.seed['doc_pub'])
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertEqual(r.get_json()['data']['id'], ink_id)
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_on_single_visible_for_admin(self):
        """开关开：管理员单查不受影响。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-single-5')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._single('blk-single-5', self.h_c,
                             resource_id=self.seed['doc_pub'])
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertEqual(r.get_json()['data']['id'], ink_id)
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    def test_hide_on_single_via_resources_branch(self):
        """resources 切读分支：单查读 resources 表时开关同样生效。"""
        ink_id = self._create_ink(self.seed['doc_pub'], 'blk-single-6')
        self._set_hide(self.seed['doc_pub'], True)
        old = resource_read.USE_RESOURCES
        resource_read.USE_RESOURCES = True
        try:
            r = self._single('blk-single-6', self.h_b,
                             resource_id=self.seed['doc_pub'])
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertEqual(r.get_json()['data'], {'items': []})
            r = self._single('blk-single-6', self.h_a,
                             resource_id=self.seed['doc_pub'])
            self.assertEqual(r.get_json()['data']['id'], ink_id)
        finally:
            resource_read.USE_RESOURCES = old
            self._set_hide(self.seed['doc_pub'], False)

    def test_draft_single_visible_to_author_when_hide_on(self):
        """开关开：作者本人单查草稿行（reader-draft- 前缀）仍可见；
        非作者单查草稿行同样返回空 items（草稿现有逻辑不动，只拦非作者）。"""
        draft_id = self._create_ink(
            self.seed['doc_pub'], 'reader-draft-1700000000003')
        self._set_hide(self.seed['doc_pub'], True)
        try:
            r = self._single('reader-draft-1700000000003', self.h_a,
                             resource_id=self.seed['doc_pub'])
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertEqual(r.get_json()['data']['id'], draft_id)
            r = self._single('reader-draft-1700000000003', self.h_b,
                             resource_id=self.seed['doc_pub'])
            self.assertEqual(r.status_code, 200, r.data[:300])
            self.assertEqual(r.get_json()['data'], {'items': []})
        finally:
            self._set_hide(self.seed['doc_pub'], False)

    # ── 既有行为锁定 ──

    def test_private_still_403_for_other_user(self):
        """私密笔记非作者 403 不变（列表与二进制，开关关）。"""
        ink_id = self._create_ink(self.seed['doc_priv'], 'blk-hide-priv')
        r = self._list(self.seed['doc_priv'], self.h_b)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()['error']['code'], 'forbidden')
        r = self._strokes(ink_id, self.h_b)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()['error']['code'], 'forbidden')


if __name__ == '__main__':
    unittest.main()
