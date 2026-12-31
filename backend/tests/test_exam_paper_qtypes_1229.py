# -*- coding: utf-8 -*-
"""build89 题库三件（2026-12-29）：试卷文件导入整卷 / 题型扩展 / 题目纠错。

跑法（backend 目录，主仓 venv）：
    DB_HOST=127.0.0.1 ~/workspace/zhiyu-work/zhiyu/backend/venv/bin/python \
        -m pytest tests/test_exam_paper_qtypes_1229.py -v
连本地 MariaDB；AI 调用一律 mock；试卷 docx/pptx 测试内现造，
扫描 PDF 走 OCR 文本 mock extract（真 OCR 另行手工验）。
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
from routes import ai_routes, exam_paper_routes  # noqa: E402

PAPER_LINES = [
    '2026年春季学期数学期中试卷',
    '考试时间：90分钟 满分：100分',
    '一、单项选择题（每小题2分，共4分）',
    '1. 下列哪个数是质数？',
    'A. 4 B. 6 C. 7 D. 9',
    '2. 函数 f(x)=x^2 的导数是？',
    'A. x',
    'B. 2x',
    'C. x^2',
    'D. 2',
    '二、判断题（每小题1分）',
    '3. 0 是自然数。（ ）',
    '三、简答题（每小题5分）',
    '4. 简述勾股定理的内容。',
    '四、材料分析题（10分）',
    '材料一：某市 2025 年新能源汽车保有量同比增长 40%，充电桩数量增长 15%。',
    '5. 结合材料，分析充电基础设施面临的问题。',
    '参考答案',
    '1. C 2. B 3. 对',
    '4. 直角三角形两直角边的平方和等于斜边的平方。',
    '解析：由勾股定理 a^2+b^2=c^2。',
    '5. 充电桩增速低于车辆增速，车桩比失衡。',
]


def _seed_users():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for name in ('a', 'b'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', %s)", ('ep-' + name + '-' + suffix, '试卷' + name))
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
                cur.execute("DELETE FROM exam_paper_items WHERE paper_id IN "
                            "(SELECT id FROM exam_papers WHERE owner_id=%s)", (uid,))
                cur.execute("DELETE FROM exam_papers WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM exam_sessions WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


def _make_docx(lines):
    import docx
    doc = docx.Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


class ExamPaperQtypesTest(unittest.TestCase):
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

    def _create_q(self, tok, **over):
        body = {'stem': '题干', 'qtype': 'single',
                'options': [{'key': 'A', 'text': '甲'}, {'key': 'B', 'text': '乙'}],
                'answer': 'A'}
        body.update(over)
        r = self.client.post('/api/questions', json=body, headers=self._h(tok))
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()['data']

    # ── 1. 题型扩展：枚举全支持建题 ──
    def test_all_qtypes_create(self):
        cases = [
            ('judge', {'options': None, 'answer': True}),
            ('essay', {'options': None, 'answer': '参考', 'grading_points': ['要点一']}),
            ('discussion', {'options': None, 'answer': '参考', 'grading_points': ['论点']}),
            ('calculation', {'options': None, 'answer': '42', 'grading_points': ['列式', '结果']}),
            ('proof', {'options': None, 'answer': '证明过程', 'grading_points': ['关键步']}),
            ('material', {'options': None, 'answer': '参考', 'material': '材料文本',
                          'grading_points': ['结合材料']}),
            ('translation', {'options': None, 'answer': '译文', 'grading_points': ['准确']}),
            ('outline', {'options': None, 'answer': '提纲参考', 'grading_points': ['结构']}),
        ]
        for qtype, over in cases:
            q = self._create_q(self.tok_a, qtype=qtype, stem=qtype + '题', **over)
            self.assertEqual(q['qtype'], qtype)
            self.assertEqual(q['grading_points'], over.get('grading_points'))
        # material 没材料 400；judge answer 非布尔 400；假题型 400
        r = self.client.post('/api/questions', headers=self._h(self.tok_a), json={
            'stem': 'x', 'qtype': 'material', 'options': None, 'answer': 'y'})
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/questions', headers=self._h(self.tok_a), json={
            'stem': 'x', 'qtype': 'judge', 'options': None, 'answer': 'A'})
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/questions', headers=self._h(self.tok_a), json={
            'stem': 'x', 'qtype': 'listening', 'options': None, 'answer': 'y'})
        self.assertEqual(r.status_code, 400)
        # 题型清单接口
        r = self.client.get('/api/questions/qtypes', headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        types = {t['qtype']: t for t in r.get_json()['data']['items']}
        for t in ('single', 'multiple', 'blank', 'judge', 'essay', 'discussion',
                  'calculation', 'proof', 'material', 'translation', 'outline'):
            self.assertIn(t, types)
        self.assertTrue(types['discussion']['subjective'])
        self.assertFalse(types['judge']['subjective'])

    def test_judge_grading(self):
        q = self._create_q(self.tok_a, qtype='judge', stem='地球是圆的',
                           options=None, answer=True)
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': '对'}, headers=self._h(self.tok_a))
        self.assertTrue(r.get_json()['data']['correct'])
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': False}, headers=self._h(self.tok_a))
        self.assertFalse(r.get_json()['data']['correct'])

    def test_subjective_ai_grade_sync(self):
        q = self._create_q(self.tok_a, qtype='calculation', stem='算 6*7',
                           options=None, answer='42', score=10,
                           grading_points=['列式 6*7', '结果 42'])
        # 两步打分：先确认评分标准（手动建直接生效），再逐点打分
        r = self.client.post('/api/questions/%d/rubric' % q['id'],
                             json={'points': [{'text': '列式 6*7', 'score': 5},
                                              {'text': '结果 42', 'score': 5}]},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 201, r.get_json())
        fake = json.dumps({'points': [
            {'text': '列式 6*7', 'earned_score': 5,
             'evidence': '6*7=42', 'missing': ''},
            {'text': '结果 42', 'earned_score': 3,
             'evidence': '42', 'missing': '没写单位/步骤略简'}],
            'comment': '列式对，结果对，步骤略简。'}, ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(fake, '')) as m:
            r = self.client.post('/api/questions/%d/attempts' % q['id'],
                                 json={'given_answer': '6*7=42', 'ai_grade': True},
                                 headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertTrue(d['correct'])
        self.assertEqual(d['earned_score'], 8)
        self.assertEqual(d['full_score'], 10)
        self.assertEqual(d['ai_score'], 80)
        self.assertIn('仅供参考', d['grading']['disclaimer'])
        # prompt 里带了要点
        self.assertIn('列式 6*7', m.call_args[0][1])
        # 不带 ai_grade 的主观题仍只记录
        r = self.client.post('/api/questions/%d/attempts' % q['id'],
                             json={'given_answer': '42'}, headers=self._h(self.tok_a))
        self.assertIsNone(r.get_json()['data']['correct'])
        # AI 失败不假装判分
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=('', 'AI 服务未配置')):
            r = self.client.post('/api/questions/%d/attempts' % q['id'],
                                 json={'given_answer': '42', 'ai_grade': True},
                                 headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertIsNone(d['correct'])
        self.assertEqual(d['grading']['status'], 'ai_unavailable')

    def test_generate_subjective_and_ai_note_basis(self):
        fake = json.dumps([{
            'stem': '论述光合作用的意义', 'qtype': 'discussion', 'options': None,
            'answer': '参考答案', 'explanation': '从能量转化角度讲。',
            'difficulty': 3, 'source_quote': '光合作用把光能转为化学能',
            'knowledge_tag': '光合作用', 'grading_points': ['能量转化', '氧气来源'],
        }], ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(fake, '')):
            r = self.client.post('/api/questions/generate', headers=self._h(self.tok_a),
                                 json={'topic': '光合作用', 'count': 1,
                                       'qtypes': ['discussion']})
        self.assertEqual(r.status_code, 200, r.get_json())
        item = r.get_json()['data']['items'][0]
        self.assertEqual(item['qtype'], 'discussion')
        self.assertEqual(item['grading_points'], ['能量转化', '氧气来源'])
        # AI 生成笔记作来源：依据标注来源类型（quote 须真在该笔记里，
        # 入库核验后才展示，见 test_web_learn_legacy2_1231）
        rn = self.client.post('/api/docs', headers=self._h(self.tok_a), json={
            'type': '笔记', 'title': 'AI 笔记', 'content': '某句原文在这里。',
            'visibility': 'private'})
        self.assertEqual(rn.status_code, 200, rn.get_data(as_text=True))
        q = self._create_q(self.tok_a, source_type='note',
                           source_id=rn.get_json()['id'],
                           source_kind='ai_note', source_quote='某句原文')
        self.assertEqual(q['source_kind'], 'ai_note')
        self.assertIn('AI 生成', q['basis']['label'])
        self.assertEqual(q['basis']['source_quote'], '某句原文')

    # ── 2. 试卷导入 docx → 结构 → 草稿确认 → 整卷作答 ──
    def test_paper_import_docx_confirm_attempt(self):
        raw = _make_docx(PAPER_LINES)
        r = self.client.post('/api/exam-papers/import', headers=self._h(self.tok_a),
                             data={'file': (io.BytesIO(raw), '数学期中试卷.docx')},
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 201, r.get_json())
        paper = r.get_json()['data']
        self.assertEqual(paper['status'], 'draft')
        self.assertEqual(paper['duration_min'], 90)
        items = paper['items']
        self.assertEqual(len(items), 5, items)
        by_no = {it['item_no']: it for it in items}
        self.assertEqual(by_no[1]['draft']['qtype'], 'single')
        self.assertEqual(by_no[1]['draft']['answer'], 'C')
        self.assertEqual(len(by_no[1]['draft']['options']), 4)
        self.assertIn('单项选择', by_no[1]['section_title'])
        self.assertEqual(by_no[2]['draft']['answer'], 'B')
        self.assertEqual(by_no[3]['draft']['qtype'], 'judge')
        self.assertEqual(by_no[3]['draft']['answer'], True)
        self.assertEqual(by_no[4]['draft']['qtype'], 'essay')
        self.assertIn('直角三角形', by_no[4]['draft']['answer'])
        self.assertIn('a^2+b^2', by_no[4]['draft']['explanation'])
        self.assertEqual(by_no[5]['draft']['qtype'], 'material')
        self.assertIn('新能源汽车', by_no[5]['draft']['material'])
        # 答案区不混进题干
        self.assertNotIn('参考答案', by_no[5]['draft']['stem'])
        pid = paper['id']
        # 逐题修正草稿（改第1题分值）后整卷确认
        r = self.client.put('/api/exam-papers/%d/items/%d' % (pid, by_no[1]['id']),
                            json={'score': 3}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.post('/api/exam-papers/%d/confirm' % pid,
                             json={}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_json())
        d = r.get_json()['data']
        self.assertEqual(d['status'], 'confirmed')
        self.assertTrue(all(it['question_id'] for it in d['items']))
        # 作答模式不下发答案
        r = self.client.get('/api/exam-papers/%d?mode=answer' % pid,
                            headers=self._h(self.tok_a))
        for it in r.get_json()['data']['items']:
            self.assertIsNone(it['question']['answer'])
        # 他人看不到
        r = self.client.get('/api/exam-papers/%d' % pid, headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)
        # 开考计时
        r = self.client.post('/api/exam-papers/%d/start' % pid,
                             json={}, headers=self._h(self.tok_a))
        self.assertEqual(r.get_json()['data']['duration_min'], 90)
        self.assertIsNotNone(r.get_json()['data']['deadline'])
        # 整卷交卷：第1题答错（进错题本）、简答 AI 批改
        # 简答题先确认评分标准再整卷打分（两步口径）
        essay_qid = [it for it in d['items']
                     if it['item_no'] == 4][0]['question_id']
        r = self.client.post('/api/questions/%d/rubric' % essay_qid,
                             json={'points': [{'text': '定理内容', 'score': 5}]},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 201, r.get_json())
        fake = json.dumps({'points': [
            {'text': '定理内容', 'earned_score': 4,
             'evidence': '两直角边平方和等于斜边平方', 'missing': '表述略简'}],
            'comment': '要点齐。'}, ensure_ascii=False)
        answers = [
            {'item_id': by_no[1]['id'], 'given_answer': 'A'},
            {'item_id': by_no[2]['id'], 'given_answer': 'B'},
            {'item_id': by_no[3]['id'], 'given_answer': True},
            {'item_id': by_no[4]['id'], 'given_answer': '两直角边平方和等于斜边平方'},
        ]
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(fake, '')):
            r = self.client.post('/api/exam-papers/%d/attempts' % pid,
                                 json={'duration_sec': 1800, 'answers': answers},
                                 headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 201, r.get_json())
        d = r.get_json()['data']
        self.assertIn('仅供参考', d['grading_disclaimer'])
        results = {x['item_no']: x for x in d['items']}
        self.assertFalse(results[1]['correct'])
        self.assertEqual(results[1]['earned_score'], 0)
        self.assertTrue(results[2]['correct'])
        self.assertEqual(results[4]['earned_score'], 4)
        self.assertIsNone(results[5]['correct'])  # 没答
        self.assertGreater(d['total_score'], 0)
        self.assertEqual(d['duration_sec'], 1800)
        # 错题进错题本
        r = self.client.get('/api/questions/wrong-book?limit=100',
                            headers=self._h(self.tok_a))
        wrong_ids = {it['id'] for it in r.get_json()['data']['items']}
        q1 = [it for it in d['items'] if it['item_no'] == 1][0]['question_id']
        self.assertIn(q1, wrong_ids)
        # 我的试卷列表
        r = self.client.get('/api/exam-papers', headers=self._h(self.tok_a))
        self.assertTrue(any(p['id'] == pid for p in r.get_json()['data']['items']))

    def test_paper_import_scanned_pdf_ocr_text(self):
        # 扫描件：extract 走 OCR 管线（此处 mock 其文本结果验结构识别接线）
        ocr_text = '\n'.join(PAPER_LINES)
        with mock.patch.object(exam_paper_routes, 'extract_file_bytes',
                               return_value=(ocr_text, '')):
            r = self.client.post('/api/exam-papers/import', headers=self._h(self.tok_a),
                                 data={'file': (io.BytesIO(b'%PDF-fake'), '扫描试卷.pdf')},
                                 content_type='multipart/form-data')
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(len(r.get_json()['data']['items']), 5)
        # 识别不出题时明说，不建空卷
        with mock.patch.object(exam_paper_routes, 'extract_file_bytes',
                               return_value=('随便一段没有题目的文字', '')):
            with mock.patch.object(ai_routes, '_call_deepseek_text',
                                   return_value=('[]', '')):
                r = self.client.post('/api/exam-papers/import',
                                     headers=self._h(self.tok_a),
                                     data={'file': (io.BytesIO(b'%PDF-fake'), 'x.pdf')},
                                     content_type='multipart/form-data')
        self.assertEqual(r.status_code, 422)

    def test_paper_import_pptx(self):
        from pptx import Presentation
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        tx = slide.shapes.add_textbox(0, 0, 9000000, 6000000).text_frame
        tx.text = '\n'.join(PAPER_LINES)
        buf = io.BytesIO()
        prs.save(buf)
        r = self.client.post('/api/exam-papers/import', headers=self._h(self.tok_a),
                             data={'file': (io.BytesIO(buf.getvalue()), '试卷.pptx')},
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertGreaterEqual(len(r.get_json()['data']['items']), 4)

    # ── 3. 纠错：问 AI / 修正存回 / 解析重生成 / 标记不再推送 ──
    def test_ask_correct_flag_regenerate(self):
        q = self._create_q(self.tok_a, stem='1+1=?', answer='A',
                           explanation='旧解析')
        # 追问
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=('因为计数从 1 开始。', '')) as m:
            r = self.client.post('/api/questions/%d/ask' % q['id'],
                                 json={'mode': 'followup', 'message': '为什么？'},
                                 headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertIn('计数', r.get_json()['data']['reply'])
        self.assertIn('1+1', m.call_args[0][1])
        # 指出错误 → AI 给修正建议（不自动存）
        fake = json.dumps({'changed': True, 'reason': '选项缺正确答案 2',
                           'stem': '1+1=?',
                           'options': [{'key': 'A', 'text': '2'},
                                       {'key': 'B', 'text': '3'}],
                           'answer': 'A', 'explanation': '1+1=2'}, ensure_ascii=False)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=(fake, '')):
            r = self.client.post('/api/questions/%d/ask' % q['id'],
                                 json={'mode': 'correct', 'message': '选项里没有 2'},
                                 headers=self._h(self.tok_a))
        d = r.get_json()['data']
        self.assertTrue(d['proposal']['changed'])
        self.assertEqual(d['proposal']['options'][0]['text'], '2')
        # 确认修正存回，标注已修正
        r = self.client.post('/api/questions/%d/apply-correction' % q['id'],
                             json={'options': d['proposal']['options'],
                                   'answer': 'A', 'explanation': '1+1=2',
                                   'note': '补上正确答案选项'},
                             headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_json())
        d2 = r.get_json()['data']
        self.assertIsNotNone(d2['corrected_at'])
        self.assertEqual(d2['correction_note'], '补上正确答案选项')
        # 解析重新生成
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=('新解析：1 加 1 等于 2。', '')):
            r = self.client.post(
                '/api/questions/%d/explanation/regenerate' % q['id'],
                json={}, headers=self._h(self.tok_a))
        self.assertIn('新解析', r.get_json()['data']['explanation'])
        # 题目有问题 → 标记后抽题不再推送
        r = self.client.post('/api/questions/%d/flag' % q['id'],
                             json={'reason': '题干有歧义'}, headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()['data']['flagged'])
        r = self.client.get('/api/questions/draw?count=50', headers=self._h(self.tok_a))
        self.assertNotIn(q['id'], {it['id'] for it in r.get_json()['data']['items']})
        # 取消标记后恢复
        r = self.client.delete('/api/questions/%d/flag' % q['id'],
                               headers=self._h(self.tok_a))
        self.assertFalse(r.get_json()['data']['flagged'])
        # 他人不能问/标记
        r = self.client.post('/api/questions/%d/flag' % q['id'],
                             json={'reason': 'x'}, headers=self._h(self.tok_b))
        self.assertEqual(r.status_code, 404)


if __name__ == '__main__':
    unittest.main()
