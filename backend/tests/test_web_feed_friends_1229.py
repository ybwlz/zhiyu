# -*- coding: utf-8 -*-
"""网页动态/好友复走（2026-12-29）：好友备注真路径——
只能给自己的好友设、对方看不到我的备注、清空真清、超长/非好友明说。
本地 MariaDB，跑完清理自建数据。"""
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
                            ('wff-%s-%s' % (n, sfx), '复走' + n))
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
                try:
                    cur.execute("DELETE FROM friend_remarks WHERE user_id=%s OR friend_id=%s", (uid, uid))
                except Exception:
                    pass
                cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s", (uid, uid))
                cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            for uid in uids:
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally: conn.close()

class FriendRemarkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.c = app.test_client()
        cls.u = seed(['a', 'b', 'c'])
        # a-b 成好友
        r = cls.c.post('/api/friends/request', json={'user_id': cls.u['b'][0]},
                       headers={'Authorization': 'Bearer ' + cls.u['a'][1]})
        assert r.status_code == 200, r.get_json()
        r = cls.c.get('/api/friends', headers={'Authorization': 'Bearer ' + cls.u['b'][1]})
        rid = r.get_json()['incoming'][0]['id']
        cls.rid = rid
        r = cls.c.post('/api/friends/%d' % rid, json={'action': 'accept'},
                       headers={'Authorization': 'Bearer ' + cls.u['b'][1]})
        assert r.status_code == 200, r.get_json()
    @classmethod
    def tearDownClass(cls):
        cleanup([v[0] for v in cls.u.values()])
    def h(self, n): return {'Authorization': 'Bearer ' + self.u[n][1]}

    def test_remark_set_list_clear_and_privacy(self):
        # a 给 b 设备注
        r = self.c.put('/api/friends/%d/remark' % self.rid, json={'remark': '同桌小明'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.c.get('/api/friends', headers=self.h('a'))
        row = [x for x in r.get_json()['list'] if x['other_id'] == self.u['b'][0]][0]
        self.assertEqual(row.get('remark'), '同桌小明')
        # b 看不到 a 给自己设的备注（单向私有）
        r = self.c.get('/api/friends', headers=self.h('b'))
        row_b = [x for x in r.get_json()['list'] if x['other_id'] == self.u['a'][0]][0]
        self.assertFalse(row_b.get('remark'))
        # 改备注真生效
        r = self.c.put('/api/friends/%d/remark' % self.rid, json={'remark': '明哥'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200)
        r = self.c.get('/api/friends', headers=self.h('a'))
        row = [x for x in r.get_json()['list'] if x['other_id'] == self.u['b'][0]][0]
        self.assertEqual(row.get('remark'), '明哥')
        # 清空
        r = self.c.put('/api/friends/%d/remark' % self.rid, json={'remark': '  '}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200)
        r = self.c.get('/api/friends', headers=self.h('a'))
        row = [x for x in r.get_json()['list'] if x['other_id'] == self.u['b'][0]][0]
        self.assertFalse(row.get('remark'))

    def test_profile_friend_state(self):
        # 他人主页加好友入口与发现页同口径：profile 带 friend_state
        r = self.c.get('/api/users/%d' % self.u['b'][0], headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json().get('friend_state'), 'accepted')
        r = self.c.get('/api/users/%d' % self.u['c'][0], headers=self.h('a'))
        self.assertEqual(r.get_json().get('friend_state'), '')
        # 游客不装状态
        r = self.c.get('/api/users/%d' % self.u['b'][0])
        if r.status_code == 200:
            self.assertEqual(r.get_json().get('friend_state'), '')

    def test_remark_guards(self):
        # c 不是这段好友关系的人，不许设
        r = self.c.put('/api/friends/%d/remark' % self.rid, json={'remark': 'x'}, headers=self.h('c'))
        self.assertIn(r.status_code, (403, 404))
        # 不存在的关系
        r = self.c.put('/api/friends/99999999/remark', json={'remark': 'x'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 404)
        # 超长明说
        r = self.c.put('/api/friends/%d/remark' % self.rid, json={'remark': '长' * 31}, headers=self.h('a'))
        self.assertEqual(r.status_code, 400)
        # 非字符串不 500
        r = self.c.put('/api/friends/%d/remark' % self.rid, json={'remark': 123}, headers=self.h('a'))
        self.assertIn(r.status_code, (200, 400))
        # 未登录 401
        r = self.c.put('/api/friends/%d/remark' % self.rid, json={'remark': 'x'})
        self.assertEqual(r.status_code, 401)

if __name__ == '__main__':
    unittest.main()
