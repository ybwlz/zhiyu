# -*- coding: utf-8 -*-
"""好友发申请契约核补（2026-12-29）：App 他人主页按推测契约
POST /api/friends {user_id} 加好友，后端真接口是 /friends/request，
本批核全集并补兼容：别名路径、字段、重复/已是好友/对方已申请我/
私密（search_visible 关）/自加/不存在/非字符串参数不 500，
以及关系状态查询 none/pending_out/pending_in/friends 供 App
重进页面显「已申请」而非本机态。本地 MariaDB，跑完清理自建数据。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

def seed(names):
    sfx = secrets.token_hex(4); out = {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for n in names:
                cur.execute("INSERT INTO users (username,password_hash,nickname) VALUES (%s,'x',%s)",
                            ('bfc-%s-%s' % (n, sfx), '契约' + n))
                uid = cur.lastrowid; tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                out[n] = (uid, tok)
        conn.commit()
    finally: conn.close()
    return out

def cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM friend_remarks WHERE user_id=%s OR friend_id=%s", (uid, uid))
                cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s", (uid, uid))
                cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            for uid in uids:
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally: conn.close()

class FriendContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.c = app.test_client()
        cls.u = seed(['a', 'b', 'c', 'd', 'e', 'f'])
    @classmethod
    def tearDownClass(cls):
        cleanup([v[0] for v in cls.u.values()])
    def h(self, n): return {'Authorization': 'Bearer ' + self.u[n][1]}
    def state(self, me, other):
        r = self.c.get('/api/friends/state/%d' % self.u[other][0], headers=self.h(me))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def test_01_app_alias_post_friends_and_state_flow(self):
        # App 推测契约 POST /api/friends {user_id:int} 必须通（此前 405）
        self.assertEqual(self.state('a', 'b')['state'], 'none')
        r = self.c.post('/api/friends', json={'user_id': self.u['b'][0]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json().get('state'), 'pending_out')
        self.assertEqual(r.get_json().get('friend_state'), 'outgoing')
        # 重进页面靠状态查询显「已申请」
        self.assertEqual(self.state('a', 'b')['state'], 'pending_out')
        self.assertEqual(self.state('b', 'a')['state'], 'pending_in')
        # 主页接口同步带规范化关系
        r = self.c.get('/api/users/%d' % self.u['b'][0], headers=self.h('a'))
        self.assertEqual(r.get_json().get('friend_relation'), 'pending_out')
        self.assertEqual(r.get_json().get('friend_state'), 'outgoing')
        # 重复申请 409 且带状态，App 可直接同步按钮
        r = self.c.post('/api/friends/request', json={'user_id': self.u['b'][0]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertEqual(r.get_json().get('state'), 'pending_out')
        # 对方已申请我时我再发申请 → 直接成好友
        r = self.c.post('/api/friends', json={'user_id': self.u['a'][0]}, headers=self.h('b'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json().get('auto_accepted'))
        self.assertEqual(r.get_json().get('state'), 'friends')
        self.assertEqual(self.state('a', 'b')['state'], 'friends')
        # 已是好友再申请 409 带 friends
        r = self.c.post('/api/friends', json={'user_id': self.u['b'][0]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 409, r.get_json())
        self.assertEqual(r.get_json().get('state'), 'friends')

    def test_02_field_variants(self):
        # 字段名兼容：friend_id 也认；user_id 传用户名/public_id 数字串照旧
        r = self.c.post('/api/friends/request', json={'friend_id': self.u['c'][0]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(self.state('a', 'c')['state'], 'pending_out')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT username FROM users WHERE id=%s", (self.u['d'][0],))
                uname = cur.fetchone()['username']
        finally: conn.close()
        r = self.c.post('/api/friends', json={'user_id': uname}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.c.post('/api/friends', json={'user_id': str(self.u['e'][0])}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_03_guards_no_500(self):
        # 自加自己
        r = self.c.post('/api/friends', json={'user_id': self.u['a'][0]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())
        # 不存在用户（数字/用户名）
        r = self.c.post('/api/friends', json={'user_id': 99999999}, headers=self.h('a'))
        self.assertEqual(r.status_code, 404, r.get_json())
        r = self.c.post('/api/friends', json={'user_id': 'no-such-user-xyz'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 404, r.get_json())
        # 非字符串/非整数参数：400 明说，绝不 500
        for bad in [{'user_id': ['x']}, {'user_id': {'id': 1}}, {'user_id': True},
                    {'user_id': 1.5}, {'user_id': None}, {'user_id': ''},
                    {'user_id': 0}, {'user_id': -3}, {}, ['not-a-dict'], 'str-body', 42]:
            r = self.c.post('/api/friends', json=bad, headers=self.h('a'))
            self.assertEqual(r.status_code, 400, (bad, r.status_code, r.get_json()))
        # 无 body / 未登录
        r = self.c.post('/api/friends', headers=self.h('a'))
        self.assertEqual(r.status_code, 400, r.get_json())
        r = self.c.post('/api/friends', json={'user_id': self.u['b'][0]})
        self.assertEqual(r.status_code, 401)
        r = self.c.get('/api/friends/state/%d' % self.u['b'][0])
        self.assertEqual(r.status_code, 401)
        # 状态查询：不存在 404、自己 self
        r = self.c.get('/api/friends/state/99999999', headers=self.h('a'))
        self.assertEqual(r.status_code, 404, r.get_json())
        self.assertEqual(self.state('a', 'a')['state'], 'self')

    def test_04_private_search_hidden(self):
        # 关了「允许被搜到」：按 ID 直加装不存在，状态查询 can_request=False
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET search_visible=0 WHERE id=%s", (self.u['f'][0],))
            conn.commit()
        finally: conn.close()
        r = self.c.post('/api/friends', json={'user_id': self.u['f'][0]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 404, r.get_json())
        st = self.state('a', 'f')
        self.assertEqual(st['state'], 'none')
        self.assertFalse(st.get('can_request'))

    def test_05_respond_remark_bad_body_no_500(self):
        for bad in [['x'], 's', 1]:
            r = self.c.post('/api/friends/99999999', json=bad, headers=self.h('a'))
            self.assertEqual(r.status_code, 400, (bad, r.status_code))
            r = self.c.put('/api/friends/99999999/remark', json=bad, headers=self.h('a'))
            self.assertIn(r.status_code, (400, 404), (bad, r.status_code))

if __name__ == '__main__':
    unittest.main()
