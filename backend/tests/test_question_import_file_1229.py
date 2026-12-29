# -*- coding: utf-8 -*-
"""导入题库文件解析（2026-12-29 追加）：Word/PDF/Excel/文本 → 结构化草稿。

POST /api/questions/import-file（multipart file），逐题确认后走现有
POST /api/questions 入库。识别不准标低置信，不整包失败。
官方真题库只预留入口标记，不内置内容。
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

TXT_BANK = """一、单选题
1. 光合作用的主要场所是（ ）
A. 叶绿体
B. 线粒体
C. 细胞核
D. 核糖体
答案：A
解析：光合作用在叶绿体中进行。

2. 呼吸作用的主要场所是？
A. 叶绿体 B. 线粒体 C. 细胞核 D. 核糖体
【答案】B
【解析】呼吸作用主要在线粒体。

二、填空题
3. 光合作用释放的气体是____。
答案：氧气

4. 这道题选项残缺
A. 只有一个选项
"""


class QuestionImportFileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username, password_hash, nickname) "
                            "VALUES (%s, 'x', '导入题')", ('qi-' + suffix,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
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
                cur.execute("DELETE FROM questions WHERE owner_id=%s", (cls.uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _upload(self, raw, filename, tok=None):
        return self.client.post(
            '/api/questions/import-file',
            data={'file': (io.BytesIO(raw), filename)},
            content_type='multipart/form-data',
            headers={'Authorization': 'Bearer ' + (tok or self.tok)})

    def test_txt_bank_parse_and_confirm_insert(self):
        r = self._upload(TXT_BANK.encode('utf-8'), '生物题库.txt')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        items = data['items']
        self.assertEqual(len(items), 4, items)
        q1 = items[0]
        self.assertEqual(q1['qtype'], 'single')
        self.assertEqual(q1['answer'], 'A')
        self.assertEqual([o['key'] for o in q1['options']],
                         ['A', 'B', 'C', 'D'])
        self.assertIn('叶绿体', q1['explanation'])
        self.assertEqual(q1['confidence'], 'high')
        self.assertFalse(q1['needs_review'])
        self.assertEqual(items[1]['answer'], 'B')  # inline options
        self.assertEqual(items[2]['qtype'], 'blank')
        self.assertEqual(items[2]['answer'], '氧气')
        # 残缺题不整包失败：标低置信 + 问题说明，原文留底
        q4 = items[3]
        self.assertEqual(q4['confidence'], 'low')
        self.assertTrue(q4['needs_review'])
        self.assertTrue(q4['issues'])
        self.assertIn('选项残缺', q4['raw_text'])
        self.assertEqual(data['origin'], 'user_upload')
        self.assertFalse(data['official_bank']['available'])
        # 确认后走现有入库口径
        body = {k: q1[k] for k in ('stem', 'qtype', 'options', 'answer',
                                   'explanation', 'difficulty')}
        r = self.client.post('/api/questions', json=body,
                             headers={'Authorization': 'Bearer ' + self.tok})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))

    def test_xlsx_table_bank(self):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['题干', '选项A', '选项B', '选项C', '选项D', '答案', '解析', '题型'])
        ws.append(['水的化学式是？', 'H2O', 'CO2', 'O2', 'NaCl', 'A',
                   '水由氢氧组成。', '单选'])
        ws.append(['下列属于哺乳动物的是？', '鲸', '鲨鱼', '蝙蝠', '企鹅',
                   'AC', '鲸和蝙蝠是哺乳动物。', '多选'])
        buf = io.BytesIO()
        wb.save(buf)
        r = self._upload(buf.getvalue(), '化学题库.xlsx')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 2, items)
        self.assertEqual(items[0]['answer'], 'A')
        self.assertEqual(items[0]['options'][0]['text'], 'H2O')
        self.assertEqual(items[1]['qtype'], 'multiple')
        self.assertEqual(items[1]['answer'], ['A', 'C'])

    def test_docx_bank(self):
        import docx
        d = docx.Document()
        d.add_paragraph('1. 地球绕太阳一周大约需要多久？')
        d.add_paragraph('A. 一天')
        d.add_paragraph('B. 一个月')
        d.add_paragraph('C. 一年')
        d.add_paragraph('D. 十年')
        d.add_paragraph('答案：C')
        buf = io.BytesIO()
        d.save(buf)
        r = self._upload(buf.getvalue(), '地理题库.docx')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 1, items)
        self.assertEqual(items[0]['answer'], 'C')

    def test_pdf_bank(self):
        import pymupdf
        doc = pymupdf.open()
        page = doc.new_page()
        page.insert_text((72, 72),
                         "1. What is 1+1?\nA. 1\nB. 2\nC. 3\nD. 4\n"
                         "Answer: B")
        raw = doc.tobytes()
        doc.close()
        # 英文 Answer: 不是中文「答案：」，规则认不出时走 AI 兜底也算通；
        # 这里 mock AI 返回结构化结果，验 PDF 抽取链把文字送到了识别层
        ai_items = [{'stem': 'What is 1+1?', 'qtype': 'single',
                     'options': [{'key': 'A', 'text': '1'},
                                 {'key': 'B', 'text': '2'}],
                     'answer': 'B', 'explanation': None}]
        seen = {}

        def fake(system, user_msg, **kw):
            seen['user'] = user_msg
            return json.dumps(ai_items, ensure_ascii=False), ''
        with mock.patch.object(ai_routes, '_call_deepseek_text', fake):
            r = self._upload(raw, 'bank.pdf')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 1, items)
        # PDF 抽取链把文字送到了识别层：题干/选项认出来了；
        # 英文 Answer: 规则没认到答案就标低置信，不整包失败
        self.assertIn('What is 1+1', items[0]['stem'])
        self.assertEqual(len(items[0]['options']), 4)
        self.assertEqual(items[0]['answer'], 'B')

    def test_unrecognized_text_ai_fallback_low_confidence(self):
        ai_items = [{'stem': 'AI 识别出的题？', 'qtype': 'single',
                     'options': [{'key': 'A', 'text': '甲'},
                                 {'key': 'B', 'text': '乙'}],
                     'answer': 'A', 'explanation': '解析。'}]
        with mock.patch.object(
                ai_routes, '_call_deepseek_text',
                return_value=(json.dumps(ai_items, ensure_ascii=False), '')):
            r = self._upload('一段没有题号的散文，讲的是光合作用。'.encode(),
                             '散文.txt')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['data']['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['confidence'], 'low')
        self.assertTrue(items[0]['needs_review'])

    def test_no_questions_not_whole_package_failure(self):
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=('', 'AI 服务未配置')):
            r = self._upload('完全没有题目的文字。'.encode(), '空.txt')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['items'], [])
        self.assertTrue(data['warnings'])

    def test_bad_type_and_auth(self):
        r = self._upload(b'x', '题库.exe')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/questions/import-file',
                             data={'file': (io.BytesIO(b'x'), 'a.txt')},
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 401)

    def test_official_bank_reserved_only(self):
        r = self.client.get('/api/questions/official-bank',
                            headers={'Authorization': 'Bearer ' + self.tok})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertFalse(data['available'])
        self.assertEqual(data['items'], [])


if __name__ == '__main__':
    unittest.main()
