# -*- coding: utf-8 -*-
"""AI 破坏性工具挂起确认 + 意图正则测试。
跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_ai_confirm.py -v
也可用 unittest：
    venv/bin/python -m unittest discover -s tests -v
注意：端点/SSE 测试连本地 MariaDB（backend/.env 里的开发库 document），
用完清理自己建的测试数据；不要在生产库上跑。
"""
import json
import os
import re
import secrets
import sys
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_routes  # noqa: E402
from routes.ai_routes import user_wants_delete_note, user_wants_new_note  # noqa: E402


def _seed_all():
    """建两个测试用户（各带 token）+ 用户1 的两篇笔记，返回 id/token。"""
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '确认测试')",
                        ('ai-confirm-test-' + suffix,))
            uid1 = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '确认测试2')",
                        ('ai-confirm-test2-' + suffix,))
            uid2 = cur.lastrowid
            tok1 = secrets.token_hex(24)
            tok2 = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok1, uid1))
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok2, uid2))
            cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                        "VALUES ('note', '人类', %s, %s, '# 人类\n测试笔记正文。', %s, 'private')",
                        ('ai-confirm-renlei-' + suffix, secrets.token_hex(8), uid1))
            nid_del = cur.lastrowid
            cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                        "VALUES ('note', '草稿目标', %s, %s, '# 草稿目标\n原文。', %s, 'private')",
                        ('ai-confirm-draft-' + suffix, secrets.token_hex(8), uid1))
            nid_draft = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid1': uid1, 'uid2': uid2, 'tok1': tok1, 'tok2': tok2,
            'nid_del': nid_del, 'nid_draft': nid_draft}


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_chat_logs WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM ai_tool_confirmations WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM doc_drafts WHERE doc_id IN (%s, %s)", (seed['nid_del'], seed['nid_draft']))
            cur.execute("DELETE FROM docs WHERE id IN (%s, %s)", (seed['nid_del'], seed['nid_draft']))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)", (seed['uid1'], seed['uid2']))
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


def _doc_exists(nid):
    return _fetch_one("SELECT id FROM docs WHERE id=%s", (nid,)) is not None


def _doc_trashed(nid):
    # 回收站软删：行还在、trashed_at 非空（30 天可恢复）。
    row = _fetch_one("SELECT trashed_at FROM docs WHERE id=%s", (nid,))
    return row is not None and row['trashed_at'] is not None


def _make_app():
    app = Flask(__name__)
    app.register_blueprint(ai_routes.bp)
    return app


class _FakeResp:
    """假的 urlopen 响应：按行迭代字节流的 SSE 事件。"""

    def __init__(self, lines):
        self._lines = lines

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._lines)


class TestIntentRegex(unittest.TestCase):
    """任务 2：含「怎么/如何」问句的不算意图，真意图触发。"""

    # —— 删除意图 ——
    def test_delete_how_question_not_intent(self):
        for q in ('怎么删除笔记', '如何删除一篇笔记？', '怎么才能删除这篇笔记',
                  '你知道怎么删除笔记吗', '怎样删除笔记', '怎么删笔记'):
            self.assertFalse(user_wants_delete_note(q), q)

    def test_delete_real_intent(self):
        for q in ('帮我删掉《人类》这篇笔记', '删除《人类》', '确认删除',
                  '删掉这篇', '把这篇笔记删了', '确定删吧',
                  # yao 原话（2026-12-02 13:34）：“你可以帮我删掉那篇测试吗？”——
                  # 目标正则须认“那篇”，否则门禁挡住 delete_note，走不通。
                  '你可以帮我删掉那篇测试吗？', '删掉那篇测试',
                  # 这/那对称：“那份”与“这份”同款
                  '删掉那份笔记'):
            self.assertTrue(user_wants_delete_note(q), q)

    def test_delete_how_question_plus_real_instruction(self):
        # 问句分句去掉后，剩下明确的删除指令，仍算意图
        self.assertTrue(user_wants_delete_note('怎么删除笔记？顺便帮我删掉《人类》'))

    def test_delete_vague_still_rejected(self):
        # 光说删、没目标：仍不放行（原有行为不变）
        self.assertFalse(user_wants_delete_note('删掉'))
        self.assertFalse(user_wants_delete_note('不要这篇了'))

    # —— 新建意图 ——
    def test_new_note_how_question_not_intent(self):
        for q in ('怎么新建笔记', '如何新建一篇笔记？', '怎么把内容保存成笔记',
                  '怎样创建笔记', '如何保存成笔记'):
            self.assertFalse(user_wants_new_note(q), q)

    def test_new_note_real_intent(self):
        for q in ('新建一篇笔记', '帮我新建一篇笔记，主题是三角函数',
                  '保存成笔记', '存为笔记', '帮我把这个保存一下'):
            self.assertTrue(user_wants_new_note(q), q)

    def test_new_note_how_question_plus_real_instruction(self):
        self.assertTrue(user_wants_new_note('怎么新建笔记？新建一篇关于三角函数的笔记'))


class TestSuspendHelpers(unittest.TestCase):
    """挂起 helper：note_ref 归一化 + 摘要文案。"""

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.user = {'id': cls.seed['uid1'], 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def test_normalize_pending_args_resolves_ref(self):
        ref = ai_routes._register_note_refs(
            self.seed['uid1'], [{'id': self.seed['nid_del'], 'public_id': 'x'}])[0]
        out = ai_routes._normalize_pending_args(self.user, {'note_ref': ref, 'content': 'x'})
        self.assertNotIn('note_ref', out)
        self.assertEqual(out['note_id'], self.seed['nid_del'])

    def test_normalize_pending_args_keeps_unresolvable_ref(self):
        out = ai_routes._normalize_pending_args(self.user, {'note_ref': 'N999999', 'content': 'x'})
        self.assertEqual(out.get('note_ref'), 'N999999')

    def test_suspend_stores_normalized_args(self):
        ref = ai_routes._register_note_refs(
            self.seed['uid1'], [{'id': self.seed['nid_del'], 'public_id': 'x'}])[0]
        payload = ai_routes._suspend_tool_call(
            self.user, 'sess-1', 'delete_note', {'note_ref': ref}, False, True)
        try:
            row = _fetch_one("SELECT args_json, flags_json FROM ai_tool_confirmations WHERE tool_call_id=%s",
                             (payload['tool_call_id'],))
            self.assertIsNotNone(row)
            args = json.loads(row['args_json'])
            self.assertNotIn('note_ref', args)
            self.assertEqual(args['note_id'], self.seed['nid_del'])
            flags = json.loads(row['flags_json'])
            self.assertTrue(flags['allow_delete_note'])
            self.assertEqual(payload['tool'], 'delete_note')
            self.assertEqual(payload['title'], '人类')
            self.assertEqual(payload['summary'], '删除笔记《人类》')
        finally:
            _db_delete_pending(payload['tool_call_id'])

    def test_pending_tool_summary(self):
        title, summary = ai_routes._pending_tool_summary(
            'save_draft', {'note_id': self.seed['nid_draft']}, self.user)
        self.assertEqual(title, '草稿目标')
        self.assertEqual(summary, '把草稿保存到笔记《草稿目标》')
        title, summary = ai_routes._pending_tool_summary(
            'write_note', {'note_id': self.seed['nid_draft']}, self.user)
        self.assertEqual(summary, '把内容写入笔记《草稿目标》')
        title, summary = ai_routes._pending_tool_summary(
            'delete_note', {'note_id': 999999999}, self.user)
        self.assertIsNone(title)
        self.assertEqual(summary, '删除一篇笔记')


def _db_delete_pending(tool_call_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_tool_confirmations WHERE tool_call_id=%s", (tool_call_id,))
        conn.commit()
    finally:
        conn.close()


class TestToolConfirmEndpoint(unittest.TestCase):
    """POST /api/ai/tool-confirm：确认执行 / 取消 / 404 / 403 / 410 / 400 / 401。"""

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.app = _make_app()
        cls.client = cls.app.test_client()
        cls.user = {'id': cls.seed['uid1'], 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def _auth(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _suspend(self, tool, args, session_id=None, allow_delete=True):
        return ai_routes._suspend_tool_call(
            self.user, session_id, tool, args, False, allow_delete)

    def test_confirm_true_deletes_note(self):
        payload = self._suspend('delete_note', {'note_id': self.seed['nid_del']})
        self.assertTrue(_doc_exists(self.seed['nid_del']))  # 挂起时还没删
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertTrue(body['executed'])
        self.assertIn('已删除笔记《人类》', body['message'])
        self.assertTrue(_doc_trashed(self.seed['nid_del']))

    def test_confirm_false_discards(self):
        payload = self._suspend('save_draft', {'note_id': self.seed['nid_draft'], 'content': '新内容'})
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': False},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertFalse(body['executed'])
        row = _fetch_one("SELECT content FROM doc_drafts WHERE doc_id=%s", (self.seed['nid_draft'],))
        self.assertTrue(row is None or row['content'] != '新内容')

    def test_confirm_true_save_draft(self):
        payload = self._suspend('save_draft', {'note_id': self.seed['nid_draft'], 'content': '# 草稿目标\n新内容。'})
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()['executed'])
        row = _fetch_one("SELECT content FROM doc_drafts WHERE doc_id=%s", (self.seed['nid_draft'],))
        self.assertIsNotNone(row)
        self.assertIn('新内容', row['content'])

    def test_confirm_true_delete_gate_still_applies(self):
        # 挂起时 allow_delete_note=False：确认后门禁仍拒绝，不删
        payload = self._suspend('delete_note', {'note_id': self.seed['nid_draft']}, allow_delete=False)
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertFalse(body['executed'])
        self.assertIn('没有明确要求删除', body['message'])
        self.assertTrue(_doc_exists(self.seed['nid_draft']))

    def test_unknown_tool_call_id_404(self):
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': 'no-such-id', 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.get_json()['error'], 'expired_or_not_found')

    def test_other_user_403(self):
        payload = self._suspend('save_draft', {'note_id': self.seed['nid_draft'], 'content': 'x'})
        try:
            r = self.client.post('/api/ai/tool-confirm', json={
                'tool_call_id': payload['tool_call_id'], 'confirm': True},
                headers=self._auth(self.seed['tok2']))
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.get_json()['error'], 'forbidden')
        finally:
            _db_delete_pending(payload['tool_call_id'])

    def test_wrong_session_403_then_right_session_ok(self):
        payload = self._suspend('save_draft', {'note_id': self.seed['nid_draft'], 'content': 'x'},
                                session_id='sess-A')
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': False, 'session_id': 'sess-B'},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.get_json()['error'], 'forbidden')
        # 记录还在：对的会话可以继续确认（取消）
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': False, 'session_id': 'sess-A'},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()['executed'])

    def test_expired_410(self):
        tcid = secrets.token_hex(16)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO ai_tool_confirmations "
                            "(tool_call_id, user_id, session_id, tool, args_json, flags_json, created_at) "
                            "VALUES (%s, %s, NULL, 'delete_note', '{}', '{}', NOW() - INTERVAL 11 MINUTE)",
                            (tcid, self.seed['uid1']))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/ai/tool-confirm', json={'tool_call_id': tcid, 'confirm': True},
                             headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 410)
        self.assertEqual(r.get_json()['error'], 'expired_or_not_found')
        self.assertIsNone(_fetch_one(
            "SELECT id FROM ai_tool_confirmations WHERE tool_call_id=%s", (tcid,)))

    def test_double_confirm_second_404(self):
        payload = self._suspend('save_draft', {'note_id': self.seed['nid_draft'], 'content': 'x'})
        r1 = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r2.status_code, 404)

    def test_missing_confirm_400(self):
        payload = self._suspend('save_draft', {'note_id': self.seed['nid_draft'], 'content': 'x'})
        try:
            r = self.client.post('/api/ai/tool-confirm', json={'tool_call_id': payload['tool_call_id']},
                                 headers=self._auth(self.seed['tok1']))
            self.assertEqual(r.status_code, 400)
        finally:
            _db_delete_pending(payload['tool_call_id'])

    def test_unauthenticated_401(self):
        r = self.client.post('/api/ai/tool-confirm', json={'tool_call_id': 'x', 'confirm': True})
        self.assertEqual(r.status_code, 401)


class TestSseSuspend(unittest.TestCase):
    """SSE 端到端：模型调 delete_note → 只发 confirm_required、不执行、结束 SSE；
    之后调 tool-confirm 确认才真正删除。"""

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.app = _make_app()
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def test_stream_delete_suspends_then_confirm_executes(self):
        nid = self.seed['nid_del']
        args = json.dumps({'note_id': nid})
        item = {'type': 'function_call', 'call_id': 'call_1', 'name': 'delete_note', 'arguments': args}
        lines = [
            ('data: ' + json.dumps({'type': 'response.output_item.done', 'item': item},
                                   ensure_ascii=False) + '\n').encode('utf-8'),
            b'data: {"type": "response.completed", "response": {"status": "completed"}}\n',
        ]
        fake = _FakeResp(lines)
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
                mock.patch.object(urllib.request, 'urlopen', return_value=fake):
            r = self.client.post('/api/ai/chat', json={
                'question': '帮我删掉《人类》这篇笔记', 'stream': True, 'session_id': 'sess-1'},
                headers={'Authorization': 'Bearer ' + self.seed['tok1']})
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith('data: ')]
        confirms = [e['confirm_required'] for e in events if 'confirm_required' in e]
        self.assertEqual(len(confirms), 1)
        payload = confirms[0]
        self.assertEqual(payload['tool'], 'delete_note')
        self.assertEqual(payload['title'], '人类')
        self.assertEqual(payload['summary'], '删除笔记《人类》')
        # 结束 SSE：没有 done 事件，也没有把执行结果喂回模型
        self.assertFalse(any('done' in e for e in events))
        self.assertFalse(any('tool_call' in e for e in events))
        # 笔记还在，挂起记录在库里
        self.assertTrue(_doc_exists(nid))
        row = _fetch_one("SELECT args_json FROM ai_tool_confirmations WHERE tool_call_id=%s",
                         (payload['tool_call_id'],))
        self.assertIsNotNone(row)
        self.assertEqual(json.loads(row['args_json'])['note_id'], nid)
        # 用户确认后才真正删除
        r2 = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True, 'session_id': 'sess-1'},
            headers={'Authorization': 'Bearer ' + self.seed['tok1']})
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.get_json()['executed'])
        self.assertTrue(_doc_trashed(nid))


if __name__ == '__main__':
    unittest.main()
