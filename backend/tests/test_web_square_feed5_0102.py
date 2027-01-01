# -*- coding: utf-8 -*-
"""网页广场/动态/好友五走（2027-01-02）后端，遗留两件：
1. 关注/粉丝超 200 无翻页：/api/users/<id>/followers|following 支持
   offset/limit 翻页（不带参数保持旧口径最多 200 + X-Total-Count），
   非法分页参数 400 说人话，X-Has-More 如实；
2. 动态无服务端分页：/api/docs 新增 sort=updated（纯按更新时间，
   置顶不插队，动态翻页才不重不漏）；/api/docs/types 支持
   scope=mine|following（动态分类 chips 按当前维度数，不拿全站
   公开分类冒充；游客查 mine/following 401）。
本地 MariaDB，跑完清理。
"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


class SquareFeed5(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.sfx = secrets.token_hex(4)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for name in ('me', 'pal', 'other') + tuple('f%d' % i for i in range(5)):
                    cur.execute(
                        "INSERT INTO users (username,password_hash,nickname) "
                        "VALUES (%s,'x',%s)",
                        ('wsf5-%s-%s' % (name, cls.sfx), '五走' + name + cls.sfx))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                                "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
                me = cls.users['me'][0]
                # 5 个粉丝关注我；我关注 pal
                for i in range(5):
                    cur.execute("INSERT INTO follows (follower_id,followee_id) "
                                "VALUES (%s,%s)", (cls.users['f%d' % i][0], me))
                cur.execute("INSERT INTO follows (follower_id,followee_id) "
                            "VALUES (%s,%s)", (me, cls.users['pal'][0]))
                # 我的一篇私密笔记（分类只该出现在 mine）+ 置顶旧文 + 新文
                cls.doc_ids = []
                specs = [
                    ('五走私密类' + cls.sfx, me, 'private', None),
                    ('五走置顶类' + cls.sfx, me, 'public', 'NOW()+INTERVAL 1 DAY'),
                    ('五走新类' + cls.sfx, me, 'public', None),
                    ('五走关注类' + cls.sfx, cls.users['pal'][0], 'public', None),
                    ('五走路人类' + cls.sfx, cls.users['other'][0], 'public', None),
                ]
                for typ, uid, vis, pin in specs:
                    s = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type,title,slug,public_id,content,"
                        "user_id,visibility,pinned_until) "
                        "VALUES (%s,%s,%s,%s,'正文',%s,%s," +
                        (pin if pin else 'NULL') + ")",
                        (typ, '五走' + typ, 'wsf5-' + s, 'w5' + s, uid, vis))
                    cls.doc_ids.append(cur.lastrowid)
                # 置顶文改成旧更新时间，新文保持最新
                cur.execute("UPDATE docs SET updated_at=NOW()-INTERVAL 10 DAY "
                            "WHERE id=%s", (cls.doc_ids[1],))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ids = [u[0] for u in cls.users.values()]
                ph = ','.join(['%s'] * len(ids))
                cur.execute("DELETE FROM friendships WHERE user_id IN (%s) "
                            "OR friend_id IN (%s)" % (ph, ph), ids + ids)
                cur.execute("DELETE FROM follows WHERE follower_id IN (%s) "
                            "OR followee_id IN (%s)" % (ph, ph), ids + ids)
                cur.execute("DELETE FROM note_series WHERE user_id IN (%s)" % ph, ids)
                cur.execute("DELETE FROM docs WHERE id IN (%s)" %
                            ','.join(['%s'] * len(cls.doc_ids)), cls.doc_ids)
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s)" % ph, ids)
                cur.execute("DELETE FROM users WHERE id IN (%s)" % ph, ids)
            conn.commit()
        finally:
            conn.close()

    def _h(self, name='me'):
        return {'Authorization': 'Bearer ' + self.users[name][1]}

    def test_followers_pagination_beyond_first_page(self):
        me = self.users['me'][0]
        seen = []
        for offset in (0, 2, 4):
            r = self.client.get(
                '/api/users/%d/followers?limit=2&offset=%d' % (me, offset),
                headers=self._h())
            self.assertEqual(r.status_code, 200, r.data)
            rows = r.get_json()
            self.assertEqual(r.headers.get('X-Total-Count'), '5')
            seen += [x['id'] for x in rows]
            expect_more = '1' if offset + len(rows) < 5 else '0'
            self.assertEqual(r.headers.get('X-Has-More'), expect_more)
        self.assertEqual(len(seen), 5)
        self.assertEqual(len(set(seen)), 5, '翻页不重不漏')

    def test_following_pagination_and_bad_params(self):
        me = self.users['me'][0]
        r = self.client.get('/api/users/%d/following?limit=1&offset=0' % me,
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual([x['id'] for x in r.get_json()],
                         [self.users['pal'][0]])
        self.assertEqual(r.headers.get('X-Total-Count'), '1')
        self.assertEqual(r.headers.get('X-Has-More'), '0')
        for bad in ('limit=abc', 'offset=-1', 'limit=0'):
            r = self.client.get('/api/users/%d/followers?%s' % (me, bad),
                                headers=self._h())
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn('error', r.get_json())

    def test_docs_sort_updated_pin_does_not_jump_queue(self):
        r = self.client.get('/api/docs?scope=mine&sort=updated&limit=1&page=1',
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        rows = r.get_json()
        self.assertEqual(len(rows), 1)
        # 第一页该是最新更新的「新类」，不是置顶的旧文
        self.assertEqual(rows[0]['id'], self.doc_ids[2])
        self.assertEqual(r.headers.get('X-Total-Count'), '3')
        self.assertEqual(r.headers.get('X-Has-More'), '1')

    def test_docs_types_by_scope(self):
        r = self.client.get('/api/docs/types?scope=mine', headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        types = {x['type'] for x in r.get_json()}
        self.assertIn('五走私密类' + self.sfx, types, '我的私密分类要数')
        self.assertNotIn('五走关注类' + self.sfx, types)
        r = self.client.get('/api/docs/types?scope=following',
                            headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        types = {x['type'] for x in r.get_json()}
        self.assertIn('五走关注类' + self.sfx, types)
        self.assertNotIn('五走路人类' + self.sfx, types, '没关注的人不算')
        self.assertNotIn('五走私密类' + self.sfx, types)
        r = self.client.get('/api/docs/types?scope=mine')
        self.assertEqual(r.status_code, 401, '游客没有「我的」分类')
        # 不带 scope 保持广场旧口径（公开分类）
        r = self.client.get('/api/docs/types')
        self.assertEqual(r.status_code, 200, r.data)


    def test_friend_request_at_numeric_username_not_id(self):
        # @纯数字是用户名写法，不许当数字 id 发给另一个人
        digits = '97' + ''.join(str(int(c, 16) % 10) for c in self.sfx)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x',%s)", (digits, '五走数字名' + self.sfx))
                cls_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        type(self).users['digits'] = (cls_id, '')
        r = self.client.post('/api/friends/request',
                             json={'user_id': '@' + digits},
                             headers=self._h('other'))
        self.assertEqual(r.status_code, 200, r.data)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT friend_id FROM friendships WHERE user_id=%s",
                            (self.users['other'][0],))
                rows = cur.fetchall()
        finally:
            conn.close()
        self.assertEqual([x['friend_id'] for x in rows], [cls_id])

    def test_banned_friend_masked_and_accept_neutral(self):
        # 申请人发完申请被封禁：列表遮蔽身份，同意时文案不谎称已注销
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO friendships (user_id,friend_id,status) "
                            "VALUES (%s,%s,'pending')",
                            (self.users['f0'][0], self.users['me'][0]))
                rid = cur.lastrowid
                cur.execute("UPDATE users SET banned=1 WHERE id=%s",
                            (self.users['f0'][0],))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/friends', headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        inc = [x for x in r.get_json()['incoming']
               if x['other_id'] == self.users['f0'][0]]
        self.assertEqual(len(inc), 1)
        self.assertNotIn('五走f0', inc[0]['nickname'] or '')
        self.assertFalse(inc[0].get('username'), '封禁者用户名不外露')
        self.assertFalse(inc[0].get('avatar'))
        r = self.client.post('/api/friends/%d' % rid,
                             json={'action': 'accept'}, headers=self._h())
        self.assertEqual(r.status_code, 404, r.data)
        self.assertNotIn('已注销', r.get_json().get('error', ''))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET banned=0 WHERE id=%s",
                            (self.users['f0'][0],))
            conn.commit()
        finally:
            conn.close()


    def test_series_private_chapter_meta_not_leaked(self):
        # 别人合集的私密章节：分类名/篇数/最近编辑时间不进搜索与详情
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                pal = self.users['pal'][0]
                cur.execute("INSERT INTO note_series (user_id,title) VALUES (%s,%s)",
                            (pal, '五走合集' + self.sfx))
                sid = cur.lastrowid
                ids = []
                for typ, vis in (('五走公开章类' + self.sfx, 'public'),
                                 ('五走私密章类' + self.sfx, 'private')):
                    sec = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type,title,slug,public_id,content,"
                        "user_id,visibility) VALUES (%s,%s,%s,%s,'正文',%s,%s)",
                        (typ, '五走章' + typ, 'wsf5-' + sec, 'w5' + sec, pal, vis))
                    ids.append(cur.lastrowid)
                for i, did in enumerate(ids):
                    cur.execute("INSERT INTO note_series_items "
                                "(series_id,doc_id,sort_order) VALUES (%s,%s,%s)",
                                (sid, did, i))
                # 私密章刚改过（时间戳最新），公开章是旧的
                cur.execute("UPDATE docs SET updated_at=NOW() WHERE id=%s", (ids[1],))
                cur.execute("UPDATE docs SET updated_at=NOW()-INTERVAL 30 DAY "
                            "WHERE id=%s", (ids[0],))
                cur.execute("UPDATE note_series SET updated_at=NOW()-INTERVAL 30 DAY "
                            "WHERE id=%s", (sid,))
            conn.commit()
        finally:
            conn.close()
        type(self).series_id = sid
        type(self).doc_ids += ids
        r = self.client.get('/api/search?q=' + '五走合集' + self.sfx +
                            '&scope=mixed', headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        body = r.get_data(as_text=True)
        self.assertNotIn('五走私密章类' + self.sfx, body, '搜索不漏私密章分类')
        r = self.client.get('/api/series/%d' % sid, headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        data = r.get_json()['data']
        self.assertNotIn('五走私密章类' + self.sfx,
                         str(data.get('chapter_types')))
        import time
        self.assertLess(data['latest_updated_at'], time.time() - 86400,
                        '详情最近更新不认私密章时间')

    def test_my_series_pagination(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for i in range(3):
                    cur.execute("INSERT INTO note_series (user_id,title) "
                                "VALUES (%s,%s)",
                                (self.users['me'][0], '五走我的合集%d' % i + self.sfx))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/series/mine?limit=2&page=1', headers=self._h())
        self.assertEqual(r.status_code, 200, r.data)
        d = r.get_json()['data']
        self.assertEqual(len(d['items']), 2)
        self.assertTrue(d['has_more'])
        self.assertGreaterEqual(d['total'], 3)
        r = self.client.get('/api/series/mine?limit=2&page=2', headers=self._h())
        d2 = r.get_json()['data']
        self.assertTrue(d2['items'])
        self.assertFalse({x['id'] for x in d['items']} &
                         {x['id'] for x in d2['items']}, '翻页不重')
        # 不带分页参数保持旧口径全量（App 在用）
        r = self.client.get('/api/series/mine', headers=self._h())
        self.assertGreaterEqual(len(r.get_json()['data']['items']), 3)


if __name__ == '__main__':
    unittest.main()
