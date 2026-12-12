# -*- coding: utf-8 -*-
"""MCP 破坏性确认真实路径（2026-12-12）：删除类工具不直接执行。

MCP 调 delete_note/delete_flashcard/delete_question → 只生成待确认、
数据还在 → 本人在 App 接口批准才真删 / 拒绝、过期不执行；
重复批准幂等；非本人看不到也批不了；审计记全程；
改已发布（update_note）仍直接生效不确认（yao 定案边界）。
"""
import json
import secrets
import unittest

from db import get_conn


def _mk_user(cur, name):
    cur.execute(
        "INSERT INTO users (username, email, password_hash, nickname, role, points) "
        "VALUES (%s, %s, 'x', %s, 'user', 0)",
        (name, f'{name}@t.local', name))
    uid = cur.lastrowid
    token = secrets.token_hex(16)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class TestMcpConfirm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcpc' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
                self.u2, self.t2 = _mk_user(cur, self.tag + 'b')
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, version) VALUES ('笔记', %s, %s, %s, "
                    "'正文', %s, 'private', 1)",
                    (self.tag + '要删的笔记', self.tag + '-slug',
                     self.tag + 'pid', self.u1))
                self.doc_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO flashcards (user_id, front, back, source, "
                    "next_review_at) VALUES (%s, %s, '背面', 'ai', NOW())",
                    (self.u1, self.tag + '闪卡正面'))
                self.card_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO questions (owner_id, stem, qtype, options, "
                    "answer) VALUES (%s, %s, 'single', "
                    "'[{\"key\": \"A\", \"text\": \"甲\"}]', '\"A\"')",
                    (self.u1, self.tag + '要删的题干'))
                self.qid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/mcp/clients',
                             headers={'Authorization': 'Bearer ' + self.t1},
                             json={'name': self.tag + '助手'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.mcp_token = r.get_json()['token']

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (self.u1, self.u2):
                    for sql in (
                        "DELETE FROM mcp_confirmations WHERE user_id=%s",
                        "DELETE FROM mcp_audit_logs WHERE user_id=%s",
                        "DELETE FROM mcp_tokens WHERE user_id=%s",
                        "DELETE FROM questions WHERE owner_id=%s",
                        "DELETE FROM flashcards WHERE user_id=%s",
                        "DELETE FROM tokens WHERE user_id=%s",
                    ):
                        cur.execute(sql, (uid,))
                cur.execute("DELETE FROM docs WHERE id=%s", (self.doc_id,))
                cur.execute("DELETE FROM resources WHERE id=%s",
                            (self.doc_id,))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    def tool(self, name, args, token=None):
        r = self.client.post(
            '/api/mcp',
            headers={'Authorization': 'Bearer ' + (token or self.mcp_token)},
            json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                  'params': {'name': name, 'arguments': args}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        result = r.get_json()['result']
        return result, json.loads(result['content'][0]['text'])

    def scalar(self, sql, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                row = cur.fetchone()
                return list(row.values())[0] if row else None
        finally:
            conn.close()

    def confirmations(self, token=None, status=None):
        url = '/api/mcp/confirmations'
        if status:
            url += '?status=' + status
        r = self.client.get(url, headers={
            'Authorization': 'Bearer ' + (token or self.t1)})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def decide(self, cid, verb, token=None):
        return self.client.post(
            f'/api/mcp/confirmations/{cid}/{verb}',
            headers={'Authorization': 'Bearer ' + (token or self.t1)})

    def test_delete_note_pending_then_approve_trashes(self):
        _, payload = self.tool('delete_note', {'doc_id': self.doc_id})
        self.assertEqual(payload.get('status'), 'pending_confirmation',
                         payload)
        cid = payload['confirmation_id']
        # 未批准：笔记还在、没进回收站
        self.assertIsNone(self.scalar(
            "SELECT trashed_at FROM docs WHERE id=%s", (self.doc_id,)))
        # 本人列表能看到谁要删什么；别人看不到
        mine = self.confirmations()
        self.assertEqual(mine['pending_count'], 1)
        item = mine['confirmations'][0]
        self.assertEqual(item['id'], cid)
        self.assertEqual(item['action'], 'delete_note')
        self.assertEqual(item['client_name'], self.tag + '助手')
        self.assertIn(self.tag + '要删的笔记', item['summary'])
        self.assertEqual(self.confirmations(token=self.t2)['pending_count'], 0)
        # 别人批不了
        self.assertEqual(self.decide(cid, 'approve', self.t2).status_code, 404)
        self.assertIsNone(self.scalar(
            "SELECT trashed_at FROM docs WHERE id=%s", (self.doc_id,)))
        # 本人批准：真进回收站
        r = self.decide(cid, 'approve')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertTrue(r.get_json()['executed'])
        self.assertIsNotNone(self.scalar(
            "SELECT trashed_at FROM docs WHERE id=%s", (self.doc_id,)))
        # 重复批准幂等：不再执行、仍 200
        r2 = self.decide(cid, 'approve')
        self.assertEqual(r2.status_code, 200)
        self.assertFalse(r2.get_json()['executed'])
        self.assertEqual(r2.get_json()['confirmation']['status'], 'approved')
        # 待确认列表清空
        self.assertEqual(self.confirmations()['pending_count'], 0)
        # 审计：调用 + 批准都在
        tools = self.scalar(
            "SELECT GROUP_CONCAT(tool_name) FROM mcp_audit_logs "
            "WHERE user_id=%s", (self.u1,)) or ''
        self.assertIn('delete_note', tools)
        self.assertIn('confirmation_approve', tools)

    def test_delete_flashcard_reject_keeps_card(self):
        _, payload = self.tool('delete_flashcard',
                               {'card_id': self.card_id})
        cid = payload['confirmation_id']
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM flashcards WHERE id=%s",
            (self.card_id,)), 1)
        r = self.decide(cid, 'reject')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM flashcards WHERE id=%s",
            (self.card_id,)), 1)
        # 拒绝后再批准不执行
        r2 = self.decide(cid, 'approve')
        self.assertEqual(r2.status_code, 409)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM flashcards WHERE id=%s",
            (self.card_id,)), 1)
        tools = self.scalar(
            "SELECT GROUP_CONCAT(tool_name) FROM mcp_audit_logs "
            "WHERE user_id=%s", (self.u1,)) or ''
        self.assertIn('confirmation_reject', tools)

    def test_delete_question_expired_never_executes(self):
        _, payload = self.tool('delete_question',
                               {'question_id': self.qid})
        cid = payload['confirmation_id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE mcp_confirmations SET expires_at="
                            "NOW() - INTERVAL 1 HOUR WHERE id=%s", (cid,))
            conn.commit()
        finally:
            conn.close()
        # 过期后列表不再算待确认
        self.assertEqual(self.confirmations()['pending_count'], 0)
        r = self.decide(cid, 'approve')
        self.assertEqual(r.status_code, 410)
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM questions WHERE id=%s", (self.qid,)), 1)

    def test_delete_question_approve_executes(self):
        _, payload = self.tool('delete_question',
                               {'question_id': self.qid})
        r = self.decide(payload['confirmation_id'], 'approve')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self.scalar(
            "SELECT COUNT(*) FROM questions WHERE id=%s", (self.qid,)), 0)

    def test_duplicate_request_reuses_pending(self):
        _, p1 = self.tool('delete_note', {'doc_id': self.doc_id})
        _, p2 = self.tool('delete_note', {'doc_id': self.doc_id})
        self.assertEqual(p1['confirmation_id'], p2['confirmation_id'])
        self.assertEqual(self.confirmations()['pending_count'], 1)

    def test_others_note_not_found_no_confirmation(self):
        _, payload = self.tool('delete_note', {'doc_id': 999999999})
        self.assertEqual(payload.get('error'), 'not_found')
        self.assertEqual(self.confirmations()['pending_count'], 0)

    def test_draft_off_refuses_delete(self):
        r = self.client.post(
            '/api/mcp/clients',
            headers={'Authorization': 'Bearer ' + self.t1},
            json={'name': self.tag + '只读',
                  'permissions': {'read': True, 'draft': False,
                                  'publish': False, 'pets_submit': False}})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        _, payload = self.tool('delete_note', {'doc_id': self.doc_id},
                               token=r.get_json()['token'])
        self.assertIn('error', payload)
        self.assertEqual(self.confirmations()['pending_count'], 0)

    def test_update_note_still_direct_no_confirmation(self):
        _, payload = self.tool('update_note', {
            'doc_id': self.doc_id, 'content': '改完直接生效的新正文'})
        self.assertNotIn('error', payload, payload)
        self.assertEqual(self.scalar(
            "SELECT content FROM docs WHERE id=%s", (self.doc_id,)),
            '改完直接生效的新正文')
        self.assertEqual(self.confirmations()['pending_count'], 0)


if __name__ == '__main__':
    unittest.main()
