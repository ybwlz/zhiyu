# -*- coding: utf-8 -*-
"""闪卡生成端重做（2026-12-10 定案）：来源收口 + 三条来源。

覆盖：
- POST /api/flashcards 手选建卡（source=manual）、校验、立即到期；
- POST /api/flashcards/generate AI 抽卡只回草稿、未确认不入库不入队；
- POST /api/flashcards/draft-front 给选中文字拟问题面；
- POST /api/flashcards/from-question 错题转卡 + 重复转卡去重；
- GET /api/flashcards（卡库）/ GET /api/flashcards/due（复习队列）；
- POST /api/flashcards/<id>/grade 三档排程（与 /review 同公式）；
- PATCH / DELETE 本人卡；他人卡一律够不着；
- 未被指定的笔记不产生任何卡（老路全量切卡已停）；
- /api/review/due 不再自动补种（读过/收藏/批注都不自动入队），
  手动 /add 照常入队且 origin='manual'；存量排期与进度保留。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_flashcards.py -v
连本地 MariaDB（backend/.env 的开发库 document），AI 调用一律 mock
routes.ai_routes._call_deepseek_text，不打真接口；用完清理自建数据。
"""
import json
import os
import secrets
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes import ai_routes  # noqa: E402

NOTE_CONTENT = ('快速排序平均时间复杂度是 O(n log n)，最坏情况是 O(n^2)；'
                '它的空间复杂度是 O(log n)。定义：快速排序是分治排序的一种。')

CARD_PAYLOAD = json.dumps([
    {'front': '快速排序的平均时间复杂度是多少？',
     'back': 'O(n log n)',
     'source_quote': '快速排序平均时间复杂度是 O(n log n)'},
    {'front': '快速排序的空间复杂度是多少？',
     'back': 'O(log n)',
     'source_quote': '它的空间复杂度是 O(log n)'},
    {'front': '', 'back': '没有问题的卡不许进来', 'source_quote': None},
], ensure_ascii=False)


def _seed_users():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)", ('fc-' + name + '-' + suffix, '闪卡' + name))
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


class FlashcardsTest(unittest.TestCase):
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
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM review_schedule WHERE doc_id=%s", (did,))
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM flashcards WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute("DELETE FROM review_schedule WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM read_logs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM note_favorites WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    # ── 助手 ──────────────────────────────────────────────
    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _mk_note(self, tok, content=NOTE_CONTENT):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': '快速排序', 'content': content,
            'visibility': 'private'}, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.__class__.doc_ids.append(did)
        return did

    def _create(self, tok, **kw):
        body = {'front': '快速排序平均时间复杂度？', 'back': 'O(n log n)'}
        body.update(kw)
        return self.client.post('/api/flashcards', json=body,
                                headers=self._h(tok) if tok else {})

    def _mock_ai(self, payload_text, err=''):
        return mock.patch.object(ai_routes, '_call_deepseek_text',
                                 return_value=(payload_text, err))

    # ── 鉴权 ──────────────────────────────────────────────
    def test_unauthorized(self):
        for method, path in (('get', '/api/flashcards'),
                             ('get', '/api/flashcards/due'),
                             ('post', '/api/flashcards'),
                             ('post', '/api/flashcards/generate'),
                             ('post', '/api/flashcards/from-question')):
            r = getattr(self.client, method)(path, json={})
            self.assertEqual(r.status_code, 401, path)
            self.assertEqual(r.get_json()['error']['code'], 'unauthorized', path)

    # ── 手选建卡 ──────────────────────────────────────────
    def test_create_manual_card_due_immediately(self):
        note_id = self._mk_note(self.tok_a)
        r = self._create(self.tok_a, source='manual', source_note_id=note_id)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        card = r.get_json()['data']
        self.assertGreater(card['id'], 0)
        self.assertEqual(card['source'], 'manual')
        self.assertEqual(card['source_note_id'], note_id)
        # 新卡立即可复习：进 due 队列
        r = self.client.get('/api/flashcards/due', headers=self._h(self.tok_a))
        ids = [c['id'] for c in r.get_json()['data']['items']]
        self.assertIn(card['id'], ids)

    def test_create_validation(self):
        for body in ({'front': '', 'back': 'x'},
                     {'front': 'x', 'back': '  '},
                     {'front': 'x'},
                     {'back': 'x'},
                     {'front': 'x', 'back': 'y', 'source': 'bogus'}):
            r = self.client.post('/api/flashcards', json=body,
                                 headers=self._h(self.tok_a))
            self.assertEqual(r.status_code, 400, body)
            self.assertEqual(r.get_json()['error']['code'], 'validation_error', body)

    def test_create_with_foreign_note_rejected(self):
        note_id = self._mk_note(self.tok_a)  # A 的私密笔记
        r = self._create(self.tok_b, source_note_id=note_id)
        self.assertEqual(r.status_code, 403, r.get_data(as_text=True))

    # ── 未指定来源不产生卡（老路已停） ────────────────────
    def test_unspecified_note_produces_no_cards(self):
        self._mk_note(self.tok_b)
        r = self.client.get('/api/flashcards', headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['data']['total'], 0)
        r = self.client.get('/api/flashcards/due', headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['data']['items'], [])

    def test_list_search_q_filters_front_back_deck(self):
        self._create(self.tok_a, front='光合作用的场所是？', back='叶绿体',
                     deck='生物')
        self._create(self.tok_a, front='牛顿第二定律？', back='F=ma',
                     deck='物理')
        r = self.client.get('/api/flashcards?q=光合',
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        fronts = [c['front'] for c in r.get_json()['data']['items']]
        self.assertIn('光合作用的场所是？', fronts)
        self.assertNotIn('牛顿第二定律？', fronts)
        # % 按字面搜，不当通配符把全部卡都捞出来
        r = self.client.get('/api/flashcards?q=%25',
                            headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['total'], 0)

    # ── AI 抽卡：草稿不入库、确认才入 ─────────────────────
    def test_generate_drafts_not_saved_until_confirmed(self):
        note_id = self._mk_note(self.tok_a)
        # 生成前先记下卡库总数与到期卡 id 集（同类用例共享用户，不能假设为空）
        r = self.client.get('/api/flashcards', headers=self._h(self.tok_a))
        before = r.get_json()['data']['total']
        r = self.client.get('/api/flashcards/due', headers=self._h(self.tok_a))
        due_before = {c['id'] for c in r.get_json()['data']['items']}
        with self._mock_ai(CARD_PAYLOAD):
            r = self.client.post('/api/flashcards/generate',
                                 json={'note_id': note_id, 'count': 5},
                                 headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        # 空 front 的草稿被丢弃，只剩两张合格的
        self.assertEqual(len(items), 2)
        self.assertTrue(all(c['id'] == 0 for c in items))
        self.assertTrue(all(c['source'] == 'ai' for c in items))
        self.assertEqual(items[0]['source_quote'],
                         '快速排序平均时间复杂度是 O(n log n)')
        # 未确认：卡库总数与到期队列都不变（草稿不入库不入队）
        r = self.client.get('/api/flashcards', headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['total'], before)
        r = self.client.get('/api/flashcards/due', headers=self._h(self.tok_a))
        self.assertEqual({c['id'] for c in r.get_json()['data']['items']},
                         due_before)
        # 模拟确认一张 → 入库且立即到期
        draft = items[0]
        r = self._create(self.tok_a, front=draft['front'], back=draft['back'],
                         source='ai', source_note_id=note_id,
                         source_quote=draft['source_quote'])
        self.assertEqual(r.status_code, 200)
        r = self.client.get('/api/flashcards', headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['total'], before + 1)

    def test_generate_ai_failure(self):
        note_id = self._mk_note(self.tok_a)
        with self._mock_ai('', err='AI 未配置'):
            r = self.client.post('/api/flashcards/generate',
                                 json={'note_id': note_id, 'count': 3},
                                 headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.get_json()['error']['code'], 'ai_error')

    def test_generate_note_not_found_and_forbidden(self):
        r = self.client.post('/api/flashcards/generate',
                             json={'note_id': 99999999, 'count': 3},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)
        note_id = self._mk_note(self.tok_a)
        r = self.client.post('/api/flashcards/generate',
                             json={'note_id': note_id, 'count': 3},
                             headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 403)

    # ── draft-front：给选中文字拟问题 ─────────────────────
    def test_draft_front(self):
        with self._mock_ai('快速排序的平均时间复杂度是多少？'):
            r = self.client.post('/api/flashcards/draft-front',
                                 json={'text': '快速排序平均时间复杂度是 O(n log n)'},
                                 headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn('时间复杂度', r.get_json()['data']['front'])
        r = self.client.post('/api/flashcards/draft-front',
                             json={'text': '  '}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

    # ── 错题转卡 ──────────────────────────────────────────
    def _mk_question(self, tok):
        r = self.client.post('/api/questions', json={
            'stem': '快速排序最坏时间复杂度是？', 'qtype': 'single',
            'options': [{'key': 'A', 'text': 'O(n^2)'},
                        {'key': 'B', 'text': 'O(n log n)'}],
            'answer': 'A', 'explanation': '已排好序时退化为 O(n^2)。',
            'difficulty': 3}, headers=self._h(tok))
        # 建题接口回 201（既有口径）
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']['id']

    def test_from_question_and_dedup(self):
        qid = self._mk_question(self.tok_a)
        r = self.client.post('/api/flashcards/from-question',
                             json={'question_id': qid},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertFalse(data['existed'])
        card = data['card']
        self.assertEqual(card['source'], 'wrong')
        self.assertEqual(card['source_question_id'], qid)
        self.assertIn('快速排序最坏时间复杂度', card['front'])
        self.assertIn('O(n^2)', card['back'])
        self.assertIn('解析', card['back'])
        # 再转一次：不重复建卡
        r = self.client.post('/api/flashcards/from-question',
                             json={'question_id': qid},
                             headers=self._h(self.tok_a))
        data = r.get_json()['data']
        self.assertTrue(data['existed'])
        self.assertEqual(data['card']['id'], card['id'])
        r = self.client.get('/api/flashcards?source=wrong',
                            headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['total'], 1)

    def test_from_question_foreign_rejected(self):
        qid = self._mk_question(self.tok_a)
        r = self.client.post('/api/flashcards/from-question',
                             json={'question_id': qid},
                             headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)

    # ── 打分排程 ──────────────────────────────────────────
    def test_grade_scheduling(self):
        r = self._create(self.tok_a)
        cid = r.get_json()['data']['id']
        # good：间隔 1 → 3，卡离开今日队列
        r = self.client.post(f'/api/flashcards/{cid}/grade',
                             json={'grade': 'good'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data']['interval_days'], 3)
        r = self.client.get('/api/flashcards/due', headers=self._h(self.tok_a))
        ids = [c['id'] for c in r.get_json()['data']['items']]
        self.assertNotIn(cid, ids)
        # forgot：间隔回 1、lapses +1（直接改到期时间模拟到期后再评）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE flashcards SET next_review_at=NOW() WHERE id=%s", (cid,))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post(f'/api/flashcards/{cid}/grade',
                             json={'grade': 'forgot'}, headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['interval_days'], 1)
        r = self.client.get('/api/flashcards', headers=self._h(self.tok_a))
        card = [c for c in r.get_json()['data']['items'] if c['id'] == cid][0]
        self.assertEqual(card['lapses'], 1)
        # 非法 grade
        r = self.client.post(f'/api/flashcards/{cid}/grade',
                             json={'grade': 'meh'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

    # ── 改 / 删 / 他人够不着 ──────────────────────────────
    def test_patch_delete_and_foreign(self):
        r = self._create(self.tok_a)
        cid = r.get_json()['data']['id']
        r = self.client.patch(f'/api/flashcards/{cid}',
                              json={'front': '改后的问题？'},
                              headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['data']['front'], '改后的问题？')
        for method in ('patch', 'delete'):
            r = getattr(self.client, method)(f'/api/flashcards/{cid}',
                                             json={'front': 'x'},
                                             headers=self._h(self.tok_b))
            self.assertEqual(r.status_code, 404, method)
        r = self.client.get('/api/flashcards', headers=self._h(self.tok_b))
        self.assertNotIn(cid, [c['id'] for c in r.get_json()['data']['items']])
        r = self.client.delete(f'/api/flashcards/{cid}',
                               headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        r = self.client.get('/api/flashcards', headers=self._h(self.tok_a))
        self.assertNotIn(cid, [c['id'] for c in r.get_json()['data']['items']])

    # ── 复习队列收口：不再自动补种 ────────────────────────
    def test_review_due_no_autoseed_but_manual_add_works(self):
        note_id = self._mk_note(self.tok_b)
        # 造「读过 + 收藏过」痕迹：老路会据此自动入队，新口径不许
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO read_logs (user_id, doc_id, seconds) "
                            "VALUES (%s, %s, 60)", (self.uid_b, note_id))
                cur.execute("INSERT INTO note_favorites (user_id, doc_id) "
                            "VALUES (%s, %s)", (self.uid_b, note_id))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/review/due', headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['list'], [])
        r = self.client.get('/api/review/stats', headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['due'], 0)
        # 手动加入照常入队，来源标 manual
        r = self.client.post(f'/api/review/{note_id}/add',
                             headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get('/api/review/due', headers=self._h(self.tok_b))
        items = r.get_json()['list']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['doc_id'], note_id)
        self.assertEqual(items[0].get('origin'), 'manual')


if __name__ == '__main__':
    unittest.main()
