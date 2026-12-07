# -*- coding: utf-8 -*-
"""AI 改写流式端点 POST /api/ai/edit-suggest/stream（对账新增 3b，yao 2026-12-07 09:01 拍板
「AI 总结/改写一律流式」的改写一半）。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_ai_edit_suggest_stream.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。上游 DeepSeek 全部 mock，不发真实请求。

帧格式与 /api/ai/chat stream:true 同一套客户端消费约定（07 §2.19）：
text/event-stream，每帧 `data: {JSON}\\n\\n`，按 key 分发——
{delta} 原文增量（有上下文时是 JSON 文本、空笔记时是 Markdown）、
{done: true, edits|content, used, quota} 终帧（终帧带权威解析结果，delta 只作进度展示）、
{error} 流内失败。出错/截断/上游失败不扣费、不写库。
老端点 POST /api/ai/edit-suggest 一次返回保持原样（兼容不断），本文件用
test_stream_result_matches_oneshot 把两者钉在一起。
"""
import contextlib
import io
import json
import os
import secrets
import sys
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_routes  # noqa: E402


# 假模型输出（纯文本、无反斜杠，delta 拼接须与一次返回逐字一致）
RAW_JSON = json.dumps({
    'edits': [
        {'target': '## 1、三角函数', 'replacement': '## 1、三角函数\n\n新增要点。'},
        {'target': '旧句。', 'replacement': '新句。'},
    ],
}, ensure_ascii=False)
CHUNKS = [RAW_JSON[:17], RAW_JSON[17:41], RAW_JSON[41:]]
EMPTY_MD = '## 1、新笔记\n\n正文第一段。\n\n正文第二段。'
EMPTY_CHUNKS = [EMPTY_MD[:9], EMPTY_MD[9:]]


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '改写流式')",
                        ('ai-rewrite-stream-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'tok': tok}


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM users WHERE id=%s", (seed['uid'],))
        conn.commit()
    finally:
        conn.close()


def _fetch_one(sql, args):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchone()
    finally:
        conn.close()


def _ai_used(uid):
    row = _fetch_one("SELECT ai_used FROM users WHERE id=%s", (uid,))
    return row['ai_used'] if row else None


def _make_app():
    app = Flask(__name__)
    app.register_blueprint(ai_routes.bp)
    return app


class _FakeSSE:
    """假的 urlopen 流式响应：按行迭代 SSE 事件字节流。"""

    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)


class _FakeOneShot:
    """假的 urlopen 一次返回响应：read() 返回整份 Responses API JSON。"""

    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return json.dumps(self._payload).encode('utf-8')


def _sse_lines_for_deltas(chunks, extra_tail=None):
    lines = []
    for c in chunks:
        lines.append(('data: ' + json.dumps(
            {'type': 'response.output_text.delta', 'delta': c}, ensure_ascii=False) + '\n').encode('utf-8'))
    if extra_tail:
        lines.extend(extra_tail)
    lines.append(b'data: {"type": "response.completed", "response": {"status": "completed"}}\n')
    return lines


def _parse_frames(body):
    """把 SSE 响应体解析成事件 dict 列表（按 data: 行）。"""
    events = []
    for line in body.splitlines():
        if line.startswith('data: '):
            events.append(json.loads(line[5:]))
    return events


class TestEditSuggestStream(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.app = _make_app()
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def setUp(self):
        # 每例开始把额度清零，避免用例间互相干扰
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET ai_used=0 WHERE id=%s", (self.seed['uid'],))
            conn.commit()
        finally:
            conn.close()

    def _post_stream(self, body, fake=None):
        patches = [mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key')]
        if fake is not None:
            patches.append(mock.patch.object(urllib.request, 'urlopen', return_value=fake))
        with contextlib.ExitStack() as stack:
            for p in patches:
                stack.enter_context(p)
            return self.client.post('/api/ai/edit-suggest/stream', json=body,
                                    headers={'Authorization': 'Bearer ' + self.seed['tok']})

    # —— 1. 首 chunk 到达：第一帧就是 delta，终帧才带 edits ——
    def test_stream_first_chunk_arrives_before_done(self):
        fake = _FakeSSE(_sse_lines_for_deltas(CHUNKS))
        r = self._post_stream({'instruction': '加一节要点', 'target': '',
                               'context': '## 1、三角函数\n旧句。'}, fake)
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/event-stream', r.content_type)
        events = _parse_frames(r.get_data(as_text=True))
        self.assertGreaterEqual(len(events), 2)
        self.assertIn('delta', events[0])
        self.assertEqual(events[0]['delta'], CHUNKS[0])
        deltas = [e['delta'] for e in events if 'delta' in e]
        self.assertEqual(''.join(deltas), RAW_JSON)
        done = [e for e in events if e.get('done') is True]
        self.assertEqual(len(done), 1)
        self.assertEqual(len(done[0]['edits']), 2)
        self.assertEqual(done[0]['edits'][0]['target'], '## 1、三角函数')
        self.assertEqual(done[0]['used'], 1)
        self.assertEqual(done[0]['quota'], 20)
        self.assertEqual(_ai_used(self.seed['uid']), 1)

    # —— 2. 完整拼接与一次返回结果一致 ——
    def test_stream_result_matches_oneshot(self):
        body = {'instruction': '加一节要点', 'target': '',
                'context': '## 1、三角函数\n旧句。'}
        fake_one = _FakeOneShot({'output': [{'type': 'message', 'content': [
            {'type': 'output_text', 'text': RAW_JSON}]}]})
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', return_value=fake_one):
            r1 = self.client.post('/api/ai/edit-suggest', json=body,
                                  headers={'Authorization': 'Bearer ' + self.seed['tok']})
        self.assertEqual(r1.status_code, 200)
        one = r1.get_json()
        self.assertIn('edits', one)

        # 流式调用前把额度清零，让两次调用从同一 DB 状态出发，used/quota 才能逐字比
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET ai_used=0 WHERE id=%s", (self.seed['uid'],))
            conn.commit()
        finally:
            conn.close()
        fake_stream = _FakeSSE(_sse_lines_for_deltas(CHUNKS))
        r2 = self._post_stream(body, fake_stream)
        self.assertEqual(r2.status_code, 200)
        events = _parse_frames(r2.get_data(as_text=True))
        done = [e for e in events if e.get('done') is True]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]['edits'], one['edits'])
        self.assertEqual(done[0]['used'], one['used'])
        self.assertEqual(done[0]['quota'], one['quota'])

    # —— 3. 错误中途截断：response.failed → 只有 error 帧，不扣费 ——
    def test_stream_error_midway_no_charge(self):
        lines = _sse_lines_for_deltas([CHUNKS[0]], extra_tail=[
            ('data: ' + json.dumps({'type': 'response.failed', 'response': {
                'error': {'message': 'boom'}}}, ensure_ascii=False) + '\n').encode('utf-8'),
        ])
        # failed 后不再补 completed：生成器在 failed 处直接 return
        lines = lines[:-1]
        fake = _FakeSSE(lines)
        r = self._post_stream({'instruction': '加一节要点', 'target': '',
                               'context': '## 1、三角函数\n旧句。'}, fake)
        self.assertEqual(r.status_code, 200)
        events = _parse_frames(r.get_data(as_text=True))
        self.assertEqual(len([e for e in events if 'delta' in e]), 1)
        errs = [e for e in events if 'error' in e]
        self.assertEqual(len(errs), 1)
        self.assertIn('boom', errs[0]['error'])
        self.assertFalse(any(e.get('done') is True for e in events))
        self.assertEqual(_ai_used(self.seed['uid']), 0)

    # —— 4. 截断：response.incomplete + 拼不出的 JSON → error，不扣费 ——
    def test_stream_truncated_no_charge(self):
        partial = '{"edits": [{"target": "## 1、三角函数", "replacement": "没写完'
        lines = _sse_lines_for_deltas([partial], extra_tail=[
            b'data: {"type": "response.incomplete", "response": {"status": "incomplete"}}\n',
        ])
        fake = _FakeSSE(lines)
        r = self._post_stream({'instruction': '加一节要点', 'target': '',
                               'context': '## 1、三角函数\n旧句。'}, fake)
        self.assertEqual(r.status_code, 200)
        events = _parse_frames(r.get_data(as_text=True))
        errs = [e for e in events if 'error' in e]
        self.assertEqual(len(errs), 1)
        self.assertIn('不完整', errs[0]['error'])
        self.assertFalse(any(e.get('done') is True for e in events))
        self.assertEqual(_ai_used(self.seed['uid']), 0)

    # —— 5. 上游 HTTP 失败 → error 帧，不扣费 ——
    def test_stream_http_error_no_charge(self):
        err = urllib.error.HTTPError('https://api.deepseek.com/responses', 500,
                                     'Server Error', {}, io.BytesIO(b'upstream down'))
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', side_effect=err):
            r = self.client.post('/api/ai/edit-suggest/stream',
                                 json={'instruction': '改一下', 'target': '', 'context': '正文。'},
                                 headers={'Authorization': 'Bearer ' + self.seed['tok']})
        self.assertEqual(r.status_code, 200)
        events = _parse_frames(r.get_data(as_text=True))
        errs = [e for e in events if 'error' in e]
        self.assertEqual(len(errs), 1)
        self.assertIn('500', errs[0]['error'])
        self.assertFalse(any(e.get('done') is True for e in events))
        self.assertEqual(_ai_used(self.seed['uid']), 0)

    # —— 6. 空笔记：终帧带 content（一次返回同款） ——
    def test_stream_empty_context_returns_content(self):
        fake = _FakeSSE(_sse_lines_for_deltas(EMPTY_CHUNKS))
        r = self._post_stream({'instruction': '写一篇三角函数入门', 'target': '', 'context': ''}, fake)
        self.assertEqual(r.status_code, 200)
        events = _parse_frames(r.get_data(as_text=True))
        self.assertEqual(''.join(e['delta'] for e in events if 'delta' in e), EMPTY_MD)
        done = [e for e in events if e.get('done') is True]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]['content'], EMPTY_MD)
        self.assertNotIn('edits', done[0])
        self.assertEqual(_ai_used(self.seed['uid']), 1)

    # —— 7. 开场校验与一次返回一致：缺指令 400、额度满 402（都是普通 JSON，不进流） ——
    def test_stream_missing_instruction_400(self):
        r = self._post_stream({'instruction': '  ', 'target': '', 'context': '正文。'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()['error'], '请输入修改指令')

    def test_stream_quota_exceeded_402(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET ai_used=20 WHERE id=%s", (self.seed['uid'],))
            conn.commit()
        finally:
            conn.close()
        fake = _FakeSSE(_sse_lines_for_deltas(CHUNKS))
        r = self._post_stream({'instruction': '改一下', 'target': '', 'context': '正文。'}, fake)
        self.assertEqual(r.status_code, 402)
        self.assertEqual(r.get_json()['used'], 20)
        self.assertEqual(r.get_json()['quota'], 20)
        self.assertEqual(_ai_used(self.seed['uid']), 20)

    # —— 8. 老端点兼容：一次返回仍在，不动 ——
    def test_oneshot_still_works(self):
        fake_one = _FakeOneShot({'output': [{'type': 'message', 'content': [
            {'type': 'output_text', 'text': RAW_JSON}]}]})
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', return_value=fake_one):
            r = self.client.post('/api/ai/edit-suggest',
                                 json={'instruction': '加一节要点', 'target': '',
                                       'context': '## 1、三角函数\n旧句。'},
                                 headers={'Authorization': 'Bearer ' + self.seed['tok']})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()['edits']), 2)


if __name__ == '__main__':
    unittest.main()
