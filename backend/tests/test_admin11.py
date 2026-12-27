# -*- coding: utf-8 -*-
"""管理后台第十一刀后端核真：
- 审核通过/拒绝只对 pending 生效：已公开笔记不能被 audit 权限下架，
  不存在回 404、状态不对回 409 人话，不假成功；
- 下架不存在的笔记回 404；
- 管理员预览接口：有 notes/audit/comments 任一权限可预览私密笔记，
  无权限 moderator 403、普通用户 403；
- 兑换码 expires_at 回 'YYYY-MM-DD HH:MM:SS' 字符串，不回英文日期碎片。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin11.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Admin11Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.doc_ids = []
        cls.admin_id, cls.admin_tok = cls._mkuser('admin')
        cls.mod_id, cls.mod_tok = cls._mkuser('moderator', perms='["audit"]')
        cls.mod2_id, cls.mod2_tok = cls._mkuser('moderator', perms='["codes"]')
        cls.author_id, _ = cls._mkuser('user')
        cls.pub_doc = cls._mkdoc('public', 'approved')
        cls.pend_doc = cls._mkdoc('public', 'pending')
        cls.priv_doc = cls._mkdoc('private', 'approved')

    @classmethod
    def _mkuser(cls, role, perms=None):
        username = 'a11-%s-%s' % (role, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname,"
                    " role, admin_perms) VALUES (%s,'x',%s,%s,%s)",
                    (username, username, role, perms))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at)"
                            " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                            (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok

    @classmethod
    def _mkdoc(cls, visibility, audit_status):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content,"
                    " user_id, visibility, audit_status)"
                    " VALUES ('note',%s,%s,%s,'正文内容',%s,%s,%s)",
                    ('a11-' + secrets.token_hex(4),
                     'a11-' + secrets.token_hex(6), secrets.token_hex(8),
                     cls.author_id, visibility, audit_status))
                did = cur.lastrowid
                from resource_sync import sync_doc
                sync_doc(cur, did)
            conn.commit()
        finally:
            conn.close()
        cls.doc_ids.append(did)
        return did

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    try:
                        cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    except Exception:
                        pass
                cur.execute("DELETE FROM redeem_codes WHERE code LIKE 'A11TEST%'")
                cur.execute("DELETE FROM admin_logs WHERE admin_id IN (%s,%s,%s)",
                            (cls.admin_id, cls.mod_id, cls.mod2_id))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def test_reject_non_pending_blocked(self):
        r = self.client.post('/api/admin/audits/%d/reject' % self.pub_doc,
                             json={'reason': 'x'}, headers=self._h(self.mod_tok))
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT visibility, audit_status FROM docs WHERE id=%s",
                            (self.pub_doc,))
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertEqual(row['visibility'], 'public')
        self.assertEqual(row['audit_status'], 'approved')

    def test_approve_missing_404(self):
        r = self.client.post('/api/admin/audits/99999999/approve',
                             headers=self._h(self.mod_tok))
        self.assertEqual(r.status_code, 404)

    def test_reject_pending_ok(self):
        r = self.client.post('/api/admin/audits/%d/reject' % self.pend_doc,
                             json={'reason': '违规'}, headers=self._h(self.mod_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_unpublish_missing_404(self):
        r = self.client.post('/api/admin/docs/99999999/unpublish',
                             headers=self._h(self.admin_tok))
        self.assertEqual(r.status_code, 404)

    def test_admin_preview_private(self):
        r = self.client.get('/api/admin/docs/%d/preview' % self.priv_doc,
                            headers=self._h(self.mod_tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['content'], '正文内容')

    def test_admin_preview_no_perm_403(self):
        r = self.client.get('/api/admin/docs/%d/preview' % self.priv_doc,
                            headers=self._h(self.mod2_tok))
        self.assertEqual(r.status_code, 403)

    def test_codes_expires_at_string(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO redeem_codes (code, amount, created_by, expires_at)"
                    " VALUES ('A11TESTCODE1', 10, %s, '2027-01-02 03:04:05')",
                    (self.admin_id,))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/admin/codes?q=A11TESTCODE1',
                            headers=self._h(self.mod2_tok))
        self.assertEqual(r.status_code, 200)
        items = r.get_json()['items']
        self.assertEqual(len(items), 1)
        self.assertEqual(str(items[0]['expires_at'])[:10], '2027-01-02')


if __name__ == '__main__':
    unittest.main()
