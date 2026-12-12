# -*- coding: utf-8 -*-
"""AI 工具确认流程修复测试（yao 2026-12-03 02:43 反馈）：
① 文字在前：SSE / 非流式里，破坏性工具调用时模型先输出的文字先于 confirm_required 发出；
② summary 具体：move 的 summary 带篇数和文件夹名；
③ 跟进消息：确认执行成功后响应里有非空 follow_up（模型正常 + 失败回退两路）；
④ 取消/过期/重复确认语义不变（见 test_ai_confirm.py / test_ai_folders.py）。
跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_ai_confirm_followup.py -v
用本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据。
"""
import json
import os
import secrets
import sys
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_routes  # noqa: E402


def _seed_all():
    """建一个测试用户（带 token）+ 3 篇智能小车笔记（未分类）+ 1 篇数学笔记 + 文件夹「408」。"""
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '确认跟进测试')",
                        ('ai-followup-test-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok, uid))
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, '408', 0)",
                        (uid,))
            fid_408 = cur.lastrowid
            notes = {}
            for key, typ, title in (('n1', '智能小车', '智能小车 00-路线图'),
                                    ('n2', '智能小车', '智能小车 01-底盘'),
                                    ('n3', '智能小车', '智能小车导航笔记'),
                                    ('n4', '数学', '线性代数')):
                cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                            "VALUES (%s, %s, %s, %s, %s, %s, 'private')",
                            (typ, title, 'ai-followup-' + key + '-' + suffix, secrets.token_hex(8),
                             '# ' + title + '\n正文。', uid))
                notes[key] = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'tok': tok, 'fid_408': fid_408, 'notes': notes}


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            nids = list(seed['notes'].values())
            ph = ','.join(['%s'] * len(nids))
            cur.execute("DELETE FROM ai_chat_logs WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM ai_tool_confirmations WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM doc_drafts WHERE doc_id IN (%s)" % ph, nids)
            cur.execute("DELETE FROM docs WHERE id IN (%s)" % ph, nids)
            cur.execute("DELETE FROM folders WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM users WHERE id=%s", (seed['uid'],))
        conn.commit()
    finally:
        conn.close()


def _fetch_one(sql, params=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()
    finally:
        conn.close()


def _uncategorized_count(uid):
    row = _fetch_one("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND folder_id IS NULL", (uid,))
    return (row or {}).get('c') or 0


def _db_delete_pending(tool_call_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_tool_confirmations WHERE tool_call_id=%s", (tool_call_id,))
        conn.commit()
    finally:
        conn.close()


def _make_app():
    app = Flask(__name__)
    app.register_blueprint(ai_routes.bp)
    return app


class _FakeSseResp:
    """假的 urlopen 响应：按行迭代字节流的 SSE 事件。"""

    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)


class _FakeNonStreamResp:
    """假的 urlopen 响应：非流式 Responses API 返回（read() 给 JSON）。"""

    def __init__(self, payload):
        self._payload = json.dumps(payload).encode('utf-8')

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._payload


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.app = _make_app()
        cls.client = cls.app.test_client()
        cls.user = {'id': cls.seed['uid'], 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def setUp(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                nids = list(self.seed['notes'].values())
                ph = ','.join(['%s'] * len(nids))
                cur.execute("UPDATE docs SET folder_id=NULL WHERE id IN (%s)" % ph, nids)
                cur.execute("DELETE FROM folders WHERE user_id=%s AND id<>%s",
                            (self.seed['uid'], self.seed['fid_408']))
                cur.execute("DELETE FROM ai_tool_confirmations WHERE user_id=%s", (self.seed['uid'],))
            conn.commit()
        finally:
            conn.close()

    def _auth(self):
        return {'Authorization': 'Bearer ' + self.seed['tok']}


class TestTextBeforeConfirmSse(_Base):
    """① SSE：模型先输出文字、再调破坏性工具 → delta 事件先于 confirm_required 事件。"""

    def test_sse_text_delta_before_confirm_required(self):
        nid = self.seed['notes']['n1']
        item = {'type': 'function_call', 'call_id': 'call_1', 'name': 'delete_note',
                'arguments': json.dumps({'note_id': nid})}
        text = '好的，我来删掉《智能小车 00-路线图》这篇笔记。'
        lines = [
            ('data: ' + json.dumps({'type': 'response.output_text.delta', 'delta': text},
                                   ensure_ascii=False) + '\n').encode('utf-8'),
            ('data: ' + json.dumps({'type': 'response.output_item.done', 'item': item},
                                   ensure_ascii=False) + '\n').encode('utf-8'),
            b'data: {"type": "response.completed", "response": {"status": "completed"}}\n',
        ]
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', return_value=_FakeSseResp(lines)):
            r = self.client.post('/api/ai/chat', json={
                'question': '帮我删掉《智能小车 00-路线图》这篇笔记', 'stream': True, 'session_id': 'sess-1'},
                headers=self._auth())
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith('data: ')]
        delta_idx = next(i for i, e in enumerate(events) if 'delta' in e)
        confirm_idx = next(i for i, e in enumerate(events) if 'confirm_required' in e)
        self.assertLess(delta_idx, confirm_idx)
        self.assertEqual(events[delta_idx]['delta'], text)
        self.assertEqual(events[confirm_idx]['confirm_required']['tool'], 'delete_note')
        self.assertEqual(events[confirm_idx]['confirm_required']['summary'], '删除笔记《智能小车 00-路线图》')
        # 笔记还在（挂起未执行）
        self.assertIsNotNone(_fetch_one("SELECT id FROM docs WHERE id=%s", (nid,)))
        _db_delete_pending(events[confirm_idx]['confirm_required']['tool_call_id'])


class TestTextBeforeConfirmNonStream(_Base):
    """① 非流式：同一轮先输出文字再调破坏性工具 → answer 带文字、confirm_required 同返。"""

    def test_nonstream_answer_carries_text_with_confirm(self):
        nid = self.seed['notes']['n1']
        payload = {'status': 'completed', 'output': [
            {'type': 'message', 'content': [
                {'type': 'output_text', 'text': '好的，我来删掉《智能小车 00-路线图》这篇笔记。'}]},
            {'type': 'function_call', 'call_id': 'call_1', 'name': 'delete_note',
             'arguments': json.dumps({'note_id': nid})},
        ]}
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', return_value=_FakeNonStreamResp(payload)):
            r = self.client.post('/api/ai/chat', json={
                'question': '帮我删掉《智能小车 00-路线图》这篇笔记', 'session_id': 'sess-1'},
                headers=self._auth())
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertIn('confirm_required', body)
        self.assertEqual(body['confirm_required']['tool'], 'delete_note')
        # 关键：answer 不再是空串，带上了模型那轮已输出的文字
        self.assertIn('删掉《智能小车 00-路线图》', body['answer'])
        self.assertIsNotNone(_fetch_one("SELECT id FROM docs WHERE id=%s", (nid,)))
        _db_delete_pending(body['confirm_required']['tool_call_id'])


class TestMoveSummaryAndResult(_Base):
    """② summary 具体 + 执行结果文本带关键数字（篇数/文件夹名/未分类剩余）。"""

    def test_move_summary_has_count_and_folder(self):
        title, summary = ai_routes._pending_tool_summary(
            'move_notes_to_folder',
            {'folder_id': self.seed['fid_408'], 'folder_name': '408',
             'note_ids': [self.seed['notes']['n1'], self.seed['notes']['n2'],
                          self.seed['notes']['n3']]}, self.user)
        self.assertIsNone(title)
        self.assertEqual(summary, '把 3 篇笔记移到文件夹「408」')

    def test_move_result_text_has_counts(self):
        before = _uncategorized_count(self.seed['uid'])
        self.assertEqual(before, 4)
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder',
            {'folder_name': '智能小车',
             'note_ids': [self.seed['notes']['n1'], self.seed['notes']['n2'],
                          self.seed['notes']['n3']]}, self.user)
        self.assertTrue(changed)
        self.assertIn('已把 3 篇笔记移到文件夹「智能小车」', text)
        self.assertIn('未分类还剩 1 篇', text)
        self.assertEqual(_uncategorized_count(self.seed['uid']), 1)

    def test_generate_follow_up_fallback(self):
        # 模型失败时回退文本按实际结果拼，不编数字
        with mock.patch.object(ai_routes, '_call_deepseek_text', return_value=('', 'AI 服务未配置')):
            fu = ai_routes._generate_tool_follow_up(
                'move_notes_to_folder', '把 3 篇笔记移到文件夹「智能小车」',
                '已把 3 篇笔记移到文件夹「智能小车」，未分类还剩 1 篇')
        self.assertEqual(fu, '已完成：把 3 篇笔记移到文件夹「智能小车」，未分类还剩 1 篇')

    def test_generate_follow_up_uses_model_text(self):
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=('搞定了，已把 3 篇笔记移到「智能小车」文件夹，未分类还剩 1 篇。', '')):
            fu = ai_routes._generate_tool_follow_up(
                'move_notes_to_folder', '把 3 篇笔记移到文件夹「智能小车」',
                '已把 3 篇笔记移到文件夹「智能小车」，未分类还剩 1 篇')
        self.assertIn('3 篇', fu)
        self.assertIn('智能小车', fu)


class TestToolConfirmFollowUp(_Base):
    """③ 确认执行成功后响应里有非空 follow_up；取消不带 follow_up。"""

    def _suspend_move(self):
        return ai_routes._suspend_tool_call(
            self.user, None, 'move_notes_to_folder',
            {'folder_name': '智能小车',
             'note_ids': [self.seed['notes']['n1'], self.seed['notes']['n2']]},
            False, False)

    def test_confirm_true_returns_follow_up_from_model(self):
        payload = self._suspend_move()
        remaining = _uncategorized_count(self.seed['uid']) - 2  # 确认后未分类剩余数（动态算，同类删除测试会先删 1 篇）
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               return_value=('搞定了，已把 2 篇笔记移到「智能小车」文件夹，未分类还剩 %d 篇。' % remaining, '')):
            r = self.client.post('/api/ai/tool-confirm', json={
                'tool_call_id': payload['tool_call_id'], 'confirm': True},
                headers=self._auth())
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertTrue(body['executed'])
        self.assertIn('已把 2 篇笔记移到文件夹「智能小车」', body['message'])
        self.assertIn('未分类还剩 %d 篇' % remaining, body['message'])
        self.assertTrue(body.get('follow_up'))
        self.assertIn('2 篇', body['follow_up'])
        self.assertIn('智能小车', body['follow_up'])

    def test_confirm_true_follow_up_fallback_on_model_failure(self):
        payload = self._suspend_move()
        remaining = _uncategorized_count(self.seed['uid']) - 2
        with mock.patch.object(ai_routes, '_call_deepseek_text', return_value=('', 'AI 服务未配置')):
            r = self.client.post('/api/ai/tool-confirm', json={
                'tool_call_id': payload['tool_call_id'], 'confirm': True},
                headers=self._auth())
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body['executed'])
        # 回退文本：按实际执行结果拼，不编数字
        self.assertEqual(body.get('follow_up'),
                         '已完成：把 2 篇笔记移到文件夹「智能小车」，未分类还剩 %d 篇' % remaining)

    def test_confirm_false_has_no_follow_up(self):
        payload = self._suspend_move()
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': False},
            headers=self._auth())
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertFalse(body['executed'])
        self.assertNotIn('follow_up', body)
        # 笔记没动
        self.assertIsNone(_fetch_one(
            "SELECT folder_id FROM docs WHERE id=%s AND folder_id IS NOT NULL",
            (self.seed['notes']['n1'],)))

    def test_confirm_true_delete_follow_up_keeps_title(self):
        # 删除类：摘要要在执行前算好，否则删完拿不到标题
        payload = ai_routes._suspend_tool_call(
            self.user, None, 'delete_note', {'note_id': self.seed['notes']['n4']}, False, True)
        with mock.patch.object(ai_routes, '_call_deepseek_text',
                               side_effect=lambda *a, **k: ('', 'no-key')):
            r = self.client.post('/api/ai/tool-confirm', json={
                'tool_call_id': payload['tool_call_id'], 'confirm': True},
                headers=self._auth())
        body = r.get_json()
        self.assertTrue(body['executed'])
        self.assertEqual(body.get('follow_up'), '已完成：删除笔记《线性代数》（已进回收站，30 天内可恢复）')
        self.assertIsNotNone(_fetch_one(
            "SELECT id FROM docs WHERE id=%s AND trashed_at IS NOT NULL",
            (self.seed['notes']['n4'],)))


if __name__ == '__main__':
    unittest.main()
