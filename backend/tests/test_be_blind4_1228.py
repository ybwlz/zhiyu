# -*- coding: utf-8 -*-
"""后端盲区优先四组核真（2026-12-28）：mall/exchanges、notes/share、
mcp confirmations approve/reject、auth/update-email。
涉钱/涉权限：未登录401、越权不泄露、参数非法400人话不500、
重复提交不双发币不双生效、失败不假成功。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_blind4_1228.py -v
"""
import os, secrets, sys, unittest
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app
import auth as auth_mod


class Blind4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client()

    def setUp(self):
        self.tag = 'b4' + secrets.token_hex(4)
        self.uids = []; self.doc_ids = []
        self.author, self.ha = self._user()
        self.other, self.ho = self._user()
        self.third, self.ht = self._user()

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in self.uids:
                    for t in ('note_shares', 'point_logs', 'mcp_confirmations',
                              'mcp_audit_logs', 'tokens'):
                        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                for did in self.doc_ids:
                    cur.execute("DELETE FROM note_shares WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s,%s)",
                            tuple(self.uids))
            conn.commit()
        finally:
            conn.close()
        for k in list(auth_mod.EMAIL_CODES):
            if self.tag in k:
                auth_mod.EMAIL_CODES.pop(k, None)

    def _user(self, points=0):
        name = self.tag + secrets.token_hex(3)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash, nickname, points) "
                    "VALUES (%s,%s,'x',%s,%s)", (name, name + '@t.local', name, points))
                uid = cur.lastrowid
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _doc(self, owner, visibility='public'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, version) "
                    "VALUES ('笔记',%s,%s,%s,'正文',%s,%s,1)",
                    (self.tag + '文', self.tag + secrets.token_hex(3),
                     self.tag + secrets.token_hex(3), owner, visibility))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _scalar(self, sql, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                row = cur.fetchone()
                return list(row.values())[0] if row else None
        finally:
            conn.close()

    def _exec(self, sql, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    # ── mall/exchanges ──
    def test_exchanges_unauth_401_and_only_own(self):
        r = self.client.get('/api/mall/exchanges')
        self.assertEqual(r.status_code, 401)
        self._exec("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s,-50,'exchange_ai_quota')", (self.author,))
        self._exec("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s,-300,'mall_buy')", (self.other,))
        self._exec("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s,10,'checkin')", (self.author,))
        r = self.client.get('/api/mall/exchanges', headers=self.ha)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rows = r.get_json()
        self.assertEqual(len(rows), 1)  # 只自己的兑换，签到不算
        self.assertEqual(rows[0]['cost'], 50)
        self.assertEqual(rows[0]['goods_type'], 'ai_quota')

    # ── notes/share ──
    def test_share_unauth_private_and_repeat_no_double_grant(self):
        did = self._doc(self.author)
        r = self.client.post(f'/api/notes/{did}/share')
        self.assertEqual(r.status_code, 401)
        r = self.client.post(f'/api/notes/{did}/share', headers=self.ho)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._scalar("SELECT points FROM users WHERE id=%s", (self.author,)), 2)
        r = self.client.post(f'/api/notes/{did}/share', headers=self.ho)
        self.assertEqual(r.status_code, 409)  # 重复不双发
        self.assertEqual(self._scalar("SELECT points FROM users WHERE id=%s", (self.author,)), 2)
        # 自己分享自己的不发币
        r = self.client.post(f'/api/notes/{did}/share', headers=self.ha)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._scalar("SELECT points FROM users WHERE id=%s", (self.author,)), 2)
        # 他人私密笔记分享不了、不发币
        priv = self._doc(self.author, 'private')
        r = self.client.post(f'/api/notes/{priv}/share', headers=self.ho)
        self.assertIn(r.status_code, (403, 404))
        self.assertEqual(self._scalar("SELECT points FROM users WHERE id=%s", (self.author,)), 2)
        # 不存在
        r = self.client.post('/api/notes/999999999/share', headers=self.ho)
        self.assertEqual(r.status_code, 404)

    def test_share_daily_cap_not_overshoot(self):
        # 当日已得 19（上限 20），再分享发 2 会超到 21——不该发
        self._exec("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s,19,'note_shared')", (self.author,))
        did = self._doc(self.author)
        r = self.client.post(f'/api/notes/{did}/share', headers=self.ho)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._scalar(
            "SELECT COALESCE(SUM(delta),0) FROM point_logs WHERE user_id=%s AND reason='note_shared'",
            (self.author,)), 19)

    # ── mcp confirmations ──
    def _confirmation(self, uid, payload='{}', action='delete_note'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mcp_confirmations (user_id, action, payload, summary, status, expires_at) "
                    "VALUES (%s,%s,%s,'删一篇','pending',NOW()+INTERVAL 1 HOUR)",
                    (uid, action, payload))
                cid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return cid

    def test_confirmation_unauth_other_and_double_decide(self):
        cid = self._confirmation(self.author)
        self.assertEqual(self.client.post(f'/api/mcp/confirmations/{cid}/reject').status_code, 401)
        # 非本人 404 不泄露
        r = self.client.post(f'/api/mcp/confirmations/{cid}/reject', headers=self.ho)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self._scalar("SELECT status FROM mcp_confirmations WHERE id=%s", (cid,)), 'pending')
        # 本人拒绝 → 再批准 409 不执行；再拒绝幂等
        r = self.client.post(f'/api/mcp/confirmations/{cid}/reject', headers=self.ha)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post(f'/api/mcp/confirmations/{cid}/approve', headers=self.ha)
        self.assertEqual(r.status_code, 409)
        r = self.client.post(f'/api/mcp/confirmations/{cid}/reject', headers=self.ha)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json().get('already'))
        # 不存在 id
        r = self.client.post('/api/mcp/confirmations/999999999/approve', headers=self.ha)
        self.assertEqual(r.status_code, 404)

    def test_confirmation_corrupt_payload_not_bare_500(self):
        cid = self._confirmation(self.author, payload='不是json')
        r = self.client.post(f'/api/mcp/confirmations/{cid}/approve', headers=self.ha)
        self.assertNotEqual(r.status_code, 200)
        self.assertTrue(r.is_json, r.get_data(as_text=True)[:200])
        self.assertIn('没有执行', r.get_json()['error'])
        # 失败不假成功：状态回到 pending 可重试/拒绝
        self.assertEqual(self._scalar("SELECT status FROM mcp_confirmations WHERE id=%s", (cid,)), 'pending')

    # ── auth/update-email ──
    def _seed_code(self, email, code='123456'):
        auth_mod.EMAIL_CODES[email] = {
            'code': code, 'expires': datetime.now() + timedelta(minutes=5),
            'last_sent': datetime.now()}

    def test_update_email_unauth_and_bad_types_400(self):
        r = self.client.post('/api/auth/update-email',
                             json={'email': 'a@b.com', 'code': '123456'})
        self.assertEqual(r.status_code, 401)
        for body in ({'email': 123, 'code': '123456'},
                     {'email': 'a@b.com', 'code': 123456},
                     {'email': ['a@b.com'], 'code': '123456'},
                     ['不是对象'], '字符串', {'email': '格式不对', 'code': '1'}):
            r = self.client.post('/api/auth/update-email', json=body, headers=self.ha)
            self.assertEqual(r.status_code, 400, (body, r.get_data(as_text=True)[:200]))
            self.assertIn('error', r.get_json())

    def test_update_email_flow_occupied_and_code_single_use(self):
        new_email = self.tag + 'new@t.local'
        # 没验证码
        r = self.client.post('/api/auth/update-email',
                             json={'email': new_email, 'code': '123456'}, headers=self.ha)
        self.assertEqual(r.status_code, 400)
        # 错码
        self._seed_code(new_email)
        r = self.client.post('/api/auth/update-email',
                             json={'email': new_email, 'code': '000000'}, headers=self.ha)
        self.assertEqual(r.status_code, 400)
        # 成功，邮箱脱敏回
        r = self.client.post('/api/auth/update-email',
                             json={'email': new_email, 'code': '123456'}, headers=self.ha)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertNotIn(new_email, r.get_data(as_text=True))
        self.assertEqual(self._scalar("SELECT email FROM users WHERE id=%s", (self.author,)), new_email)
        # 验证码一次性：同码再用失败
        r = self.client.post('/api/auth/update-email',
                             json={'email': new_email, 'code': '123456'}, headers=self.ha)
        self.assertEqual(r.status_code, 400)
        # 别人占用的邮箱 409，不改
        other_email = self._scalar("SELECT email FROM users WHERE id=%s", (self.other,))
        self._seed_code(other_email)
        r = self.client.post('/api/auth/update-email',
                             json={'email': other_email, 'code': '123456'}, headers=self.ha)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self._scalar("SELECT email FROM users WHERE id=%s", (self.author,)), new_email)


if __name__ == '__main__':
    unittest.main()
