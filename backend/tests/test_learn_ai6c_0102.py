# -*- coding: utf-8 -*-
"""网页学习/AI 六走 C（AI 助手，2027-01-02）：
①额度原子预留：剩 1 次时两个并行提问只许一个成功、只扣 1 次；
  上游失败退款不扣。
②草稿卡暂存按请求隔离：别的会话/中断残留不串进本轮。
③非对象 JSON / history 杂项不 500；确认卡错误带人话 message。
④记忆改一改没改字保存不报「没找到」；并行加同一条只落一条。
⑤存为笔记连点/重试短窗内同一篇不重复建。
⑥AI 设置非对象 body / 字符串布尔不假成功；游客 401。
⑦propose_note_draft 的 tags 传字符串不拆成单字。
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

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
import ai_memory  # noqa: E402
from routes import ai_routes  # noqa: E402
from config import FREE_AI_QUOTA  # noqa: E402


class _FakeResp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._b


FAKE_CRED = {'api_key': 'test-key', 'model_id': 'deepseek-v4-flash',
             'web_search': True, 'byok': False, 'unlimited': False}

ANSWER = {'output': [{'type': 'message', 'content': [
    {'type': 'output_text', 'text': '我能陪你查笔记、答疑、出题。'}]}]}


class LearnAi6cTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        s = secrets.token_hex(4)
        cls.suffix = s
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x','六走C')", ('l6c-' + s,))
                cls.uid = cur.lastrowid
                cls.tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                            (cls.tok, cls.uid))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for t, col in (("ai_tool_confirmations", "user_id"),
                               ("ai_memory_items", "user_id"),
                               ("ai_chat_logs", "user_id"),
                               ("note_tags", None),
                               ("docs", "user_id"),
                               ("resources", "user_id"),
                               ("tokens", "user_id"), ("users", "id")):
                    if col:
                        cur.execute(f"DELETE FROM {t} WHERE {col}=%s",
                                    (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def h(self):
        return {'Authorization': 'Bearer ' + self.tok}

    def set_used(self, n):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET ai_used=%s, ai_quota_bonus=0 "
                            "WHERE id=%s", (n, self.uid))
            conn.commit()
        finally:
            conn.close()

    def get_used(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT ai_used FROM users WHERE id=%s",
                            (self.uid,))
                return cur.fetchone()['ai_used']
        finally:
            conn.close()

    def chat(self, body):
        return self.client.post('/api/ai/chat', headers=self.h(), json=body)

    # ① 额度
    def test_quota_parallel_last_one_only_charged_once(self):
        self.set_used(FREE_AI_QUOTA - 1)

        def slow_urlopen(req, timeout=None):
            time.sleep(0.4)
            return _FakeResp(ANSWER)

        results = []

        def ask():
            c = app.test_client()
            r = c.post('/api/ai/chat', headers=self.h(),
                       json={'question': '你会做什么？'})
            results.append(r.status_code)

        with mock.patch.object(ai_routes.urllib.request, 'urlopen',
                               side_effect=slow_urlopen), \
                mock.patch.object(ai_routes, '_ai_cred', return_value=dict(FAKE_CRED)), \
                mock.patch.object(ai_memory, 'schedule_extraction',
                                  lambda *a, **k: None):
            ts = [threading.Thread(target=ask) for _ in range(2)]
            [t.start() for t in ts]
            [t.join() for t in ts]
        self.assertEqual(sorted(results), [200, 402], results)
        self.assertEqual(self.get_used(), FREE_AI_QUOTA)

    def test_quota_upstream_failure_refunds(self):
        self.set_used(3)
        with mock.patch.object(ai_routes.urllib.request, 'urlopen',
                               side_effect=OSError('boom')), \
                mock.patch.object(ai_routes, '_ai_cred', return_value=dict(FAKE_CRED)), \
                mock.patch.object(ai_memory, 'schedule_extraction',
                                  lambda *a, **k: None):
            r = self.chat({'question': '你会做什么？'})
        self.assertEqual(r.status_code, 502, r.get_json())
        self.assertEqual(self.get_used(), 3)

    # ② 草稿暂存隔离
    def test_note_draft_stash_not_visible_to_other_thread(self):
        def stash():
            ai_routes._stash_note_draft(
                self.uid, {'title': '串话草稿', 'content': '别串'})
        t = threading.Thread(target=stash)
        t.start(); t.join()
        self.assertIsNone(ai_routes._pop_note_draft(self.uid))

    def test_propose_tags_string_not_split_into_chars(self):
        out, _ = ai_routes.run_ai_tool(
            'propose_note_draft',
            {'title': '六走C标签', 'content': '正文', 'tags': '数学'},
            {'id': self.uid, 'role': 'user'})
        draft = ai_routes._pop_note_draft(self.uid)
        self.assertIsNotNone(draft, out)
        self.assertEqual(draft['tags'], ['数学'])

    # ③ 杂项 body 不 500
    def test_chat_non_dict_body_and_history_junk(self):
        r = self.client.post('/api/ai/chat', headers=self.h(), json=['x'])
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True)[:200])
        self.set_used(0)
        with mock.patch.object(ai_routes.urllib.request, 'urlopen',
                               return_value=_FakeResp(ANSWER)), \
                mock.patch.object(ai_routes, '_ai_cred', return_value=dict(FAKE_CRED)), \
                mock.patch.object(ai_memory, 'schedule_extraction',
                                  lambda *a, **k: None):
            r = self.chat({'question': '你会做什么？',
                           'history': ['junk', {'role': 'user',
                                                'content': 'hi'}]})
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_tool_confirm_error_has_human_message(self):
        r = self.client.post('/api/ai/tool-confirm', headers=self.h(),
                             json={'tool_call_id': 'nope-' + self.suffix,
                                   'confirm': True})
        self.assertEqual(r.status_code, 404)
        msg = (r.get_json() or {}).get('message') or ''
        self.assertTrue(any('\u4e00' <= ch <= '\u9fff' for ch in msg), msg)

    # ④ 记忆
    def test_memory_edit_unchanged_saves_ok(self):
        content = '六走C偏好-' + self.suffix
        r = self.client.post('/api/ai/memory/items', headers=self.h(),
                             json={'content': content})
        self.assertEqual(r.status_code, 200, r.get_json())
        iid = r.get_json()['id']
        r = self.client.put(f'/api/ai/memory/items/{iid}', headers=self.h(),
                            json={'content': content, 'category': 'fact'})
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_memory_parallel_add_same_only_one_row(self):
        content = '六走C并行-' + self.suffix
        codes = []

        def add():
            c = app.test_client()
            r = c.post('/api/ai/memory/items', headers=self.h(),
                       json={'content': content})
            codes.append(r.status_code)

        ts = [threading.Thread(target=add) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(codes.count(200), 1, codes)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) n FROM ai_memory_items "
                            "WHERE user_id=%s AND content=%s",
                            (self.uid, content))
                self.assertEqual(cur.fetchone()['n'], 1)
        finally:
            conn.close()

    # ⑤ 存笔记连点
    def test_save_note_double_click_same_note(self):
        body = {'title': '六走C存笔记-' + self.suffix,
                'content': '同一份正文，连点只存一篇。'}
        r1 = self.client.post('/api/ai/save-note', headers=self.h(),
                              json=body)
        r2 = self.client.post('/api/ai/save-note', headers=self.h(),
                              json=body)
        self.assertEqual(r1.status_code, 200, r1.get_json())
        self.assertEqual(r2.status_code, 200, r2.get_json())
        self.assertEqual(r1.get_json()['id'], r2.get_json()['id'])

    # ⑥ 设置 / 游客
    def test_settings_non_dict_and_string_bool_rejected(self):
        r = self.client.put('/api/ai/settings', headers=self.h(), json=['x'])
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True)[:200])
        r = self.client.put('/api/ai/settings', headers=self.h(),
                            json={'web_search_enabled': 'false'})
        self.assertEqual(r.status_code, 400, r.get_json())
        r = self.client.put('/api/ai/settings/byok', headers=self.h(),
                            json=['x'])
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True)[:200])
        r = self.client.put('/api/ai/memory/settings', headers=self.h(),
                            json={'auto_extract': 'false'})
        self.assertEqual(r.status_code, 400, r.get_json())

    def test_guest_401_not_fake_success(self):
        for method, url in (('get', '/api/ai/settings'),
                            ('get', '/api/ai/memory/items'),
                            ('post', '/api/ai/chat'),
                            ('post', '/api/ai/save-note'),
                            ('post', '/api/ai/tool-confirm')):
            r = getattr(self.client, method)(url, json={})
            self.assertEqual(r.status_code, 401, (url, r.status_code))


if __name__ == '__main__':
    unittest.main()


class _FakeSseResp:
    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)


class LearnAi6cStreamTest(LearnAi6cTest):
    """流式：成功扣 1 次；上游失败退款。"""

    def _stream_chat(self, fake):
        with mock.patch.object(ai_routes.urllib.request, 'urlopen',
                               side_effect=fake), \
                mock.patch.object(ai_routes, '_ai_cred',
                                  return_value=dict(FAKE_CRED)), \
                mock.patch.object(ai_memory, 'schedule_extraction',
                                  lambda *a, **k: None):
            r = self.chat({'question': '你会做什么？', 'stream': True})
            return r.get_data(as_text=True)

    def test_stream_success_charges_once(self):
        self.set_used(5)
        lines = [
            b'data: {"type":"response.output_text.delta","delta":"hi"}\n',
            b'data: {"type":"response.completed"}\n',
        ]
        body = self._stream_chat(lambda req, timeout=None: _FakeSseResp(lines))
        self.assertIn('"done": true', body)
        self.assertEqual(self.get_used(), 6)

    def test_stream_failure_refunds(self):
        self.set_used(5)

        def boom(req, timeout=None):
            raise OSError('down')
        body = self._stream_chat(boom)
        self.assertIn('error', body)
        self.assertEqual(self.get_used(), 5)
