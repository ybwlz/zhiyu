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

    # ── AI 流水线第三片：超长分段整理合并 ──────────────────────
    # collect_paper_text 打桩（页数/字数构造），模型按调用计数打桩；
    # 任务仍走真建任务 + 执行器线程 + 真落草稿。

    def _draft_count(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM note_drafts "
                            "WHERE user_id=%s", (self.seed['uid'],))
                return cur.fetchone()['n']
        finally:
            conn.close()

    def _draft_content(self, draft_id):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT content FROM note_drafts WHERE id=%s",
                            (draft_id,))
                return cur.fetchone()['content']
        finally:
            conn.close()

    def _run_segmented(self, pages, total, fake_ai):
        """打桩 collect（照真函数口径：超 max_pages 回 too_many_pages）
        与模型，建任务等跑完；回 (done, collect 收到的 max_pages)。"""
        seen = {}

        def fake_collect(doc, max_pages=50):
            seen['max_pages'] = max_pages
            if total > max_pages:
                return None, 'too_many_pages', total
            return pages, None, total

        with mock.patch.object(ai_task_routes, 'collect_paper_text',
                               fake_collect), \
                mock.patch.object(ai_task_routes, '_call_deepseek_text',
                                  fake_ai):
            r = self._create()
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            done = self._wait_done(r.get_json()['data']['task_id'])
        return done, seen.get('max_pages')

    @staticmethod
    def _pages(n, text_of):
        return [{'page': i, 'text': text_of(i), 'source': 'embedded'}
                for i in range(1, n + 1)]

    def test_over_50_pages_segmented_merge_in_order(self):
        pages = self._pages(90, lambda i: '第%d页要点内容' % i)
        msgs = []

        def fake_ai(system, user_msg, **kw):
            msgs.append(user_msg)
            return '## 第%d段整理结果' % len(msgs), ''

        before = self._draft_count()
        done, max_pages = self._run_segmented(pages, 90, fake_ai)
        self.assertEqual(done['status'], 'done', done)
        self.assertEqual(max_pages, 300)  # 硬上限 300 页，不再 50 页拦
        # 每段 ≤40 页：90 页切 40+40+10 三段，段提示词带段号
        self.assertEqual(len(msgs), 3)
        for i, msg in enumerate(msgs, 1):
            self.assertIn('第%d/3段' % i, msg)
        self.assertIn('【第40页】', msgs[0])
        self.assertNotIn('【第41页】', msgs[0])
        self.assertIn('【第41页】', msgs[1])
        self.assertIn('【第80页】', msgs[1])
        self.assertNotIn('【第81页】', msgs[1])
        self.assertIn('【第90页】', msgs[2])
        # 合并成一份草稿，段序正确，尾注明说共多少页、分几段
        self.assertEqual(self._draft_count(), before + 1)
        content = self._draft_content(done['result']['draft_id'])
        pos = [content.index('第%d段整理结果' % i) for i in (1, 2, 3)]
        self.assertEqual(pos, sorted(pos))
        self.assertIn('共 90 页', content)
        self.assertIn('分 3 段', content)

    def test_over_60k_chars_segmented_by_chars(self):
        # 3 页每页 3 万字：页数没超、正文超 6 万字，按字数切三段
        pages = [{'page': 1, 'text': '甲' * 30000, 'source': 'embedded'},
                 {'page': 2, 'text': '乙' * 30000, 'source': 'ocr'},
                 {'page': 3, 'text': '丙' * 30000, 'source': 'embedded'}]
        msgs = []

        def fake_ai(system, user_msg, **kw):
            msgs.append(user_msg)
            return '## 第%d段整理结果' % len(msgs), ''

        done, _ = self._run_segmented(pages, 3, fake_ai)
        self.assertEqual(done['status'], 'done', done)
        self.assertEqual(len(msgs), 3)  # 每段 ≤45000 字，一页一段
        self.assertIn('甲', msgs[0])
        self.assertNotIn('乙', msgs[0])
        self.assertIn('乙', msgs[1])
        self.assertNotIn('丙', msgs[1])
        self.assertIn('丙', msgs[2])
        content = self._draft_content(done['result']['draft_id'])
        pos = [content.index('第%d段整理结果' % i) for i in (1, 2, 3)]
        self.assertEqual(pos, sorted(pos))
        self.assertIn('共 3 页', content)
        self.assertIn('分 3 段', content)

    def test_single_huge_page_own_segment_not_failed(self):
        # 单页超长（7 万字）自成一段照常整理，不再 too_much_text
        pages = [{'page': 1, 'text': '甲' * 70000, 'source': 'embedded'}]
        calls = []

        def fake_ai(system, user_msg, **kw):
            calls.append(user_msg)
            return '## 单页整理结果', ''

        done, _ = self._run_segmented(pages, 1, fake_ai)
        self.assertEqual(done['status'], 'done', done)
        self.assertEqual(len(calls), 1)
        content = self._draft_content(done['result']['draft_id'])
        self.assertIn('单页整理结果', content)

    def test_middle_segment_failure_fails_with_segment_no(self):
        pages = self._pages(90, lambda i: '第%d页要点内容' % i)
        for fail_return in (('', 'AI 服务错误: 500'), ('', '')):
            calls = []

            def fake_ai(system, user_msg, **kw):
                calls.append(user_msg)
                if len(calls) == 2:
                    return fail_return
                return '## 第%d段整理结果' % len(calls), ''

            before = self._draft_count()
            done, _ = self._run_segmented(pages, 90, fake_ai)
            self.assertEqual(done['status'], 'failed', done)
            # 错误码带段号、稳定可映射；不建草稿、不再往后跑
            self.assertEqual(done['error'], 'segment_failed:2/3')
            self.assertEqual(len(calls), 2)
            self.assertEqual(self._draft_count(), before)

    def test_over_hard_limit_still_too_many_pages(self):
        pages = self._pages(301, lambda i: '第%d页要点内容' % i)
        calls = []

        def fake_ai(system, user_msg, **kw):
            calls.append(user_msg)
            return '## 不该被调用', ''

        before = self._draft_count()
        done, max_pages = self._run_segmented(pages, 301, fake_ai)
        self.assertEqual(done['status'], 'failed', done)
        self.assertEqual(done['error'], 'too_many_pages')
        self.assertEqual(max_pages, 300)  # 硬上限 300 页防失控
        self.assertEqual(calls, [])  # 超硬上限不烧模型
        self.assertEqual(self._draft_count(), before)

if __name__ == '__main__':
    unittest.main()
