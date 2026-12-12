# -*- coding: utf-8 -*-
"""知识点标签整组改名/合并：POST /api/questions/tag-rename。

真实路径：掌握度地图上两个近义知识点（如「细胞呼吸」与
「细胞呼吸作用」）散成两组 → 整组改名把一组的题全改过去，
改成已有同名即合并成一组；只动自己的题，别人同名标签不动；
新名 2-12 字，空/过短/超长 400 明说；自己没有旧标签 404；
未登录 401。

跑法（backend 目录）：venv/bin/python -m pytest tests/test_question_tag_rename.py -v
连本地 MariaDB；用完清理自建数据。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

OPTS = [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '线粒体'}]


def _seed_user(tag):
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)", (tag + '-' + suffix, '改名'))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


class QuestionTagRenameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed_user('qtr')
        cls.other_uid, cls.other_tok = _seed_user('qtr2')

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
        body = {'stem': '细胞呼吸的主要场所是？', 'qtype': 'single',
                'options': OPTS, 'answer': 'B', 'explanation': '在线粒体。'}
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

    def _rename(self, old, new, tok=None):
        return self.client.post(
            '/api/questions/tag-rename',
            json={'old_tag': old, 'new_tag': new}, headers=self._h(tok))

    def test_unauthenticated_401(self):
        r = self.client.post('/api/questions/tag-rename',
                             json={'old_tag': '细胞呼吸', 'new_tag': '呼吸作用'})
        self.assertEqual(r.status_code, 401, r.get_data(as_text=True))

    def test_rename_whole_group_only_own_questions(self):
        q1 = self._create(stem='题一', knowledge_tag='细胞呼吸')
        q2 = self._create(stem='题二', knowledge_tag='细胞呼吸')
        q3 = self._create(stem='别的知识点', knowledge_tag='光合作用')
        # 别人同名标签：不动
        q4 = self._create(tok=self.other_tok, stem='别人的题',
                          knowledge_tag='细胞呼吸')
        r = self._rename('细胞呼吸', ' 呼吸作用 ')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['old_tag'], '细胞呼吸')
        self.assertEqual(data['new_tag'], '呼吸作用')
        self.assertEqual(data['updated_count'], 2)
        self.assertFalse(data['merged'])
        self.assertEqual(self._tag_of(q1['id']), '呼吸作用')
        self.assertEqual(self._tag_of(q2['id']), '呼吸作用')
        self.assertEqual(self._tag_of(q3['id']), '光合作用')
        self.assertEqual(self._tag_of(q4['id'], tok=self.other_tok), '细胞呼吸')

    def test_rename_into_existing_tag_merges(self):
        q1 = self._create(stem='近义一组', knowledge_tag='细胞呼吸作用')
        q2 = self._create(stem='近义二组', knowledge_tag='细胞呼吸')
        q3 = self._create(stem='近义二组二', knowledge_tag='细胞呼吸')
        r = self._rename('细胞呼吸作用', '细胞呼吸')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['updated_count'], 1)
        self.assertTrue(data['merged'])
        for q in (q1, q2, q3):
            self.assertEqual(self._tag_of(q['id']), '细胞呼吸')

    def test_new_tag_validation_400(self):
        self._create(stem='题一', knowledge_tag='细胞呼吸')
        for bad in ('', '   ', '呼', '这是一个超过十二个字的整句话标签啊'):
            r = self._rename('细胞呼吸', bad)
            self.assertEqual(r.status_code, 400,
                             (bad, r.get_data(as_text=True)))
            msg = r.get_json()['error']['message']
            self.assertIn('2-12', msg)
        # 校验不过一道不动
        r = self.client.get('/api/questions/mastery-summary',
                            headers=self._h())
        tags = [g['knowledge_tag']
                for g in r.get_json()['data']['knowledge_groups']]
        self.assertIn('细胞呼吸', tags)

    def test_old_tag_not_found_404(self):
        self._create(stem='题一', knowledge_tag='光合作用')
        # 自己没有这个标签（别人有也不算自己的）
        self._create(tok=self.other_tok, stem='别人的题',
                     knowledge_tag='细胞呼吸')
        r = self._rename('细胞呼吸', '呼吸作用')
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        self.assertIn('细胞呼吸', r.get_json()['error']['message'])

    def test_same_name_400(self):
        self._create(stem='题一', knowledge_tag='细胞呼吸')
        r = self._rename('细胞呼吸', '细胞呼吸')
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertIn('一样', r.get_json()['error']['message'])


if __name__ == '__main__':
    unittest.main()
