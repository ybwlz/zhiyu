# -*- coding: utf-8 -*-
"""网页群聊/好友走查（2026-12-27）：好友请求真路径、群公告/解散、
权限与隐私真拦截。本地 MariaDB，跑完清理自建数据。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

def seed(names, **flags):
    sfx = secrets.token_hex(4); out = {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for n in names:
                extra = flags.get(n, {})
                cols = ['username','password_hash','nickname'] + list(extra.keys())
                vals = ['wgf-%s-%s' % (n, sfx), 'x', '走查' + n] + list(extra.values())
                cur.execute("INSERT INTO users (%s) VALUES (%s)" % (','.join(cols), ','.join(['%s']*len(cols))), vals)
                uid = cur.lastrowid; tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                out[n] = (uid, tok, 'wgf-%s-%s' % (n, sfx))
        conn.commit()
    finally: conn.close()
    return out

def cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in uids:
                cur.execute("DELETE FROM message_reads WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM group_messages WHERE sender_id=%s", (uid,))
                cur.execute("DELETE FROM chat_group_members WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s", (uid, uid))
                cur.execute("DELETE FROM follows WHERE follower_id=%s OR followee_id=%s", (uid, uid))
                cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s", (uid, uid))
                cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            cur.execute("DELETE FROM chat_groups WHERE owner_id IN (%s)" % ','.join(['%s']*len(uids)), uids)
            for uid in uids:
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally: conn.close()

class WebGroupFriendsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.c = app.test_client()
        cls.u = seed(['a','b','c','d','gone','hidden','banned'],
                     gone={'cancelled_at':'2026-01-01 00:00:00'},
                     hidden={'search_visible':0,'profile_visible':0,'points':777,'bio':'私密简介'},
                     banned={'banned':1})
    @classmethod
    def tearDownClass(cls):
        cleanup([v[0] for v in cls.u.values()])
    def h(self, n): return {'Authorization': 'Bearer ' + self.u[n][1]}

    def test_friend_request_by_numeric_id_and_username(self):
        # 阅读页传数字 user_id，必须真能发（旧版只按用户名查必 404）
        r = self.c.post('/api/friends/request', json={'user_id': self.u['b'][0]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        # b 在 incoming 里看到，同意真生效
        r = self.c.get('/api/friends', headers=self.h('b'))
        inc = r.get_json()['incoming']; self.assertEqual(len(inc), 1)
        rid = inc[0]['id']
        r = self.c.post('/api/friends/%d' % rid, json={'action':'accept'}, headers=self.h('b'))
        self.assertEqual(r.status_code, 200)
        r = self.c.get('/api/friends', headers=self.h('a'))
        row = [x for x in r.get_json()['list'] if x['other_id']==self.u['b'][0]][0]
        self.assertEqual(row['status'], 'accepted')
        self.assertIn('direction', row)
        # 已是好友后 reject 不许把好友删掉（旧版无 pending 校验）
        r = self.c.post('/api/friends/%d' % rid, json={'action':'reject'}, headers=self.h('b'))
        self.assertIn(r.status_code, (400,404,409))
        r = self.c.get('/api/friends', headers=self.h('a'))
        self.assertTrue(any(x['other_id']==self.u['b'][0] for x in r.get_json()['list']))
        # 坏 action 人话
        r = self.c.post('/api/friends/%d' % rid, json={'action':'x'}, headers=self.h('b'))
        self.assertNotIn(r.get_json().get('error'), ('bad_action','not_found'))

    def test_friend_request_privacy(self):
        # 注销/封禁/关搜人：按用户名直加也不许通，统一装不存在不泄露
        for target in ('gone','banned','hidden'):
            r = self.c.post('/api/friends/request', json={'user_id': self.u[target][2]}, headers=self.h('c'))
            self.assertEqual(r.status_code, 404, (target, r.get_json()))
        # 好友列表不泄露关主页者的币数/简介，注销者头像简介币数遮蔽
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO friendships (user_id,friend_id,status) VALUES (%s,%s,'accepted')", (self.u['c'][0], self.u['hidden'][0]))
                cur.execute("INSERT INTO friendships (user_id,friend_id,status) VALUES (%s,%s,'accepted')", (self.u['c'][0], self.u['gone'][0]))
            conn.commit()
        finally: conn.close()
        r = self.c.get('/api/friends', headers=self.h('c'))
        rows = {x['other_id']: x for x in r.get_json()['list']}
        self.assertEqual(rows[self.u['hidden'][0]]['points'], 0)
        self.assertFalse(rows[self.u['hidden'][0]].get('bio'))
        self.assertEqual(rows[self.u['gone'][0]]['nickname'], '已注销用户')
        self.assertFalse(rows[self.u['gone'][0]].get('avatar'))

    def test_dm_to_cancelled_or_banned_blocked(self):
        for target in ('gone','banned'):
            r = self.c.post('/api/messages', json={'to_user_id': self.u[target][0], 'content':'hi'}, headers=self.h('a'))
            self.assertIn(r.status_code, (403,404), (target, r.get_json()))

    def test_group_create_validates_members(self):
        # 不存在/注销/非好友成员不许拉进群（旧版任意 id 直接入群）
        r = self.c.post('/api/groups', json={'name':'x','member_ids':[99999999]}, headers=self.h('a'))
        self.assertIn(r.status_code, (400,403,404))
        r = self.c.post('/api/groups', json={'name':'x','member_ids':[self.u['gone'][0]]}, headers=self.h('a'))
        self.assertIn(r.status_code, (400,403,404))
        r = self.c.post('/api/groups', json={'name':'x','member_ids':[self.u['d'][0]]}, headers=self.h('a'))
        self.assertIn(r.status_code, (400,403), '非好友不许直接拉群')

    def test_group_announcement_and_dissolve(self):
        # a-b 已是好友（上个测试），建群
        r = self.c.post('/api/groups', json={'name':'公告群','member_ids':[self.u['b'][0]]}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json()); gid = r.get_json()['id']
        # 非群主改公告/解散被拦
        r = self.c.patch('/api/groups/%d' % gid, json={'announcement':'大家好'}, headers=self.h('b'))
        self.assertEqual(r.status_code, 403)
        r = self.c.post('/api/groups/%d/dissolve' % gid, headers=self.h('b'))
        self.assertEqual(r.status_code, 403)
        # 群主改公告真生效，详情与列表都带
        r = self.c.patch('/api/groups/%d' % gid, json={'announcement':'周五交作业'}, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.c.get('/api/groups/%d' % gid, headers=self.h('b'))
        self.assertEqual(r.get_json()['group'].get('announcement'), '周五交作业')
        # 加非好友被拦；移出非成员不假成功
        r = self.c.post('/api/groups/%d/members' % gid, json={'user_ids':[self.u['d'][0]]}, headers=self.h('a'))
        self.assertIn(r.status_code, (400,403))
        r = self.c.delete('/api/groups/%d/members/%d' % (gid, self.u['d'][0]), headers=self.h('a'))
        self.assertIn(r.status_code, (400,404))
        # 群主解散真生效，成员列表里消失
        r = self.c.post('/api/groups/%d/dissolve' % gid, headers=self.h('a'))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.c.get('/api/groups', headers=self.h('b'))
        self.assertFalse(any(g['id']==gid for g in r.get_json()))
        r = self.c.get('/api/groups/%d/messages' % gid, headers=self.h('b'))
        self.assertIn(r.status_code, (403,404))

if __name__ == '__main__':
    unittest.main()
