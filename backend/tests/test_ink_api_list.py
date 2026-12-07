# -*- coding: utf-8 -*-
"""统一手写接口按笔记列表端点（GET /api/inks?note_id=，2026-12-07）。

草稿切换的前置端点：按笔记列出 ink_strokes 全部行（含 block_id 带
reader-draft- 前缀的草稿），07 新信封 {ok, data:{items}}，鉴权与
单查一致（需登录；owner 或笔记公开可读）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_ink_api_list.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建
的测试数据；不要在生产库上跑。
"""
import io
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '列表甲')", ('inklist-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '列表乙')", ('inklist-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '列表测试私密笔记', %s, %s, '# 私\\n正文。', %s, 'private')",
                ('inklist-doc-priv-' + suffix, secrets.token_hex(8), uid_a))
            doc_priv = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '列表测试公开笔记', %s, %s, '# 公\\n正文。', %s, 'public')",
                ('inklist-doc-pub-' + suffix, secrets.token_hex(8), uid_a))
            doc_pub = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {
        'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b,
        'tok_a': tok_a, 'tok_b': tok_b,
        'doc_priv': doc_priv, 'doc_pub': doc_pub,
    }


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for doc_id in (seed['doc_priv'], seed['doc_pub']):
                cur.execute("DELETE FROM ink_strokes WHERE resource_id=%s", (doc_id,))
                cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class InkApiListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()  # 建 ink_strokes 表（幂等）
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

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

    def _list(self, doc_id, headers=None):
        return self.client.get(f'/api/inks?note_id={doc_id}',
                               headers=headers or self.h_a)

    def test_list_returns_all_rows_including_drafts(self):
        """作者列私密笔记：正文块 + 草稿前缀块都在，按 id 升序，
        字段走 _ink_data 形状（id/block_id/kind/strokes_url）。"""
        doc = self.seed['doc_priv']
        id1 = self._create_ink(doc, 'blk-list-1')
        id2 = self._create_ink(doc, 'reader-draft-1700000000001')
        id3 = self._create_ink(doc, 'blk-list-2')
        r = self._list(doc)
        self.assertEqual(r.status_code, 200, r.data[:300])
        body = r.get_json()
        self.assertTrue(body['ok'])
        items = body['data']['items']
        # 只看本用例自己建的三行：同 class 其他用例也会往 doc_priv 写墨迹
        # （如单查回归的 blk-single），断言不能假设这篇笔记只有自己的行。
        mine = [x for x in items if x['id'] in (id1, id2, id3)]
        self.assertEqual([x['id'] for x in mine], [id1, id2, id3])
        self.assertEqual([x['block_id'] for x in mine],
                         ['blk-list-1', 'reader-draft-1700000000001', 'blk-list-2'])
        for x in mine:
            self.assertEqual(x['kind'], 'block')
            self.assertEqual(x['strokes_url'], f"/api/inks/{x['id']}/strokes")

    def test_list_empty_note(self):
        """没有墨迹的笔记返回空 items，不是 404。"""
        r = self._list(self.seed['doc_pub'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['data']['items'], [])

    def test_list_requires_login(self):
        r = self.client.get(f"/api/inks?note_id={self.seed['doc_priv']}")
        self.assertEqual(r.status_code, 401)
        body = r.get_json()
        self.assertFalse(body['ok'])
        self.assertEqual(body['error']['code'], 'unauthorized')

    def test_list_private_forbidden_for_non_owner(self):
        r = self._list(self.seed['doc_priv'], headers=self.h_b)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()['error']['code'], 'forbidden')

    def test_list_public_visible_to_other_user(self):
        doc = self.seed['doc_pub']
        ink_id = self._create_ink(doc, 'blk-list-pub')
        r = self._list(doc, headers=self.h_b)
        self.assertEqual(r.status_code, 200, r.data[:300])
        ids = [x['id'] for x in r.get_json()['data']['items']]
        self.assertIn(ink_id, ids)

    def test_list_note_not_found(self):
        r = self._list(999999999)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()['error']['code'], 'not_found')

    def test_list_bad_note_id(self):
        r = self.client.get('/api/inks?note_id=abc', headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'validation_error')

    def test_get_without_params_still_400(self):
        """不带 note_id 也不带 block_id：保持原行为 400。"""
        r = self.client.get('/api/inks', headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'validation_error')

    def test_get_by_block_still_works(self):
        """单查回归：?block_id=&resource_id= 仍返回单条信封。"""
        doc = self.seed['doc_priv']
        ink_id = self._create_ink(doc, 'blk-single')
        r = self.client.get(
            f'/api/inks?block_id=blk-single&resource_id={doc}',
            headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['data']['id'], ink_id)
        r = self.client.get(
            f'/api/inks?block_id=blk-nope&resource_id={doc}',
            headers=self.h_a)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()['error']['code'], 'not_found')


if __name__ == '__main__':
    unittest.main()
