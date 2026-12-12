# -*- coding: utf-8 -*-
"""掌握度地图知识点维度：题目带 knowledge_tag 的全链路。

真实路径：假 AI 出题（草稿带知识点）→ 确认入库（知识点落库）→ 作答
→ 掌握度汇总按知识点聚合（题数/已练/平均掌握度/待加强，旧题无
知识点归「未分类」组、knowledge_tag=null 明说）→ 按知识点列题/抽题
重做 → 手动改/清知识点。

跑法（backend 目录）：venv/bin/python -m pytest tests/test_mastery_tags.py -v
连本地 MariaDB，AI 一律 mock，不打真接口；用完清理自建数据。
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

OPTS = [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '线粒体'}]
NOTE_CONTENT = '光合作用在叶绿体中进行，把二氧化碳和水合成有机物并释放氧气。'


def _seed_user():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)", ('mt-' + suffix, '知识点'))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


class MasteryTagsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed_user()
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                cur.execute("DELETE FROM question_attempts WHERE user_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM question_mastery WHERE user_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM questions WHERE owner_id=%s",
                            (cls.uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _create(self, **over):
        body = {'stem': '光合作用的场所是？', 'qtype': 'single',
                'options': OPTS, 'answer': 'A', 'explanation': '在叶绿体。'}
        body.update(over)
        r = self.client.post('/api/questions', json=body, headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']

    def _attempt(self, qid, given):
        r = self.client.post('/api/questions/%d/attempts' % qid,
                             json={'given_answer': given}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['data']

    def test_ai_generate_carries_knowledge_tag_into_bank(self):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': '光合作用', 'content': NOTE_CONTENT,
            'visibility': 'private'}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        note_id = r.get_json()['id']
        self.__class__.doc_ids.append(note_id)
        payload = json.dumps([{
            'stem': '光合作用的主要场所是？', 'qtype': 'single',
            'options': OPTS, 'answer': 'A',
            'explanation': '光合作用在叶绿体中进行。', 'difficulty': 2,
            'source_quote': '光合作用在叶绿体中进行',
            'knowledge_tag': '光合作用场所',
        }, {
            # 模型没给知识点：草稿如实为 null，不编造、不丢题
            'stem': '光合作用释放的气体是____。', 'qtype': 'blank',
            'options': None, 'answer': '氧气',
            'explanation': '光合作用释放氧气。', 'difficulty': 3,
            'source_quote': '释放氧气',
        }], ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(payload, '')):
            r = self.client.post('/api/questions/generate', json={
                'note_id': note_id, 'count': 2,
                'qtypes': ['single', 'blank']}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['knowledge_tag'], '光合作用场所')
        self.assertIsNone(items[1]['knowledge_tag'])
        # 确认入库：知识点跟着落库，详情能读回
        saved = self._create(
            stem=items[0]['stem'], options=items[0]['options'],
            answer=items[0]['answer'], explanation=items[0]['explanation'],
            knowledge_tag=items[0]['knowledge_tag'],
            source_type='note', source_id=note_id)
        self.assertEqual(saved['knowledge_tag'], '光合作用场所')
        r = self.client.get('/api/questions/%d' % saved['id'],
                            headers=self._h())
        self.assertEqual(r.get_json()['data']['knowledge_tag'],
                         '光合作用场所')

    def test_summary_groups_by_knowledge_tag_and_redo_filter(self):
        # 同一知识点两道：一道答对（0.34）、一道没练 → 均值 0.17、待加强
        q1 = self._create(stem='知识点聚合1', knowledge_tag='细胞呼吸')
        self._create(stem='知识点聚合2', knowledge_tag='细胞呼吸')
        # 旧题没知识点 → 未分类组（knowledge_tag=null），不冒充已分类
        q_old = self._create(stem='没知识点的旧题')
        self.assertIsNone(q_old['knowledge_tag'])
        self._attempt(q1['id'], 'A')
        self._attempt(q_old['id'], 'A')
        self._attempt(q_old['id'], 'A')
        self._attempt(q_old['id'], 'A')  # 未分类这道练到 1.0

        r = self.client.get('/api/questions/mastery-summary',
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()['data']
        self.assertIn('knowledge_groups', d)
        by_tag = {g['knowledge_tag']: g for g in d['knowledge_groups']}
        g = by_tag['细胞呼吸']
        self.assertEqual(g['total'], 2)
        self.assertEqual(g['practiced'], 1)
        self.assertAlmostEqual(g['mastery'], 0.17)
        self.assertTrue(g['weak'])
        untagged = by_tag[None]
        self.assertGreaterEqual(untagged['total'], 1)
        # 薄弱的知识点排在练满的未分类前面（最弱置顶口径一致）
        order = [x['knowledge_tag'] for x in d['knowledge_groups']]
        self.assertLess(order.index('细胞呼吸'), order.index(None))

        # 点知识点看该点题目：列表按知识点过滤，只回这个点的题
        r = self.client.get('/api/questions',
                            query_string={'knowledge_tag': '细胞呼吸'},
                            headers=self._h())
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 2)
        self.assertTrue(all(i['knowledge_tag'] == '细胞呼吸'
                            for i in items))
        # 未分类过滤：只回没知识点的题
        r = self.client.get('/api/questions',
                            query_string={'untagged': '1'}, headers=self._h())
        items = r.get_json()['data']['items']
        self.assertTrue(items)
        self.assertTrue(all(i['knowledge_tag'] is None for i in items))
        # 去重做：抽题按知识点过滤，只抽这个点的题
        r = self.client.get('/api/questions/draw',
                            query_string={'count': 10,
                                          'knowledge_tag': '细胞呼吸'},
                            headers=self._h())
        drawn = r.get_json()['data']['items']
        self.assertEqual(len(drawn), 2)
        self.assertTrue(all(i['knowledge_tag'] == '细胞呼吸'
                            for i in drawn))

    def test_manual_edit_and_clear_knowledge_tag(self):
        q = self._create(stem='手动改知识点', knowledge_tag='  旧知识点  ')
        # 入库时去首尾空白
        self.assertEqual(q['knowledge_tag'], '旧知识点')
        r = self.client.put('/api/questions/%d' % q['id'],
                            json={'knowledge_tag': '新知识点'},
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['data']['knowledge_tag'], '新知识点')
        # 清空 → 回到未分类（null），空字符串也算清空
        r = self.client.put('/api/questions/%d' % q['id'],
                            json={'knowledge_tag': '  '}, headers=self._h())
        self.assertIsNone(r.get_json()['data']['knowledge_tag'])
        # 太长不收，人话报错
        r = self.client.post('/api/questions', json={
            'stem': 'x', 'qtype': 'single', 'options': OPTS, 'answer': 'A',
            'knowledge_tag': '长' * 51}, headers=self._h())
        self.assertEqual(r.status_code, 400)
        # 非字符串不收
        r = self.client.put('/api/questions/%d' % q['id'],
                            json={'knowledge_tag': 123}, headers=self._h())
        self.assertEqual(r.status_code, 400)


if __name__ == '__main__':
    unittest.main()
