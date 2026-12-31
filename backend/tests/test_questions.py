# -*- coding: utf-8 -*-
"""题库数据层（2026-12-06）：题目 CRUD / 按来源列题 / 判分 / 掌握度升降 /
到期抽题 / 错题本 / 权限隔离。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_questions.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

OPTS = [{'key': 'A', 'text': '甲', 'image': None},
        {'key': 'B', 'text': '乙', 'image': 'https://x/b.png'},
        {'key': 'C', 'text': '丙', 'image': None}]


def _seed_users():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)", ('q-' + name + '-' + suffix, '题库' + name))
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


def _cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class QuestionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.users = _seed_users()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']

    @classmethod
    def tearDownClass(cls):
        _cleanup([cls.uid_a, cls.uid_b])

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _create(self, tok, **over):
        body = {'stem': '1+1=?', 'qtype': 'single', 'options': OPTS,
                'answer': 'B', 'explanation': '略', 'difficulty': 2,
                'source_type': 'note', 'source_id': 424242,
                'source_anchor': 'p3', 'original_image': 'https://x/orig.png'}
        body.update(over)
        r = self.client.post('/api/questions', json=body, headers=self._h(tok))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']

    # ── CRUD + 信封 + 按来源列题 ──────────────────────────────
    def test_crud_and_list_by_source(self):
        q = self._create(self.tok_a)
        self.assertEqual(q['answer'], 'B')
        self.assertEqual(q['options'][1]['image'], 'https://x/b.png')
        self.assertEqual(q['original_image'], 'https://x/orig.png')
        self.assertIsInstance(q['created_at'], int)
        self.assertEqual(q['mastery'], 0.0) if 'mastery' in q else None
        # 详情带掌握度缺省
        r = self.client.get('/api/questions/%d' % q['id'], headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertEqual(d['mastery'], 0.0)
        self.assertIsNone(d['due_at'])
        # 更新
        r = self.client.put('/api/questions/%d' % q['id'],
                            json={'difficulty': 5}, headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['difficulty'], 5)
        # 按来源列题
        r = self.client.get('/api/questions?source_type=note&source_id=424242',
                            headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertEqual(d['total'], 1)
        self.assertEqual(d['items'][0]['id'], q['id'])
        self.assertFalse(d['has_more'])
        # 删除
        r = self.client.delete('/api/questions/%d' % q['id'], headers=self._h(self.tok_a))
        self.assertTrue(r.get_json()['data']['deleted'])
        r = self.client.get('/api/questions/%d' % q['id'], headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 404)

    # ── source_quote 溯源：创建/读取/更新都透传 ─────────────
    def test_source_quote_roundtrip(self):
        # 无来源笔记时用户自填依据原样透传；声称出自某篇笔记的
        # quote 入库要核验真在原文（见 test_web_learn_legacy2_1231）
        q = self._create(self.tok_a, source_type=None, source_id=None,
                         source_quote='1+1 的原文依据句。')
        self.assertEqual(q['source_quote'], '1+1 的原文依据句。')
        r = self.client.get('/api/questions/%d' % q['id'],
                            headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['source_quote'],
                         '1+1 的原文依据句。')
        r = self.client.put('/api/questions/%d' % q['id'],
                            json={'source_quote': '改后的依据句。'},
                            headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['source_quote'], '改后的依据句。')

    def test_validation(self):
        r = self.client.post('/api/questions', json={'stem': 'x', 'qtype': 'single'},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error']['code'], 'validation_error')
        r = self.client.post('/api/questions',
                             json={'stem': 'x', 'qtype': 'single', 'options': OPTS,
                                   'answer': 'Z'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

    # ── 判分 ──────────────────────────────────────────────────
    def test_grading_objective_and_essay(self):
        q = self._create(self.tok_a)
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': 'B'}, headers=self._h(self.tok_a))
        self.assertTrue(r.get_json()['data']['correct'])
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': 'A'}, headers=self._h(self.tok_a))
        self.assertFalse(r.get_json()['data']['correct'])
        # 多选：集合相等、顺序无关
        qm = self._create(self.tok_a, qtype='multiple', answer=['A', 'C'])
        r = self.client.post('/api/questions/%d/attempts' % qm['id'],
                             json={'given_answer': ['C', 'A']}, headers=self._h(self.tok_a))
        self.assertTrue(r.get_json()['data']['correct'])
        r = self.client.post('/api/questions/%d/attempts' % qm['id'],
                             json={'given_answer': ['A']}, headers=self._h(self.tok_a))
        self.assertFalse(r.get_json()['data']['correct'])
        # 填空：多答案任一命中、不分大小写
        qb = self._create(self.tok_a, qtype='blank', options=None,
                          stem='打招呼用英文说____', answer=['Hello', 'hi'])
        r = self.client.post('/api/questions/%d/attempts' % qb['id'],
                             json={'given_answer': ' hello '}, headers=self._h(self.tok_a))
        self.assertTrue(r.get_json()['data']['correct'])
        # 主观题：只记录，correct=null，掌握度不动
        qe = self._create(self.tok_a, qtype='essay', options=None,
                          answer='参考答案')
        r = self.client.post('/api/questions/%d/attempts' % qe['id'],
                             json={'given_answer': '我的作答'}, headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertIsNone(d['correct'])
        self.assertEqual(d['mastery'], 0.0)
        self.assertIsNone(d['due_at'])

    # ── 掌握度升降 + 到期排程 ─────────────────────────────────
    def test_mastery_up_down_and_due(self):
        q = self._create(self.tok_a)
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': 'B'}, headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertAlmostEqual(d['mastery'], 0.34)
        due1 = datetime.fromtimestamp(d['due_at'])
        self.assertTrue(timedelta(hours=23) < due1 - datetime.now() < timedelta(days=2))
        # 再对一次 -> 0.68，间隔 3 天
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': 'B'}, headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertAlmostEqual(d['mastery'], 0.68)
        due2 = datetime.fromtimestamp(d['due_at'])
        self.assertTrue(timedelta(days=2) < due2 - datetime.now() < timedelta(days=4))
        # 答错 -> 掉回 0.34，10 分钟后到期
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': 'A'}, headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertAlmostEqual(d['mastery'], 0.34)
        due3 = datetime.fromtimestamp(d['due_at'])
        self.assertTrue(timedelta(minutes=5) < due3 - datetime.now() < timedelta(minutes=15))

    # ── 到期抽题 + 错题本 ─────────────────────────────────────
    def test_draw_priority_and_wrong_book(self):
        q_new = self._create(self.tok_a, stem='新题')
        q_due = self._create(self.tok_a, stem='到期题')
        q_future = self._create(self.tok_a, stem='未到期题')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO question_mastery (user_id, question_id, mastery, due_at, updated_at) "
                    "VALUES (%s, %s, 0.34, NOW() - INTERVAL 1 HOUR, NOW())",
                    (self.uid_a, q_due['id']))
                cur.execute(
                    "INSERT INTO question_mastery (user_id, question_id, mastery, due_at, updated_at) "
                    "VALUES (%s, %s, 0.68, NOW() + INTERVAL 3 DAY, NOW())",
                    (self.uid_a, q_future['id']))
                # 到期题最近一次答错 -> 进错题本
                cur.execute(
                    "INSERT INTO question_attempts (user_id, question_id, given_answer, correct, created_at) "
                    "VALUES (%s, %s, '\"A\"', 0, NOW())", (self.uid_a, q_due['id']))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/questions/draw?count=3', headers=self._h(self.tok_a))
        items = r.get_json()['data']['items']
        self.assertEqual(items[0]['id'], q_due['id'])       # 到期未掌握优先
        self.assertEqual(items[1]['id'], q_new['id'])       # 其次没练过
        self.assertEqual(items[2]['id'], q_future['id'])    # 最后补齐
        r = self.client.get('/api/questions/wrong-book', headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertEqual(d['total'], 1)
        self.assertEqual(d['items'][0]['id'], q_due['id'])

    # ── 闪卡自评（self_rated）：自评为准判分并回写掌握度 ────────
    def test_self_rated_attempt(self):
        # 简答题自评「会了」：旧口径里 correct=null、掌握度不动；
        # 带 self_rated 后判 True、掌握度 +0.34、到期 1 天。
        qe = self._create(self.tok_a, qtype='essay', options=None,
                          answer='参考答案')
        r = self.client.post('/api/questions/%d/attempts' % qe['id'],
                             json={'self_rated': True},
                             headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertTrue(d['correct'])
        self.assertAlmostEqual(d['mastery'], 0.34)
        self.assertIsNotNone(d['due_at'])
        # 简答题自评「还不会」：掌握度掉回 0，10 分钟后到期。
        r = self.client.post('/api/questions/%d/attempts' % qe['id'],
                             json={'self_rated': False},
                             headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertFalse(d['correct'])
        self.assertAlmostEqual(d['mastery'], 0.0)
        # 客观题自评优先于自动判分：given 明明答错，自评会了也算对。
        q = self._create(self.tok_a)
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': 'A', 'self_rated': True},
                             headers=self._h(self.tok_a))
        self.assertTrue(r.get_json()['data']['correct'])
        # self_rated 非布尔值 400；既无 given_answer 又无 self_rated 也 400。
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'self_rated': 'yes'},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

    # ── draw 按来源过滤（第七片）：只抽该来源的题，范围外一题都不出 ──
    def test_draw_source_filter(self):
        q_a1 = self._create(self.tok_a, stem='A组题1',
                            source_type='note', source_id=111)
        q_a2 = self._create(self.tok_a, stem='A组题2',
                            source_type='note', source_id=111)
        q_b1 = self._create(self.tok_a, stem='B组题1',
                            source_type='note', source_id=222)
        # 只抽 A 组：B 组的题一题都不许出现
        r = self.client.get(
            '/api/questions/draw?count=10&source_type=note&source_id=111',
            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        got = {i['id'] for i in r.get_json()['data']['items']}
        self.assertEqual(got, {q_a1['id'], q_a2['id']})
        # 只传 source_id 也过滤（与列表接口同口径）
        r = self.client.get('/api/questions/draw?count=10&source_id=222',
                            headers=self._h(self.tok_a))
        got = [i['id'] for i in r.get_json()['data']['items']]
        self.assertEqual(got, [q_b1['id']])
        # 不传来源还是全量抽（旧调用兼容）
        r = self.client.get('/api/questions/draw?count=50',
                            headers=self._h(self.tok_a))
        got = {i['id'] for i in r.get_json()['data']['items']}
        self.assertTrue({q_a1['id'], q_a2['id'], q_b1['id']} <= got)
        # 非法参数 400
        r = self.client.get('/api/questions/draw?source_type=xyz',
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)
        r = self.client.get('/api/questions/draw?source_id=abc',
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 400)

    # ── 权限隔离 ──────────────────────────────────────────────
    def test_permission_isolation(self):
        q = self._create(self.tok_a)
        for method in ('get', 'put', 'delete'):
            fn = getattr(self.client, method)
            kw = {'json': {'stem': 'x'}} if method == 'put' else {}
            r = fn('/api/questions/%d' % q['id'], headers=self._h(self.tok_b), **kw)
            self.assertEqual(r.status_code, 404, method)
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': 'B'}, headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/questions', headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['data']['total'], 0)
        r = self.client.get('/api/questions/draw', headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['data']['count'], 0)
        r = self.client.get('/api/questions')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()['error']['code'], 'unauthorized')

    # ── 掌握度汇总（掌握度地图页）────────────────────────────────
    def test_mastery_summary_groups(self):
        # A 组（笔记 999001）：两道题，一道答对一次（0.34）、一道没练过
        qa = self._create(self.tok_a, stem='汇总A1',
                          source_type='note', source_id=999001)
        self._create(self.tok_a, stem='汇总A2',
                     source_type='note', source_id=999001)
        r = self.client.post('/api/questions/%d/attempts' % qa['id'],
                             json={'given_answer': 'B'},
                             headers=self._h(self.tok_a))
        self.assertAlmostEqual(r.get_json()['data']['mastery'], 0.34)
        # B 组（未关联来源）：一道题，答对三次到 1.0
        qb = self._create(self.tok_a, stem='汇总B1',
                          source_type=None, source_id=None)
        for _ in range(3):
            self.client.post('/api/questions/%d/attempts' % qb['id'],
                             json={'given_answer': 'B'},
                             headers=self._h(self.tok_a))
        r = self.client.get('/api/questions/mastery-summary',
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()['data']
        by_key = {(g['source_type'], g['source_id']): g for g in d['groups']}
        ga = by_key[('note', 999001)]
        self.assertEqual(ga['total'], 2)
        self.assertEqual(ga['practiced'], 1)
        self.assertAlmostEqual(ga['mastery'], 0.17)
        self.assertTrue(ga['weak'])  # 练过且均值 < 0.5 -> 待加强
        gb = by_key[(None, None)]
        self.assertEqual(gb['total'], 1)
        self.assertEqual(gb['practiced'], 1)
        self.assertAlmostEqual(gb['mastery'], 1.0)
        self.assertFalse(gb['weak'])
        # 最弱的练过组置顶：A 组排在 B 组前面
        keys = [(g['source_type'], g['source_id']) for g in d['groups']]
        self.assertLess(keys.index(('note', 999001)),
                        keys.index((None, None)))
        # 隔离：B 用户看不到 A 用户的组；未登录 401
        r = self.client.get('/api/questions/mastery-summary',
                            headers=self._h(self.tok_b))
        self.assertEqual(r.get_json()['data']['groups'], [])
        r = self.client.get('/api/questions/mastery-summary')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.get_json()['error']['code'], 'unauthorized')


if __name__ == '__main__':
    unittest.main()
