# -*- coding: utf-8 -*-
"""管理后台第九刀：接口全对照查缺——操作日志入口/各模块搜索筛选/通知全文/AI日志详情。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin9.py -v
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Admin9Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.sfx = secrets.token_hex(4)
        cls.uids, cls.doc_ids, cls.series_ids = [], [], []
        cls.misc = []  # (table, id) 清理用
        cls.admin_id, cls.admin_tok, _ = cls._mkuser('admin')
        cls.mod_id, cls.mod_tok, _ = cls._mkuser('moderator', perms='["notes"]')
        cls.user_id, _, cls.username = cls._mkuser('user', nick='九刀用户' + cls.sfx)
        cls.banned_id, _, _ = cls._mkuser('user', banned=1)

    @classmethod
    def _mkuser(cls, role, nick=None, perms=None, banned=0):
        username = 'a9-%s-%s' % (role, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, role,"
                    " admin_perms, banned) VALUES (%s,'x',%s,%s,%s,%s)",
                    (username, nick or username, role, perms, banned))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at)"
                            " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok, username

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for table, i in cls.misc:
                    cur.execute("DELETE FROM %s WHERE id=%%s" % table, (i,))
                for sid in cls.series_ids:
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                cur.execute("DELETE FROM admin_logs WHERE admin_id=%s",
                            (cls.admin_id,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok=None):
        return {'Authorization': 'Bearer ' + (tok or self.admin_tok)}

    def _insert(self, sql, args, table):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                i = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.misc.append((table, i))
        return i

    def _doc(self, title, audit='pending'):
        from resource_sync import sync_doc
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,"
                    "user_id,visibility,audit_status) VALUES"
                    " ('note',%s,%s,%s,'正文',%s,'public',%s)",
                    (title, 'a9-' + secrets.token_hex(6),
                     secrets.token_hex(8), self.user_id, audit))
                did = cur.lastrowid
                sync_doc(cur, did)
                cur.execute("UPDATE resources SET audit_status=%s WHERE id=%s",
                            (audit, did))
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    # ── 操作日志：以前只写 admin_logs、全站无处可看 ──
    def test_admin_logs_list_search_filter(self):
        self._insert(
            "INSERT INTO admin_logs (admin_id, action, target_type,"
            " target_id, detail) VALUES (%s,'grant_coins','user',%s,%s)",
            (self.admin_id, str(self.user_id), '九刀日志' + self.sfx),
            'admin_logs')
        r = self.client.get('/api/admin/logs?q=九刀日志' + self.sfx,
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['action'], 'grant_coins')
        self.assertTrue(items[0].get('admin_username'))
        r = self.client.get('/api/admin/logs?action=ban_user&q=九刀日志'
                            + self.sfx, headers=self._h())
        self.assertEqual(r.get_json()['total'], 0)
        # 未登录 401、没 admins 权限点的辅助管理员 403
        self.assertEqual(self.client.get('/api/admin/logs').status_code, 401)
        r = self.client.get('/api/admin/logs', headers=self._h(self.mod_tok))
        self.assertEqual(r.status_code, 403)

    def test_audits_search(self):
        did = self._doc('九刀待审' + self.sfx)
        self._doc('别的待审' + self.sfx)
        r = self.client.get('/api/admin/audits?q=九刀待审' + self.sfx,
                            headers=self._h())
        self.assertEqual([i['id'] for i in r.get_json()['items']], [did])

    def test_coins_logs_search_by_user(self):
        self._insert(
            "INSERT INTO point_logs (user_id, delta, reason)"
            " VALUES (%s, 7, 'admin_grant')", (self.user_id,), 'point_logs')
        r = self.client.get('/api/admin/coins/logs?q=' + self.username,
                            headers=self._h())
        self.assertIn(self.user_id,
                      [i['user_id'] for i in r.get_json()['items']])
        r = self.client.get('/api/admin/coins/logs?q=不存在' + self.sfx,
                            headers=self._h())
        self.assertEqual(r.get_json()['total'], 0)

    def test_codes_search_and_status(self):
        code = 'A9' + self.sfx.upper() + 'XXXXXX'
        cid = self._insert(
            "INSERT INTO redeem_codes (code, amount, created_by)"
            " VALUES (%s, 100, %s)", (code, self.admin_id), 'redeem_codes')
        used = self._insert(
            "INSERT INTO redeem_codes (code, amount, created_by, used_by)"
            " VALUES (%s, 100, %s, %s)",
            ('B9' + self.sfx.upper() + 'XXXXXX', self.admin_id, self.user_id),
            'redeem_codes')
        r = self.client.get('/api/admin/codes?q=' + code, headers=self._h())
        self.assertEqual([i['id'] for i in r.get_json()['items']], [cid])
        r = self.client.get('/api/admin/codes?status=used&q=' + self.sfx.upper(),
                            headers=self._h())
        self.assertEqual([i['id'] for i in r.get_json()['items']], [used])
        r = self.client.get('/api/admin/codes?status=unused&q=' + self.sfx.upper(),
                            headers=self._h())
        self.assertEqual([i['id'] for i in r.get_json()['items']], [cid])

    def test_notice_history_search_and_full_content(self):
        long_content = '九刀通知' + self.sfx + '字' * 200
        extra = json.dumps({'title': '九刀标题' + self.sfx,
                            'content': long_content}, ensure_ascii=False)
        self._insert(
            "INSERT INTO notifications (user_id, actor_id, type, extra)"
            " VALUES (%s,%s,'admin_notice',%s)",
            (self.user_id, self.admin_id, extra), 'notifications')
        r = self.client.get('/api/admin/notices/history?q=九刀标题' + self.sfx,
                            headers=self._h())
        items = r.get_json()['items']
        self.assertEqual(len(items), 1)
        # 点开看全文就得是全文，不能截 120 字还叫全文
        self.assertEqual(items[0]['content'], long_content)

    def test_comments_search_by_user(self):
        did = self._doc('九刀评论宿主' + self.sfx, audit='approved')
        cid = self._insert(
            "INSERT INTO note_comments (doc_id, user_id, content)"
            " VALUES (%s,%s,'普通评论')", (did, self.user_id), 'note_comments')
        r = self.client.get('/api/admin/comments?q=' + self.username,
                            headers=self._h())
        self.assertIn(cid, [i['id'] for i in r.get_json()['items']])

    def test_ai_logs_detail_fields_and_question_search(self):
        lid = self._insert(
            "INSERT INTO ai_chat_logs (user_id, page, question, answer, err,"
            " elapsed_ms) VALUES (%s,'editor',%s,'九刀回答','',1234)",
            (self.user_id, '九刀问题' + self.sfx), 'ai_chat_logs')
        r = self.client.get('/api/admin/ai-logs?q=九刀问题' + self.sfx,
                            headers=self._h())
        items = r.get_json()['items']
        self.assertEqual([i['id'] for i in items], [lid])
        self.assertEqual(items[0]['answer'], '九刀回答')
        self.assertEqual(items[0]['elapsed_ms'], 1234)

    def test_users_banned_filter(self):
        r = self.client.get('/api/admin/users?banned=1&q=a9-user-',
                            headers=self._h())
        ids = [i['id'] for i in r.get_json()['items']]
        self.assertIn(self.banned_id, ids)
        self.assertNotIn(self.user_id, ids)

    def test_series_hidden_filter(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_series (user_id, title, hidden)"
                            " VALUES (%s,%s,1)",
                            (self.user_id, '九刀隐藏合集' + self.sfx))
                sid = cur.lastrowid
                cur.execute("INSERT INTO note_series (user_id, title, hidden)"
                            " VALUES (%s,%s,0)",
                            (self.user_id, '九刀展示合集' + self.sfx))
                sid2 = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.series_ids += [sid, sid2]
        r = self.client.get('/api/admin/series?hidden=1&q=九刀',
                            headers=self._h())
        self.assertEqual([i['id'] for i in r.get_json()['items']], [sid])


    def test_managers_perms_not_empty(self):
        # 回归：admin_routes 漏 import json 时 perms 被 except 吞成 []，
        # 调整权限弹窗全不勾选、一保存就把权限清光
        r = self.client.get('/api/admin/managers', headers=self._h())
        mine = [i for i in r.get_json()['items'] if i['id'] == self.mod_id]
        self.assertEqual(mine[0]['perms'], ['notes'])


if __name__ == '__main__':
    unittest.main()
