# -*- coding: utf-8 -*-
"""AI 问答引用呈现：回答真依据笔记时才挂引用，没用不硬挂。

口径（与 yao 2026-12-02 AI 聊天定案不打架）：不展示工具调用细节、
不摊检索结果；只有回答内容确实落到某篇笔记上，文末才给一条
克制的「依据」溯源（篇名 + 原文段落摘句），点开回原文定位。
私密笔记的引用只回给本人；别人的私密笔记永不进引用。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_citations.py -v
纯判定部分不连库；接口部分连本地 MariaDB、假 urlopen 不出网。
"""
import json
import os
import secrets
import sys
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

NOTE = {
    'id': 11, 'public_id': 'pub-linear', 'title': '线性代数复习',
    'type': '数学', 'user_id': 7, 'visibility': 'private',
    'content': ('# 线性代数复习\n\n## 行列式\n\n'
                '行列式按行展开时，余子式要乘上代数余子式的符号，'
                '符号由行号与列号之和的奇偶决定。\n\n'
                '## 矩阵\n\n矩阵乘法不满足交换律，先后顺序不能随便换。\n'),
}
OTHER = {
    'id': 12, 'public_id': 'pub-cook', 'title': '家常菜谱',
    'type': '生活', 'user_id': 7, 'visibility': 'private',
    'content': '# 家常菜谱\n\n番茄炒蛋先炒蛋再下番茄，盐最后放。\n',
}


class TestSelectCitations(unittest.TestCase):
    def _select(self, **kw):
        from ai_citations import select_citations
        base = dict(user_id=7, question='行列式怎么展开？',
                    answer='按行展开时，余子式要乘上代数余子式的符号，'
                           '符号由行号与列号之和的奇偶决定。',
                    candidates=[NOTE, OTHER], current_note=None,
                    tool_read_ids=())
        base.update(kw)
        return select_citations(**base)

    def test_grounded_answer_cites_only_used_note(self):
        cites = self._select()
        self.assertEqual([c['title'] for c in cites], ['线性代数复习'])
        self.assertEqual(cites[0]['doc_key'], 'pub-linear')
        self.assertIn('余子式', cites[0]['quote'])
        self.assertEqual(cites[0]['heading'], '行列式')
        self.assertTrue(cites[0]['is_private'])

    def test_unrelated_answer_no_citation(self):
        cites = self._select(
            question='今天天气怎么样？',
            answer='我看不到实时天气，建议查一下天气预报再出门。')
        self.assertEqual(cites, [])

    def test_retrieved_but_unused_note_not_cited(self):
        # 检索捞到了菜谱，但回答讲的是行列式：不许把捞到的都挂上
        cites = self._select()
        self.assertNotIn('家常菜谱', [c['title'] for c in cites])

    def test_other_users_private_never_cited(self):
        foreign = dict(NOTE, id=99, public_id='pub-x', user_id=8)
        cites = self._select(candidates=[foreign])
        self.assertEqual(cites, [])

    def test_other_users_public_can_be_cited(self):
        pub = dict(NOTE, id=98, public_id='pub-y', user_id=8,
                   visibility='public')
        cites = self._select(candidates=[pub])
        self.assertEqual([c['doc_key'] for c in cites], ['pub-y'])
        self.assertFalse(cites[0]['is_private'])

    def test_answer_says_notes_have_nothing_no_citation(self):
        cites = self._select(
            answer='你的笔记里没有讲行列式展开的内容，我按自己的知识说：'
                   '余子式要乘上代数余子式的符号。')
        self.assertEqual(cites, [])

    def test_current_note_cited_when_answer_uses_it(self):
        cites = self._select(candidates=[], current_note=NOTE)
        self.assertEqual([c['title'] for c in cites], ['线性代数复习'])

    def test_tool_read_note_cited_with_light_overlap(self):
        cites = self._select(
            question='帮我看看那篇',
            answer='这篇主要讲行列式展开和矩阵乘法两块。',
            candidates=[NOTE], tool_read_ids=(11,))
        self.assertEqual([c['title'] for c in cites], ['线性代数复习'])

    def test_cap_three(self):
        notes = []
        for i in range(5):
            n = dict(NOTE, id=20 + i, public_id=f'pub-{i}',
                     title=f'笔记{i}')
            notes.append(n)
        cites = self._select(candidates=notes)
        self.assertLessEqual(len(cites), 3)


# ── 接口：假 AI 两路（问笔记带引用 / 问无关不带）──

def _seed():
    from db import get_conn
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', 'AI引用')", ('ai-cite-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (user_id, title, slug, content, type, visibility, public_id) "
                "VALUES (%s, %s, %s, %s, '数学', 'private', %s)",
                (uid, '行列式笔记' + suffix, 'cite-' + suffix,
                 '## 行列式展开\n\n行列式按行展开时，余子式要乘上代数余子式'
                 '的符号，符号由行号与列号之和的奇偶决定，展开前先找零多的行。',
                 'cite' + suffix))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'tok': tok, 'doc_id': doc_id, 'suffix': suffix}


def _cleanup(seed):
    from db import get_conn
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_chat_logs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM docs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM users WHERE id=%s", (seed['uid'],))
        conn.commit()
    finally:
        conn.close()


class _FakeOneShot:
    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self._payload).encode('utf-8')


class TestChatCitationsApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes import ai_routes
        cls.ai_routes = ai_routes
        cls.seed = _seed()
        app = Flask(__name__)
        app.register_blueprint(ai_routes.bp)
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _chat(self, question, answer):
        payload = {'status': 'completed',
                   'output': [{'type': 'message', 'content': [
                       {'type': 'output_text', 'text': answer}]}]}

        def _fake_urlopen(req, timeout=180):
            return _FakeOneShot(payload)

        with mock.patch.object(self.ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen',
                                  side_effect=_fake_urlopen):
            return self.client.post(
                '/api/ai/chat', json={'question': question},
                headers={'Authorization': 'Bearer ' + self.seed['tok']})

    def test_note_question_answer_carries_citation(self):
        r = self._chat(
            '行列式按行展开要注意什么？',
            '按行展开时，余子式要乘上代数余子式的符号，符号由行号与'
            '列号之和的奇偶决定，展开前先找零多的行。')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        cites = r.get_json().get('citations') or []
        self.assertEqual(len(cites), 1, cites)
        self.assertEqual(cites[0]['doc_key'], 'cite' + self.seed['suffix'])
        self.assertIn('余子式', cites[0]['quote'])
        self.assertTrue(cites[0]['is_private'])

    def test_unrelated_question_no_citation(self):
        r = self._chat('帮我写一句生日祝福',
                       '祝你生日快乐，岁岁平安，心想事成！')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json().get('citations') or [], [])

    def test_unauthenticated_401_no_citation_leak(self):
        r = self.client.post('/api/ai/chat',
                             json={'question': '行列式按行展开要注意什么？'})
        self.assertEqual(r.status_code, 401)
        self.assertNotIn('余子式', r.get_data(as_text=True))

    def test_stream_done_event_carries_citation(self):
        text = ('按行展开时，余子式要乘上代数余子式的符号，符号由行号与'
                '列号之和的奇偶决定，展开前先找零多的行。')
        lines = [
            ('data: ' + json.dumps(
                {'type': 'response.output_text.delta', 'delta': text},
                ensure_ascii=False) + '\n').encode('utf-8'),
            b'data: {"type": "response.completed", '
            b'"response": {"status": "completed"}}\n',
        ]

        class _FakeSse:
            def __enter__(self):
                return iter(lines)

            def __exit__(self, *exc):
                return False

        with mock.patch.object(self.ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen',
                                  return_value=_FakeSse()):
            r = self.client.post(
                '/api/ai/chat',
                json={'question': '行列式按行展开要注意什么？',
                      'stream': True},
                headers={'Authorization': 'Bearer ' + self.seed['tok']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        events = [json.loads(line[5:])
                  for line in r.get_data(as_text=True).splitlines()
                  if line.startswith('data: ')]
        done = [e for e in events if e.get('done')]
        self.assertEqual(len(done), 1, events)
        cites = done[0].get('citations') or []
        self.assertEqual(len(cites), 1, cites)
        self.assertEqual(cites[0]['doc_key'], 'cite' + self.seed['suffix'])


if __name__ == '__main__':
    unittest.main()
