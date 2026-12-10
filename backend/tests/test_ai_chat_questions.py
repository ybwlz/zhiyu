# -*- coding: utf-8 -*-
"""AI 对话出题 generate_questions（笔记/主题/联网三来源，草稿不入库）。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_chat_questions.py -v
连本地 MariaDB，AI 调用一律 mock routes.ai_routes._call_deepseek_text，
不打真接口；用完清理自建数据。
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
    'stem': '二叉树第 k 层最多有几个结点？', 'qtype': 'single',
    'options': [{'key': 'A', 'text': '2^(k-1)'}, {'key': 'B', 'text': '2^k'},
                {'key': 'C', 'text': '2k'}, {'key': 'D', 'text': 'k^2'}],
    'answer': 'A', 'explanation': '满二叉树逐层翻倍，第 k 层至多 2^(k-1) 个。',
    'difficulty': 2,
}
GOOD_BLANK = {
    'stem': '算法必须满足的特性包括有穷性、确定性、可行性、输入和____。',
    'qtype': 'blank', 'options': None, 'answer': '输出',
    'explanation': '算法五大特性：有穷性、确定性、可行性、输入、输出。',
    'difficulty': 2,
}
# yao 2026-12-10 真机坏题原样：填空没挖空、答案留在题干、解析提「笔记」
BAD_BLANK_YAO = {
    'stem': '算法必须满足的特性包括有穷性、确定性、可行性和输入输出，共五个特性。',
    'qtype': 'blank', 'options': None, 'answer': '有穷性',
    'explanation': '笔记列出算法特性为有穷性、确定性、可行性、输入、输出。',
    'difficulty': 2,
}
SOURCE_TALK = {
    'stem': '栈的入栈顺序是 1、2、3，出栈顺序可以是？', 'qtype': 'single',
    'options': [{'key': 'A', 'text': '3、2、1'}, {'key': 'B', 'text': '2、3、1'},
                {'key': 'C', 'text': '3、1、2'}, {'key': 'D', 'text': '1、3、2'}],
    'answer': 'A', 'explanation': '根据资料里说的，栈是后进先出。',
    'difficulty': 3,
}


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', '出题测试')", ('ai-q-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    # 走 API 建笔记，保证 resources 双写同步（切读时也能取到）
    client = app.test_client()
    r = client.post('/api/docs', json={
        'type': '笔记', 'title': '算法特性',
        'content': '算法五大特性：有穷性、确定性、可行性、输入、输出。',
        'visibility': 'private'},
        headers={'Authorization': 'Bearer ' + tok})
    assert r.status_code == 200, r.get_data(as_text=True)
    return uid, r.get_json()['id']


class AiChatQuestionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.uid, cls.nid = _seed()
        cls.user = {'id': cls.uid, 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM questions WHERE owner_id=%s", (cls.uid,))
                cur.execute("DELETE FROM docs WHERE id=%s", (cls.nid,))
                cur.execute("DELETE FROM resources WHERE id=%s", (cls.nid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _mock_ai(self, items):
        return mock.patch.object(
            ai_routes, '_call_deepseek_text',
            return_value=(json.dumps(items, ensure_ascii=False), ''))

    def _question_count(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM questions WHERE owner_id=%s",
                            (self.uid,))
                return cur.fetchone()['c']
        finally:
            conn.close()

    def test_tool_registered(self):
        names = [t['function']['name'] for t in ai_routes.AI_TOOLS]
        self.assertIn('generate_questions', names)
        resp_names = [t.get('name') for t in ai_routes.AI_TOOLS_RESPONSES]
        self.assertIn('generate_questions', resp_names)
        self.assertIn({'type': 'web_search'}, ai_routes.AI_TOOLS_RESPONSES)

    def test_topic_drafts_not_saved(self):
        before = self._question_count()
        with self._mock_ai([GOOD_SINGLE, GOOD_BLANK]) as m:
            result, changed = ai_routes.run_ai_tool(
                'generate_questions',
                {'topic': '408 数据结构', 'count': 2}, self.user)
        self.assertFalse(changed)
        self.assertIn('收进题库', result)
        # 主题出题不联网
        self.assertFalse(m.call_args.kwargs.get('web_search'))
        payload = ai_routes._pop_question_drafts(self.uid)
        self.assertIsNotNone(payload)
        self.assertEqual(payload['source'], 'topic')
        self.assertEqual(len(payload['items']), 2)
        self.assertTrue(all(it['id'] == 0 for it in payload['items']))
        self.assertIsNone(payload['items'][0]['source_type'])
        # 草稿不入库
        self.assertEqual(self._question_count(), before)
        # pop 后清空
        self.assertIsNone(ai_routes._pop_question_drafts(self.uid))

    def test_note_drafts_carry_source(self):
        with self._mock_ai([GOOD_BLANK]):
            result, changed = ai_routes.run_ai_tool(
                'generate_questions', {'note_id': self.nid, 'count': 1},
                self.user)
        self.assertFalse(changed)
        payload = ai_routes._pop_question_drafts(self.uid)
        self.assertEqual(payload['source'], 'note')
        self.assertEqual(payload['items'][0]['source_type'], 'note')
        self.assertEqual(payload['items'][0]['source_id'], self.nid)

    def test_web_search_flag_passed(self):
        with self._mock_ai([GOOD_SINGLE]) as m:
            ai_routes.run_ai_tool(
                'generate_questions',
                {'topic': '2026 考研政治时政', 'count': 1, 'use_web': True},
                self.user)
        self.assertTrue(m.call_args.kwargs.get('web_search'))
        payload = ai_routes._pop_question_drafts(self.uid)
        self.assertEqual(payload['source'], 'web')
        self.assertIn('联网出题', payload['items'][0]['source_anchor'])

    def test_bad_questions_dropped(self):
        # 坏填空（没挖空+答案在题干+解析提笔记）与来源腔解析都被丢，
        # 只剩好题
        with self._mock_ai([BAD_BLANK_YAO, SOURCE_TALK, GOOD_SINGLE]):
            ai_routes.run_ai_tool(
                'generate_questions', {'topic': '数据结构', 'count': 5},
                self.user)
        payload = ai_routes._pop_question_drafts(self.uid)
        self.assertEqual(len(payload['items']), 1)
        self.assertEqual(payload['items'][0]['stem'], GOOD_SINGLE['stem'])

    def test_all_bad_returns_error_no_stash(self):
        with self._mock_ai([BAD_BLANK_YAO]):
            result, changed = ai_routes.run_ai_tool(
                'generate_questions', {'topic': '数据结构', 'count': 1},
                self.user)
        self.assertFalse(changed)
        self.assertIn('没出成', result)
        self.assertIsNone(ai_routes._pop_question_drafts(self.uid))

    def test_no_topic_no_note_asks(self):
        result, changed = ai_routes.run_ai_tool(
            'generate_questions', {'count': 3}, self.user)
        self.assertFalse(changed)
        self.assertIn('按什么出题', result)

    def test_other_users_note_rejected(self):
        result, _ = ai_routes.run_ai_tool(
            'generate_questions', {'note_id': self.nid, 'count': 1},
            {'id': self.uid + 999999, 'role': 'user'})
        self.assertIn('找不到该笔记', result)


if __name__ == '__main__':
    unittest.main()
