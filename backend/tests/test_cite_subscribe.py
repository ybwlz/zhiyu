# -*- coding: utf-8 -*-
"""单篇订阅 + 引用：订阅/取消、更新通知、引用落表+被引通知、自己不能订阅。"""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app
from tests.test_series import _seed_users, _seed_doc

class CiteSubscribeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client=app.test_client()
        cls.users=_seed_users(); cls.a,cls.atok=cls.users['a']; cls.b,cls.btok=cls.users['b']
        cls.d1=_seed_doc(cls.a,'被订阅的文章','public')
        cls.priv=_seed_doc(cls.a,'私密文章','private')
    @classmethod
    def tearDownClass(cls):
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM notifications WHERE actor_id IN (%s,%s)",(cls.a,cls.b))
                cur.execute("DELETE FROM doc_subscriptions WHERE user_id IN (%s,%s)",(cls.a,cls.b))
                cur.execute("DELETE FROM doc_references WHERE from_user_id IN (%s,%s)",(cls.a,cls.b))
                cur.execute("DELETE FROM doc_versions WHERE doc_id IN (SELECT id FROM docs WHERE user_id IN (%s,%s))",(cls.a,cls.b))
                cur.execute("DELETE FROM docs WHERE user_id IN (%s,%s)",(cls.a,cls.b))
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s,%s)",(cls.a,cls.b))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",(cls.a,cls.b))
            conn.commit()
        finally: conn.close()
    def _notifs(self,uid,typ):
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT doc_id,extra FROM notifications WHERE user_id=%s AND type=%s",(uid,typ))
                return cur.fetchall()
        finally: conn.close()
    def test_subscribe_update_notify_unsubscribe(self):
        ha={'Authorization':'Bearer '+self.atok}; hb={'Authorization':'Bearer '+self.btok}
        self.assertEqual(self.client.post(f'/api/docs/{self.d1}/subscribe',headers=ha).status_code,400)
        self.assertIn(self.client.post(f'/api/docs/{self.priv}/subscribe',headers=hb).status_code,(403,404))
        r=self.client.post(f'/api/docs/{self.d1}/subscribe',headers=hb)
        self.assertTrue(r.get_json()['is_subscribed']); self.assertEqual(r.get_json()['subscriber_count'],1)
        d=self.client.get(f'/api/docs/{self.d1}',headers=hb).get_json()
        self.assertTrue(d['is_subscribed']); self.assertEqual(d['subscriber_count'],1)
        mine=self.client.get('/api/docs/subscriptions',headers=hb).get_json()['items']
        self.assertEqual([i['doc_id'] for i in mine],[self.d1])
        # 作者更新公开版 -> 订阅者收到 doc_update
        r=self.client.put(f'/api/docs/{self.d1}',json={'type':'笔记','title':'被订阅的文章','content':'新正文','visibility':'public'},headers=ha)
        self.assertEqual(r.status_code,200)
        rows=self._notifs(self.b,'doc_update')
        self.assertEqual(len(rows),1); self.assertEqual(rows[0]['doc_id'],self.d1)
        # 取消后不再通知
        self.client.delete(f'/api/docs/{self.d1}/subscribe',headers=hb)
        self.client.put(f'/api/docs/{self.d1}',json={'type':'笔记','title':'被订阅的文章','content':'又新正文','visibility':'public'},headers=ha)
        self.assertEqual(len(self._notifs(self.b,'doc_update')),1)
    def test_cite_sync_and_notify(self):
        hb={'Authorization':'Bearer '+self.btok}
        r=self.client.post('/api/docs',json={'title':'引用方的文章','type':'笔记','visibility':'public',
            'content':f'开头\n\n:::cite {self.d1} 被订阅的文章\n\n结尾'},headers=hb)
        self.assertEqual(r.status_code,200); from_id=r.get_json()['id']
        d=self.client.get(f'/api/docs/{from_id}',headers=hb).get_json()
        self.assertEqual([x['doc_id'] for x in d['references']],[self.d1])
        target=self.client.get(f'/api/docs/{self.d1}',headers=hb).get_json()
        self.assertEqual(target['cited_by_count'],1)
        self.assertEqual(target['cited_by'][0]['doc_id'],from_id)
        rows=self._notifs(self.a,'doc_cited')
        self.assertEqual(len(rows),1); self.assertIn('引用方的文章',rows[0]['extra'])
        # 删掉引用行再保存：关系清掉，不重复通知
        self.client.put(f'/api/docs/{from_id}',json={'type':'笔记','title':'引用方的文章','content':'没引用了','visibility':'public'},headers=hb)
        d=self.client.get(f'/api/docs/{from_id}',headers=hb).get_json()
        self.assertEqual(d['references'],[])
        self.assertEqual(len(self._notifs(self.a,'doc_cited')),1)
if __name__=='__main__': unittest.main()
