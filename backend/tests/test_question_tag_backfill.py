# -*- coding: utf-8 -*-
"""旧题 AI 补知识点标签：POST /api/questions/tag-backfill。

真实路径：自己没标知识点的旧题 → 明确点补标 → AI 给 2-12 字标签
落库、掌握度地图未分类减少；已标（含手动改的）永不覆盖；别人
的题不动；单批上限 20 明说、剩下的如实报 remaining；AI 失败 /
给不出有效标签如实不编（不落假标签）；未登录 401。

跑法（backend 目录）：venv/bin/python -m pytest tests/test_question_tag_backfill.py -v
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


def _seed_user(tag):
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)", (tag + '-' + suffix, '补标'))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


class QuestionTagBackfillTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed_user('qtb')
        cls.other_uid, cls.other_tok = _seed_user('qtb2')

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (cls.uid, cls.other_uid):
                    cur.execute(
                        "DELETE FROM question_attempts WHERE user_id=%s",
                        (uid,))
                    cur.execute(
                        "DELETE FROM question_mastery WHERE user_id=%s",
                        (uid,))
                    cur.execute("DELETE FROM questions WHERE owner_id=%s",
                                (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def setUp(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM questions WHERE owner_id IN (%s,%s)",
                            (self.uid, self.other_uid))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok=None):
        return {'Authorization': 'Bearer ' + (tok or self.tok)}

    def _create(self, tok=None, **over):
        body = {'stem': '光合作用的场所是？', 'qtype': 'single',
                'options': OPTS, 'answer': 'A', 'explanation': '在叶绿体。'}
        body.update(over)
        r = self.client.post('/api/questions', json=body,
                             headers=self._h(tok))
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()['data']

    def _tag_of(self, qid, tok=None):
        r = self.client.get('/api/questions/%d' % qid,
                            headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['data']['knowledge_tag']

    def _backfill(self, ai_return, tok=None):
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=ai_return) as m:
            r = self.client.post('/api/questions/tag-backfill', json={},
                                 headers=self._h(tok))
        return r, m

    def test_unauthenticated_401(self):
        r = self.client.post('/api/questions/tag-backfill', json={})
        self.assertEqual(r.status_code, 401, r.get_data(as_text=True))

    def test_fills_only_untagged_own_questions(self):
        q1 = self._create(stem='光合作用的场所是？')
        q2 = self._create(stem='细胞呼吸的主要场所是？')
        # 已手动标的：永不覆盖
        q3 = self._create(stem='手动标过的题', knowledge_tag='我自己标的')
        # 别人的没标题：不动
        q4 = self._create(tok=self.other_tok, stem='别人的旧题')
        payload = json.dumps([
            {'id': q1['id'], 'knowledge_tag': '光合作用场所'},
            {'id': q2['id'], 'knowledge_tag': '细胞呼吸'},
            # AI 就算回了已标/别人的 id 也不采信
            {'id': q3['id'], 'knowledge_tag': '想覆盖手动的'},
            {'id': q4['id'], 'knowledge_tag': '想动别人的'},
        ], ensure_ascii=False)
        r, m = self._backfill((payload, ''))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['scanned'], 2)
        self.assertEqual(data['tagged'], 2)
        self.assertEqual(data['skipped'], 0)
        self.assertEqual(data['remaining_untagged'], 0)
        self.assertEqual(data['limit'], 20)
        self.assertEqual(self._tag_of(q1['id']), '光合作用场所')
        self.assertEqual(self._tag_of(q2['id']), '细胞呼吸')
        self.assertEqual(self._tag_of(q3['id']), '我自己标的')
        self.assertIsNone(self._tag_of(q4['id'], tok=self.other_tok))
        # 送 AI 的只有自己没标的两道，不带已标/别人的题干
        sent = m.call_args[0][1]
        self.assertIn('光合作用的场所', sent)
        self.assertNotIn('手动标过的题', sent)
        self.assertNotIn('别人的旧题', sent)

    def test_invalid_tags_not_invented(self):
        q1 = self._create(stem='判不准的题一')
        q2 = self._create(stem='判不准的题二')
        q3 = self._create(stem='判得准的题')
        payload = json.dumps([
            {'id': q1['id'], 'knowledge_tag': '这是一个超过十二个字的整句话标签啊'},
            {'id': q2['id'], 'knowledge_tag': None},
            {'id': q3['id'], 'knowledge_tag': '  极限 定义 '},
            {'id': 999999999, 'knowledge_tag': '不存在的题'},
        ], ensure_ascii=False)
        r, _ = self._backfill((payload, ''))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['tagged'], 1)
        self.assertEqual(data['skipped'], 2)
        self.assertEqual(data['remaining_untagged'], 2)
        self.assertIsNone(self._tag_of(q1['id']))
        self.assertIsNone(self._tag_of(q2['id']))
        self.assertEqual(self._tag_of(q3['id']), '极限 定义')

    def test_ai_failure_changes_nothing(self):
        q1 = self._create(stem='AI 挂了时别乱标')
        r, _ = self._backfill(('', 'AI 服务未配置'))
        self.assertEqual(r.status_code, 502, r.get_data(as_text=True))
        self.assertIsNone(self._tag_of(q1['id']))

    def test_no_untagged_no_ai_call(self):
        self._create(stem='都标好了', knowledge_tag='已有标签')
        r, m = self._backfill(('[]', ''))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['scanned'], 0)
        self.assertEqual(data['tagged'], 0)
        self.assertEqual(data['remaining_untagged'], 0)
        m.assert_not_called()

    def test_batch_limit_20_and_remaining_reported(self):
        ids = [self._create(stem='旧题%d' % i)['id'] for i in range(23)]
        # AI 只看得到本批 20 道；回全部 23 个 id 也只落本批的
        payload = json.dumps(
            [{'id': i, 'knowledge_tag': '知识点甲'} for i in ids],
            ensure_ascii=False)
        r, m = self._backfill((payload, ''))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['scanned'], 20)
        self.assertEqual(data['tagged'], 20)
        self.assertEqual(data['remaining_untagged'], 3)
        sent = m.call_args[0][1]
        self.assertNotIn('旧题22', sent)


if __name__ == '__main__':
    unittest.main()
