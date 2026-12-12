# -*- coding: utf-8 -*-
"""掌握度标红 + 手写变闪卡（2026-12-12）真路径测试。

覆盖：
- GET /api/docs/<doc_id>/mastery-marks：建笔记→建带 source_quote
  的题→没答过不标、答错出现、同一句多题合并取最低 mastery、
  掌握满 1 消失；无 quote 的题不标；未登录 401、他人私密笔记
  403、笔记不存在 404；
- POST /api/flashcards/from-ink：新表 ink_strokes 与旧表
  note_inks 的手写都能转卡（source='ink'、带 source_ink_block
  与 quote）、重复转 existed=true 不重复建卡、别人的墨迹 404、
  不存在的墨迹 404、front/back 空 400、未登录 401。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_mastery_inkcard.py -v
连本地 MariaDB（backend/.env 的开发库 document），用完清理自建数据。
"""
import io
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

QUOTE = '快速排序平均时间复杂度是 O(n log n)'
CONTENT = QUOTE + '，最坏情况是 O(n^2)。'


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
                    ('mi-' + name + '-' + suffix, '标红' + name))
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


class MasteryInkcardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users = _seed_users()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM flashcards WHERE user_id=%s", (uid,))
                    cur.execute(
                        "DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                    cur.execute(
                        "DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute(
                        "DELETE FROM ink_strokes WHERE owner_user_id=%s", (uid,))
                    cur.execute("DELETE FROM note_inks WHERE user_id=%s", (uid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _mk_note(self, tok, visibility='private'):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': '快速排序', 'content': CONTENT,
            'visibility': visibility}, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.__class__.doc_ids.append(did)
        return did

    def _mk_question(self, tok, note_id, quote=QUOTE, stem='快排平均复杂度？'):
        body = {
            'stem': stem, 'qtype': 'single',
            'options': [{'key': 'A', 'text': 'O(n log n)'},
                        {'key': 'B', 'text': 'O(n^2)'}],
            'answer': 'A', 'explanation': '平均分治均匀。',
            'source_type': 'note', 'source_id': note_id}
        if quote is not None:
            body['source_quote'] = quote
        r = self.client.post('/api/questions', json=body,
                             headers=self._h(tok))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']['id']

    def _answer(self, tok, qid, given):
        r = self.client.post(f'/api/questions/{qid}/attempts',
                             json={'given_answer': given},
                             headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['data']

    def _marks(self, tok, note_id):
        r = self.client.get(f'/api/docs/{note_id}/mastery-marks',
                            headers=self._h(tok) if tok else {})
        return r

    # ── 掌握度标红 ────────────────────────────────────────
    def test_marks_appear_on_wrong_and_disappear_at_full_mastery(self):
        note_id = self._mk_note(self.tok_a)
        q1 = self._mk_question(self.tok_a, note_id)
        # 没答过：不标
        r = self._marks(self.tok_a, note_id)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data']['items'], [])
        # 答错：出现，mastery<1，带 quote/stem/question_id
        data = self._answer(self.tok_a, q1, 'B')
        self.assertFalse(data['correct'])
        items = self._marks(self.tok_a, note_id).get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['question_id'], q1)
        self.assertEqual(items[0]['quote'], QUOTE)
        self.assertLess(items[0]['mastery'], 1)
        self.assertIn('快排平均复杂度', items[0]['stem'])
        # 同一句再来一道题、答对一次（mastery 0.34）：合并成一条，
        # 取最低 mastery（q1 的 0），question_id 跟着最低的那道
        q2 = self._mk_question(self.tok_a, note_id, stem='快排平均复杂度二？')
        self._answer(self.tok_a, q2, 'A')
        items = self._marks(self.tok_a, note_id).get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['mastery'], 0)
        self.assertEqual(items[0]['question_id'], q1)
        # 无 quote 的题答错也不标
        q3 = self._mk_question(self.tok_a, note_id, quote=None,
                               stem='无原文依据的题？')
        self._answer(self.tok_a, q3, 'B')
        items = self._marks(self.tok_a, note_id).get_json()['data']['items']
        self.assertEqual(len(items), 1)
        # q1 连对 3 次掌握满：标红只剩 q2 的 0.34
        for _ in range(3):
            data = self._answer(self.tok_a, q1, 'A')
        self.assertEqual(data['mastery'], 1.0)
        items = self._marks(self.tok_a, note_id).get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['question_id'], q2)
        self.assertAlmostEqual(items[0]['mastery'], 0.34)
        # q2 也掌握满：标红消失
        for _ in range(2):
            data = self._answer(self.tok_a, q2, 'A')
        self.assertEqual(data['mastery'], 1.0)
        items = self._marks(self.tok_a, note_id).get_json()['data']['items']
        self.assertEqual(items, [])

    def test_marks_auth_and_visibility(self):
        note_id = self._mk_note(self.tok_a)
        r = self._marks(None, note_id)
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()['error']['code'], 'unauthorized')
        # 他人私密笔记 403、不存在 404（照 _fetch_note_for_generate）
        r = self._marks(self.tok_b, note_id)
        self.assertEqual(r.status_code, 403)
        r = self._marks(self.tok_a, 99999999)
        self.assertEqual(r.status_code, 404)

    # ── 手写转卡 ──────────────────────────────────────────
    def _mk_ink_new(self, tok, note_id, block_id):
        r = self.client.post('/api/inks', data={
            'resource_id': str(note_id), 'block_id': block_id,
            'kind': 'block',
            'strokes': (io.BytesIO(b'\x01\x02\x03\x04'), 'strokes.bin'),
        }, content_type='multipart/form-data', headers=self._h(tok))
        self.assertIn(r.status_code, (200, 201), r.get_data(as_text=True))
        return r

    def _mk_ink_old(self, tok, note_id, block_id):
        r = self.client.post(f'/api/notes/{note_id}/inks', json={
            'block_id': block_id,
            'strokes': [{'points': [[1.0, 2.0, 0.5], [3.0, 4.0, 0.5]],
                         'color': '#000000', 'width': 2.0, 'tool': 'pen'}],
        }, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r

    def _from_ink(self, tok, **kw):
        body = {'front': '我手写的那条公式是？', 'back': 'O(n log n)'}
        body.update(kw)
        return self.client.post('/api/flashcards/from-ink', json=body,
                                headers=self._h(tok) if tok else {})

    def test_from_ink_new_table_and_dedup(self):
        note_id = self._mk_note(self.tok_a)
        self._mk_ink_new(self.tok_a, note_id, 'ink-blk-new')
        r = self._from_ink(self.tok_a, note_id=note_id,
                           block_id='ink-blk-new', quote=QUOTE)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertFalse(data['existed'])
        card = data['card']
        self.assertEqual(card['source'], 'ink')
        self.assertEqual(card['source_note_id'], note_id)
        self.assertEqual(card['source_ink_block'], 'ink-blk-new')
        self.assertEqual(card['source_quote'], QUOTE)
        # 重复转：existed=true、同一张卡，不重复建
        r = self._from_ink(self.tok_a, note_id=note_id,
                           block_id='ink-blk-new',
                           front='换个问法也不许新建', back='x')
        data = r.get_json()['data']
        self.assertTrue(data['existed'])
        self.assertEqual(data['card']['id'], card['id'])
        r = self.client.get('/api/flashcards?source=ink',
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        ink_cards = [c for c in r.get_json()['data']['items']
                     if c['source_ink_block'] == 'ink-blk-new']
        self.assertEqual(len(ink_cards), 1)

    def test_from_ink_old_table(self):
        note_id = self._mk_note(self.tok_a)
        self._mk_ink_old(self.tok_a, note_id, 'ink-blk-old')
        r = self._from_ink(self.tok_a, note_id=note_id,
                           block_id='ink-blk-old')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertFalse(data['existed'])
        self.assertEqual(data['card']['source'], 'ink')
        self.assertEqual(data['card']['source_ink_block'], 'ink-blk-old')
        self.assertIsNone(data['card']['source_quote'])

    def test_from_ink_foreign_and_missing_404(self):
        # A 的公开笔记 + A 的手写：B 能看笔记，但墨迹不是 B 的 → 404
        note_id = self._mk_note(self.tok_a, visibility='public')
        self._mk_ink_new(self.tok_a, note_id, 'ink-blk-foreign')
        r = self._from_ink(self.tok_b, note_id=note_id,
                           block_id='ink-blk-foreign')
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        # 本人笔记里没有这块墨迹 → 404
        r = self._from_ink(self.tok_a, note_id=note_id,
                           block_id='ink-blk-nope')
        self.assertEqual(r.status_code, 404)
        # 笔记不存在 404、他人私密笔记 403
        r = self._from_ink(self.tok_a, note_id=99999999, block_id='x')
        self.assertEqual(r.status_code, 404)
        priv_id = self._mk_note(self.tok_a)
        r = self._from_ink(self.tok_b, note_id=priv_id, block_id='x')
        self.assertEqual(r.status_code, 403)

    def test_from_ink_validation_and_auth(self):
        note_id = self._mk_note(self.tok_a)
        self._mk_ink_new(self.tok_a, note_id, 'ink-blk-val')
        r = self._from_ink(None, note_id=note_id, block_id='ink-blk-val')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()['error']['code'], 'unauthorized')
        for kw in ({'note_id': note_id, 'block_id': 'ink-blk-val',
                    'front': '', 'back': 'x'},
                   {'note_id': note_id, 'block_id': 'ink-blk-val',
                    'front': 'x', 'back': '  '},
                   {'note_id': note_id, 'block_id': ''},
                   {'block_id': 'ink-blk-val'},
                   {'note_id': 'abc', 'block_id': 'ink-blk-val'}):
            r = self._from_ink(self.tok_a, **kw)
            self.assertEqual(r.status_code, 400, kw)
            self.assertEqual(r.get_json()['error']['code'],
                             'validation_error', kw)


if __name__ == '__main__':
    unittest.main()
