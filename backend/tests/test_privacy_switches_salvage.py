# -*- coding: utf-8 -*-
"""batch-next2 打捞 privacy-switches 独有拦截（列口径用 main 隐私全面化）：
profile_visible 关→主页笔记/收藏/点赞对他人空+profile_private；
following_public 关→粉丝列表对他人空；annotations_public 关→墨迹对他人空。
本人不受影响。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.c = app.test_client(); cls.s = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.ids = {}
                for n in ('a','b'):
                    cur.execute("INSERT INTO users (username,password_hash,nickname,bio) VALUES (%s,'x',%s,'简介')",(f'psv-{n}-{cls.s}',f'打捞{n}'))
                    cls.ids[n]=cur.lastrowid
                    tok=secrets.token_hex(24); cls.ids['tok_'+n]=tok
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",(tok,cls.ids[n]))
                cur.execute("INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) VALUES ('note','打捞公开笔记',%s,%s,'正文',%s,'public')",('psv-doc-'+cls.s,secrets.token_hex(8),cls.ids['a']))
                cls.doc=cur.lastrowid
                cur.execute("INSERT INTO follows (follower_id,followee_id) VALUES (%s,%s)",(cls.ids['b'],cls.ids['a']))
                cur.execute("INSERT INTO note_inks (note_id,user_id,block_id,strokes) VALUES (%s,%s,'b1','[]')",(cls.doc,cls.ids['a']))
            conn.commit()
        finally: conn.close()
    @classmethod
    def tearDownClass(cls):
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_inks WHERE note_id=%s",(cls.doc,))
                cur.execute("DELETE FROM docs WHERE id=%s",(cls.doc,))
                for n in ('a','b'):
                    cur.execute("DELETE FROM follows WHERE follower_id=%s OR followee_id=%s",(cls.ids[n],cls.ids[n]))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s",(cls.ids[n],))
                    cur.execute("DELETE FROM users WHERE id=%s",(cls.ids[n],))
            conn.commit()
        finally: conn.close()
    def _set(self,**kw):
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                for k,v in kw.items(): cur.execute(f"UPDATE users SET {k}=%s WHERE id=%s",(v,self.ids['a']))
            conn.commit()
        finally: conn.close()
    def _h(self,n): return {'Authorization':'Bearer '+self.ids['tok_'+n]}
    def test_profile_private_gates_lists(self):
        a=self.ids['a']
        self.assertTrue(self.c.get(f'/api/users/{a}/notes',headers=self._h('b')).get_json())
        self._set(profile_visible=0)
        try:
            self.assertEqual(self.c.get(f'/api/users/{a}/notes',headers=self._h('b')).get_json(),[])
            self.assertEqual(self.c.get(f'/api/users/{a}/favorites',headers=self._h('b')).get_json(),[])
            self.assertEqual(self.c.get(f'/api/users/{a}/likes',headers=self._h('b')).get_json(),[])
            prof=self.c.get(f'/api/users/{a}',headers=self._h('b')).get_json()
            self.assertTrue(prof.get('profile_private'))
            self.assertTrue(self.c.get(f'/api/users/{a}/notes',headers=self._h('a')).get_json())
        finally: self._set(profile_visible=1)
    def test_followers_and_ink_gates(self):
        a=self.ids['a']
        self.assertTrue(self.c.get(f'/api/users/{a}/followers',headers=self._h('b')).get_json())
        self._set(following_public=0,annotations_public=0)
        try:
            self.assertEqual(self.c.get(f'/api/users/{a}/followers',headers=self._h('b')).get_json(),[])
            self.assertTrue(self.c.get(f'/api/users/{a}/followers',headers=self._h('a')).get_json())
            self.assertEqual(self.c.get(f'/api/notes/{self.doc}/inks',headers=self._h('b')).get_json(),[])
            self.assertTrue(self.c.get(f'/api/notes/{self.doc}/inks',headers=self._h('a')).get_json())
        finally: self._set(following_public=1,annotations_public=1)
if __name__=='__main__': unittest.main()
