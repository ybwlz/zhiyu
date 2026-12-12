# -*- coding: utf-8 -*-
"""合集追更：追更/取消、整本收藏自动追更、新章节通知、自己不能追。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app
from tests.test_series import _seed_users, _seed_doc

class SeriesFollowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client=app.test_client()
        cls.users=_seed_users(); cls.a,cls.atok=cls.users['a']; cls.b,cls.btok=cls.users['b']
        cls.d1=_seed_doc(cls.a,'第一章','public'); cls.d2=_seed_doc(cls.a,'第二章','public')
        r=cls.client.post('/api/series',json={'title':'追更合集'},headers={'Authorization':'Bearer '+cls.atok})
        cls.sid=r.get_json()['data']['id']
        cls.client.put(f'/api/series/{cls.sid}/items',json={'doc_ids':[cls.d1]},headers={'Authorization':'Bearer '+cls.atok})
    @classmethod
    def tearDownClass(cls):
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM notifications WHERE actor_id=%s",(cls.a,))
                cur.execute("DELETE FROM series_follows WHERE series_id=%s",(cls.sid,))
                cur.execute("DELETE FROM reading_list WHERE user_id IN (%s,%s)",(cls.a,cls.b))
                cur.execute("DELETE FROM note_series_items WHERE series_id=%s",(cls.sid,))
                cur.execute("DELETE FROM note_series WHERE id=%s",(cls.sid,))
                cur.execute("DELETE FROM docs WHERE id IN (%s,%s)",(cls.d1,cls.d2))
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s,%s)",(cls.a,cls.b))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",(cls.a,cls.b))
            conn.commit()
        finally: conn.close()
    def test_follow_collect_notify_unfollow(self):
        h={'Authorization':'Bearer '+self.btok}; ha={'Authorization':'Bearer '+self.atok}
        self.assertEqual(self.client.post(f'/api/series/{self.sid}/follow',headers=ha).status_code,400)
        r=self.client.post(f'/api/series/{self.sid}/follow',headers=h); self.assertTrue(r.get_json()['data']['is_following'])
        d=self.client.get(f'/api/series/{self.sid}',headers=h).get_json()['data']
        self.assertTrue(d['is_following']); self.assertEqual(d['follower_count'],1)
        # 新章节 -> 通知
        self.client.put(f'/api/series/{self.sid}/items',json={'doc_ids':[self.d1,self.d2]},headers=ha)
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT type,doc_id,extra FROM notifications WHERE user_id=%s AND type='series_update'",(self.b,))
                rows=cur.fetchall()
        finally: conn.close()
        self.assertEqual(len(rows),1); self.assertEqual(rows[0]['doc_id'],self.d2); self.assertIn('追更合集',rows[0]['extra'])
        # 取消后整本收藏自动追更回来
        self.client.delete(f'/api/series/{self.sid}/follow',headers=h)
        r=self.client.post(f'/api/series/{self.sid}/collect',headers=h)
        self.assertTrue(r.get_json()['data']['is_following'])
        d=self.client.get(f'/api/series/{self.sid}',headers=h).get_json()['data']; self.assertTrue(d['is_following'])
if __name__=='__main__': unittest.main()
