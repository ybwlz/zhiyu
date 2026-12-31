# -*- coding: utf-8 -*-
"""网页广场/动态/好友四走（2026-12-31）后端：
1. 封禁用户不进搜人/推荐（搜到了也关注不了、加不了好友，纯误导）；
2. /api/series?following=1 服务端只回关注的人的合集（动态此前拉全站
   前 100 本再前端筛，关注者的合集会被整批挤掉）；
3. /api/docs 列表带 author_followed_by_me（广场关注按钮只靠关注列表
   前 200 人判断，关注超 200 时已关注作者谎报「+ 关注」，点下去
   无确认地取关）。
本地 MariaDB，跑完清理。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


class SquareFeed4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.sfx = secrets.token_hex(4)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for name, banned in (('me', 0), ('pal', 0), ('bad', 1), ('other', 0)):
                    cur.execute(
                        "INSERT INTO users (username,password_hash,nickname,banned) "
                        "VALUES (%s,'x',%s,%s)",
                        ('wsf4-%s-%s' % (name, cls.sfx), '四走' + name + cls.sfx, banned))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                                "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
                me = cls.users['me'][0]
                # 我关注 pal；pal 与 other 各一本有公开章节的合集、一篇公开笔记
                cur.execute("INSERT INTO follows (follower_id,followee_id) VALUES (%s,%s)",
                            (me, cls.users['pal'][0]))
                cls.doc_ids, cls.series_ids = [], []
                for name in ('pal', 'other', 'bad'):
                    uid = cls.users[name][0]
                    s = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) "
                        "VALUES ('笔记',%s,%s,%s,'正文',%s,'public')",
                        ('四走笔记' + name + cls.sfx, 'wsf4-' + s, 'w4' + s, uid))
                    did = cur.lastrowid
                    cls.doc_ids.append(did)
                    cur.execute("INSERT INTO note_series (user_id,title) VALUES (%s,%s)",
                                (uid, '四走合集' + name + cls.sfx))
                    sid = cur.lastrowid
                    cls.series_ids.append(sid)
                    cur.execute("INSERT INTO note_series_items (series_id,doc_id,sort_order) "
                                "VALUES (%s,%s,0)", (sid, did))
                # pal 另发一篇散篇（不在合集里），广场列表要能看到
                s = secrets.token_hex(6)
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) "
                    "VALUES ('笔记',%s,%s,%s,'正文',%s,'public')",
                    ('四走散篇' + cls.sfx, 'wsf4-' + s, 'w4' + s, cls.users['pal'][0]))
                cls.loose_doc = cur.lastrowid
                cls.doc_ids.append(cls.loose_doc)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for sid in cls.series_ids:
                    cur.execute("DELETE FROM note_series_items WHERE series_id=%s", (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid, _ in cls.users.values():
                    cur.execute("DELETE FROM follows WHERE follower_id=%s OR followee_id=%s", (uid, uid))
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                for uid, _ in cls.users.values():
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def hdr(self, name):
        return {'Authorization': 'Bearer ' + self.users[name][1]}

    def test_banned_not_in_user_search(self):
        r = self.client.get('/api/users/search?q=' + self.sfx + '&offset=0&limit=50',
                            headers=self.hdr('me'))
        self.assertEqual(r.status_code, 200, r.data)
        ids = [u['id'] for u in r.get_json()['items']]
        self.assertIn(self.users['pal'][0], ids)
        self.assertNotIn(self.users['bad'][0], ids, '封禁用户不该搜得到')

    def test_banned_not_in_recommended(self):
        r = self.client.get('/api/users/recommended', headers=self.hdr('me'))
        self.assertEqual(r.status_code, 200, r.data)
        ids = [u['id'] for u in r.get_json()]
        self.assertNotIn(self.users['bad'][0], ids, '封禁用户不该进推荐')

    def test_series_following_server_filter(self):
        r = self.client.get('/api/series?following=1&limit=100', headers=self.hdr('me'))
        self.assertEqual(r.status_code, 200, r.data)
        items = r.get_json()['data']['items']
        titles = [x['title'] for x in items]
        self.assertIn('四走合集pal' + self.sfx, titles)
        self.assertNotIn('四走合集other' + self.sfx, titles, '没关注的人的合集不进关注动态')
        self.assertNotIn('四走合集bad' + self.sfx, titles)

    def test_series_following_guest_empty(self):
        r = self.client.get('/api/series?following=1&limit=100')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['data']['items'], [], '游客没有关注流，回空不回全站')

    def test_docs_author_followed_flag(self):
        r = self.client.get('/api/docs?scope=public&page=1&limit=100', headers=self.hdr('me'))
        self.assertEqual(r.status_code, 200, r.data)
        rows = {x['id']: x for x in r.get_json()}
        self.assertIn(self.loose_doc, rows)
        self.assertTrue(rows[self.loose_doc].get('author_followed_by_me'),
                        '已关注作者的笔记要带 author_followed_by_me=true')


if __name__ == '__main__':
    unittest.main()
