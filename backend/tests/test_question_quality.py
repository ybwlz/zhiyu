# -*- coding: utf-8 -*-
"""AI 出题质量校验（2026-12-10 yao 真机实测：每日一问「填空题」没挖空、
答案留在题干里，用户按判断题答「对」被判错）。

覆盖：_question_quality_ok 单元口径（含 yao 原题回归）、生成草稿丢弃坏题、
抽题跳过存量坏题不下发（不删库）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_question_quality.py -v
连本地 MariaDB，AI 调用 mock，不打真接口；用完清理自建数据。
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
from routes.question_routes import _question_quality_ok  # noqa: E402

# yao 2026-12-10 真机原题：标填空题，题干无空，答案「有穷性」在题干里
YAO_BAD_BLANK = {
    'stem': '算法必须满足的特性包括有穷性、确定性、可行性和输入输出，共五个特性。',
    'qtype': 'blank', 'options': None, 'answer': '有穷性',
    'explanation': '笔记列出算法特性为有穷性、确定性、可行性、输入、输出。',
    'difficulty': 2,
}
GOOD_BLANK = {
    'stem': '算法必须在执行有限步后结束，这一特性叫____。',
    'qtype': 'blank', 'options': None, 'answer': '有穷性',
    'explanation': '有穷性要求算法在执行有限步后结束。', 'difficulty': 2,
}
GOOD_SINGLE = {
    'stem': '光合作用的主要场所是？', 'qtype': 'single',
    'options': [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '线粒体'},
                {'key': 'C', 'text': '细胞核'}, {'key': 'D', 'text': '核糖体'}],
    'answer': 'A', 'explanation': '光合作用在叶绿体中进行。', 'difficulty': 2,
}
NOTE_CONTENT = '算法的特性包括有穷性、确定性、可行性、输入和输出。'


class QualityOkTest(unittest.TestCase):
    def test_yao_original_bad_blank_rejected(self):
        self.assertFalse(_question_quality_ok(
            YAO_BAD_BLANK['qtype'], YAO_BAD_BLANK['stem'],
            YAO_BAD_BLANK['options'], YAO_BAD_BLANK['answer']))

    def test_blank_with_hole_and_answer_hidden_ok(self):
        self.assertTrue(_question_quality_ok(
            'blank', GOOD_BLANK['stem'], None, '有穷性'))

    def test_blank_with_hole_but_answer_leaked_rejected(self):
        self.assertFalse(_question_quality_ok(
            'blank', '有穷性是算法的特性之一，另一个特性是____。',
            None, '有穷性'))

    def test_blank_answer_list_any_leak_rejected(self):
        self.assertFalse(_question_quality_ok(
            'blank', '输入和____是算法的两个特性。', None, ['输入', '输出']))

    def test_blank_single_char_answer_not_blocked(self):
        # 单字答案在题干里出现太常见，不拦（有空位即过）
        self.assertTrue(_question_quality_ok(
            'blank', '这个说法对不对：____。', None, '对'))

    def test_blank_other_markers_ok(self):
        for stem in ('特性包括（ ）和确定性。', '特性包括【 】和确定性。',
                     '特性包括＿＿和确定性。'):
            self.assertTrue(_question_quality_ok(
                'blank', stem, None, '有穷性'), stem)

    def test_single_duplicate_options_rejected(self):
        opts = [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '叶绿体'}]
        self.assertFalse(_question_quality_ok('single', '场所是？', opts, 'A'))

    def test_single_one_option_rejected(self):
        opts = [{'key': 'A', 'text': '叶绿体'}]
        self.assertFalse(_question_quality_ok('single', '场所是？', opts, 'A'))

    def test_single_empty_option_text_rejected(self):
        opts = [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '  '}]
        self.assertFalse(_question_quality_ok('single', '场所是？', opts, 'A'))

    def test_multiple_needs_two_answers(self):
        opts = [{'key': 'A', 'text': '甲'}, {'key': 'B', 'text': '乙'},
                {'key': 'C', 'text': '丙'}]
        self.assertFalse(_question_quality_ok('multiple', '哪些？', opts, ['A']))
        self.assertFalse(_question_quality_ok(
            'multiple', '哪些？', opts, ['A', 'A']))
        self.assertTrue(_question_quality_ok(
            'multiple', '哪些？', opts, ['A', 'C']))

    def test_essay_not_blocked(self):
        self.assertTrue(_question_quality_ok(
            'essay', '论述算法的五个特性。', None, '参考答案'))


def _seed_user():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)", ('qq-' + suffix, '出题质量'))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _cleanup(uid, note_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
            cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
            cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
            cur.execute("DELETE FROM docs WHERE id=%s", (note_id,))
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class GenerateAndDrawGuardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed_user()
        r = cls.client.post('/api/docs', json={
            'type': '笔记', 'title': '算法特性', 'content': NOTE_CONTENT,
            'visibility': 'private'},
            headers={'Authorization': 'Bearer ' + cls.tok})
        assert r.status_code == 200, r.get_data(as_text=True)
        cls.note_id = r.get_json()['id']

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.uid, cls.note_id)

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def test_generate_drops_bad_blank_keeps_good(self):
        payload = json.dumps([YAO_BAD_BLANK, GOOD_BLANK, GOOD_SINGLE],
                             ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(payload, None)):
            r = self.client.post(
                '/api/questions/generate',
                json={'note_id': self.note_id, 'count': 5,
                      'qtypes': ['single', 'blank']},
                headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        stems = [i['stem'] for i in items]
        self.assertNotIn(YAO_BAD_BLANK['stem'], stems)
        self.assertIn(GOOD_BLANK['stem'], stems)
        self.assertIn(GOOD_SINGLE['stem'], stems)
        self.assertEqual(len(items), 2)


    def test_generate_cleans_source_talk_in_explanation(self):
        item = dict(GOOD_BLANK)
        item['explanation'] = ('笔记列出算法特性为有穷性、确定性，'
                               '其中有穷性要求算法在有限步后结束。')
        only_source = dict(GOOD_SINGLE)
        only_source['explanation'] = '笔记里列出了相关内容。'
        payload = json.dumps([item, only_source], ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(payload, None)):
            r = self.client.post(
                '/api/questions/generate',
                json={'note_id': self.note_id, 'count': 5,
                      'qtypes': ['single', 'blank']},
                headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        # 解析只剩来源话术的题被丢弃；能剥干净的保留且解析无「笔记」
        self.assertEqual(len(items), 1)
        self.assertNotIn('笔记', items[0]['explanation'])
        self.assertTrue(items[0]['explanation'].startswith('算法特性为有穷性'))

    def test_draw_skips_stored_bad_blank(self):
        # 存量坏题直接入库（模拟旧数据），抽题不得下发，名额由好题补齐
        def create(body):
            r = self.client.post('/api/questions', json=body, headers=self._h())
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
            return r.get_json()['data']['id']
        # 坏题直插库模拟存量旧数据（入库接口已同口径拦截，建不进来）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO questions (owner_id, stem, qtype, options, "
                    "answer, explanation, difficulty, created_at, updated_at) "
                    "VALUES (%s,%s,'blank',NULL,%s,%s,2,NOW(),NOW())",
                    (self.uid, YAO_BAD_BLANK['stem'],
                     json.dumps(YAO_BAD_BLANK['answer'], ensure_ascii=False),
                     YAO_BAD_BLANK['explanation']))
                bad_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        good_ids = set()
        for i in range(3):
            good_ids.add(create({
                'stem': '第%d个特性是____。' % i, 'qtype': 'blank',
                'options': None, 'answer': '有穷性',
                'explanation': '略', 'difficulty': 2}))
        r = self.client.get('/api/questions/draw?count=3', headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        drawn = {i['id'] for i in items}
        self.assertNotIn(bad_id, drawn)
        self.assertEqual(drawn, good_ids)
        # 不删库：坏题在列表里仍可见（作者能自己处置）
        r = self.client.get('/api/questions?limit=100', headers=self._h())
        listed = {i['id'] for i in r.get_json()['data']['items']}
        self.assertIn(bad_id, listed)


if __name__ == '__main__':
    unittest.main()


from routes.question_routes import _clean_explanation  # noqa: E402


class CleanExplanationTest(unittest.TestCase):
    def test_yao_original_explanation_cleaned(self):
        # yao 原题解析：「笔记列出算法特性为…」必须改干净
        out = _clean_explanation(
            '笔记列出算法特性为有穷性、确定性、可行性、输入、输出，'
            '其中有穷性要求算法在执行有限步后结束。')
        self.assertIsNotNone(out)
        self.assertNotIn('笔记', out)
        self.assertTrue(out.startswith('算法特性为有穷性'))

    def test_source_sentence_dropped_knowledge_kept(self):
        out = _clean_explanation(
            '原文中提到了五个特性。有穷性要求算法在有限步后结束。')
        self.assertEqual(out, '有穷性要求算法在有限步后结束。')

    def test_only_source_talk_returns_none(self):
        self.assertIsNone(_clean_explanation('笔记里列出了相关内容。'))
        self.assertIsNone(_clean_explanation(''))
        self.assertIsNone(_clean_explanation(None))

    def test_clean_explanation_untouched(self):
        text = '有穷性要求算法在执行有限步后结束，所以选它。'
        self.assertEqual(_clean_explanation(text), text)

    def test_content_sentence_starting_with_note_word_kept(self):
        # 「笔记的定义是…」是正文不是来源话术，不许剥坏
        text = '笔记的定义是记录要点的文字。'
        self.assertEqual(_clean_explanation(text), text)
