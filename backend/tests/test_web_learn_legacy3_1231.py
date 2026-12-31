# -*- coding: utf-8 -*-
"""网页学习遗留第三刀（2026-12-31）：
①闪卡 AI 抽卡 source_quote 同出题口径核验（核不到剥掉+明说标记），
  建卡带来源笔记时同样核验，不让编造句绕回来。
②考试记录建场防重复挂载：已挂在旧场的作答不许再挂新场偷空旧场。
③draft_note（带笔记写草稿）/ send_message 纳入破坏性确认挂起，
  确认摘要明说收件人与内容；无笔记的 draft_note 只生成不挂起。
④自带密钥对看图 / 记忆抽取 / 工具内生成生效。
跑法：backend 目录 DB_HOST=127.0.0.1 venv/bin/python -m pytest
  tests/test_web_learn_legacy3_1231.py -v
连本地 MariaDB，AI mock；用完清理自建数据。
"""
import io
import json
import os
import secrets
import sys
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
import ai_memory  # noqa: E402
from routes import ai_routes  # noqa: E402

NOTE = '光合作用在叶绿体中进行，把光能转成化学能，并释放氧气。'
OPTS = [{'key': 'A', 'text': '甲'}, {'key': 'B', 'text': '乙'}]


def _seed_user(tag):
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)",
                ('wl3-' + tag + '-' + suffix, '遗留三' + tag))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


class _FakeResp:
    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)

    def read(self):
        return b''.join(self._lines)


class Legacy3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed_user('a')
        cls.uid_b, cls.tok_b = _seed_user('b')
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (cls.uid, cls.uid_b):
                    cur.execute(
                        "DELETE FROM messages WHERE sender_id=%s "
                        "OR receiver_id=%s", (uid, uid))
                    cur.execute(
                        "DELETE FROM ai_tool_confirmations WHERE user_id=%s",
                        (uid,))
                    cur.execute(
                        "DELETE FROM ai_chat_logs WHERE user_id=%s", (uid,))
                    cur.execute(
                        "DELETE FROM flashcards WHERE user_id=%s", (uid,))
                    cur.execute(
                        "DELETE FROM question_attempts WHERE user_id=%s",
                        (uid,))
                    cur.execute(
                        "DELETE FROM exam_sessions WHERE user_id=%s", (uid,))
                    cur.execute(
                        "DELETE FROM question_mastery WHERE user_id=%s",
                        (uid,))
                    cur.execute(
                        "DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute(
                        "DELETE FROM ai_memory_items WHERE user_id=%s",
                        (uid,))
                    cur.execute(
                        "DELETE FROM user_ai_memory WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                for did in cls.doc_ids:
                    cur.execute(
                        "DELETE FROM doc_drafts WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute(
                        "DELETE FROM resources WHERE id=%s", (did,))
                for uid in (cls.uid, cls.uid_b):
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok=None):
        return {'Authorization': 'Bearer ' + (tok or self.tok)}

    def _mk_note(self, title, content=NOTE):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': title, 'content': content,
            'visibility': 'private'}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.__class__.doc_ids.append(did)
        return did

    # ── ① 闪卡 source_quote 核验 ─────────────────────────────
    def test_flashcard_generate_fabricated_quote_stripped_real_kept(self):
        note_id = self._mk_note('闪卡核验笔记')
        cards = [
            {'front': '光合作用在哪进行？', 'back': '叶绿体',
             'source_quote': '线粒体是光合作用的唯一场所。'},
            {'front': '释放什么气体？', 'back': '氧气',
             'source_quote': '释放氧气'},
            {'front': '没给依据的卡？', 'back': '无', 'source_quote': None},
        ]
        with mock.patch.object(
                ai_routes, '_call_deepseek_text',
                return_value=(json.dumps(cards, ensure_ascii=False), '')):
            r = self.client.post(
                '/api/flashcards/generate',
                json={'note_id': note_id, 'count': 3}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 3)
        by_front = {c['front']: c for c in items}
        fake = by_front['光合作用在哪进行？']
        self.assertIsNone(fake['source_quote'],
                          '编的依据句不许当原文展示')
        self.assertFalse(fake.get('source_quote_verified'),
                         '核不到要明说（verified=False）')
        real = by_front['释放什么气体？']
        self.assertEqual(real['source_quote'], '释放氧气')
        self.assertTrue(real.get('source_quote_verified'))
        self.assertFalse(
            by_front['没给依据的卡？'].get('source_quote_verified'))

    def test_flashcard_create_with_fabricated_quote_stripped(self):
        note_id = self._mk_note('闪卡建卡核验')
        r = self.client.post('/api/flashcards', json={
            'front': '问题一', 'back': '答案一', 'source': 'ai',
            'source_note_id': note_id,
            'source_quote': '这句根本不在笔记里，是编的。'},
            headers=self._h())
        self.assertIn(r.status_code, (200, 201),
                      r.get_data(as_text=True))
        self.assertIsNone(r.get_json()['data']['source_quote'])
        r = self.client.post('/api/flashcards', json={
            'front': '问题二', 'back': '答案二', 'source': 'ai',
            'source_note_id': note_id,
            'source_quote': '把光能转成化学能'}, headers=self._h())
        self.assertEqual(r.get_json()['data']['source_quote'],
                         '把光能转成化学能')

    # ── ② 考试建场防重复挂载 ─────────────────────────────────
    def _mk_attempt(self, stem):
        r = self.client.post('/api/questions', json={
            'stem': stem, 'qtype': 'single', 'answer': 'A',
            'options': OPTS, 'explanation': '因为甲对'}, headers=self._h())
        self.assertIn(r.status_code, (200, 201),
                      r.get_data(as_text=True))
        qid = r.get_json()['data']['id']
        r = self.client.post('/api/questions/%d/attempts' % qid,
                             json={'given_answer': 'A'}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['data']['attempt_id']

    def _create_session(self, attempt_ids, total=None):
        return self.client.post('/api/questions/exam-sessions', json={
            'attempt_ids': attempt_ids,
            'total_count': len(attempt_ids) if total is None else total,
            'duration_sec': 60}, headers=self._h())

    def test_exam_session_cannot_steal_attempts_from_old_session(self):
        a1 = self._mk_attempt('防偷空第一题')
        a2 = self._mk_attempt('防偷空第二题')
        r = self._create_session([a1, a2])
        self.assertIn(r.status_code, (200, 201),
                      r.get_data(as_text=True))
        sid1 = r.get_json()['data']['session_id']
        # 同一批作答再建一场：必须拒绝，旧场不被偷空
        r = self._create_session([a1, a2])
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        det = self.client.get('/api/questions/exam-sessions/%d' % sid1,
                              headers=self._h())
        self.assertEqual(
            [i['attempt_id'] for i in det.get_json()['data']['items']],
            [a1, a2], '旧场的作答不能被新场偷走')
        # 混一个已挂场的 + 一个新作答：整场不建，新作答也不被挂走
        a3 = self._mk_attempt('防偷空第三题')
        r = self._create_session([a3, a1])
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self._create_session([a3])
        self.assertIn(r.status_code, (200, 201),
                      '没挂过场的作答仍能正常建场：' +
                      r.get_data(as_text=True))

    # ── ③ draft_note / send_message 纳入确认 ─────────────────
    def test_tool_needs_confirmation_matrix(self):
        needs = ai_routes._tool_needs_confirmation
        self.assertTrue(needs('send_message',
                              {'to': 'x', 'content': 'hi'}))
        self.assertTrue(needs('draft_note', {'note_id': 1,
                                             'content': 'x'}))
        self.assertTrue(needs('draft_note', {'note_ref': 'N1',
                                             'topic': 't'}))
        self.assertFalse(needs('draft_note', {'topic': 't'}),
                         '无笔记只生成正文不写库，不挂起')
        self.assertTrue(needs('delete_note', {'note_id': 1}))
        self.assertFalse(needs('search_note', {'keyword': 'x'}))

    def test_pending_summary_send_message_and_draft_note(self):
        user = {'id': self.uid, 'role': 'user'}
        _t, summary = ai_routes._pending_tool_summary(
            'send_message', {'to': '小明', 'content': '明天下午三点开会'},
            user)
        self.assertIn('小明', summary)
        self.assertIn('明天下午三点开会', summary,
                      '确认卡要明说发什么，不能只说发私信')
        note_id = self._mk_note('草稿确认目标')
        title, summary = ai_routes._pending_tool_summary(
            'draft_note', {'note_id': note_id, 'content': 'x'}, user)
        self.assertEqual(title, '草稿确认目标')
        self.assertIn('草稿确认目标', summary)

    def _chat_tool_call(self, name, args, question):
        item = {'type': 'function_call', 'call_id': 'call_1',
                'name': name, 'arguments': json.dumps(args)}
        lines = [
            ('data: ' + json.dumps(
                {'type': 'response.output_item.done', 'item': item},
                ensure_ascii=False) + '\n').encode('utf-8'),
            b'data: {"type": "response.completed", '
            b'"response": {"status": "completed"}}\n',
        ]
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen',
                                  return_value=_FakeResp(lines)):
            r = self.client.post('/api/ai/chat', json={
                'question': question, 'stream': True,
                'session_id': 'sess-wl3'}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        events = [json.loads(line[5:])
                  for line in r.get_data(as_text=True).splitlines()
                  if line.startswith('data: ')]
        return [e['confirm_required'] for e in events
                if 'confirm_required' in e]

    def test_stream_send_message_suspends_then_confirm_sends(self):
        confirms = self._chat_tool_call(
            'send_message',
            {'to': str(self.uid_b), 'content': '确认后才发的私信'},
            '帮我给朋友发私信')
        self.assertEqual(len(confirms), 1,
                         'send_message 必须挂起等确认，不能直接发')
        self.assertEqual(confirms[0]['tool'], 'send_message')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM messages "
                    "WHERE sender_id=%s AND receiver_id=%s",
                    (self.uid, self.uid_b))
                self.assertEqual(cur.fetchone()['c'], 0,
                                 '没确认之前私信不能发出去')
        finally:
            conn.close()
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': confirms[0]['tool_call_id'], 'confirm': True,
            'session_id': 'sess-wl3'}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(r.get_json()['executed'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT content FROM messages WHERE sender_id=%s "
                    "AND receiver_id=%s", (self.uid, self.uid_b))
                rows = cur.fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]['content'], '确认后才发的私信')
        finally:
            conn.close()

    def test_stream_draft_note_with_note_suspends(self):
        note_id = self._mk_note('流式草稿挂起')
        confirms = self._chat_tool_call(
            'draft_note',
            {'note_id': note_id, 'content': '# 改好的草稿\n正文。'},
            '帮我改这篇笔记')
        self.assertEqual(len(confirms), 1,
                         'draft_note 写进笔记草稿必须挂起等确认')
        self.assertEqual(confirms[0]['tool'], 'draft_note')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT content FROM doc_drafts WHERE doc_id=%s",
                    (note_id,))
                row = cur.fetchone()
                self.assertTrue(
                    row is None or '改好的草稿' not in row['content'],
                    '没确认之前草稿不能写进去')
        finally:
            conn.close()
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': confirms[0]['tool_call_id'],
            'confirm': False, 'session_id': 'sess-wl3'},
            headers=self._h())
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()['executed'])

    # ── ④ 自带密钥生效 ───────────────────────────────────────
    def test_describe_image_uses_byok_key(self):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured['auth'] = req.get_header('Authorization')
            body = json.dumps({'choices': [{'message': {
                'content': '图里是一棵树'}}]}).encode()
            return _FakeResp([body])

        cred = {'api_key': 'byok-vision-key', 'model_id': 'm',
                'web_search': True, 'byok': True, 'unlimited': True}
        with mock.patch.object(ai_routes, 'resolve_ai_credential',
                               return_value=cred) as resolve, \
                mock.patch.object(urllib.request, 'urlopen', fake_urlopen):
            out = ai_routes._describe_image(
                'data:image/png;base64,AAAA', user_id=self.uid)
        self.assertEqual(out, '图里是一棵树')
        resolve.assert_called_with(self.uid)
        self.assertEqual(captured['auth'], 'Bearer byok-vision-key',
                         '看图要走用户自带密钥，不是平台密钥')

    def test_memory_extract_uses_byok_key(self):
        captured = {}

        def fake_urlopen(req, timeout=None):
            captured['auth'] = req.get_header('Authorization')
            body = json.dumps({'choices': [{'message': {
                'content': '[]'}}]}).encode()
            return _FakeResp([body])

        cred = {'api_key': 'byok-memory-key', 'model_id': 'm',
                'web_search': True, 'byok': True, 'unlimited': True}
        with mock.patch('ai_user_settings.resolve_ai_credential',
                        return_value=cred) as resolve, \
                mock.patch.object(urllib.request, 'urlopen', fake_urlopen):
            out = ai_memory._llm_extract('问题', '回答', (),
                                         user_id=self.uid)
        self.assertEqual(out, [])
        resolve.assert_called_with(self.uid)
        self.assertEqual(captured['auth'], 'Bearer byok-memory-key',
                         '记忆抽取要走用户自带密钥')

    def test_extract_and_store_passes_user_id_to_extractor(self):
        seen = {}

        def fake_extractor(question, answer, existing=(), user_id=None):
            seen['user_id'] = user_id
            return []

        conn = get_conn()
        try:
            with mock.patch.object(ai_memory, 'EXTRACTOR', fake_extractor):
                ai_memory.extract_and_store(conn, self.uid, 'q', 'a')
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(seen.get('user_id'), self.uid)

    def test_tool_inner_generation_passes_user_id(self):
        note_id = self._mk_note('工具内生成笔记')
        user = {'id': self.uid, 'role': 'user'}
        calls = []

        def fake_call(system, user_msg, **kw):
            calls.append(kw)
            return '生成结果', ''

        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               side_effect=fake_call):
            ai_routes.run_ai_tool('summarize_note',
                                  {'note_id': note_id}, user)
            ai_routes.run_ai_tool('outline_note',
                                  {'note_id': note_id}, user)
            ai_routes.run_ai_tool('quiz_note', {'note_id': note_id}, user)
            ai_routes.run_ai_tool('draft_note', {'topic': '三角函数'},
                                  user)
        self.assertEqual(len(calls), 4)
        for kw in calls:
            self.assertEqual(kw.get('user_id'), self.uid,
                             '工具内生成要带 user_id 走自带密钥')

    def test_generate_questions_tool_passes_user_id(self):
        user = {'id': self.uid, 'role': 'user'}
        calls = []
        item = {'stem': '1+1=?', 'qtype': 'single',
                'options': [{'key': 'A', 'text': '2'},
                            {'key': 'B', 'text': '3'}],
                'answer': 'A', 'explanation': '一加一等于二。',
                'difficulty': 1}

        def fake_call(system, user_msg, **kw):
            calls.append(kw)
            return json.dumps([item], ensure_ascii=False), ''

        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               side_effect=fake_call):
            payload, err = ai_routes._generate_question_drafts(
                user, {'topic': '加法', 'count': 1})
        self.assertFalse(err)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].get('user_id'), self.uid)


if __name__ == '__main__':
    unittest.main()
