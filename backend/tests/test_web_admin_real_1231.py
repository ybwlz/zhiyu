# -*- coding: utf-8 -*-
"""2026-12-31 网页管理员真后端走查回归（本地真库+样本逐模块走）：
- 商城商品只能上下架、不能改价（走查任务明确要改价，接口 404、无 UI）；
- 封禁确认框承诺「封禁后其公开笔记会隐藏」，实际游客直达/列表/搜索仍可见；
- 意见反馈回复/标状态不记操作日志（审计缺口）；
- 崩溃报告删除日志在前端显「其他操作/其他对象」（前端测试覆盖）。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_web_admin_real_1231.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class WebAdminReal1231Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.doc_ids = []
        cls.admin_id, cls.admin_tok = cls._mkuser('admin')
        cls.mod_id, cls.mod_tok = cls._mkuser('moderator', perms='["audit"]')
        cls.author_id, cls.author_tok = cls._mkuser('user')
        cls.pub_doc = cls._mkdoc('public', 'approved')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, cost FROM mall_goods ORDER BY id LIMIT 1")
                row = cur.fetchone()
                cls.goods_id, cls.goods_cost = row['id'], row['cost']
                cur.execute(
                    "INSERT INTO user_feedback (user_id, category, content, status)"
                    " VALUES (%s,'bug','走查回归反馈','new')", (cls.author_id,))
                cls.feedback_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE mall_goods SET cost=%s WHERE id=%s",
                            (cls.goods_cost, cls.goods_id))
                cur.execute("DELETE FROM user_feedback WHERE id=%s",
                            (cls.feedback_id,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM admin_logs WHERE admin_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def _mkuser(cls, role, perms=None):
        username = 'war1231-%s-%s' % (role, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname,"
                    " role, admin_perms, points) VALUES (%s,'x',%s,%s,%s,5000)",
                    (username, username, role, perms))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at)"
                            " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok

    @classmethod
    def _mkdoc(cls, visibility, audit_status):
        title = '走查回归公开笔记-' + secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (title, content, user_id, visibility,"
                    " audit_status, type, public_id, slug)"
                    " VALUES (%s,'正文',%s,%s,%s,'note',%s,%s)",
                    (title, cls.author_id, visibility, audit_status,
                     secrets.token_hex(8), secrets.token_hex(6)))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        cls.doc_ids.append(did)
        cls.pub_title = title
        return did

    def _ha(self):
        return {'Authorization': 'Bearer ' + self.admin_tok}

    def test_mall_goods_price_edit(self):
        ha = self._ha()
        url = f'/api/admin/mall/goods/{self.goods_id}/price'
        # 无 coins 权限的辅助管理员不能改价
        r = self.client.post(url, headers={'Authorization': 'Bearer ' + self.mod_tok},
                             json={'cost': 123})
        self.assertEqual(r.status_code, 403)
        # 非法价格人话 400，不假成功
        for bad in (0, -5, 100001, 1.5, 'abc', True, None):
            r = self.client.post(url, headers=ha, json={'cost': bad})
            self.assertEqual(r.status_code, 400, bad)
        r = self.client.post('/api/admin/mall/goods/99999999/price',
                             headers=ha, json={'cost': 123})
        self.assertEqual(r.status_code, 404)
        # 改价成功：后台列表与商城公开列表同价，操作日志留痕
        new_cost = self.goods_cost + 7
        r = self.client.post(url, headers=ha, json={'cost': new_cost})
        self.assertEqual(r.status_code, 200, r.get_json())
        goods = self.client.get('/api/admin/mall/goods', headers=ha).get_json()['items']
        self.assertEqual([g for g in goods if g['id'] == self.goods_id][0]['cost'], new_cost)
        logs = self.client.get('/api/admin/logs?action=mall_goods_price',
                               headers=ha).get_json()['items']
        self.assertTrue(any(str(l['target_id']) == str(self.goods_id) for l in logs))

    def test_banned_author_public_doc_hidden(self):
        ha = self._ha()
        # 封禁前游客可见
        self.assertEqual(self.client.get(f'/api/docs/{self.pub_doc}').status_code, 200)
        r = self.client.post(f'/api/admin/users/{self.author_id}/ban',
                             headers=ha, json={})
        self.assertEqual(r.status_code, 200)
        try:
            # 直达链接、公开列表、公开搜索都隐藏（确认框承诺口径）
            self.assertIn(self.client.get(f'/api/docs/{self.pub_doc}').status_code,
                          (403, 404))
            items = self.client.get('/api/docs?scope=public').get_json()
            self.assertNotIn(self.pub_doc, [d['id'] for d in items])
            r = self.client.get('/api/docs?scope=public&search=' + self.pub_title)
            self.assertNotIn(self.pub_doc, [d['id'] for d in r.get_json()])
            # 站长仍能看（审核需要）
            self.assertEqual(
                self.client.get(f'/api/docs/{self.pub_doc}', headers=ha).status_code, 200)
        finally:
            self.client.post(f'/api/admin/users/{self.author_id}/unban',
                             headers=ha, json={})
        # 解封恢复可见
        self.assertEqual(self.client.get(f'/api/docs/{self.pub_doc}').status_code, 200)

    def test_feedback_update_logged(self):
        ha = self._ha()
        r = self.client.patch(f'/api/admin/feedback/{self.feedback_id}',
                              headers=ha,
                              json={'status': 'done', 'reply': '已处理'})
        self.assertEqual(r.status_code, 200)
        logs = self.client.get('/api/admin/logs?action=feedback_update',
                               headers=ha).get_json()['items']
        self.assertTrue(any(str(l['target_id']) == str(self.feedback_id)
                            for l in logs))


if __name__ == '__main__':
    unittest.main()
