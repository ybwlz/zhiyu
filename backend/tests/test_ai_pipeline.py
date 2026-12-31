# -*- coding: utf-8 -*-
"""AI 流水线第二片：整理后草稿/笔记一键串联出题/闪卡。

契约：POST /api/ai/tasks {kind:'pipeline', target:'questions'|'flashcards',
draft_id XOR resource_id, count?}。用户明确点才建任务；产物是待确认
草稿（不自动进题库/牌组），result 带 source 回溯与 items；别人的
草稿 404、别人私密笔记 403 不漏内容；未完同参数幂等；AI 失败
failed 明说、不建空产物。跑法（backend 目录）：
DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_pipeline.py -v
"""
import json
import os
import secrets
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_task_routes  # noqa: E402

CONTENT = '极限的定义是自变量趋近时函数值趋近的常数。导数公式是差商的极限。'


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = {}
            for key, nick in (('uid', '流水线主'), ('uid_b', '流水线客')):
                cur.execute("INSERT INTO users (username, password_hash, nickname) "
                            "VALUES (%s, 'x', %s)",
                            ('pipe-%s-%s' % (key, suffix), nick))
                ids[key] = cur.lastrowid
            toks = {}
            for k, u in (('tok', ids['uid']), ('tok_b', ids['uid_b'])):
                toks[k] = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                            (toks[k], u))
            cur.execute("INSERT INTO note_drafts (user_id, title, content, type) "
                        "VALUES (%s, '高数讲义 · AI整理', %s, '笔记')",
                        (ids['uid'], CONTENT))
            ids['draft'] = cur.lastrowid
            cur.execute("INSERT INTO docs (type, title, slug, public_id, content, "
                        "user_id, visibility) VALUES ('笔记', '私密笔记', %s, %s, "
                        "%s, %s, 'private')",
                        ('pipe-note-' + suffix, secrets.token_hex(8),
                         CONTENT, ids['uid']))
            ids['note'] = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {**ids, **toks}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_artifacts WHERE resource_id IN (%s, %s)",
                        (seed['draft'], seed['note']))
            cur.execute("DELETE FROM ai_tasks WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM questions WHERE owner_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM flashcards WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM note_drafts WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM docs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                        (seed['uid'], seed['uid_b']))
        conn.commit()
    finally:
        conn.close()


QUESTIONS_JSON = json.dumps([{
    'stem': '极限的定义是什么？', 'qtype': 'single',
    'options': [{'key': 'A', 'text': '趋近的常数'},
                {'key': 'B', 'text': '最大值'}],
    'answer': 'A', 'explanation': '极限是自变量趋近时函数值趋近的常数。',
    'difficulty': 2, 'source_quote': '极限的定义是自变量趋近时函数值趋近的常数',
    'knowledge_tag': '极限定义',
}], ensure_ascii=False)

CARDS_JSON = json.dumps([{
    'front': '导数公式是什么？', 'back': '差商的极限',
    'source_quote': '导数公式是差商的极限',
}], ensure_ascii=False)


class AiPipelineTest(unittest.TestCase):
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

    def _create(self, body, tok='tok'):
        return self.client.post('/api/ai/tasks', headers=self._h(tok),
                                json={'kind': 'pipeline', **body})

    def _wait_done(self, task_id, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = self.client.get('/api/ai/tasks/' + task_id, headers=self._h())
            data = r.get_json()['data']
            if data['status'] in ('done', 'failed'):
                return data
            time.sleep(0.3)
        self.fail('任务超时未完: ' + task_id)

    def test_unauthorized_and_bad_params(self):
        r = self.client.post('/api/ai/tasks', json={
            'kind': 'pipeline', 'target': 'questions', 'draft_id': 1})
        self.assertEqual(r.status_code, 401)
        r = self._create({'target': 'nope', 'draft_id': self.seed['draft']})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self._create({'target': 'questions'})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self._create({'target': 'questions',
                          'draft_id': self.seed['draft'],
                          'resource_id': self.seed['note']})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    def test_other_private_not_leaked(self):
        r = self._create({'target': 'questions',
                          'draft_id': self.seed['draft']}, tok='tok_b')
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        r = self._create({'target': 'flashcards',
                          'resource_id': self.seed['note']}, tok='tok_b')
        self.assertIn(r.status_code, (403, 404), r.get_data(as_text=True))
        self.assertNotIn('极限', r.get_data(as_text=True))

    def test_draft_to_questions_pending_confirm(self):
        release = threading.Event()

        def fake_ai(system, user_msg, **kw):
            release.wait(20)
            return QUESTIONS_JSON, ''

        with mock.patch.object(ai_task_routes, '_call_deepseek_text', fake_ai):
            body = {'target': 'questions', 'draft_id': self.seed['draft'],
                    'count': 5}
            r = self._create(body)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            task_id = r.get_json()['data']['task_id']
            r2 = self._create(body)
            self.assertEqual(r2.get_json()['data']['task_id'], task_id)
            release.set()
            done = self._wait_done(task_id)
        self.assertEqual(done['status'], 'done', done)
        result = done['result']
        self.assertEqual(result['target'], 'questions')
        self.assertEqual(result['source']['type'], 'draft')
        self.assertEqual(result['source']['id'], self.seed['draft'])
        self.assertIn('高数讲义', result['source']['title'])
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['source_quote'],
                         '极限的定义是自变量趋近时函数值趋近的常数')
        # 待确认：题库里还没有这道题，不自动塞
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM questions "
                            "WHERE owner_id=%s", (self.seed['uid'],))
                self.assertEqual(cur.fetchone()['n'], 0)
        finally:
            conn.close()

    def test_note_to_flashcards_pending_confirm(self):
        with mock.patch.object(ai_task_routes, '_call_deepseek_text',
                               return_value=(CARDS_JSON, '')):
            r = self._create({'target': 'flashcards',
                              'resource_id': self.seed['note'], 'count': 10})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            done = self._wait_done(r.get_json()['data']['task_id'])
        self.assertEqual(done['status'], 'done', done)
        result = done['result']
        self.assertEqual(result['target'], 'flashcards')
        self.assertEqual(result['source']['type'], 'note')
        self.assertEqual(result['source']['id'], self.seed['note'])
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(result['items'][0]['front'], '导数公式是什么？')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM flashcards "
                            "WHERE user_id=%s", (self.seed['uid'],))
                self.assertEqual(cur.fetchone()['n'], 0)
        finally:
            conn.close()

    def test_topic_to_questions_pending_confirm(self):
        # 按主题出题（无 resource_id/draft_id，payload 带 topic）：
        # 结果形状与笔记出题一致，source 标 topic、每题来源全 null，
        # 模型硬凑的 source_quote 剥掉。
        captured = {}

        def fake_ai(system, user_msg, **kw):
            captured['system'] = system
            captured['user'] = user_msg
            return QUESTIONS_JSON, ''

        body = {'target': 'questions', 'topic': '二次函数顶点式',
                'count': 3, 'qtypes': ['single'], 'difficulty': 2}
        with mock.patch.object(ai_task_routes, '_call_deepseek_text',
                               fake_ai):
            r = self._create(body)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            task_id = r.get_json()['data']['task_id']
            r2 = self._create(body)
            self.assertEqual(r2.get_json()['data']['task_id'], task_id)
            done = self._wait_done(task_id)
        self.assertEqual(done['status'], 'done', done)
        result = done['result']
        self.assertEqual(result['target'], 'questions')
        self.assertEqual(result['source']['type'], 'topic')
        self.assertEqual(result['source']['topic'], '二次函数顶点式')
        self.assertEqual(len(result['items']), 1)
        it = result['items'][0]
        self.assertIsNone(it['source_type'])
        self.assertIsNone(it['source_id'])
        self.assertIsNone(it['source_quote'])
        self.assertEqual(it['knowledge_tag'], '极限定义')
        self.assertIn('二次函数顶点式', captured['user'])
        # 待确认不自动入库
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS n FROM questions "
                            "WHERE owner_id=%s", (self.seed['uid'],))
                self.assertEqual(cur.fetchone()['n'], 0)
                cur.execute("DELETE FROM ai_artifacts WHERE resource_id=0 "
                            "AND payload LIKE %s", ('%二次函数顶点式%',))
            conn.commit()
        finally:
            conn.close()

    def test_topic_bad_params(self):
        for body in (
                {'target': 'questions', 'topic': '极限',
                 'resource_id': self.seed['note']},
                {'target': 'questions', 'topic': '极限',
                 'draft_id': self.seed['draft']},
                {'target': 'questions', 'topic': '  '},
                {'target': 'questions', 'topic': '题' * 201},
                {'target': 'questions', 'topic': 123},
                {'target': 'questions', 'topic': '极限', 'difficulty': 9},
                # essay（简答）已是合法题型（11 种之一，见
                # question_routes.GENERATE_QTYPES）；非法值才该 400。
                {'target': 'questions', 'topic': '极限',
                 'qtypes': ['bogus_qtype']},
                {'target': 'flashcards', 'topic': '极限'},
        ):
            r = self._create(body)
            self.assertEqual(r.status_code, 400,
                             (body, r.get_data(as_text=True)))
            self.assertTrue(r.get_json()['error']['message'], body)

    def test_ai_failure_failed_explicitly(self):
        with mock.patch.object(ai_task_routes, '_call_deepseek_text',
                               return_value=('', 'AI 服务错误: 500')):
            r = self._create({'target': 'flashcards',
                              'draft_id': self.seed['draft']})
            done = self._wait_done(r.get_json()['data']['task_id'])
        self.assertEqual(done['status'], 'failed', done)
        self.assertIn('AI 服务错误', done['error'])


if __name__ == '__main__':
    unittest.main()
