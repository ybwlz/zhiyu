# -*- coding: utf-8 -*-
"""后端盲区第二组核真（2026-12-29）：auth/send-code、docs edit-proposal
GET/confirm/reject、preview/<id>/file、mcp cover-upload 与 tokens DELETE。
涉权限/私密：越权不泄露存在性、作者关下载不被预览绕过、非字符串不500、
限流不被伪造 XFF 绕过、并发不双生效、草稿封面确认不丢。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_blind5_1229.py -v
"""
import hashlib
import os
import secrets
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app
import auth as auth_mod
import signed_uploads
from config import UPLOAD_FOLDER
from routes import auth_routes


class Blind5Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'b5' + secrets.token_hex(4)
        self.uids = []
        self.doc_ids = []
        self.files = []
        self.author, self.ha = self._user()
        self.other, self.ho = self._user()
        auth_routes.CODE_SEND_IP.clear()
        auth_mod.EMAIL_CODES.clear()
        signed_uploads._public_ref_cache.clear()
        self._orig_send = auth_routes.send_email_code
        auth_routes.send_email_code = lambda e, c: True

    def tearDown(self):
        auth_routes.send_email_code = self._orig_send
        auth_routes.CODE_SEND_IP.clear()
        auth_mod.EMAIL_CODES.clear()
        signed_uploads._public_ref_cache.clear()
        for p in self.files:
            try:
                os.remove(p)
            except OSError:
                pass
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in self.doc_ids:
                    for t in ('doc_drafts', 'doc_versions'):
                        cur.execute(f"DELETE FROM {t} WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for uid in self.uids:
                    cur.execute("DELETE FROM mcp_tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute(
                        "DELETE fu FROM file_uploaders fu JOIN files f "
                        "ON f.id=fu.file_id WHERE f.owner_user_id=%s", (uid,))
                    cur.execute("DELETE FROM files WHERE owner_user_id=%s", (uid,))
                if self.uids:
                    cur.execute(
                        "DELETE FROM users WHERE id IN (%s)" %
                        ','.join(['%s'] * len(self.uids)), tuple(self.uids))
            conn.commit()
        finally:
            conn.close()

    def _user(self):
        name = self.tag + secrets.token_hex(3)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash, nickname) "
                    "VALUES (%s,%s,'x',%s)", (name, name + '@t.local', name))
                uid = cur.lastrowid
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _doc(self, owner, visibility='public', downloadable=1,
             attachment=None, cover=None):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, version, downloadable, attachment, cover) "
                    "VALUES ('笔记',%s,%s,%s,'正文',%s,%s,1,%s,%s,%s)",
                    (self.tag + '文', self.tag + secrets.token_hex(3),
                     self.tag + secrets.token_hex(3), owner, visibility,
                     downloadable, attachment, cover))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _draft(self, did, content='草稿正文', title='草稿题', base=1, cover=None):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO doc_drafts (doc_id, content, title, "
                    "base_version, cover) VALUES (%s,%s,%s,%s,%s)",
                    (did, content, title, base, cover))
            conn.commit()
        finally:
            conn.close()

    def _doc_row(self, did):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT title, content, version, cover FROM docs "
                            "WHERE id=%s", (did,))
                return cur.fetchone()
        finally:
            conn.close()

    # ── send-code ──────────────────────────────────────────────
    def test_send_code_non_string_email_400_not_500(self):
        for bad in (123, ['a@b.com'], {'x': 1}, True):
            r = self.client.post('/api/auth/send-code', json={'email': bad})
            self.assertEqual(r.status_code, 400, (bad, r.status_code))
        r = self.client.post('/api/auth/send-code', json=['a@b.com'])
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/auth/send-code', json='a@b.com')
        self.assertEqual(r.status_code, 400)

    def test_send_code_xff_spoof_does_not_bypass_ip_limit(self):
        email = self.tag + '@t.local'
        h1 = {'X-Real-IP': '203.0.113.9', 'X-Forwarded-For': '1.1.1.1'}
        h2 = {'X-Real-IP': '203.0.113.9', 'X-Forwarded-For': '2.2.2.2'}
        r1 = self.client.post('/api/auth/send-code',
                              json={'email': email}, headers=h1)
        self.assertEqual(r1.status_code, 200, r1.get_json())
        # 换伪造 XFF、换邮箱，同一真实 IP 5 秒内仍应限流
        r2 = self.client.post('/api/auth/send-code',
                              json={'email': 'x' + email}, headers=h2)
        self.assertEqual(r2.status_code, 429, r2.get_json())

    def test_send_code_email_cooldown_does_not_burn_ip_quota(self):
        ip = '203.0.113.10'
        now = datetime.now()
        auth_routes.CODE_SEND_IP[ip] = {
            'last': now - timedelta(seconds=10),
            'hour': [now - timedelta(minutes=30)] * 29}
        email = self.tag + '@t.local'
        auth_mod.EMAIL_CODES[email] = {
            'code': '123456', 'expires': now + timedelta(minutes=10),
            'last_sent': now}
        r = self.client.post('/api/auth/send-code', json={'email': email},
                             headers={'X-Real-IP': ip})
        self.assertEqual(r.status_code, 429)  # 邮箱 60 秒冷却
        # 冷却解除后同 IP 应还能发（刚才那次不该吃掉第 30 个名额）
        auth_mod.EMAIL_CODES.pop(email)
        r2 = self.client.post('/api/auth/send-code', json={'email': email},
                              headers={'X-Real-IP': ip})
        self.assertEqual(r2.status_code, 200, r2.get_json())

    def test_send_code_smtp_failure_does_not_burn_cooldown(self):
        auth_routes.send_email_code = lambda e, c: False
        old = (auth_routes.SMTP_HOST, auth_routes.SMTP_USER)
        auth_routes.SMTP_HOST, auth_routes.SMTP_USER = 'smtp.t.local', 'u'
        try:
            email = self.tag + '@t.local'
            r1 = self.client.post('/api/auth/send-code',
                                  json={'email': email},
                                  headers={'X-Real-IP': '203.0.113.11'})
            self.assertEqual(r1.status_code, 200)
            self.assertFalse(r1.get_json()['sent'])
            # 换 IP 立刻重试：不该被「60 秒」挡住（上一封根本没发出去）
            r2 = self.client.post('/api/auth/send-code',
                                  json={'email': email},
                                  headers={'X-Real-IP': '203.0.113.12'})
            self.assertNotEqual(r2.status_code, 429, r2.get_json())
        finally:
            auth_routes.SMTP_HOST, auth_routes.SMTP_USER = old

    def test_send_code_no_account_enumeration(self):
        # 已注册与未注册邮箱响应同形（不查账号存在性）
        r1 = self.client.post(
            '/api/auth/send-code',
            json={'email': self.tag + 'a@t.local'},
            headers={'X-Real-IP': '203.0.113.13'})
        r2 = self.client.post(
            '/api/auth/send-code',
            json={'email': self.tag + 'b@t.local'},
            headers={'X-Real-IP': '203.0.113.14'})
        self.assertEqual(r1.status_code, r2.status_code)
        self.assertEqual(set(r1.get_json()), set(r2.get_json()))

    def test_auth_siblings_non_string_not_500(self):
        # send-code 同文件兄弟路由同类非字符串不许 500
        cases = [
            ('/api/auth/register', {'email': 1, 'password': 2, 'code': [],
                                    'nickname': {}}, None),
            ('/api/auth/code-login', {'email': [], 'code': 3}, None),
            ('/api/auth/login', {'email': {}, 'password': 4}, None),
            ('/api/auth/reset-password',
             {'email': 5, 'code': 6, 'new_password': 7}, None),
            ('/api/auth/update-username', {'username': 8}, self.ha),
            ('/api/auth/change-password',
             {'old_password': 9, 'new_password': 'longenough'}, self.ha),
        ]
        for path, body, headers in cases:
            r = self.client.post(path, json=body, headers=headers or {})
            self.assertNotEqual(r.status_code, 500, (path, r.status_code))
            r = self.client.post(path, json=['x'], headers=headers or {})
            self.assertNotEqual(r.status_code, 500, (path, r.status_code))

    # ── edit-proposal ──────────────────────────────────────────
    def test_edit_proposal_other_user_404_and_draft_intact(self):
        did = self._doc(self.author, visibility='private')
        self._draft(did)
        for method, path in (
                ('get', f'/api/docs/{did}/edit-proposal'),
                ('post', f'/api/docs/{did}/edit-proposal/confirm'),
                ('post', f'/api/docs/{did}/edit-proposal/reject')):
            r = getattr(self.client, method)(path, headers=self.ho)
            self.assertEqual(r.status_code, 404, (path, r.status_code))
            r = getattr(self.client, method)(path)  # 未登录
            self.assertEqual(r.status_code, 401, (path, r.status_code))
        r = self.client.get(f'/api/docs/{did}/edit-proposal', headers=self.ha)
        self.assertIsNotNone(r.get_json()['proposal'])

    def test_edit_proposal_confirm_applies_draft_cover(self):
        did = self._doc(self.author, cover='/uploads/images/old.png')
        self._draft(did, cover='/uploads/images/new.png')
        r = self.client.post(f'/api/docs/{did}/edit-proposal/confirm',
                             headers=self.ha)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self._doc_row(did)['cover'],
                         '/uploads/images/new.png')

    def test_edit_proposal_confirm_empty_cover_clears(self):
        did = self._doc(self.author, cover='/uploads/images/old.png')
        self._draft(did, cover='')
        r = self.client.post(f'/api/docs/{did}/edit-proposal/confirm',
                             headers=self.ha)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertFalse(self._doc_row(did)['cover'])

    def test_edit_proposal_concurrent_confirm_only_once(self):
        did = self._doc(self.author)
        self._draft(did)
        barrier = threading.Barrier(2)
        results = []

        def go():
            c = app.test_client()
            barrier.wait()
            r = c.post(f'/api/docs/{did}/edit-proposal/confirm',
                       headers=self.ha)
            results.append(r.status_code)

        ts = [threading.Thread(target=go) for _ in range(2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(sorted(results), [200, 404], results)
        self.assertEqual(self._doc_row(did)['version'], 2)  # 只 +1
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM doc_versions "
                            "WHERE doc_id=%s", (did,))
                self.assertEqual(cur.fetchone()['c'], 1)  # 只快照一次
        finally:
            conn.close()

    def test_edit_proposal_reject_then_confirm_404(self):
        did = self._doc(self.author)
        self._draft(did)
        r = self.client.post(f'/api/docs/{did}/edit-proposal/reject',
                             headers=self.ha)
        self.assertEqual(r.status_code, 200)
        r = self.client.post(f'/api/docs/{did}/edit-proposal/confirm',
                             headers=self.ha)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self._doc_row(did)['content'], '正文')

    # ── preview ────────────────────────────────────────────────
    def _attachment(self, ext='pdf'):
        name = secrets.token_hex(8) + '.' + ext
        rel = 'imports/' + name
        path = os.path.join(UPLOAD_FOLDER, 'imports', name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(b'%PDF-1.4 fake')
        self.files.append(path)
        return rel

    def test_preview_private_doc_404_not_403(self):
        did = self._doc(self.author, visibility='private',
                        attachment=self._attachment())
        for path in (f'/api/preview/{did}', f'/api/preview/{did}/file'):
            r = self.client.get(path, headers=self.ho)
            self.assertEqual(r.status_code, 404, (path, r.status_code))
            r = self.client.get(path)
            self.assertEqual(r.status_code, 404, (path, r.status_code))
        r = self.client.get(f'/api/preview/{did}/file', headers=self.ha)
        self.assertEqual(r.status_code, 200)

    def test_preview_downloadable_off_blocks_non_author(self):
        did = self._doc(self.author, downloadable=0,
                        attachment=self._attachment())
        for path in (f'/api/preview/{did}', f'/api/preview/{did}/file'):
            r = self.client.get(path, headers=self.ho)
            self.assertEqual(r.status_code, 403, (path, r.status_code))
            r = self.client.get(path)
            self.assertEqual(r.status_code, 403, (path, r.status_code))
        r = self.client.get(f'/api/preview/{did}/file', headers=self.ha)
        self.assertEqual(r.status_code, 200)

    def test_preview_traversal_attachment_404(self):
        for att in ('../secret.pdf', 'imports/../../secret.pdf',
                    '/etc/passwd', 'imports/nothex.pdf'):
            did = self._doc(self.author, attachment=att)
            r = self.client.get(f'/api/preview/{did}/file', headers=self.ha)
            self.assertEqual(r.status_code, 404, (att, r.status_code))

    def test_static_attachment_downloadable_off_not_public(self):
        rel = self._attachment()
        self._doc(self.author, downloadable=0, attachment=rel)
        signed_uploads._public_ref_cache.clear()
        r = self.client.get('/uploads/' + rel)
        self.assertEqual(r.status_code, 403, r.status_code)

    def test_static_attachment_downloadable_on_public(self):
        rel = self._attachment()
        self._doc(self.author, downloadable=1, attachment=rel)
        signed_uploads._public_ref_cache.clear()
        r = self.client.get('/uploads/' + rel)
        self.assertEqual(r.status_code, 200, r.status_code)

    # ── mcp cover-upload / tokens DELETE ───────────────────────
    def _cover_url(self, uid, ext='png'):
        rel = f'images/n{uid}_{secrets.token_hex(8)}.{ext}'
        exp, sig = signed_uploads.sign_upload_put(rel)
        return rel, f'/api/mcp/cover-upload/{rel}?exp={exp}&sig={sig}'

    PNG = b'\x89PNG\r\n\x1a\n' + b'\x00' * 64
    JPG = b'\xff\xd8\xff\xe0' + b'\x00' * 64

    def test_cover_upload_magic_ext_mismatch_400(self):
        rel, url = self._cover_url(self.author, ext='jpg')
        self.files.append(os.path.join(UPLOAD_FOLDER, rel))
        r = self.client.put(url, data=self.PNG,
                            content_type='application/octet-stream')
        self.assertEqual(r.status_code, 400, r.get_json())

    def test_cover_upload_bad_sig_and_traversal(self):
        rel, url = self._cover_url(self.author)
        r = self.client.put(url.split('?')[0] + '?exp=9999999999&sig=bad',
                            data=self.PNG,
                            content_type='application/octet-stream')
        self.assertEqual(r.status_code, 403)
        r = self.client.put('/api/mcp/cover-upload/images/../../x.png',
                            data=self.PNG,
                            content_type='application/octet-stream')
        self.assertIn(r.status_code, (400, 403, 404))

    def test_cover_upload_retry_registers_orphan_file(self):
        # 上次 PUT 落盘后登记失败（进程崩）：文件在、files 行不在。
        # 同地址重试应补登记，而不是假成功留个无主文件。
        rel, url = self._cover_url(self.author)
        path = os.path.join(UPLOAD_FOLDER, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as f:
            f.write(self.PNG)
        self.files.append(path)
        r = self.client.put(url, data=self.PNG,
                            content_type='application/octet-stream')
        self.assertEqual(r.status_code, 200, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM files WHERE storage_path=%s",
                            (rel,))
                self.assertIsNotNone(cur.fetchone(),
                                     '重试后 files 仍无登记')
        finally:
            conn.close()

    def test_cover_upload_happy_and_repeat(self):
        rel, url = self._cover_url(self.author)
        self.files.append(os.path.join(UPLOAD_FOLDER, rel))
        r = self.client.put(url, data=self.PNG,
                            content_type='application/octet-stream')
        self.assertEqual(r.status_code, 200, r.get_json())
        r2 = self.client.put(url, data=self.PNG,
                             content_type='application/octet-stream')
        self.assertEqual(r2.status_code, 200)
        with open(os.path.join(UPLOAD_FOLDER, rel), 'rb') as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(),
                             hashlib.sha256(self.PNG).hexdigest())

    def test_mcp_tokens_delete_owner_only(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mcp_tokens (user_id, token_hash, token_prefix, name) "
                    "VALUES (%s,%s,'t','t')",
                    (self.author, hashlib.sha256(b'x').hexdigest()))
                cid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        r = self.client.delete(f'/api/mcp/tokens/{cid}')
        self.assertEqual(r.status_code, 401)
        r = self.client.delete(f'/api/mcp/tokens/{cid}', headers=self.ho)
        self.assertEqual(r.status_code, 404)
        r = self.client.delete(f'/api/mcp/tokens/{cid}', headers=self.ha)
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.delete(f'/api/mcp/tokens/{cid}', headers=self.ha)
        self.assertEqual(r.status_code, 404)  # 重复吊销不假成功


if __name__ == '__main__':
    unittest.main()
