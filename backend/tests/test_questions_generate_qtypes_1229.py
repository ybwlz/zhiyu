# -*- coding: utf-8 -*-
"""AI 出题生成侧题型扩展（2026-12-29 build89 审核打回）。

生成接口与 AI 对话出题工具都必须真支持全部 11 题型：
single/multiple/blank/judge + 主观 essay/discussion/calculation/
proof/material/translation/outline。mock 模型返回各题型，锁
解析/校验/草稿形状与入库形状；主观题缺参考答案或评分要点丢弃，
judge 答案字符串归一为布尔，非选择题 options 归一为 null。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest 本文件 -v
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

ALL_QTYPES = ['single', 'multiple', 'blank', 'judge', 'essay',
              'discussion', 'calculation', 'proof', 'material',
              'translation', 'outline']


def _item(qtype, **over):
    base = {'stem': qtype + ' 题干', 'qtype': qtype, 'options': None,
            'answer': '参考答案', 'explanation': '解析讲知识点。',
            'difficulty': 3, 'knowledge_tag': '光合作用'}
    if qtype in ('single', 'multiple'):
        base['options'] = [{'key': 'A', 'text': '叶绿体'},
                           {'key': 'B', 'text': '线粒体'},
                           {'key': 'C', 'text': '细胞核'},
                           {'key': 'D', 'text': '核糖体'}]
        base['answer'] = 'A' if qtype == 'single' else ['A', 'B']
    elif qtype == 'blank':
        base['stem'] = '光合作用的产物之一是____。'
        base['answer'] = '氧气'
    elif qtype == 'judge':
        base['stem'] = '光合作用只在叶绿体中进行。'
        base['answer'] = True
    else:
        base['grading_points'] = ['要点一', '要点二', '要点三']
        if qtype == 'material':
            base['material'] = '材料：某植物在光下释放氧气。'
            base['stem'] = '根据材料说明氧气的来源。'
    base.update(over)
    return base


class GenerateQtypesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)",
                    ('qgt-' + suffix, '题型扩展'))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                    (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM questions WHERE owner_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _gen(self, body, payload, captured=None):
        def fake(system, user_msg, **kw):
            if captured is not None:
                captured['system'] = system
                captured['user'] = user_msg
            return json.dumps(payload, ensure_ascii=False), ''
        with mock.patch.object(ai_routes, '_call_deepseek_text', fake):
            return self.client.post(
                '/api/questions/generate', json=body,
                headers={'Authorization': 'Bearer ' + self.tok})

    def test_all_eleven_qtypes_generated_and_saved(self):
        payload = [_item(t) for t in ALL_QTYPES]
        captured = {}
        r = self._gen({'topic': '光合作用', 'count': 11,
                       'qtypes': ALL_QTYPES}, payload, captured)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual([i['qtype'] for i in items], ALL_QTYPES)
        by_type = {i['qtype']: i for i in items}
        self.assertIs(by_type['judge']['answer'], True)
        self.assertIsNone(by_type['judge']['options'])
        for t in ALL_QTYPES[4:]:
            self.assertEqual(by_type[t]['answer'], '参考答案')
            self.assertEqual(by_type[t]['grading_points'],
                             ['要点一', '要点二', '要点三'])
            self.assertIsNone(by_type[t]['options'])
        self.assertIn('氧气', by_type['material']['material'])
        # 提示词按题型给结构，且不许再自相矛盾说没有判断题
        self.assertNotIn('本系统没有判断题', captured['system'])
        self.assertIn('judge', captured['system'])
        self.assertIn('grading_points', captured['system'])
        # 草稿形状能原样入库（材料/要点/判断布尔都不丢）
        for it in items:
            body = {k: it[k] for k in
                    ('stem', 'qtype', 'options', 'answer', 'explanation',
                     'difficulty', 'knowledge_tag', 'material',
                     'grading_points') if it.get(k) is not None}
            r = self.client.post(
                '/api/questions', json=body,
                headers={'Authorization': 'Bearer ' + self.tok})
            self.assertEqual(r.status_code, 201,
                             it['qtype'] + r.get_data(as_text=True))
            saved = r.get_json()['data']
            self.assertEqual(saved['qtype'], it['qtype'])
            if it['qtype'] == 'material':
                self.assertEqual(saved['material'], it['material'])
            if it['qtype'] in ALL_QTYPES[4:]:
                self.assertEqual(saved['grading_points'],
                                 it['grading_points'])

    def test_judge_string_answer_normalized_options_stripped(self):
        payload = [_item('judge', answer='对',
                         options=[{'key': 'A', 'text': '对'},
                                  {'key': 'B', 'text': '错'}]),
                   _item('essay', options=[{'key': 'A', 'text': 'x'}])]
        r = self._gen({'topic': '光合作用', 'count': 2,
                       'qtypes': ['judge', 'essay']}, payload)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 2)
        self.assertIs(items[0]['answer'], True)
        self.assertIsNone(items[0]['options'])
        self.assertIsNone(items[1]['options'])

    def test_subjective_without_answer_or_points_dropped(self):
        payload = [
            _item('essay'),
            _item('discussion', grading_points=None),
            _item('calculation', answer=''),
            _item('proof', grading_points=[]),
            _item('material', material=None),
        ]
        r = self._gen({'topic': '光合作用', 'count': 5,
                       'qtypes': ['essay', 'discussion', 'calculation',
                                  'proof', 'material']}, payload)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual([i['qtype'] for i in items], ['essay'])

    def test_illegal_qtype_rejected_clearly(self):
        r = self._gen({'topic': '光合作用', 'count': 1,
                       'qtypes': ['judge', '听力']}, [_item('judge')])
        self.assertEqual(r.status_code, 400)
        msg = r.get_json()['error']['message']
        self.assertIn('judge', msg)
        self.assertIn('essay', msg)

    def test_ai_chat_tool_supports_judge_and_subjective(self):
        payload = [_item('judge', answer='错'), _item('essay'),
                   _item('material')]
        captured = {}

        def fake(system, user_msg, **kw):
            captured['system'] = system
            return json.dumps(payload, ensure_ascii=False), ''

        user = {'id': self.uid, 'username': 'qgt'}
        with mock.patch.object(ai_routes, '_call_deepseek_text', fake):
            result, err = ai_routes._generate_question_drafts(user, {
                'topic': '光合作用', 'count': 3,
                'qtypes': ['judge', 'essay', 'material']})
        self.assertEqual(err, '')
        self.assertEqual([i['qtype'] for i in result['items']],
                         ['judge', 'essay', 'material'])
        self.assertIs(result['items'][0]['answer'], False)
        self.assertEqual(result['items'][1]['grading_points'],
                         ['要点一', '要点二', '要点三'])
        self.assertIn('氧气', result['items'][2]['material'])
        self.assertIn('judge', captured['system'])
        # 工具 schema 描述也要放出全部题型，不许只写老三样
        schema = json.dumps(ai_routes.AI_TOOLS, ensure_ascii=False)
        self.assertIn('judge（判断）', schema)
        self.assertIn('essay（简答）', schema)


if __name__ == '__main__':
    unittest.main()
