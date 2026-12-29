# -*- coding: utf-8 -*-
"""后端盲区第七组（2026-12-29）：mcp 余下 + admin 路由核真。

真走发现的假成功/500/类型混淆：
- admin unban、删笔记对不存在的对象回 200 假成功；
- admin 通知 target 传整数 500、传字典按 key 发、传字符串逐字符拆
  （生产上会发给个位数 id 的真用户）；
- admin 管理员 perms 传整数 500、传字符串静默变空权限、传字典按 key 授；
- admin 合集隐藏/商品上下架：hidden/active 传 "false" 反着生效、
  不传字段默认恢复展示/下架（误触即改状态）；
- MCP 新建接入 permissions 传非对象（如 "readonly"）被忽略、默认全开；
- MCP expires_days 传 true/1.9 被截断成 1 天；
- MCP JSON-RPC method 非字符串、params 非对象直接 500；
  arguments 非对象被当空参数真执行工具；
- MCP 改名传字典把 "{'x': 1}" 存成名字；权限开关传 "false" 反着开；
- MCP 配对 client_name 传字典/列表存成 Python repr，
  permissions 传 "false" 反着申请到发布权。

跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest
tests/test_be_blind7_mcp_admin_1229.py -v（本地 MariaDB，自建自清）。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Blind7Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(3)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                specs = [('admin', 'admin', None),
                         ('mod', 'moderator',
                          '["users","coins","notes","admins","notices"]'),
                         ('plain', 'user', None),
                         ('victim', 'user', None)]
                for tag, role, perms in specs:
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " email, email_verified, public_id, role, points,"
                        " admin_perms) VALUES (%s,%s,%s,%s,1,%s,%s,100,%s)",
                        (f'b7-{tag}-{cls.suffix}',
                         generate_password_hash('x'), f'盲七{tag}',
                         f'b7-{tag}-{cls.suffix}@example.com',
                         secrets.token_hex(8), role, perms))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at)"
                        " VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[tag] = {
                        'id': uid,
                        'headers': {'Authorization': 'Bearer ' + tok}}
                cur.execute(
                    "INSERT INTO note_series (user_id, title) VALUES (%s,%s)",
                    (cls.users['victim']['id'], 'b7-series-' + cls.suffix))
                cls.series_id = cur.lastrowid
                cls.goods_id = 910000 + int(cls.suffix, 16) % 80000
                cur.execute(
                    "INSERT INTO mall_goods (id,name,`desc`,cost,type,sku,"
                    "active) VALUES (%s,%s,'d',10,'x',%s,1)",
                    (cls.goods_id, 'b7-goods-' + cls.suffix,
                     'b7-' + cls.suffix))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_series WHERE id=%s",
                            (cls.series_id,))
                cur.execute("DELETE FROM mall_goods WHERE id=%s",
                            (cls.goods_id,))
                cur.execute(
                    "DELETE FROM mcp_pairings WHERE client_name LIKE %s",
                    ('b7-pair-%',))
                for u in cls.users.values():
                    uid = u['id']
                    for t, col in (('mcp_audit_logs', 'user_id'),
                                   ('mcp_tokens', 'user_id'),
                                   ('point_logs', 'user_id'),
                                   ('admin_logs', 'admin_id'),
                                   ('notifications', 'user_id'),
                                   ('notifications', 'actor_id'),
                                   ('tokens', 'user_id')):
                        cur.execute(
                            f"DELETE FROM {t} WHERE {col}=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    @property
    def A(self):
        return self.users['admin']['headers']

    @property
    def M(self):
        return self.users['mod']['headers']

    @property
    def P(self):
        return self.users['plain']['headers']

    def _scalar(self, sql, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                row = cur.fetchone()
                return list(row.values())[0] if row else None
        finally:
            conn.close()

    # ── admin 假成功 ──────────────────────────────────────────────
    def test_unban_nonexistent_404(self):
        r = self.client.post('/api/admin/users/99999999/unban',
                             headers=self.A)
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))

    def test_delete_doc_nonexistent_404(self):
        r = self.client.delete('/api/admin/docs/99999999', headers=self.A)
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))

    # ── admin 通知 target 类型 ────────────────────────────────────
    def test_notice_target_must_be_all_or_list(self):
        vid = self.users['victim']['id']
        before = self._scalar(
            "SELECT COUNT(*) FROM notifications WHERE user_id=%s", (vid,))
        for bad in (vid, str(vid), {str(vid): 1}, True):
            r = self.client.post('/api/admin/notices', headers=self.A,
                                 json={'target': bad, 'content': '盲七'})
            self.assertEqual(r.status_code, 400,
                             (bad, r.get_data(as_text=True)))
        after = self._scalar(
            "SELECT COUNT(*) FROM notifications WHERE user_id=%s", (vid,))
        self.assertEqual(before, after)
        r = self.client.post('/api/admin/notices', headers=self.A,
                             json={'target': [vid], 'content': '盲七真发'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['sent'], 1)

    # ── admin 管理员 perms 类型 + 站长保护 ────────────────────────
    def test_managers_perms_must_be_list(self):
        vid = self.users['victim']['id']
        for bad in (123, 'users', {'users': 1}):
            r = self.client.post('/api/admin/managers', headers=self.A,
                                 json={'user_id': vid, 'role': 'moderator',
                                       'perms': bad})
            self.assertEqual(r.status_code, 400,
                             (bad, r.get_data(as_text=True)))
        role = self._scalar("SELECT role FROM users WHERE id=%s", (vid,))
        self.assertEqual(role, 'user')

    def test_mod_cannot_demote_or_ban_admin(self):
        aid = self.users['admin']['id']
        vid = self.users['victim']['id']
        r = self.client.post('/api/admin/managers', headers=self.M,
                             json={'user_id': aid, 'role': 'user'})
        self.assertEqual(r.status_code, 403)
        r = self.client.post('/api/admin/managers', headers=self.M,
                             json={'user_id': vid, 'role': 'moderator',
                                   'perms': ['admins']})
        self.assertEqual(r.status_code, 403)
        r = self.client.post(f'/api/admin/users/{aid}/ban', headers=self.M)
        self.assertEqual(r.status_code, 403)
        r = self.client.delete(f'/api/admin/users/{aid}', headers=self.M)
        self.assertEqual(r.status_code, 403)

    # ── admin 开关字段严格布尔 ────────────────────────────────────
    def test_series_hide_requires_bool(self):
        sid = self.series_id
        for body in ({'hidden': 'false'}, {'hidden': '0'}, {}):
            r = self.client.post(f'/api/admin/series/{sid}/hide',
                                 headers=self.A, json=body)
            self.assertEqual(r.status_code, 400,
                             (body, r.get_data(as_text=True)))
        hidden = self._scalar(
            "SELECT COALESCE(hidden,0) FROM note_series WHERE id=%s",
            (sid,))
        self.assertEqual(hidden, 0)
        r = self.client.post(f'/api/admin/series/{sid}/hide',
                             headers=self.A, json={'hidden': True})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()['hidden'])
        r = self.client.post(f'/api/admin/series/{sid}/hide',
                             headers=self.A, json={'hidden': False})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()['hidden'])

    def test_mall_active_requires_bool(self):
        gid = self.goods_id
        for body in ({'active': 'false'}, {}):
            r = self.client.post(f'/api/admin/mall/goods/{gid}/active',
                                 headers=self.A, json=body)
            self.assertEqual(r.status_code, 400,
                             (body, r.get_data(as_text=True)))
        active = self._scalar(
            "SELECT active FROM mall_goods WHERE id=%s", (gid,))
        self.assertEqual(active, 1)

    def test_admin_unauth_and_plain_no_leak(self):
        self.assertEqual(self.client.get('/api/admin/stats').status_code,
                         401)
        self.assertEqual(
            self.client.get('/api/admin/users', headers=self.P).status_code,
            403)
        self.assertEqual(
            self.client.get('/api/admin/stats', headers=self.P).status_code,
            403)

    # ── MCP 新建接入类型 ──────────────────────────────────────────
    def test_mcp_create_permissions_must_be_object(self):
        for bad in ('readonly', ['read'], 1):
            r = self.client.post('/api/mcp/clients', headers=self.P,
                                 json={'name': 'b7', 'permissions': bad})
            self.assertEqual(r.status_code, 400,
                             (bad, r.get_data(as_text=True)))

    def test_mcp_create_expires_days_must_be_int(self):
        for bad in (True, 1.9, '30x'):
            r = self.client.post('/api/mcp/clients', headers=self.P,
                                 json={'name': 'b7', 'expires_days': bad})
            self.assertEqual(r.status_code, 400,
                             (bad, r.get_data(as_text=True)))

    def _readonly_client(self):
        r = self.client.post(
            '/api/mcp/clients', headers=self.P,
            json={'name': 'b7-ro',
                  'permissions': {'read': True, 'draft': False,
                                  'publish': False}})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        return r.get_json()

    def _rpc(self, token, payload):
        return self.client.post(
            '/api/mcp', headers={'Authorization': 'Bearer ' + token},
            json=payload)

    def test_mcp_rpc_malformed_not_500(self):
        c = self._readonly_client()
        for payload in (
                {'jsonrpc': '2.0', 'id': 1, 'method': 123},
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                 'params': [1]},
                {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                 'params': 'x'},
                {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                 'params': {'name': 'list_folders', 'arguments': [1]}},
                {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                 'params': {'name': {'x': 1}, 'arguments': {}}},
        ):
            r = self._rpc(c['token'], payload)
            self.assertNotEqual(r.status_code, 500,
                                (payload, r.get_data(as_text=True)))
            body = r.get_json() or {}
            self.assertIn('error', body, (payload, body))

    def test_mcp_readonly_write_rejected_and_revoke_kills(self):
        c = self._readonly_client()
        r = self._rpc(c['token'], {
            'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
            'params': {'name': 'create_note',
                       'arguments': {'title': 't', 'content': 'c'}}})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()['result']['isError'])
        r = self.client.post(f"/api/mcp/clients/{c['id']}/revoke",
                             headers=self.P)
        self.assertEqual(r.status_code, 200)
        r = self._rpc(c['token'],
                      {'jsonrpc': '2.0', 'id': 1, 'method': 'ping'})
        self.assertEqual(r.status_code, 401)

    def test_mcp_patch_name_and_perms_types(self):
        c = self._readonly_client()
        r = self.client.patch(f"/api/mcp/clients/{c['id']}",
                              headers=self.P, json={'name': {'x': 1}})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        r = self.client.patch(f"/api/mcp/clients/{c['id']}",
                              headers=self.P,
                              json={'permissions': {'read': 'false'}})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        name = self._scalar("SELECT name FROM mcp_tokens WHERE id=%s",
                            (c['id'],))
        self.assertEqual(name, 'b7-ro')

    def test_mcp_pairing_name_and_perms_types(self):
        r = self.client.post(
            '/api/mcp/pairing/start',
            json={'client_name': {'x': 1},
                  'permissions': {'publish': 'false', 'draft': 'false'}})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        body = r.get_json()
        self.assertNotIn('{', body['client_name'])
        self.assertFalse(body['permissions']['publish'])
        self.assertFalse(body['permissions']['draft'])
        # 清掉这条配对（名字已归一化，按 device_secret 找不回，靠时间窗
        # 太脆；直接按返回的 user_code 删）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM mcp_pairings WHERE user_code=%s",
                            (body.get('user_code'),))
            conn.commit()
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
