# -*- coding: utf-8 -*-
"""MCP 管理面（2026-12-11）定向测试。

覆盖：权限三档只读/可建草稿/可发布默认全开、关掉可建草稿后写工具
被拒、改名、过期设置、一键撤销后 401、撤销后可真删记录、过期后 401、
可发布单独开关且只能发自己草稿、
调用审计查得到且不含笔记全文、越权查别人接入/日志被拒。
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
    token = secrets.token_hex(24)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class TestMcpManagement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcpm' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
                self.u2, self.t2 = _mk_user(cur, self.tag + 'b')
            conn.commit()
        finally:
            conn.close()

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (self.u1, self.u2):
                    cur.execute("DELETE FROM mcp_audit_logs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM note_drafts WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM mcp_tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def auth(self, t=None):
        return {'Authorization': 'Bearer ' + (t or self.t1)}

    def create_client(self, **kw):
        body = {'name': self.tag + '接入'}
        body.update(kw)
        r = self.client.post('/api/mcp/clients', headers=self.auth(), json=body)
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def call_tool(self, name, args, token):
        r = self.client.post('/api/mcp', headers=self.auth(token), json={
            'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': name, 'arguments': args}})
        return r

    def tool_payload(self, name, args, token):
        r = self.call_tool(name, args, token)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        result = r.get_json()['result']
        return result, json.loads(result['content'][0]['text'])

    def test_default_all_on_then_disable_draft(self):
        c = self.create_client()
        self.assertEqual(c['permissions'],
                         {'read': True, 'draft': True,
                          'publish': True, 'pets_submit': False})
        self.assertTrue(c['token'].startswith('zhiyu_'))
        # 默认可建草稿：直接能建
        _, payload = self.tool_payload(
            'create_note', {'title': self.tag + '默认可改', 'content': 'y'},
            c['token'])
        self.assertTrue(payload.get('draft_id'))
        # 列表里不回明文
        r = self.client.get('/api/mcp/clients', headers=self.auth())
        rows = r.get_json()['clients']
        self.assertEqual(len(rows), 1)
        self.assertNotIn('token', rows[0])
        self.assertEqual(rows[0]['status'], 'active')
        self.assertIn('created_at', rows[0])
        # 关掉可建草稿后写工具被拒、读工具照常，可发布不受影响
        r = self.client.patch(f"/api/mcp/clients/{c['id']}",
                              headers=self.auth(),
                              json={'permissions': {'draft': False}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        perms = r.get_json()['client']['permissions']
        self.assertFalse(perms['draft'])
        self.assertTrue(perms['publish'])
        result, payload = self.tool_payload(
            'create_note', {'title': self.tag + '草稿', 'content': '正文'},
            c['token'])
        self.assertTrue(result.get('isError'))
        _, payload = self.tool_payload('list_folders', {}, c['token'])
        self.assertIn('folders', payload)
        # 改名 + 过期
        r = self.client.patch(f"/api/mcp/clients/{c['id']}",
                              headers=self.auth(),
                              json={'name': '新名字', 'expires_days': 30})
        client = r.get_json()['client']
        self.assertEqual(client['name'], '新名字')
        self.assertTrue(client['expires_at'])

    def test_revoke_and_expired_401(self):
        c = self.create_client()
        r = self.client.post(f"/api/mcp/clients/{c['id']}/revoke",
                             headers=self.auth())
        self.assertEqual(r.status_code, 200)
        r = self.call_tool('list_folders', {}, c['token'])
        self.assertEqual(r.status_code, 401)
        # 过期自动失效
        c2 = self.create_client(name='会过期的')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE mcp_tokens SET expires_at=NOW() - INTERVAL 1 HOUR "
                            "WHERE id=%s", (c2['id'],))
            conn.commit()
        finally:
            conn.close()
        r = self.call_tool('list_folders', {}, c2['token'])
        self.assertEqual(r.status_code, 401)
        r = self.client.get('/api/mcp/clients', headers=self.auth())
        by_id = {x['id']: x for x in r.get_json()['clients']}
        self.assertEqual(by_id[c['id']]['status'], 'revoked')
        self.assertEqual(by_id[c2['id']]['status'], 'expired')

    def test_delete_revoked_client(self):
        # yao bug：撤销了删不掉。撤销→删除→列表无此项
        c = self.create_client()
        # 还有效的不能直接删
        r = self.client.delete(f"/api/mcp/clients/{c['id']}",
                               headers=self.auth())
        self.assertEqual(r.status_code, 400)
        r = self.client.post(f"/api/mcp/clients/{c['id']}/revoke",
                             headers=self.auth())
        self.assertEqual(r.status_code, 200)
        # 别人删不了我的
        r = self.client.delete(f"/api/mcp/clients/{c['id']}",
                               headers=self.auth(self.t2))
        self.assertEqual(r.status_code, 404)
        r = self.client.delete(f"/api/mcp/clients/{c['id']}",
                               headers=self.auth())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get('/api/mcp/clients', headers=self.auth())
        self.assertNotIn(c['id'],
                         [x['id'] for x in r.get_json()['clients']])
        # 再删一次 404；过期接入也能删
        r = self.client.delete(f"/api/mcp/clients/{c['id']}",
                               headers=self.auth())
        self.assertEqual(r.status_code, 404)
        c2 = self.create_client(name='过期的')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE mcp_tokens SET expires_at=NOW() - INTERVAL 1 HOUR "
                            "WHERE id=%s", (c2['id'],))
            conn.commit()
        finally:
            conn.close()
        r = self.client.delete(f"/api/mcp/clients/{c2['id']}",
                               headers=self.auth())
        self.assertEqual(r.status_code, 200)

    def test_publish_toggle_and_own_draft_only(self):
        c = self.create_client()
        _, payload = self.tool_payload(
            'create_note', {'title': self.tag + '待发', 'content': '内容'},
            c['token'])
        draft_id = payload['draft_id']
        self.client.patch(f"/api/mcp/clients/{c['id']}", headers=self.auth(),
                          json={'permissions': {'publish': False}})
        result, payload = self.tool_payload(
            'publish_note', {'draft_id': draft_id}, c['token'])
        self.assertTrue(result.get('isError'))  # 可发布关着
        self.client.patch(f"/api/mcp/clients/{c['id']}", headers=self.auth(),
                          json={'permissions': {'publish': True}})
        # 别人的草稿发不了
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_drafts (user_id, title, content) "
                            "VALUES (%s, '他人草稿', 'x')", (self.u2,))
                foreign = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        result, payload = self.tool_payload(
            'publish_note', {'draft_id': foreign}, c['token'])
        self.assertTrue(result.get('isError'))
        self.assertEqual(payload.get('error'), 'not_found')
        # 自己的可以，转正为私有正式笔记，草稿消失
        _, payload = self.tool_payload(
            'publish_note', {'draft_id': draft_id}, c['token'])
        self.assertTrue(payload.get('id'))
        self.assertEqual(payload.get('visibility'), 'private')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM note_drafts WHERE id=%s",
                            (draft_id,))
                self.assertEqual(cur.fetchone()['c'], 0)
                cur.execute("SELECT visibility FROM docs WHERE id=%s",
                            (payload['id'],))
                row = cur.fetchone()
                if row:  # resources 双写口径下 docs 也有行
                    self.assertEqual(row['visibility'], 'private')
        finally:
            conn.close()

    def test_audit_log_no_full_text_and_pagination(self):
        secret = self.tag + '绝密正文' * 20
        c = self.create_client(permissions={'read': True, 'draft': True})
        self.tool_payload('create_note',
                          {'title': self.tag + '标题', 'content': secret},
                          c['token'])
        self.tool_payload('search_notes', {'query': self.tag}, c['token'])
        r = self.client.get('/api/mcp/audit', headers=self.auth())
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(data['retention_days'], 90)
        self.assertGreaterEqual(data['total'], 2)
        blob = json.dumps(data, ensure_ascii=False)
        self.assertNotIn(secret, blob)
        self.assertNotIn('绝密正文', blob)
        tools = [x['tool_name'] for x in data['logs']]
        self.assertIn('create_note', tools)
        for x in data['logs']:
            self.assertIn('duration_ms', x)
            self.assertIn('success', x)
        # 按接入筛选 + 分页
        r = self.client.get(f"/api/mcp/audit?client_id={c['id']}&page=1&page_size=1",
                            headers=self.auth())
        data = r.get_json()
        self.assertEqual(len(data['logs']), 1)
        self.assertGreaterEqual(data['total'], 2)

    def test_cannot_touch_others_client_or_audit(self):
        c = self.create_client()
        # 别人改名/撤销/查日志都拒
        r = self.client.patch(f"/api/mcp/clients/{c['id']}",
                              headers=self.auth(self.t2),
                              json={'name': '偷改'})
        self.assertEqual(r.status_code, 404)
        r = self.client.post(f"/api/mcp/clients/{c['id']}/revoke",
                             headers=self.auth(self.t2))
        self.assertEqual(r.status_code, 404)
        r = self.client.get(f"/api/mcp/audit?client_id={c['id']}",
                            headers=self.auth(self.t2))
        self.assertEqual(r.status_code, 404)
        # 别人的列表里没有我的接入，日志里也没有我的记录
        self.tool_payload('list_folders', {}, c['token'])
        r = self.client.get('/api/mcp/clients', headers=self.auth(self.t2))
        self.assertEqual(r.get_json()['clients'], [])
        r = self.client.get('/api/mcp/audit', headers=self.auth(self.t2))
        self.assertEqual(r.get_json()['total'], 0)


if __name__ == '__main__':
    unittest.main()
