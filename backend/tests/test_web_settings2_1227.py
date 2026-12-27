# -*- coding: utf-8 -*-
"""网页设置/隐私/通知偏好走查（2026-12-27）核真修复。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_web_settings2_1227.py -v
- 主页公开关：他人/游客在主页接口看不到计数（笔记/被赞/好友/关注/粉丝）与头像框
- 关注列表公开关：他人看不到关注/粉丝计数（列表本就隐藏，计数不许漏）
- 推荐用户：主页关了的人简介/知屿币遮蔽（与搜人/关注列表同口径）
- 关注通知：关注生成 follow 通知（App/网页通知中心早有此分类，后端从未生成），
  通知偏好新增 follow 类别，关掉不生成且列表不显
- 无密码账号注销：验证码发到本人邮箱的专用接口（网页端拿到的邮箱是脱敏的，
  旧流程永远报联系管理员）；有密码账号明说用密码
- 改密新旧相同后端明说 400（不只靠前端拦）
"""
import os, secrets, sys, unittest, uuid
from datetime import datetime, timedelta
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash
from db import get_conn, init_db
from app import app
from auth import EMAIL_CODES


class WebSettings2Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM user_notification_prefs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM follows WHERE follower_id=%s OR followee_id=%s", (uid, uid))
                    cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s", (uid, uid))
                    cur.execute("DELETE FROM note_likes WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, password='Pass12345', **cols):
        suffix = secrets.token_hex(4); username = f'ws2-{suffix}'
        email = f'{username}@example.com'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,email,email_verified,public_id,role,bio,points,avatar_frame) "
                    "VALUES (%s,%s,%s,%s,1,%s,'user',%s,777,'frame-x')",
                    (username, generate_password_hash(password) if password else '',
                     f'设置{suffix}', email, secrets.token_hex(8), '简介不该漏'))
                uid = cur.lastrowid
                for k, v in cols.items():
                    cur.execute(f"UPDATE users SET {k}=%s WHERE id=%s", (v, uid))
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token,session_id,user_id,device_name,platform,ip_address,last_seen_at,expires_at,created_at) VALUES (%s,%s,%s,'测试','web','127.0.0.1',%s,%s,%s)",
                    (tok, str(uuid.uuid4()), uid, datetime.now(),
                     datetime.now() + timedelta(days=30), datetime.now()))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': f'Bearer {tok}'}, email

    def _seed_counts(self, uid, other):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO docs (type,user_id,title,slug,public_id,content,visibility) VALUES ('note',%s,'公开篇',%s,%s,'正文','public')", (uid, 'ws2-'+secrets.token_hex(4), secrets.token_hex(8)))
                doc = cur.lastrowid
                cur.execute("INSERT INTO note_likes (user_id,doc_id) VALUES (%s,%s)", (other, doc))
                cur.execute("INSERT INTO follows (follower_id,followee_id) VALUES (%s,%s)", (uid, other))
                cur.execute("INSERT INTO follows (follower_id,followee_id) VALUES (%s,%s)", (other, uid))
                cur.execute("INSERT INTO friendships (user_id,friend_id,status) VALUES (%s,%s,'accepted')", (uid, other))
            conn.commit()
        finally:
            conn.close()

    def test_profile_private_hides_counts(self):
        uid, h, _ = self._user(profile_visible=0)
        other, oh, _ = self._user()
        self._seed_counts(uid, other)
        for headers in (oh, {}):
            u = self.client.get(f'/api/users/{uid}', headers=headers).get_json()
            self.assertTrue(u['profile_private'])
            for k in ('public_notes', 'received_likes', 'friends_count',
                      'following_count', 'followers_count'):
                self.assertEqual(u[k], 0, f'{k} 应遮蔽，实际 {u[k]}')
            self.assertIsNone(u.get('avatar_frame'))
            self.assertIsNone(u.get('bio'))
        me = self.client.get(f'/api/users/{uid}', headers=h).get_json()
        self.assertEqual(me['public_notes'], 1)
        self.assertEqual(me['following_count'], 1)

    def test_following_private_hides_counts(self):
        uid, h, _ = self._user(following_public=0)
        other, oh, _ = self._user()
        self._seed_counts(uid, other)
        u = self.client.get(f'/api/users/{uid}', headers=oh).get_json()
        self.assertEqual(u['following_count'], 0)
        self.assertEqual(u['followers_count'], 0)
        self.assertEqual(u['public_notes'], 1, '主页公开时笔记数照常')
        me = self.client.get(f'/api/users/{uid}', headers=h).get_json()
        self.assertEqual(me['following_count'], 1)

    def test_recommended_masks_private_profile(self):
        uid, h, _ = self._user(profile_visible=0)
        other, oh, _ = self._user()
        self._seed_counts(uid, other)
        _, vh, _ = self._user()
        rows = self.client.get('/api/users/recommended', headers=vh).get_json()
        hit = [r for r in rows if r['id'] == uid]
        self.assertTrue(hit, '有公开笔记仍可被推荐')
        self.assertIsNone(hit[0].get('bio'))
        self.assertEqual(hit[0].get('points'), 0)

    def test_follow_notification_and_pref(self):
        target, th, _ = self._user()
        fan, fh, _ = self._user()
        prefs = self.client.get('/api/notifications/prefs', headers=th).get_json()['prefs']
        self.assertIs(prefs.get('follow'), True, '偏好应含 follow 类别默认开')
        r = self.client.post('/api/follows/toggle', json={'user_id': target}, headers=fh)
        self.assertTrue(r.get_json()['following'])
        lst = self.client.get('/api/notifications?types=follow', headers=th).get_json()
        self.assertEqual(len(lst['list']), 1, '关注应生成 follow 通知')
        self.assertEqual(lst['list'][0]['type'], 'follow')
        # 关掉 follow：列表不显、再关注不生成
        self.client.put('/api/notifications/prefs', json={'follow': False}, headers=th)
        lst = self.client.get('/api/notifications?types=follow', headers=th).get_json()
        self.assertEqual(len(lst['list']), 0)
        self.client.post('/api/follows/toggle', json={'user_id': target}, headers=fh)  # 取关
        self.client.post('/api/follows/toggle', json={'user_id': target}, headers=fh)  # 再关注
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM notifications WHERE user_id=%s AND type='follow'", (target,))
                self.assertEqual(cur.fetchone()['c'], 1, '关掉后不生成新通知')
        finally:
            conn.close()

    def test_cancel_send_code_no_password(self):
        uid, h, email = self._user(password=None)
        self.assertEqual(self.client.post('/api/user/cancel-account/send-code').status_code, 401)
        with mock.patch('routes.users_routes.send_email_code', return_value=True) as send:
            r = self.client.post('/api/user/cancel-account/send-code', headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(send.call_args[0][0], email, '验证码发到本人真实邮箱（服务端取，不靠前端脱敏值）')
        code = EMAIL_CODES[email]['code']
        r = self.client.post('/api/user/cancel-account', json={'code': code}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        EMAIL_CODES.pop(email, None)

    def test_cancel_send_code_with_password_rejected(self):
        uid, h, email = self._user()
        with mock.patch('routes.users_routes.send_email_code', return_value=True):
            r = self.client.post('/api/user/cancel-account/send-code', headers=h)
        self.assertEqual(r.status_code, 400)
        self.assertIn('密码', r.get_json()['error'])

    def test_change_password_same_as_old(self):
        uid, h, _ = self._user()
        r = self.client.post('/api/auth/change-password',
                             json={'old_password': 'Pass12345', 'new_password': 'Pass12345'}, headers=h)
        self.assertEqual(r.status_code, 400)
        self.assertIn('一样', r.get_json()['error'])


if __name__ == '__main__':
    unittest.main()
