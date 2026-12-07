# -*- coding: utf-8 -*-
"""账号注销（第一片·后端）：软注销 + 令牌失效 + 内容处置口径。

口径（2026-12-07 yao 定，账号注销入总规划）：
- POST /api/user/cancel-account：登录态 + 二次确认（有密码验密码；
  无密码账号验本人邮箱验证码）才可注销自己。
- 软注销：users.cancelled_at 打标（含时间），不物理删任何行；
  立即无法再登录（密码登录 / 验证码登录都回明确的「已注销」错误，
  与「账号或密码错误」区分），全部令牌失效（tokens 删除、
  mcp_tokens 置 revoked_at），旧 token 调任何接口 401。
- 内容处置：公开内容（公开笔记/评论）保留，作者展示统一为
  「已注销用户」（序列化层收口）；私密内容保留在库但任何接口
  不可见不可达；个人主页返回已注销状态、不露邮箱等个人信息。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_account_cancellation.py -v
连本地 MariaDB（backend/.env 里的开发库 document），测试账号/笔记
都是本文件新建并在 tearDownClass 清理；不要在生产库上跑。
"""
import hashlib
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from auth import EMAIL_CODES  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from resource_sync import sync_doc  # noqa: E402

CANCELLED_NAME = '已注销用户'


def _mk_user(cur, tag, password='secret123', with_password=True, email=True):
    suffix = secrets.token_hex(4)
    username = f'cancel-{tag}-{suffix}'
    mail = f'{username}@example.com' if email else None
    pw_hash = generate_password_hash(password) if with_password else ''
    cur.execute(
        "INSERT INTO users (username, password_hash, nickname, email, email_verified, public_id) "
        "VALUES (%s, %s, %s, %s, 1, %s)",
        (username, pw_hash, f'注销{tag}{suffix}', mail, secrets.token_hex(8)))
    uid = cur.lastrowid
    tok = secrets.token_hex(24)
    cur.execute(
        "INSERT INTO tokens (token, user_id, expires_at) "
        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
    return {'uid': uid, 'username': username, 'email': mail,
            'nickname': f'注销{tag}{suffix}', 'password': password,
            'headers': {'Authorization': 'Bearer ' + tok}, 'token': tok}


def _mk_doc(cur, uid, title, visibility):
    cur.execute(
        "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
        "VALUES ('note', %s, %s, %s, '# 正文', %s, %s)",
        (title, 'cancel-doc-' + secrets.token_hex(6), secrets.token_hex(8),
         uid, visibility))
    did = cur.lastrowid
    assert sync_doc(cur, did), '双写失败 doc=%s' % did
    return did


class AccountCancellationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM note_comments WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM mcp_tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    # ── 帮手 ──────────────────────────────────────────
    def _user(self, tag, **kw):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                u = _mk_user(cur, tag, **kw)
            conn.commit()
        finally:
            conn.close()
        self.uids.append(u['uid'])
        return u

    def _doc(self, uid, title, visibility):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                did = _mk_doc(cur, uid, title, visibility)
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _cancelled_at(self, uid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT cancelled_at FROM users WHERE id=%s", (uid,))
                row = cur.fetchone()
                return row['cancelled_at'] if row else 'NO-USER'
        finally:
            conn.close()

    def _cancel(self, u, **json_kw):
        return self.client.post('/api/user/cancel-account',
                                json=json_kw, headers=u['headers'])

    # ── 迁移/建列 ─────────────────────────────────────
    def test_00_cancelled_at_column_exists(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM information_schema.COLUMNS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='users' "
                    "AND COLUMN_NAME='cancelled_at'")
                self.assertEqual(cur.fetchone()['c'], 1)
        finally:
            conn.close()

    # ── 接口门禁 ──────────────────────────────────────
    def test_01_cancel_requires_login(self):
        r = self.client.post('/api/user/cancel-account', json={'password': 'x'})
        self.assertEqual(r.status_code, 401)

    def test_02_wrong_password_rejected_and_nothing_changes(self):
        u = self._user('wrongpw')
        r = self._cancel(u, password='not-the-password')
        self.assertEqual(r.status_code, 400, r.data[:300])
        self.assertIsNone(self._cancelled_at(u['uid']))
        # token 仍有效
        r2 = self.client.get('/api/auth/me', headers=u['headers'])
        self.assertEqual(r2.status_code, 200, r2.data[:300])

    def test_03_missing_password_rejected(self):
        u = self._user('nopw')
        r = self._cancel(u)
        self.assertEqual(r.status_code, 400, r.data[:300])
        self.assertIsNone(self._cancelled_at(u['uid']))

    # ── 注销成功与令牌失效 ────────────────────────────
    def test_04_cancel_success_invalidates_all_tokens(self):
        u = self._user('ok')
        # 造一个 MCP 令牌，注销后必须一并失效（revoked_at 打标）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mcp_tokens (user_id, name, token_hash, token_prefix) "
                    "VALUES (%s, '默认', %s, 'zy_cancel01')",
                    (u['uid'], hashlib.sha256(b'cancel-test').hexdigest()))
            conn.commit()
        finally:
            conn.close()
        r = self._cancel(u, password=u['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertTrue(r.get_json().get('success'))
        self.assertIsNotNone(self._cancelled_at(u['uid']))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM tokens WHERE user_id=%s", (u['uid'],))
                self.assertEqual(cur.fetchone()['c'], 0)
                cur.execute("SELECT revoked_at FROM mcp_tokens WHERE user_id=%s", (u['uid'],))
                self.assertIsNotNone(cur.fetchone()['revoked_at'])
        finally:
            conn.close()
        # 旧 token 立即失效
        r2 = self.client.get('/api/auth/me', headers=u['headers'])
        self.assertEqual(r2.status_code, 401, r2.data[:300])

    def test_05_login_after_cancel_has_distinct_error(self):
        u = self._user('login')
        r = self._cancel(u, password=u['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        # 密码正确 → 明确的已注销错误，与密码错误文案区分
        r2 = self.client.post('/api/auth/login', json={
            'email': u['email'], 'password': u['password']})
        self.assertEqual(r2.status_code, 403, r2.data[:300])
        err = r2.get_json().get('error', '')
        self.assertIn('已注销', err)
        self.assertNotEqual(err, '账号或密码错误')
        # 密码错误 → 仍是通用文案，不泄露注销状态
        r3 = self.client.post('/api/auth/login', json={
            'email': u['email'], 'password': 'wrong-password'})
        self.assertEqual(r3.status_code, 401, r3.data[:300])
        self.assertEqual(r3.get_json().get('error'), '账号或密码错误')

    def test_06_code_login_after_cancel_blocked(self):
        u = self._user('codelogin')
        r = self._cancel(u, password=u['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        EMAIL_CODES[u['email']] = {
            'code': '654321', 'expires': datetime.now() + timedelta(minutes=10),
            'last_sent': datetime.now()}
        try:
            r2 = self.client.post('/api/auth/code-login', json={
                'email': u['email'], 'code': '654321'})
            self.assertEqual(r2.status_code, 403, r2.data[:300])
            self.assertIn('已注销', r2.get_json().get('error', ''))
        finally:
            EMAIL_CODES.pop(u['email'], None)

    # ── 无密码账号：邮箱验证码二次确认 ────────────────
    def test_07_passwordless_cancel_via_email_code(self):
        u = self._user('nopassword', with_password=False)
        # 没给验证码 → 拒绝
        r = self._cancel(u)
        self.assertEqual(r.status_code, 400, r.data[:300])
        self.assertIsNone(self._cancelled_at(u['uid']))
        # 验证码错 → 拒绝
        EMAIL_CODES[u['email']] = {
            'code': '111111', 'expires': datetime.now() + timedelta(minutes=10),
            'last_sent': datetime.now()}
        try:
            r2 = self._cancel(u, code='999999')
            self.assertEqual(r2.status_code, 400, r2.data[:300])
            self.assertIsNone(self._cancelled_at(u['uid']))
            # 验证码对 → 注销成功
            r3 = self._cancel(u, code='111111')
            self.assertEqual(r3.status_code, 200, r3.data[:300])
            self.assertIsNotNone(self._cancelled_at(u['uid']))
        finally:
            EMAIL_CODES.pop(u['email'], None)

    # ── 内容处置：公开保留+改名、私密不可达、主页状态 ──
    def test_08_public_note_kept_but_author_masked(self):
        a = self._user('author')
        b = self._user('viewer')
        title = '注销公开笔记' + secrets.token_hex(3)
        did = self._doc(a['uid'], title, 'public')
        # 注销前：列表里是真昵称（对照组）
        r = self.client.get('/api/docs?scope=public&search=' + title,
                            headers=b['headers'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        rows = [x for x in r.get_json() if x['id'] == did]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['author_nickname'], a['nickname'])
        # 注销后：笔记还在，作者名变「已注销用户」（列表 + 详情）
        r = self._cancel(a, password=a['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        r = self.client.get('/api/docs?scope=public&search=' + title,
                            headers=b['headers'])
        rows = [x for x in r.get_json() if x['id'] == did]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['author_nickname'], CANCELLED_NAME)
        r = self.client.get(f'/api/docs/{did}', headers=b['headers'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['author_nickname'], CANCELLED_NAME)

    def test_09_comment_author_masked(self):
        a = self._user('commenter')
        b = self._user('host')
        did = self._doc(b['uid'], '注销评论宿主' + secrets.token_hex(3), 'public')
        r = self.client.post(f'/api/notes/{did}/comments',
                             json={'content': '注销前的评论'}, headers=a['headers'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        r = self._cancel(a, password=a['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        r = self.client.get(f'/api/notes/{did}/comments', headers=b['headers'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        mine = [c for c in r.get_json() if c['user_id'] == a['uid']]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]['nickname'], CANCELLED_NAME)
        self.assertEqual(mine[0]['content'], '注销前的评论')

    def test_10_profile_reports_cancelled(self):
        a = self._user('profile')
        b = self._user('visitor')
        r = self._cancel(a, password=a['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        r = self.client.get(f"/api/users/{a['uid']}", headers=b['headers'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        data = r.get_json()
        self.assertTrue(data.get('cancelled'))
        self.assertEqual(data.get('nickname'), CANCELLED_NAME)
        self.assertFalse(data.get('email'))

    def test_11_private_note_unreachable_after_cancel(self):
        a = self._user('private')
        b = self._user('outsider')
        title = '注销私密笔记' + secrets.token_hex(3)
        did = self._doc(a['uid'], title, 'private')
        r = self._cancel(a, password=a['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        # 详情：他人不可达。状态码口径与未注销时一致——平台既有
        # fetch_doc_visible 对「存在但无权看」一律 403 forbidden（404 只给
        # 不存在的文档），注销不改变这一口径，内容拿不到即满足不可达。
        # （2026-12-08 实测对照：未注销作者的私密笔记他人访问同样 403。）
        r = self.client.get(f'/api/docs/{did}', headers=b['headers'])
        self.assertEqual(r.status_code, 403, r.data[:300])
        self.assertNotIn('注销私密笔记', r.get_data(as_text=True))
        # 公开列表里没有
        r = self.client.get('/api/docs?scope=public&search=' + title,
                            headers=b['headers'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual([x for x in r.get_json() if x['id'] == did], [])
        # 但数据还在库里（软注销不物理删）
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM docs WHERE id=%s", (did,))
                self.assertEqual(cur.fetchone()['c'], 1)
        finally:
            conn.close()

    def test_12_other_users_unaffected(self):
        a = self._user('bystander-a')
        b = self._user('bystander-b')
        title = '注销旁观笔记' + secrets.token_hex(3)
        did = self._doc(b['uid'], title, 'public')
        r = self._cancel(a, password=a['password'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        r = self.client.get('/api/docs?scope=public&search=' + title,
                            headers=b['headers'])
        rows = [x for x in r.get_json() if x['id'] == did]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['author_nickname'], b['nickname'])
        r = self.client.get(f"/api/users/{b['uid']}", headers=b['headers'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertFalse(r.get_json().get('cancelled'))
        self.assertEqual(r.get_json().get('nickname'), b['nickname'])


if __name__ == '__main__':
    unittest.main()
