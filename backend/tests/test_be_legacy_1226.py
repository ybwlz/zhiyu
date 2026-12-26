# -*- coding: utf-8 -*-
"""后端遗留接口组（2026-12-26）：
①收藏/点赞分页（带 page/limit 回 {items,total,has_more}，不带参数旧数组不变；
  本人失效收藏明说 unavailable，别人看不到失效条目）
②浏览历史删单条/清空（只删自己的 read_logs）
③我的反馈 GET /api/feedback/mine（只看自己的，含状态/回复）
④search.py 无 SyntaxWarning
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_legacy_1226.py -v
"""
import os, secrets, sys, unittest, warnings
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

class BeLegacyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.sfx = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.users = {}
                for name in ('me', 'other', 'author'):
                    cur.execute("INSERT INTO users (username,password_hash,nickname,role) VALUES (%s,'x',%s,'user')",
                                ('blg-'+name+'-'+cls.sfx, '遗留'+name))
                    uid = cur.lastrowid; tok = secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
                author = cls.users['author'][0]; me = cls.users['me'][0]
                cls.docs = {}
                for key, vis in (('pub1','public'),('pub2','public'),('pub3','public'),('priv','private')):
                    cur.execute("INSERT INTO docs (user_id,title,slug,content,visibility,type) VALUES (%s,%s,%s,'正文',%s,'note')",
                                (author, 'blg-'+key+'-'+cls.sfx, 'blg-'+key+'-'+cls.sfx, vis))
                    cls.docs[key] = cur.lastrowid
                # 收藏：3 公开 + 1 转私密 + 1 已删（doc 行不存在的孤儿收藏）
                for k in ('pub1','pub2','pub3','priv'):
                    cur.execute("INSERT INTO note_favorites (user_id,doc_id) VALUES (%s,%s)", (me, cls.docs[k]))
                cur.execute("INSERT INTO note_favorites (user_id,doc_id) VALUES (%s,%s)", (me, 999999001))
                for k in ('pub1','priv'):
                    cur.execute("INSERT INTO note_likes (user_id,doc_id) VALUES (%s,%s)", (me, cls.docs[k]))
                # 浏览历史
                for k in ('pub1','pub2'):
                    cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds) VALUES (%s,%s,60)", (me, cls.docs[k]))
                cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds) VALUES (%s,%s,60)",
                            (cls.users['other'][0], cls.docs['pub1']))
            conn.commit()
        finally: conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                uids = [u for u,_ in cls.users.values()]
                ph = ','.join(['%s']*len(uids))
                for t in ('note_favorites','note_likes','read_logs','user_feedback','tokens'):
                    col = 'user_id'
                    cur.execute(f"DELETE FROM {t} WHERE {col} IN ({ph})", uids)
                cur.execute("DELETE FROM docs WHERE title LIKE %s", ('blg-%-'+cls.sfx,))
                cur.execute(f"DELETE FROM users WHERE id IN ({ph})", uids)
            conn.commit()
        finally: conn.close()

    def _auth(self, n): return {'Authorization': 'Bearer ' + self.users[n][1]}

    def test_favorites_pagination_and_unavailable(self):
        me = self.users['me'][0]
        # 旧调用：不带参数仍是数组、只有公开有效条目（App 不破）
        r = self.client.get(f'/api/users/{me}/favorites', headers=self._auth('me'))
        self.assertEqual(r.status_code, 200); self.assertIsInstance(r.get_json(), list)
        self.assertEqual(len(r.get_json()), 3)
        # 分页：本人能看到失效条目并明说
        r = self.client.get(f'/api/users/{me}/favorites?page=1&limit=2', headers=self._auth('me'))
        d = r.get_json(); self.assertEqual(r.status_code, 200, d)
        self.assertEqual(d['total'], 5); self.assertTrue(d['has_more']); self.assertEqual(len(d['items']), 2)
        r = self.client.get(f'/api/users/{me}/favorites?page=1&limit=50', headers=self._auth('me'))
        items = r.get_json()['items']; self.assertFalse(r.get_json()['has_more'])
        un = [i for i in items if i.get('unavailable')]
        self.assertEqual(len(un), 2, items)
        reasons = {i['unavailable_reason'] for i in un}
        self.assertEqual(reasons, {'private', 'deleted'})
        for i in un: self.assertFalse(i.get('excerpt'))  # 失效不泄露正文摘要
        # 别人看：只有公开、total 不含失效
        r = self.client.get(f'/api/users/{me}/favorites?page=1&limit=50', headers=self._auth('other'))
        d = r.get_json(); self.assertEqual(d['total'], 3)
        self.assertTrue(all(not i.get('unavailable') for i in d['items']))
        # 点赞同款
        r = self.client.get(f'/api/users/{me}/likes?page=1&limit=50', headers=self._auth('me'))
        d = r.get_json(); self.assertEqual(d['total'], 2)
        self.assertEqual(sum(1 for i in d['items'] if i.get('unavailable')), 1)
        # 坏参数不 500
        r = self.client.get(f'/api/users/{me}/favorites?page=abc&limit=-9', headers=self._auth('me'))
        self.assertEqual(r.status_code, 200)

    def test_history_delete_single_and_clear(self):
        c = self.client
        self.assertEqual(c.delete(f"/api/reading/history/{self.docs['pub1']}").status_code, 401)
        r = c.delete(f"/api/reading/history/{self.docs['pub1']}", headers=self._auth('me'))
        self.assertEqual(r.status_code, 200, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM read_logs WHERE user_id=%s AND doc_id=%s",
                            (self.users['me'][0], self.docs['pub1'])); self.assertEqual(cur.fetchone()['c'], 0)
                # 别人的记录不动
                cur.execute("SELECT COUNT(*) c FROM read_logs WHERE user_id=%s AND doc_id=%s",
                            (self.users['other'][0], self.docs['pub1'])); self.assertEqual(cur.fetchone()['c'], 1)
        finally: conn.close()
        # 清空只清自己的
        r = c.delete('/api/reading/history', headers=self._auth('me'))
        self.assertEqual(r.status_code, 200, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) c FROM read_logs WHERE user_id=%s", (self.users['me'][0],))
                self.assertEqual(cur.fetchone()['c'], 0)
                cur.execute("SELECT COUNT(*) c FROM read_logs WHERE user_id=%s", (self.users['other'][0],))
                self.assertEqual(cur.fetchone()['c'], 1)
        finally: conn.close()

    def test_my_feedback(self):
        c = self.client
        self.assertEqual(c.get('/api/feedback/mine').status_code, 401)
        r = c.post('/api/feedback', headers=self._auth('me'),
                   json={'category':'bug','content':'我的反馈 blg-'+self.sfx})
        self.assertEqual(r.status_code, 200, r.get_json()); fid = r.get_json()['id']
        c.post('/api/feedback', headers=self._auth('other'),
               json={'category':'bug','content':'别人的反馈 blg-'+self.sfx})
        r = c.get('/api/feedback/mine', headers=self._auth('me'))
        self.assertEqual(r.status_code, 200, r.get_json())
        items = r.get_json()['items']
        self.assertEqual([i['id'] for i in items], [fid])
        self.assertEqual(items[0]['status'], 'new'); self.assertIn('reply', items[0])

    def test_search_no_syntax_warning(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'search.py')
        src = open(path, encoding='utf-8').read()
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter('always'); compile(src, path, 'exec')
        bad = [x for x in w if issubclass(x.category, SyntaxWarning)]
        self.assertEqual(bad, [], [str(x.message) for x in bad])

if __name__ == '__main__': unittest.main()
