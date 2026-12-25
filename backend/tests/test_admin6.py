# -*- coding: utf-8 -*-
"""管理后台第六刀：评论所属笔记状态、AI日志/摘要搜索、备案校验、合集隐藏、商城上下架/订单。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin6.py -v
"""
import os, secrets, sys, unittest, uuid
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash
from db import get_conn, init_db
from app import app


class Admin6Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client()
        cls.uids = []; cls.doc_ids = []; cls.series_ids = []
        cls.comment_ids = []; cls.log_ids = []; cls.digest_ids = []
        cls.order_ids = []; cls.goods_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for i in cls.comment_ids: cur.execute("DELETE FROM note_comments WHERE id=%s", (i,))
                for i in cls.log_ids: cur.execute("DELETE FROM ai_chat_logs WHERE id=%s", (i,))
                for i in cls.digest_ids: cur.execute("DELETE FROM daily_digests WHERE id=%s", (i,))
                for i in cls.order_ids: cur.execute("DELETE FROM mall_orders WHERE id=%s", (i,))
                for i in cls.goods_ids: cur.execute("DELETE FROM mall_goods WHERE id=%s", (i,))
                for i in cls.series_ids:
                    cur.execute("DELETE FROM note_series_items WHERE series_id=%s", (i,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (i,))
                for i in cls.doc_ids:
                    cur.execute("DELETE FROM resources WHERE id=%s", (i,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (i,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
                cur.execute("DELETE FROM site_config WHERE k IN ('icp_no','icp_link','gongan_no','gongan_link')")
            conn.commit()
        finally:
            conn.close()

    def _user(self, role='user', nick=None):
        suffix = secrets.token_hex(4); username = f'a6-{role}-{suffix}'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname,email,email_verified,public_id,role) VALUES (%s,%s,%s,%s,1,%s,%s)",
                            (username, generate_password_hash('Pass12345'), nick or f'六{role}',
                             f'{username}@example.com', secrets.token_hex(8), role))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,session_id,user_id,device_name,platform,ip_address,last_seen_at,expires_at,created_at) VALUES (%s,%s,%s,'测试','android','127.0.0.1',%s,%s,%s)",
                            (tok, str(uuid.uuid4()), uid, datetime.now(),
                             datetime.now() + timedelta(days=30), datetime.now()))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid); return uid, tok, username

    def _doc(self, uid, title, visibility='public', trashed=False):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                from resource_sync import sync_doc
                cur.execute("INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) VALUES ('note',%s,%s,%s,'# 正文',%s,%s)",
                            (title, 'a6-doc-' + secrets.token_hex(6), secrets.token_hex(8), uid, visibility))
                did = cur.lastrowid
                sync_doc(cur, did)
                if trashed:
                    cur.execute("UPDATE docs SET trashed_at=NOW() WHERE id=%s", (did,))
                    cur.execute("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (did,))
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did); return did

    def test_comment_doc_state(self):
        _, atok, _ = self._user('admin')
        uid, _, _ = self._user('user')
        pub = self._doc(uid, '公开笔记甲', 'public')
        priv = self._doc(uid, '私密笔记乙', 'private')
        gone = self._doc(uid, '已删笔记丙', 'public', trashed=True)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did, txt in [(pub, '评公开'), (priv, '评私密'), (gone, '评已删')]:
                    cur.execute("INSERT INTO note_comments (doc_id,user_id,content) VALUES (%s,%s,%s)", (did, uid, txt))
                    self.comment_ids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()
        h = {'Authorization': f'Bearer {atok}'}
        items = self.client.get('/api/admin/comments?size=50', headers=h).get_json()['items']
        by = {i['content']: i for i in items}
        self.assertEqual(by['评公开']['doc_visibility'], 'public')
        self.assertFalse(by['评公开']['doc_gone'])
        self.assertEqual(by['评私密']['doc_visibility'], 'private')
        self.assertTrue(by['评已删']['doc_gone'])

    def test_ai_logs_and_digests_search(self):
        _, atok, _ = self._user('admin')
        uid, _, uname = self._user('user', nick='搜我昵称')
        other, _, _ = self._user('user', nick='别人')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO ai_chat_logs (user_id,page) VALUES (%s,'editor')", (uid,))
                self.log_ids.append(cur.lastrowid)
                cur.execute("INSERT INTO ai_chat_logs (user_id,page) VALUES (%s,'note-reader')", (other,))
                self.log_ids.append(cur.lastrowid)
                cur.execute("INSERT INTO daily_digests (digest_date,summary) VALUES ('2099-01-01','独特摘要关键词甲')")
                self.digest_ids.append(cur.lastrowid)
                cur.execute("INSERT INTO daily_digests (digest_date,summary) VALUES ('2099-01-02','普通摘要乙')")
                self.digest_ids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()
        h = {'Authorization': f'Bearer {atok}'}
        r = self.client.get('/api/admin/ai-logs?q=搜我昵称', headers=h).get_json()
        self.assertEqual([i['user_id'] for i in r['items']], [uid])
        r = self.client.get('/api/admin/ai-logs?q=编辑器', headers=h).get_json()
        self.assertIn(uid, [i['user_id'] for i in r['items']])
        self.assertNotIn(other, [i['user_id'] for i in r['items']])
        r = self.client.get('/api/admin/digests?q=独特摘要关键词', headers=h).get_json()
        self.assertEqual(len(r['items']), 1)
        self.assertIn('独特', r['items'][0]['summary'])

    def test_beian_validation(self):
        _, atok, _ = self._user('admin')
        h = {'Authorization': f'Bearer {atok}'}
        r = self.client.post('/api/admin/site-config', headers=h,
                             json={'icp_no': '随便填的', 'icp_link': '', 'gongan_no': '', 'gongan_link': ''})
        self.assertEqual(r.status_code, 400)
        self.assertIn('ICP', r.get_json()['error'])
        r = self.client.post('/api/admin/site-config', headers=h,
                             json={'icp_no': '', 'icp_link': 'javascript:alert(1)', 'gongan_no': '', 'gongan_link': ''})
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/admin/site-config', headers=h,
                             json={'icp_no': '粤ICP备2025000000号', 'icp_link': 'https://beian.miit.gov.cn/',
                                   'gongan_no': '粤公网安备 44030000000000号', 'gongan_link': ''})
        self.assertEqual(r.status_code, 200, r.get_json())
        # 清空恢复
        self.client.post('/api/admin/site-config', headers=h,
                         json={'icp_no': '', 'icp_link': '', 'gongan_no': '', 'gongan_link': ''})

    def test_series_hide_and_mall(self):
        _, atok, _ = self._user('admin')
        _, utok, _ = self._user('user')
        uid, _, _ = self._user('user')
        did = self._doc(uid, '合集章节丁', 'public')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_series (user_id,title) VALUES (%s,'待隐藏合集')", (uid,))
                sid = cur.lastrowid
                cur.execute("INSERT INTO note_series_items (series_id,doc_id,sort_order) VALUES (%s,%s,0)", (sid, did))
                gid = 900000 + int(secrets.token_hex(2), 16)
                cur.execute("INSERT INTO mall_goods (id,name,`desc`,cost,type,sku,active,sort_order) VALUES (%s,'测试商品','',10,'badge','test_sku',1,99)", (gid,))
                cur.execute("INSERT INTO mall_orders (user_id,goods_id,sku,cost) VALUES (%s,%s,'test_sku',10)", (uid, gid))
                self.order_ids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()
        self.series_ids.append(sid); self.goods_ids.append(gid)
        ha = {'Authorization': f'Bearer {atok}'}
        hu = {'Authorization': f'Bearer {utok}'}
        # 无权限
        self.assertEqual(self.client.get('/api/admin/series', headers=hu).status_code, 403)
        self.assertEqual(self.client.get('/api/admin/mall/goods', headers=hu).status_code, 403)
        # 合集列表含该合集，隐藏后公开列表消失、详情 404，恢复后回来
        items = self.client.get('/api/admin/series?q=待隐藏', headers=ha).get_json()['items']
        self.assertEqual([i['id'] for i in items], [sid])
        self.assertIn(sid, [i['id'] for i in self.client.get('/api/series?limit=100').get_json()['data']['items']])
        r = self.client.post(f'/api/admin/series/{sid}/hide', headers=ha, json={'hidden': True})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertNotIn(sid, [i['id'] for i in self.client.get('/api/series?limit=100').get_json()['data']['items']])
        self.assertEqual(self.client.get(f'/api/series/{sid}').status_code, 404)
        r = self.client.post(f'/api/admin/series/{sid}/hide', headers=ha, json={'hidden': False})
        self.assertEqual(r.status_code, 200)
        self.assertIn(sid, [i['id'] for i in self.client.get('/api/series?limit=100').get_json()['data']['items']])
        # 商城商品上下架 + 订单只读
        goods = self.client.get('/api/admin/mall/goods', headers=ha).get_json()['items']
        self.assertIn(gid, [g['id'] for g in goods])
        r = self.client.post(f'/api/admin/mall/goods/{gid}/active', headers=ha, json={'active': False})
        self.assertEqual(r.status_code, 200, r.get_json())
        pub = self.client.get('/api/mall/goods').get_json()
        pub_items = pub if isinstance(pub, list) else pub.get('goods', [])
        self.assertNotIn(gid, [g['id'] for g in pub_items])
        orders = self.client.get('/api/admin/mall/orders?q=测试商品', headers=ha).get_json()['items']
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]['goods_name'], '测试商品')


if __name__ == '__main__':
    unittest.main()
