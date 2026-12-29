# -*- coding: utf-8 -*-
"""评分标准（2026-12-29 追加）：三来源构建 / 两步确认 / 逐点打分。

没确认过的评分标准不许黑箱打分：ai_grade 先回 rubric_required
并生成草稿标准，用户确认（可改每点分值）后再打分，逐点给
得分+依据答卷原句+缺什么。AI 一律 mock。
"""
import io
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


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', '评分')", ('rb-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


class RubricTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM grading_rubrics WHERE owner_id=%s", (cls.uid,))
                cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM questions WHERE owner_id=%s", (cls.uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def _mk_q(self, **over):
        body = {'stem': '简述勾股定理并举例', 'qtype': 'essay', 'options': None,
                'answer': '直角三角形两直角边平方和等于斜边平方，如 3-4-5。',
                'score': 10, 'grading_points': ['定理内容', '举例']}
        body.update(over)
        r = self.client.post('/api/questions', json=body, headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()['data']

    def test_two_step_no_black_box(self):
        q = self._mk_q()
        rubric_fake = json.dumps({'points': [
            {'text': '定理内容', 'score': 6, 'criteria': '说清平方和关系'},
            {'text': '举例', 'score': 4, 'criteria': '给出具体边长例子'}]},
            ensure_ascii=False)
        # 第一步：直接 ai_grade 不给分，先生成草稿标准待确认
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(rubric_fake, '')):
            r = self.client.post('/api/questions/%d/attempts' % q['id'],
                                 json={'given_answer': '两直角边平方和等于斜边平方',
                                       'ai_grade': True}, headers=self._h())
        d = r.get_json()['data']
        self.assertIsNone(d['correct'])
        self.assertIsNone(d['earned_score'])
        self.assertEqual(d['grading']['status'], 'rubric_required')
        draft = d['grading']['rubric']
        self.assertEqual(draft['status'], 'draft')
        self.assertEqual(draft['source'], 'ai')
        self.assertEqual(len(draft['points']), 2)
        attempt_id = d['attempt_id']
        # 改每点分值后确认
        points = [{'text': '定理内容', 'score': 5, 'criteria': '说清平方和关系'},
                  {'text': '举例', 'score': 5, 'criteria': '给出具体边长例子'}]
        r = self.client.put('/api/rubrics/%d' % draft['id'],
                            json={'points': points}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['data']['total_score'], 10)
        r = self.client.post('/api/rubrics/%d/confirm' % draft['id'],
                             json={}, headers=self._h())
        self.assertEqual(r.get_json()['data']['status'], 'confirmed')
        # 第二步：对已交作答打分，逐点得分+依据原句+缺什么
        grade_fake = json.dumps({
            'points': [
                {'text': '定理内容', 'earned_score': 5,
                 'evidence': '两直角边平方和等于斜边平方', 'missing': ''},
                {'text': '举例', 'earned_score': 0,
                 'evidence': '', 'missing': '没有给出具体边长例子'}],
            'comment': '定理答对，缺例子。'}, ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(grade_fake, '')) as m:
            r = self.client.post(
                '/api/questions/attempts/%d/ai-grade' % attempt_id,
                json={}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_json())
        d = r.get_json()['data']
        self.assertEqual(d['earned_score'], 5)
        self.assertEqual(d['full_score'], 10)
        self.assertFalse(d['correct'])  # 50% < 60
        self.assertIn('仅供参考', d['grading']['disclaimer'])
        pts = d['grading']['points']
        self.assertEqual(pts[0]['earned_score'], 5)
        self.assertIn('平方和', pts[0]['evidence'])
        self.assertIn('例子', pts[1]['missing'])
        # 批改 prompt 带确认后的评分标准
        self.assertIn('定理内容', m.call_args[0][1])
        # 标准已绑定题目复用：之后 ai_grade 直接逐点打分
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(grade_fake, '')):
            r = self.client.post('/api/questions/%d/attempts' % q['id'],
                                 json={'given_answer': '两直角边平方和等于斜边平方',
                                       'ai_grade': True}, headers=self._h())
        d = r.get_json()['data']
        self.assertEqual(d['grading']['status'], 'graded')
        self.assertEqual(d['earned_score'], 5)
        # 查题目标准
        r = self.client.get('/api/questions/%d/rubric' % q['id'],
                            headers=self._h())
        self.assertEqual(r.get_json()['data']['confirmed']['id'], draft['id'])

    def test_rubric_sources_upload_paste_manual(self):
        q = self._mk_q(stem='论述题二')
        # 粘贴文本识别成标准（规则解析带分值行）
        r = self.client.post('/api/questions/%d/rubric/upload' % q['id'],
                             json={'text': '评分标准：\n1. 论点明确（4分）\n'
                                           '2. 论据充分（4分）\n3. 结构完整（2分）'},
                             headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_json())
        d = r.get_json()['data']
        self.assertEqual(d['source'], 'paste')
        self.assertEqual(d['status'], 'draft')
        self.assertEqual([p['score'] for p in d['points']], [4, 4, 2])
        # 上传 Word 文件
        import docx
        doc = docx.Document()
        doc.add_paragraph('要点一：概念准确（5分）')
        doc.add_paragraph('要点二：分析深入（5分）')
        buf = io.BytesIO()
        doc.save(buf)
        r = self.client.post('/api/questions/%d/rubric/upload' % q['id'],
                             data={'file': (io.BytesIO(buf.getvalue()), '标准.docx')},
                             content_type='multipart/form-data', headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(r.get_json()['data']['source'], 'file')
        self.assertEqual(len(r.get_json()['data']['points']), 2)
        # 手动编辑建标准（用户自写，直接确认生效）
        r = self.client.post('/api/questions/%d/rubric' % q['id'],
                             json={'points': [{'text': '概念', 'score': 6},
                                              {'text': '分析', 'score': 4}]},
                             headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_json())
        d = r.get_json()['data']
        self.assertEqual(d['source'], 'manual')
        self.assertEqual(d['status'], 'confirmed')
        self.assertEqual(d['question_id'], q['id'])
        # 分值不合法拦下
        r = self.client.post('/api/questions/%d/rubric' % q['id'],
                             json={'points': [{'text': 'x', 'score': 0}]},
                             headers=self._h())
        self.assertEqual(r.status_code, 400)

    def test_rubric_generate_endpoint_and_paper_binding(self):
        q = self._mk_q(stem='计算题三', qtype='calculation', score=8)
        fake = json.dumps({'points': [
            {'text': '列式', 'score': 3}, {'text': '计算过程', 'score': 3},
            {'text': '结果', 'score': 2}]}, ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(fake, '')) as m:
            r = self.client.post('/api/questions/%d/rubric/generate' % q['id'],
                                 json={}, headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_json())
        d = r.get_json()['data']
        self.assertEqual(d['status'], 'draft')
        self.assertEqual(d['total_score'], 8)
        # 生成 prompt 带题目+参考答案
        self.assertIn('计算题三', m.call_args[0][1])


if __name__ == '__main__':
    unittest.main()
