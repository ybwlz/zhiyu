# -*- coding: utf-8 -*-
"""后端遗留组三（2026-12-27）：
①书房搜父文件夹含子夹/孙夹笔记（/api/search 与 /api/docs folder_id 同口径，
  别人的文件夹不泄露、总数含子夹）
②广场信息流服务端排序分页：/api/docs sort=recommend|hot|latest +
  following=1，分页稳定不重不漏、合集章节不散列、旧调用不变
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_legacy3_1227.py -v
"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

class BeLegacy3Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.sfx = secrets.token_hex(4)
        cls.kw = '子夹词' + cls.sfx
        cls.type_name = '遗留三' + cls.sfx
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.users = {}
                for name in ('me', 'other', 'author', 'author2'):
                    cur.execute("INSERT INTO users (username,password_hash,nickname,role) VALUES (%s,'x',%s,'user')",
                                ('bl3-'+name+'-'+cls.sfx, '遗留三'+name))
                    uid = cur.lastrowid; tok = secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
                me = cls.users['me'][0]; other = cls.users['other'][0]
                # 文件夹：父 > 子 > 孙；别人的同名层级
                def folder(uid, parent, name, so=0):
                    cur.execute("INSERT INTO folders (user_id,parent_id,name,sort_order) VALUES (%s,%s,%s,%s)",
                                (uid, parent, name, so))
                    return cur.lastrowid
                cls.f_parent = folder(me, None, '父夹'+cls.sfx)
                cls.f_child = folder(me, cls.f_parent, '子夹'+cls.sfx)
                cls.f_grand = folder(me, cls.f_child, '孙夹'+cls.sfx)
                cls.f_other = folder(other, None, '别人的夹'+cls.sfx)
                cls.docs = {}
                def doc(uid, title, folder_id=None, vis='private', likes=0, favs=0, comments=0, pinned=False, typ=None):
                    s = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (user_id,title,slug,public_id,content,visibility,type,folder_id,"
                        "likes_count,favorites_count,comments_count,pinned_until) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                        (uid, title, 'bl3-'+s, 'bl3'+s, cls.kw+' 正文', vis,
                         typ or ('note'+cls.sfx), folder_id, likes, favs, comments,
                         '2099-01-01 00:00:00' if pinned else None))
                    return cur.lastrowid
                cls.docs['in_parent'] = doc(me, '父夹篇'+cls.sfx, cls.f_parent)
                cls.docs['in_child'] = doc(me, '子夹篇'+cls.sfx, cls.f_child)      # 私密自己的
                cls.docs['in_grand'] = doc(me, '孙夹篇'+cls.sfx, cls.f_grand, vis='public')
                cls.docs['in_other'] = doc(other, '别人篇'+cls.sfx, cls.f_other)   # 私密别人的
                cls.docs['no_folder'] = doc(me, '未分类篇'+cls.sfx, None)
                # 广场：同 type 公开篇，点赞/热度/置顶各异
                author = cls.users['author'][0]; author2 = cls.users['author2'][0]
                cls.docs['pin_low'] = doc(author, '置顶低赞'+cls.sfx, vis='public', likes=1, pinned=True, typ=cls.type_name)
                cls.docs['likes_high'] = doc(author, '高赞'+cls.sfx, vis='public', likes=90, favs=0, comments=0, typ=cls.type_name)
                cls.docs['heat_high'] = doc(author2, '高热'+cls.sfx, vis='public', likes=10, favs=50, comments=50, typ=cls.type_name)
                cls.docs['plain'] = doc(author2, '普通'+cls.sfx, vis='public', likes=5, typ=cls.type_name)
                cls.docs['chapter'] = doc(author, '合集章节'+cls.sfx, vis='public', likes=999, typ=cls.type_name)
                cur.execute("INSERT INTO note_series (user_id,title) VALUES (%s,%s)", (author, '遗留三合集'+cls.sfx))
                cls.series_id = cur.lastrowid
                cur.execute("INSERT INTO note_series_items (series_id,doc_id,sort_order) VALUES (%s,%s,0)",
                            (cls.series_id, cls.docs['chapter']))
                # me 只关注 author
                cur.execute("INSERT INTO follows (follower_id,followee_id) VALUES (%s,%s)", (me, author))
            conn.commit()
        finally: conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                uids = [u for u, _ in cls.users.values()]
                ph = ','.join(['%s']*len(uids))
                cur.execute("DELETE FROM note_series_items WHERE series_id=%s", (cls.series_id,))
                cur.execute("DELETE FROM note_series WHERE id=%s", (cls.series_id,))
                cur.execute(f"DELETE FROM follows WHERE follower_id IN ({ph}) OR followee_id IN ({ph})", uids+uids)
                cur.execute("DELETE FROM docs WHERE title LIKE %s", ('%'+cls.sfx,))
                cur.execute(f"DELETE FROM folders WHERE user_id IN ({ph})", uids)
                cur.execute(f"DELETE FROM tokens WHERE user_id IN ({ph})", uids)
                cur.execute(f"DELETE FROM users WHERE id IN ({ph})", uids)
            conn.commit()
        finally: conn.close()

    def _auth(self, n): return {'Authorization': 'Bearer ' + self.users[n][1]}

    def test_search_parent_folder_includes_descendants(self):
        r = self.client.get('/api/search', query_string={
            'q': self.kw, 'scope': 'mine', 'folder_id': self.f_parent, 'limit': 50},
            headers=self._auth('me'))
        d = r.get_json(); self.assertEqual(r.status_code, 200, d)
        ids = {x['id'] for x in d['results']}
        self.assertEqual(ids, {self.docs['in_parent'], self.docs['in_child'], self.docs['in_grand']}, d)
        self.assertEqual(d['total'], 3)  # 总数含子夹，明说不假
        # 子夹只含自己+孙夹，不含父夹直属
        r = self.client.get('/api/search', query_string={
            'q': self.kw, 'scope': 'mine', 'folder_id': self.f_child, 'limit': 50},
            headers=self._auth('me'))
        ids = {x['id'] for x in r.get_json()['results']}
        self.assertEqual(ids, {self.docs['in_child'], self.docs['in_grand']})
        # 别人的文件夹：空，不泄露
        r = self.client.get('/api/search', query_string={
            'q': self.kw, 'scope': 'mine', 'folder_id': self.f_other, 'limit': 50},
            headers=self._auth('me'))
        self.assertEqual(r.get_json()['total'], 0)
        self.assertEqual(r.get_json()['results'], [])

    def test_list_docs_folder_includes_descendants(self):
        r = self.client.get('/api/docs', query_string={
            'scope': 'mine', 'folder_id': self.f_parent}, headers=self._auth('me'))
        self.assertEqual(r.status_code, 200)
        ids = {x['id'] for x in r.get_json()}
        self.assertTrue({self.docs['in_parent'], self.docs['in_child'], self.docs['in_grand']} <= ids, ids)
        self.assertNotIn(self.docs['no_folder'], ids)
        r = self.client.get('/api/docs', query_string={
            'scope': 'mine', 'folder_id': self.f_other}, headers=self._auth('me'))
        self.assertEqual(r.get_json(), [])

    def _feed(self, qs, auth=None):
        return self.client.get('/api/docs?scope=public&type=%s%s' % (self.type_name, qs),
                               headers=self._auth(auth) if auth else {})

    def test_feed_sort_recommend_hot_latest_paged(self):
        # recommend：置顶 > 点赞；合集章节不散列
        r = self._feed('&sort=recommend&page=1&limit=2')
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual([x['id'] for x in r.get_json()],
                         [self.docs['pin_low'], self.docs['likes_high']])
        self.assertEqual(r.headers.get('X-Total-Count'), '4')  # 章节不计
        self.assertEqual(r.headers.get('X-Has-More'), '1')
        r2 = self._feed('&sort=recommend&page=2&limit=2')
        ids2 = [x['id'] for x in r2.get_json()]
        self.assertEqual(ids2, [self.docs['heat_high'], self.docs['plain']])
        self.assertEqual(r2.headers.get('X-Has-More'), '0')
        # hot：置顶仍最前，其次热度（收藏*3+点赞*2+评论）
        r = self._feed('&sort=hot&page=1&limit=10')
        self.assertEqual([x['id'] for x in r.get_json()],
                         [self.docs['pin_low'], self.docs['heat_high'],
                          self.docs['likes_high'], self.docs['plain']])
        # latest 与旧调用：置顶 + 更新时间倒序（后建在前）
        r = self._feed('&sort=latest&page=1&limit=10')
        latest_ids = [x['id'] for x in r.get_json()]
        self.assertEqual(latest_ids[0], self.docs['pin_low'])
        self.assertNotIn(self.docs['chapter'], latest_ids)
        r_old = self._feed('')
        self.assertEqual([x['id'] for x in r_old.get_json()], latest_ids)
        # 非法 sort 明说 400，不静默乱序
        self.assertEqual(self._feed('&sort=bogus&page=1').status_code, 400)

    def test_feed_following_filter_server_side(self):
        r = self._feed('&following=1&sort=latest&page=1&limit=10', auth='me')
        self.assertEqual(r.status_code, 200, r.get_json())
        ids = {x['id'] for x in r.get_json()}
        self.assertEqual(ids, {self.docs['pin_low'], self.docs['likes_high']})  # 只 author，章节仍不散
        self.assertEqual(r.headers.get('X-Total-Count'), '2')
        # 游客 following：空列表，不泄露也不报错装有
        r = self._feed('&following=1&page=1&limit=10')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), [])
        self.assertEqual(r.headers.get('X-Total-Count'), '0')

    def test_public_types_counts_exclude_series_chapters(self):
        r = self.client.get('/api/docs/types')
        self.assertEqual(r.status_code, 200, r.get_json())
        row = [x for x in r.get_json() if x['type'] == self.type_name]
        self.assertEqual(len(row), 1)
        self.assertEqual(row[0]['count'], 4)  # 合集章节不计，与信息流同口径

if __name__ == '__main__':
    unittest.main()
