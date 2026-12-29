# -*- coding: utf-8 -*-
"""会话 peer 备注 + 网页设置/账号复走（2026-12-29）：
会话列表/单聊历史 peer 带自己给好友的备注（对方看不到、非好友不带、
游客 401）；换邮箱换成现在的明说、改 ID 只改大小写不烧次数、
注销密码非字符串不 500、隐私开关非布尔不假保存、昵称长度与网页一致。
本地 MariaDB，跑完清理自建数据。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app
from werkzeug.security import generate_password_hash


def seed(names):
    sfx = secrets.token_hex(4); out = {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for n in names:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,email) "
                    "VALUES (%s,%s,%s,%s)",
                    ('wsa-%s-%s' % (n, sfx), generate_password_hash('pw123456'),
                     '复走' + n, 'wsa-%s-%s@example.com' % (n, sfx)))
                uid = cur.lastrowid; tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                out[n] = (uid, tok)
        conn.commit()
    finally:
        conn.close()
    return out


def cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s",
                            (uid, uid))
                cur.execute("DELETE FROM friend_remarks WHERE user_id=%s OR friend_id=%s",
                            (uid, uid))
                cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s",
                            (uid, uid))
                cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s",
                            (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            for uid in uids:
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class PeerRemarkAndAccountTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.c = app.test_client()
        cls.u = seed(['a', 'b', 'c'])
        a, b, c = cls.u['a'][0], cls.u['b'][0], cls.u['c'][0]
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO friendships (user_id,friend_id,status) "
                            "VALUES (%s,%s,'accepted')", (a, b))
                cls.rid = cur.lastrowid
                # c 不是 a 的好友，但库里留一条陈旧备注行：接口不许带出来
                cur.execute("INSERT INTO friend_remarks (user_id,friend_id,remark) "
                            "VALUES (%s,%s,'陈旧备注')", (a, c))
                cur.execute("INSERT INTO messages (sender_id,receiver_id,content) "
                            "VALUES (%s,%s,'在吗')", (b, a))
                cur.execute("INSERT INTO messages (sender_id,receiver_id,content) "
                            "VALUES (%s,%s,'你好')", (c, a))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        cleanup([v[0] for v in cls.u.values()])

    def h(self, n):
        return {'Authorization': 'Bearer ' + self.u[n][1]}

    def test_peer_remark_in_conversations_and_history(self):
        a, b, c = self.u['a'][0], self.u['b'][0], self.u['c'][0]
        # PUT 字段名 {remark} 与 App 一致
        r = self.c.put('/api/friends/%d/remark' % self.rid,
                       json={'remark': '同桌小明'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json().get('remark'), '同桌小明')
        # 会话列表：a 看 b 带备注，c 非好友不带（陈旧行不泄露）
        r = self.c.get('/api/messages/conversations', headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        peers = {x['peer']['id']: x['peer'] for x in r.get_json()['list']}
        self.assertEqual(peers[b].get('remark'), '同桌小明')
        self.assertFalse(peers[c].get('remark'))
        # 单聊历史：a 看 b 带备注
        r = self.c.get('/api/messages?with=%d' % b, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['peer'].get('remark'), '同桌小明')
        # b 看 a：看不到 a 给自己设的备注
        r = self.c.get('/api/messages/conversations', headers=self.h('b'))
        peers_b = {x['peer']['id']: x['peer'] for x in r.get_json()['list']}
        self.assertFalse(peers_b[a].get('remark'))
        r = self.c.get('/api/messages?with=%d' % a, headers=self.h('b'))
        self.assertFalse(r.get_json()['peer'].get('remark'))
        # 游客 401
        self.assertEqual(self.c.get('/api/messages/conversations').status_code, 401)
        self.assertEqual(
            self.c.get('/api/messages?with=%d' % b).status_code, 401)

    def test_update_email_same_as_current_rejected(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT email FROM users WHERE id=%s", (self.u['a'][0],))
                mail = cur.fetchone()['email']
        finally:
            conn.close()
        r = self.c.post('/api/auth/update-email',
                        json={'email': mail, 'code': '000000'},
                        headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())
        self.assertIn('现在的邮箱', r.get_json().get('error', ''))

    def test_update_username_case_only_rejected(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT username FROM users WHERE id=%s", (self.u['a'][0],))
                name = cur.fetchone()['username']
        finally:
            conn.close()
        r = self.c.post('/api/auth/update-username',
                        json={'username': name.upper()}, headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT username, username_changed_at FROM users "
                            "WHERE id=%s", (self.u['a'][0],))
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertEqual(row['username'], name)
        self.assertIsNone(row['username_changed_at'])

    def test_cancel_password_non_string_not_500(self):
        r = self.c.post('/api/user/cancel-account',
                        json={'password': 123456}, headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())

    def test_profile_privacy_flag_type_and_dm_value(self):
        # 字符串 "false" 不许被当真值把开关打开还报成功
        r = self.c.put('/api/user/profile',
                       json={'profile_visible': 'false'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())
        r = self.c.put('/api/user/profile',
                       json={'dm_permission': 'everybody'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())
        # 合法值照常
        r = self.c.put('/api/user/profile',
                       json={'profile_visible': 0, 'dm_permission': 'none'},
                       headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json().get('profile_visible'), 0)
        self.assertEqual(r.get_json().get('dm_permission'), 'none')
        r = self.c.put('/api/user/profile',
                       json={'profile_visible': True, 'dm_permission': 'all'},
                       headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_nickname_length_matches_web(self):
        r = self.c.put('/api/user/profile', json={'nickname': 'x'},
                       headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())
        r = self.c.put('/api/user/profile', json={'nickname': '长' * 33},
                       headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())


if __name__ == '__main__':
    unittest.main()
