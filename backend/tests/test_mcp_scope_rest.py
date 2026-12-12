# -*- coding: utf-8 -*-
"""MCP 文件夹作用域剩余工具：publish/favorite/series/出题抽卡来源/
计划绑定/列表类（合集章节、收藏、最近笔记、待发布编辑）限定后
只认选定文件夹内自己的笔记，夹外/别人公开一律 not_found 或不出现；
未限定令牌行为不变。"""
import json
import secrets
import unittest

from db import get_conn, init_db
from tests.test_mcp_folder_scope import _mk_user


class TestMcpScopeRest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mr' + secrets.token_hex(3)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
                self.u2, self.t2 = _mk_user(cur, self.tag + 'b')
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s,%s)",
                            (self.u1, self.tag + '允许夹'))
                self.fa = cur.lastrowid
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s,%s)",
                            (self.u1, self.tag + '禁区夹'))
                self.fb = cur.lastrowid
                self.docs = {}
                for key, fid, uid, vis in (
                        ('a', self.fa, self.u1, 'private'),
                        ('b', self.fb, self.u1, 'private'),
                        ('c', None, self.u2, 'public')):
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, content, "
                        "user_id, visibility, version, folder_id) VALUES "
                        "('笔记', %s, %s, %s, %s, %s, %s, 1, %s)",
                        (self.tag + key + '笔记', self.tag + '-' + key,
                         self.tag + 'pid' + key, self.tag + '正文' + key,
                         uid, vis, fid))
                    self.docs[key] = cur.lastrowid
                # 草稿：允许夹 / 禁区夹 / 未分类
                self.drafts = {}
                for key, fid in (('a', self.fa), ('b', self.fb), ('n', None)):
                    cur.execute(
                        "INSERT INTO note_drafts (user_id, title, content, "
                        "folder_id) VALUES (%s,%s,%s,%s)",
                        (self.u1, self.tag + '草稿' + key, '内容', fid))
                    self.drafts[key] = cur.lastrowid
                # 合集含 a、b 两章；收藏 a、b、c；b 有待发布编辑
                cur.execute("INSERT INTO note_series (user_id, title) "
                            "VALUES (%s,%s)", (self.u1, self.tag + '合集'))
                self.series = cur.lastrowid
                for i, key in enumerate(('a', 'b')):
                    cur.execute(
                        "INSERT INTO note_series_items (series_id, doc_id, "
                        "sort_order) VALUES (%s,%s,%s)",
                        (self.series, self.docs[key], i))
                for key in ('a', 'b', 'c'):
                    cur.execute("INSERT INTO note_favorites (user_id, doc_id) "
                                "VALUES (%s,%s)", (self.u1, self.docs[key]))
                for key in ('a', 'b'):
                    cur.execute(
                        "INSERT INTO doc_drafts (doc_id, title, content) "
                        "VALUES (%s,%s,'改稿')",
                        (self.docs[key], self.tag + key + '笔记'))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/mcp/clients',
                             headers={'Authorization': 'Bearer ' + self.t1},
                             json={'name': self.tag + '助手'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        body = r.get_json()
        self.mcp_token = body['token']
        self.client_id = body['id']

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_series_items WHERE series_id=%s",
                            (self.series,))
                cur.execute("DELETE FROM note_series WHERE user_id=%s",
                            (self.u1,))
                cur.execute("DELETE FROM note_favorites WHERE user_id=%s",
                            (self.u1,))
                cur.execute("DELETE FROM doc_drafts WHERE doc_id IN (%s,%s)",
                            (self.docs['a'], self.docs['b']))
                for sql in (
                        "DELETE FROM questions WHERE owner_id=%s",
                        "DELETE FROM flashcards WHERE user_id=%s",
                        "DELETE FROM plans WHERE user_id=%s",
                        "DELETE FROM mcp_confirmations WHERE user_id=%s",
                        "DELETE FROM mcp_audit_logs WHERE user_id=%s",
                        "DELETE FROM mcp_tokens WHERE user_id=%s",
                        "DELETE FROM note_drafts WHERE user_id=%s",
                        "DELETE FROM tokens WHERE user_id=%s"):
                    cur.execute(sql, (self.u1,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (self.u2,))
                cur.execute("DELETE FROM docs WHERE user_id IN (%s,%s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM resources WHERE user_id IN (%s,%s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM folders WHERE user_id=%s", (self.u1,))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    def call(self, name, args):
        r = self.client.post(
            '/api/mcp',
            headers={'Authorization': 'Bearer ' + self.mcp_token},
            json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                  'params': {'name': name, 'arguments': args}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return json.loads(r.get_json()['result']['content'][0]['text'])

    def limit_to_a(self):
        r = self.client.patch(
            f'/api/mcp/clients/{self.client_id}',
            headers={'Authorization': 'Bearer ' + self.t1},
            json={'folder_ids': [self.fa]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_unlimited_unchanged(self):
        out = self.call('favorite_note', {'doc_id': self.docs['c']})
        self.assertTrue(out.get('favorited'))
        out = self.call('list_favorites', {})
        self.assertEqual(out.get('count'), 3)
        out = self.call('publish_note', {'draft_id': self.drafts['n']})
        self.assertIn('id', out)

    def test_publish_and_favorite_blocked_outside(self):
        self.limit_to_a()
        for key in ('b', 'n'):
            out = self.call('publish_note', {'draft_id': self.drafts[key]})
            self.assertEqual(out.get('error'), 'not_found', key)
        out = self.call('publish_note', {'draft_id': self.drafts['a']})
        self.assertIn('id', out)
        for key in ('b', 'c'):
            out = self.call('favorite_note', {'doc_id': self.docs[key]})
            self.assertEqual(out.get('error'), 'not_found', key)
        out = self.call('favorite_note', {'doc_id': self.docs['a']})
        self.assertTrue(out.get('favorited'))

    def test_series_blocked_and_filtered(self):
        self.limit_to_a()
        out = self.call('add_to_series', {'series_id': self.series,
                                          'doc_id': self.docs['b']})
        self.assertEqual(out.get('error'), 'not_found')
        out = self.call('reorder_series',
                        {'series_id': self.series,
                         'doc_ids': [self.docs['b'], self.docs['a']]})
        self.assertEqual(out.get('error'), 'not_found')
        out = self.call('list_series', {})
        text = json.dumps(out, ensure_ascii=False)
        self.assertIn(self.tag + 'a笔记', text)
        self.assertNotIn(self.tag + 'b笔记', text)

    def test_source_and_plan_blocked_outside(self):
        self.limit_to_a()
        q = [{'stem': '水的化学式是____。', 'qtype': 'blank',
              'answer': 'H2O'}]
        for key in ('b', 'c'):
            out = self.call('create_questions',
                            {'questions': q,
                             'source_note_id': self.docs[key]})
            self.assertEqual(out.get('error'), 'not_found', key)
        out = self.call('create_questions',
                        {'questions': q, 'source_note_id': self.docs['a']})
        self.assertEqual(out.get('created'), 1, out)
        out = self.call('create_flashcards',
                        {'cards': [{'front': 'f', 'back': 'b'}],
                         'source_note_id': self.docs['b']})
        self.assertEqual(out.get('error'), 'not_found')
        out = self.call('create_flashcards',
                        {'cards': [{'front': 'f', 'back': 'b'}],
                         'source_note_id': self.docs['a']})
        self.assertEqual(out.get('created'), 1, out)
        out = self.call('create_plan',
                        {'title': '计划', 'target_value': 10,
                         'doc_id': self.docs['b']})
        self.assertEqual(out.get('error'), 'not_found')
        out = self.call('create_plan',
                        {'title': '计划', 'target_value': 10,
                         'doc_id': self.docs['a']})
        self.assertIn('plan_id', out)

    def test_lists_filtered(self):
        self.limit_to_a()
        out = self.call('list_favorites', {})
        ids = [r['doc_id'] for r in out.get('favorites') or []]
        self.assertEqual(ids, [self.docs['a']])
        out = self.call('list_pending_edits', {})
        ids = [r['doc_id'] for r in out.get('pending_edits') or []]
        self.assertEqual(ids, [self.docs['a']])
        out = self.call('get_daily_digest', {})
        text = json.dumps(out, ensure_ascii=False)
        self.assertNotIn(self.tag + 'b笔记', text)


if __name__ == '__main__':
    unittest.main()
