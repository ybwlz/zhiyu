# -*- coding: utf-8 -*-
"""纸/PDF 一键 AI 整理成结构化笔记草稿（AI 流水线第一片）。

契约：POST /api/ai/tasks {kind:'paper_note', resource_id} 只认纸的
作者本人；执行器逐页取文字（文字层优先、OCR 缓存次之、无则现
识别）→ 调模型整理 → 落 note_drafts 草稿箱（原纸不动），任务
result 回 {draft_id, draft_title, source_doc_id}；没字/页太多/AI
失败一律 failed + 机器码明说，不建空草稿。重复建未完任务幂等。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest
tests/test_paper_ai_note.py -v（本地 MariaDB，模型调用打桩）。
"""
import os
import secrets
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_task_routes  # noqa: E402


def _make_pdf(path, pages_text):
    import pymupdf
    d = pymupdf.open()
    for text in pages_text:
        p = d.new_page(width=595, height=842)
        if text:
            p.insert_text((72, 100), text, fontname='china-s', fontsize=20)
    d.save(path)
    d.close()


def _seed():
    suffix = secrets.token_hex(4)
    imp_dir = os.path.join(UPLOAD_FOLDER, 'imports')
    os.makedirs(imp_dir, exist_ok=True)
    files = {}
    for key, texts in (('doc', ['第一页讲极限定义', '第二页讲导数公式']),
                       ('blank', [''])):
        name = secrets.token_hex(8) + '.pdf'
        path = os.path.join(imp_dir, name)
        _make_pdf(path, texts)
        files[key] = (name, path)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', 'AI整理测试主')",
                        ('paper-ai-a-' + suffix,))
            uid = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', 'AI整理测试客')",
                        ('paper-ai-b-' + suffix,))
            uid_b = cur.lastrowid
            toks = {}
            for k, u in (('tok', uid), ('tok_b', uid_b)):
                toks[k] = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                            (toks[k], u))
            ids = {}
            for key, title in (('doc', '高数讲义'), ('blank', '空白扫描')):
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, attachment) VALUES ('笔记', %s, %s, "
                    "%s, '', %s, 'private', %s)",
                    (title, 'paper-ai-%s-%s' % (key, suffix),
                     secrets.token_hex(8), uid, 'imports/' + files[key][0]))
                ids[key] = cur.lastrowid
            # 一篇普通笔记（无原文件）：建任务应被拦 not_paper
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, "
                "user_id, visibility) VALUES ('笔记', '普通笔记', %s, %s, "
                "'正文', %s, 'private')",
                ('paper-ai-note-' + suffix, secrets.token_hex(8), uid))
            ids['note'] = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'uid_b': uid_b, 'files': files, 'ids': ids, **toks}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_tasks WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM note_drafts WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM paper_ocr WHERE doc_id IN (%s, %s)",
                        (seed['ids']['doc'], seed['ids']['blank']))
            cur.execute("DELETE FROM docs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
        conn.commit()
    finally:
        conn.close()
    for _name, path in seed['files'].values():
        try:
            os.remove(path)
        except OSError:
            pass


class PaperAiNoteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        app = Flask(__name__)
        app.register_blueprint(ai_task_routes.bp)
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _h(self, tok='tok'):
        return {'Authorization': 'Bearer ' + self.seed[tok]}

    def _create(self, doc_key='doc', tok='tok'):
        return self.client.post('/api/ai/tasks', headers=self._h(tok),
                                json={'kind': 'paper_note',
                                      'resource_id': self.seed['ids'][doc_key]})

    def _task_row(self, task_id):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM ai_tasks WHERE id=%s",
                            (int(task_id[2:]),))
                return cur.fetchone()
        finally:
            conn.close()

    def _wait_done(self, task_id, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self.client.get('/api/ai/tasks/' + task_id, headers=self._h())
            data = r.get_json()['data']
            if data['status'] in ('done', 'failed'):
                return data
            time.sleep(0.3)
        self.fail('任务超时未完: ' + task_id)

    def test_unauthorized_401(self):
        r = self.client.post('/api/ai/tasks',
                             json={'kind': 'paper_note', 'resource_id': 1})
        self.assertEqual(r.status_code, 401, r.get_data(as_text=True))

    def test_other_user_and_plain_note_rejected(self):
        r = self._create(tok='tok_b')
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        r = self._create(doc_key='note')
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['error']['code'], 'not_paper')

    def test_run_creates_draft_and_keeps_original(self):
        seen = {}
        release = threading.Event()

        def fake_ai(system, user_msg, **kw):
            seen['msg'] = user_msg
            release.wait(20)
            return '## 极限\n\n- 定义要点\n\n## 导数\n\n- 公式要点', ''

        with mock.patch.object(ai_task_routes, '_call_deepseek_text', fake_ai):
            r = self._create()
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            task_id = r.get_json()['data']['task_id']
            # 未完重复建：同一任务，不重复跑
            r2 = self._create()
            self.assertEqual(r2.get_json()['data']['task_id'], task_id)
            release.set()
            done = self._wait_done(task_id)
        self.assertEqual(done['status'], 'done', done)
        # 两页文字都进了模型输入，且带页码标记可回溯
        self.assertIn('第1页', seen['msg'])
        self.assertIn('极限定义', seen['msg'])
        self.assertIn('第2页', seen['msg'])
        self.assertIn('导数公式', seen['msg'])
        result = done['result']
        self.assertEqual(result['source_doc_id'], self.seed['ids']['doc'])
        self.assertIn('高数讲义', result['draft_title'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM note_drafts WHERE id=%s",
                            (result['draft_id'],))
                draft = cur.fetchone()
                cur.execute("SELECT attachment FROM docs WHERE id=%s",
                            (self.seed['ids']['doc'],))
                doc = cur.fetchone()
        finally:
            conn.close()
        self.assertEqual(draft['user_id'], self.seed['uid'])
        self.assertIn('## 极限', draft['content'])
        self.assertIn('高数讲义', draft['content'])  # 来源回溯写进草稿
        self.assertTrue(doc['attachment'])  # 原纸保留不动

    def test_blank_paper_fails_explicitly_no_draft(self):
        # 空白页无文字层；OCR 打桩回空（模拟识别不出字）
        with mock.patch('routes.paper_routes._run_tesseract',
                        return_value=({'text': '', 'lines': []}, None)):
            r = self._create(doc_key='blank')
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            task_id = r.get_json()['data']['task_id']
            done = self._wait_done(task_id)
        self.assertEqual(done['status'], 'failed', done)
        self.assertEqual(done['error'], 'no_text_found')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM note_drafts "
                            "WHERE user_id=%s AND title LIKE '%%空白扫描%%'",
                            (self.seed['uid'],))
                self.assertEqual(cur.fetchone()['n'], 0)
        finally:
            conn.close()

    def test_ai_failure_fails_task_no_draft(self):
        with mock.patch.object(ai_task_routes, '_call_deepseek_text',
                               return_value=('', 'AI 服务错误: 500')):
            r = self._create()
            task_id = r.get_json()['data']['task_id']
            done = self._wait_done(task_id)
        self.assertEqual(done['status'], 'failed', done)
        self.assertIn('AI 服务错误', done['error'])

if __name__ == '__main__':
    unittest.main()
