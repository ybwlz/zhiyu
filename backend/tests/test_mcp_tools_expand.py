# -*- coding: utf-8 -*-
"""MCP 工具扩容（2026-12-12）真实路径测试。

覆盖：AI 改已发布直接生效（旧版进快照、记审计）→ 历史回退；
已有未发布草稿时拒绝覆盖；关掉可建草稿后写工具全拒、读照常；
出题入库（坏题跳过）；闪卡/计划/合集/收藏工具通；别人的数据碰不到。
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


class TestMcpToolsExpand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        from routes.docs_routes import bp as docs_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        app.register_blueprint(docs_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcpx' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
                self.u2, self.t2 = _mk_user(cur, self.tag + 'b')
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, version) VALUES ('笔记', %s, %s, %s, "
                    "%s, %s, 'private', 1)",
                    (self.tag + '已发布', self.tag + '-slug',
                     self.tag + 'pid', '第一段\n第二段旧内容\n第三段',
                     self.u1))
                self.doc_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/mcp/clients',
                             headers={'Authorization': 'Bearer ' + self.t1},
                             json={'name': self.tag + '接入'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        body = r.get_json()
        self.client_id = body['id']
        self.mcp_token = body['token']
        # 默认三档全开（只读/可建草稿/可发布）
        self.assertEqual(body['permissions'],
                         {'read': True, 'draft': True, 'publish': True,
                          'pets_submit': False})

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (self.u1, self.u2):
                    for sql in (
                        "DELETE FROM mcp_audit_logs WHERE user_id=%s",
                        "DELETE FROM mcp_tokens WHERE user_id=%s",
                        "DELETE FROM note_drafts WHERE user_id=%s",
                        "DELETE FROM questions WHERE owner_id=%s",
                        "DELETE FROM flashcards WHERE user_id=%s",
                        "DELETE FROM plans WHERE user_id=%s",
                        "DELETE FROM note_favorites WHERE user_id=%s",
                        "DELETE FROM tokens WHERE user_id=%s",
                    ):
                        cur.execute(sql, (uid,))
                    cur.execute(
                        "DELETE i FROM note_series_items i JOIN note_series s "
                        "ON s.id=i.series_id WHERE s.user_id=%s", (uid,))
                    cur.execute("DELETE FROM note_series WHERE user_id=%s",
                                (uid,))
                cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s",
                            (self.doc_id,))
                cur.execute("DELETE FROM doc_versions WHERE doc_id=%s",
                            (self.doc_id,))
                cur.execute("DELETE FROM docs WHERE id=%s", (self.doc_id,))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    def auth(self, t=None):
        return {'Authorization': 'Bearer ' + (t or self.t1)}

    def tool(self, name, args, token=None):
        r = self.client.post(
            '/api/mcp', headers=self.auth(token or self.mcp_token), json={
                'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                'params': {'name': name, 'arguments': args}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        result = r.get_json()['result']
        return result, json.loads(result['content'][0]['text'])

    def live_content(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT content, version FROM docs WHERE id=%s",
                            (self.doc_id,))
                return cur.fetchone()
        finally:
            conn.close()

    def test_update_note_direct_snapshot_restore(self):
        # AI 改已发布：直接生效，不用确认（yao 2026-12-12 定）
        _, p = self.tool('update_note', {
            'doc_id': self.doc_id,
            'content': '第一段\n第二段新内容\n第三段\n第四段新增'})
        self.assertEqual(p['status'], 'updated')
        self.assertEqual(p['version'], 2)
        self.assertGreaterEqual(p['added_lines'], 1)
        live = self.live_content()
        self.assertIn('新内容', live['content'])
        self.assertEqual(live['version'], 2)
        # 调用记了审计
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM mcp_audit_logs "
                            "WHERE user_id=%s AND tool_name='update_note'",
                            (self.u1,))
                self.assertGreaterEqual(cur.fetchone()['c'], 1)
                # 旧版进快照
                cur.execute("SELECT content FROM doc_versions "
                            "WHERE doc_id=%s", (self.doc_id,))
                rows = cur.fetchall()
                self.assertEqual(len(rows), 1)
                self.assertIn('旧内容', rows[0]['content'])
                # 用户自己留了未发布草稿时 AI 再改被拒（不覆盖）
                cur.execute("INSERT INTO doc_drafts (doc_id, content) "
                            "VALUES (%s, '我自己没写完的')", (self.doc_id,))
            conn.commit()
        finally:
            conn.close()
        result, p = self.tool('update_note', {
            'doc_id': self.doc_id, 'content': '完全另一版'})
        self.assertTrue(result.get('isError'))
        self.assertTrue(p.get('pending_draft'))
        self.assertIn('新内容', self.live_content()['content'])
        _, p = self.tool('list_pending_edits', {})
        self.assertEqual(p['count'], 1)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s",
                            (self.doc_id,))
            conn.commit()
        finally:
            conn.close()
        # 历史快照可回退，回退前当前版也进快照
        r = self.client.get(f'/api/docs/{self.doc_id}/versions',
                            headers=self.auth(self.t2))
        self.assertEqual(r.status_code, 404)
        r = self.client.get(f'/api/docs/{self.doc_id}/versions',
                            headers=self.auth())
        versions = r.get_json()['versions']
        self.assertEqual(len(versions), 1)
        r = self.client.post(
            f"/api/docs/{self.doc_id}/versions/{versions[0]['id']}/restore",
            headers=self.auth())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn('旧内容', self.live_content()['content'])
        r = self.client.get(f'/api/docs/{self.doc_id}/versions',
                            headers=self.auth())
        self.assertEqual(len(r.get_json()['versions']), 2)

    def test_draft_off_blocks_writes(self):
        r = self.client.patch(f'/api/mcp/clients/{self.client_id}',
                              headers=self.auth(),
                              json={'permissions': {'draft': False}})
        self.assertEqual(r.status_code, 200)
        for name, args in (
                ('update_note',
                 {'doc_id': self.doc_id, 'content': 'x'}),
                ('create_questions', {'questions': [
                    {'stem': '1+1=?', 'qtype': 'blank', 'answer': '2'}]}),
                ('create_plan', {'title': 'p', 'target_value': 10}),
                ('favorite_note', {'doc_id': self.doc_id})):
            result, p = self.tool(name, args)
            self.assertTrue(result.get('isError'), name)
            self.assertIn('可建草稿', p.get('error', ''))
        # 读照常
        _, p = self.tool('list_plans', {})
        self.assertIn('plans', p)
        # 线上没被动过
        self.assertIn('旧内容', self.live_content()['content'])

    def test_create_questions_and_study_tools(self):
        _, p = self.tool('create_questions', {
            'source_note_id': self.doc_id,
            'questions': [
                {'stem': '第二段讲的是什么？', 'qtype': 'single',
                 'options': [{'key': 'A', 'text': '旧内容'},
                             {'key': 'B', 'text': '别的'}],
                 'answer': 'A', 'explanation': '第二段就是旧内容。',
                 'source_quote': '第二段旧内容'},
                {'stem': '填空：第一段后面是____', 'qtype': 'blank',
                 'answer': '第二段旧内容', 'explanation': '顺序如此。'},
                {'stem': '坏题没答案', 'qtype': 'single',
                 'options': [{'key': 'A', 'text': 'x'},
                             {'key': 'B', 'text': 'y'}],
                 'answer': 'Z'},
            ]})
        self.assertEqual(p['created'], 2, p)
        self.assertEqual(len(p['skipped']), 1)
        _, p = self.tool('list_questions', {})
        self.assertEqual(p['total'], 2)
        _, p = self.tool('get_attempts', {})
        self.assertEqual(p['total'], 0)
        _, p = self.tool('get_wrong_book', {})
        self.assertEqual(p['count'], 0)
        # 闪卡
        _, p = self.tool('create_flashcards', {
            'source_note_id': self.doc_id,
            'cards': [{'front': '第二段内容？', 'back': '旧内容'},
                      {'front': '', 'back': '坏卡'}]})
        self.assertEqual(p['created'], 1)
        card_id = p['created_ids'][0]
        _, p = self.tool('list_flashcards', {'due_only': True})
        self.assertEqual(p['due'], 1)
        _, p = self.tool('grade_flashcard',
                         {'card_id': card_id, 'grade': 'good'})
        self.assertEqual(p['interval_days'], 3)
        # 计划 + 专注
        _, p = self.tool('create_plan', {
            'title': self.tag + '计划', 'target_type': 'minutes',
            'target_value': 300, 'doc_id': self.doc_id})
        plan_id = p['plan_id']
        _, p = self.tool('update_plan',
                         {'plan_id': plan_id, 'current_value': 60})
        self.assertEqual(p['plan_id'], plan_id)
        _, p = self.tool('list_plans', {})
        self.assertEqual(p['plans'][0]['current_value'], 60)
        _, p = self.tool('get_focus_stats', {})
        self.assertIn('today', p)
        # 合集 + 收藏
        _, p = self.tool('create_series', {'title': self.tag + '合集'})
        sid = p['series_id']
        _, p = self.tool('add_to_series',
                         {'series_id': sid, 'doc_id': self.doc_id})
        self.assertTrue(p['added'])
        _, p = self.tool('add_to_series',
                         {'series_id': sid, 'doc_id': self.doc_id})
        self.assertEqual(p['chapter_count'], 1)
        _, p = self.tool('favorite_note', {'doc_id': self.doc_id})
        self.assertTrue(p['favorited'])
        _, p = self.tool('list_favorites', {})
        self.assertEqual(p['count'], 1)
        # 别人的笔记改不了、收藏不了私有
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, version) VALUES ('笔记','他人',%s,%s,"
                    "'秘密',%s,'private',1)",
                    (self.tag + '-other', self.tag + 'opid', self.u2))
                other_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        try:
            result, p = self.tool('update_note',
                                  {'doc_id': other_id, 'content': '篡改'})
            self.assertTrue(result.get('isError'))
            self.assertEqual(p.get('error'), 'not_found')
            result, p = self.tool('favorite_note', {'doc_id': other_id})
            self.assertTrue(result.get('isError'))
        finally:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM docs WHERE id=%s", (other_id,))
                conn.commit()
            finally:
                conn.close()


if __name__ == '__main__':
    unittest.main()
