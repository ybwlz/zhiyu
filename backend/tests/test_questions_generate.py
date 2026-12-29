# -*- coding: utf-8 -*-
"""POST /api/questions/generate（AI 从笔记出题，草稿不入库）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_questions_generate.py -v
连本地 MariaDB（backend/.env 里的开发库 document），AI 调用一律 mock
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

GOOD_SINGLE = {
    'stem': '光合作用的主要场所是？', 'qtype': 'single',
    'options': [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '线粒体'},
                {'key': 'C', 'text': '细胞核'}, {'key': 'D', 'text': '核糖体'}],
    'answer': 'A', 'explanation': '光合作用在叶绿体中进行。', 'difficulty': 2,
}
GOOD_BLANK = {
    'stem': '光合作用的产物之一是____。', 'qtype': 'blank',
    'options': None, 'answer': '氧气',
    'explanation': '光合作用释放氧气。', 'difficulty': 3,
}
NOTE_CONTENT = '光合作用是植物利用光能，在叶绿体中把二氧化碳和水合成有机物并释放氧气的过程。'


def _seed_users():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)", ('qg-' + name + '-' + suffix, '出题' + name))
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


class QuestionsGenerateTest(unittest.TestCase):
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
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _mk_note(self, tok, content=NOTE_CONTENT, visibility='private'):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': '光合作用', 'content': content,
            'visibility': visibility}, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.__class__.doc_ids.append(did)
        return did

    def _gen(self, tok, body):
        return self.client.post('/api/questions/generate', json=body,
                                headers=self._h(tok) if tok else {})

    def _mock_ai(self, payload_text, err=''):
        return mock.patch.object(ai_routes, '_call_deepseek_text',
                                 return_value=(payload_text, err))

    # ── 鉴权 ──────────────────────────────────────────────
    def test_unauthorized(self):
        r = self._gen(None, {'note_id': 1, 'count': 3, 'qtypes': ['single']})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()['error']['code'], 'unauthorized')

    # ── 正常生成：形状 + 草稿不入库 ───────────────────────
    def test_generate_ok_and_not_saved(self):
        note_id = self._mk_note(self.tok_a)
        payload = json.dumps([GOOD_SINGLE, GOOD_BLANK], ensure_ascii=False)
        with self._mock_ai(payload):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 2,
                                       'qtypes': ['single', 'blank']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertTrue(body['ok'])
        items = body['data']['items']
        self.assertEqual(len(items), 2)
        for it in items:
            self.assertEqual(it['id'], 0)
            self.assertEqual(it['owner_id'], self.uid_a)
            self.assertEqual(it['source_type'], 'note')
            self.assertEqual(it['source_id'], note_id)
            self.assertTrue(it['answer'])
            self.assertTrue(it['explanation'])
        self.assertEqual(items[0]['qtype'], 'single')
        self.assertEqual(items[0]['options'][0]['key'], 'A')
        self.assertIn('image', items[0]['options'][0])
        self.assertEqual(items[1]['qtype'], 'blank')
        # 草稿不入库：按来源查题库应为 0
        r = self.client.get('/api/questions',
                            query_string={'source_type': 'note',
                                          'source_id': note_id},
                            headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['total'], 0)

    # ── source_quote 溯源：模型给了就带上，草稿与入库都透传 ──
    def test_generate_returns_source_quote(self):
        note_id = self._mk_note(self.tok_a)
        quoted = dict(
            GOOD_SINGLE,
            source_quote='光合作用是植物利用光能，在叶绿体中把二氧化碳和水合成有机物并释放氧气的过程。')
        payload = json.dumps([quoted], ensure_ascii=False)
        with self._mock_ai(payload):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['source_quote'], quoted['source_quote'])
        self.assertEqual(items[0]['source_type'], 'note')
        self.assertEqual(items[0]['source_id'], note_id)

    def test_generate_without_source_quote_kept(self):
        # 模型没给原文依据也不丢题：quote 为空，题照常进预览。
        note_id = self._mk_note(self.tok_a)
        payload = json.dumps([GOOD_SINGLE], ensure_ascii=False)
        with self._mock_ai(payload):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertIn('source_quote', items[0])
        self.assertIsNone(items[0]['source_quote'])

    # ── 校验丢弃坏题（答案越界 / 缺解析 / 题型不在请求内）──
    def test_invalid_items_dropped(self):
        note_id = self._mk_note(self.tok_a)
        bad_answer = dict(GOOD_SINGLE, answer='Z')
        no_expl = dict(GOOD_SINGLE, stem='没有解析的题', explanation='')
        essay = {'stem': '论述光合作用的意义', 'qtype': 'essay',
                 'options': None, 'answer': '参考答案',
                 'explanation': '言之有理即可。'}
        payload = json.dumps([GOOD_SINGLE, bad_answer, no_expl, essay],
                             ensure_ascii=False)
        with self._mock_ai(payload):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 4,
                                       'qtypes': ['single', 'blank']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['stem'], GOOD_SINGLE['stem'])

    # ── 题数不足如实返回，不编造补数 ─────────────────────
    def test_fewer_than_requested_returned_as_is(self):
        note_id = self._mk_note(self.tok_a)
        payload = json.dumps([GOOD_SINGLE], ensure_ascii=False)
        with self._mock_ai(payload):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 5,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(len(r.get_json()['data']['items']), 1)

    # ── 笔记不存在 / 无权 / 内容为空 ─────────────────────
    def test_note_not_found(self):
        with self._mock_ai('[]'):
            r = self._gen(self.tok_a, {'note_id': 99999999, 'count': 3,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()['error']['code'], 'not_found')

    def test_other_users_private_note_forbidden(self):
        note_id = self._mk_note(self.tok_a)
        with self._mock_ai('[]'):
            r = self._gen(self.tok_b, {'note_id': note_id, 'count': 3,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()['error']['code'], 'forbidden')

    def test_empty_note_content(self):
        note_id = self._mk_note(self.tok_a)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE docs SET content='' WHERE id=%s", (note_id,))
            conn.commit()
        finally:
            conn.close()
        with self._mock_ai('[]'):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 3,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'validation_error')

    # ── AI 失败 / 输出不可解析 ────────────────────────────
    def test_ai_failure(self):
        note_id = self._mk_note(self.tok_a)
        with self._mock_ai('', 'AI 服务未配置'):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 3,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.get_json()['error']['code'], 'ai_error')

    def test_ai_garbage_output(self):
        note_id = self._mk_note(self.tok_a)
        with self._mock_ai('这不是 JSON，就是一段闲聊。'):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 3,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.get_json()['error']['code'], 'ai_error')

    # ── 按主题出题（不依赖笔记，2026-12-27 yao 真机反馈）──
    def test_generate_by_topic_ok(self):
        # 模型硬凑的 source_quote 必须被剥成 null：没有原文就不许编
        quoted = dict(GOOD_SINGLE, source_quote='某篇不存在的原文句子',
                      knowledge_tag='光合作用场所')
        captured = {}

        def fake_ai(system, user_msg, **kw):
            captured['system'] = system
            captured['user'] = user_msg
            captured['kw'] = kw
            return json.dumps([quoted], ensure_ascii=False), ''

        with mock.patch.object(ai_routes, '_call_deepseek_text', fake_ai):
            r = self._gen(self.tok_a, {'topic': '光合作用', 'count': 1,
                                       'qtypes': ['single'],
                                       'difficulty': 4})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertIsNone(it['source_type'])
        self.assertIsNone(it['source_id'])
        self.assertIsNone(it['source_quote'])
        self.assertEqual(it['knowledge_tag'], '光合作用场所')
        # 用户选了难度 4，草稿难度就按 4（模型回的 2 不算）
        self.assertEqual(it['difficulty'], 4)
        self.assertIn('光合作用', captured['user'])
        self.assertIn('4', captured['user'])
        self.assertIn('source_quote', captured['system'])
        self.assertIn('null', captured['system'])
        self.assertEqual(captured['kw'].get('user_id'), self.uid_a)
        # 草稿不入库
        r = self.client.get('/api/questions', headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['total'], 0)

    def test_generate_by_topic_tag_fallback(self):
        # 模型没给知识点、主题本身是短标签时，用主题兜底不留空
        payload = json.dumps([GOOD_SINGLE], ensure_ascii=False)
        with self._mock_ai(payload):
            r = self._gen(self.tok_a, {'topic': '二次函数', 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        it = r.get_json()['data']['items'][0]
        self.assertEqual(it['knowledge_tag'], '二次函数')
        self.assertIsNone(it['source_type'])
        self.assertIsNone(it['source_quote'])

    def test_generate_topic_validation(self):
        note_id = self._mk_note(self.tok_a)
        bad_bodies = [
            {'count': 1, 'qtypes': ['single']},                     # 都不给
            {'note_id': note_id, 'topic': '光合作用', 'count': 1,
             'qtypes': ['single']},                                 # 同时给
            {'topic': '', 'count': 1, 'qtypes': ['single']},
            {'topic': '   ', 'count': 1, 'qtypes': ['single']},
            {'topic': 123, 'count': 1, 'qtypes': ['single']},
            {'topic': '题' * 201, 'count': 1, 'qtypes': ['single']},
            {'topic': '光合作用', 'count': 'x', 'qtypes': ['single']},
            {'topic': '光合作用', 'count': 1, 'qtypes': ['listening']},
            {'topic': '光合作用', 'count': 1, 'qtypes': ['single'],
             'difficulty': 0},
            {'topic': '光合作用', 'count': 1, 'qtypes': ['single'],
             'difficulty': 6},
            {'topic': '光合作用', 'count': 1, 'qtypes': ['single'],
             'difficulty': '3'},
            {'topic': '光合作用', 'count': 1, 'qtypes': ['single'],
             'difficulty': True},
        ]
        for body in bad_bodies:
            with self._mock_ai('[]'):
                r = self._gen(self.tok_a, body)
            self.assertEqual(r.status_code, 400, (body, r.get_data(as_text=True)))
            self.assertEqual(r.get_json()['error']['code'],
                             'validation_error', body)
            self.assertTrue(r.get_json()['error']['message'], body)

    def test_generate_by_topic_ai_failure(self):
        with self._mock_ai('', 'AI 服务未配置'):
            r = self._gen(self.tok_a, {'topic': '光合作用', 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.get_json()['error']['code'], 'ai_error')

    # ── 入参校验 ──────────────────────────────────────────
    def test_bad_params(self):
        note_id = self._mk_note(self.tok_a)
        with self._mock_ai('[]'):
            r = self._gen(self.tok_a, {'count': 3, 'qtypes': ['single']})
        self.assertEqual(r.status_code, 400)
        with self._mock_ai('[]'):
            r = self._gen(self.tok_a, {'note_id': note_id, 'count': 3,
                                       'qtypes': ['listening']})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'validation_error')


if __name__ == '__main__':
    unittest.main()
