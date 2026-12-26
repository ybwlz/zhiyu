# -*- coding: utf-8 -*-
"""商城第一版：签到防重、购买扣币/幂等/余额不足、头像框佩戴、
主题拥有校验、扩容真加配额、账单。本地 MariaDB，跑完清理。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

class MallTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []
    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    for t in ('user_items','mall_orders','point_logs','user_quota','tokens'):
                        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally: conn.close()
    def _user(self, points=0):
        name = 'mall' + secrets.token_hex(4)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, points) VALUES (%s,'x',%s,%s)",
                    (name, name, points))
                uid = cur.lastrowid
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                    (tok, uid))
            conn.commit()
        finally: conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}
    def test_checkin_once(self):
        uid, h = self._user(0)
        r = self.client.post('/api/mall/checkin', headers=h)
        self.assertEqual(r.status_code, 200); self.assertEqual(r.get_json()['balance'], 10)
        r = self.client.post('/api/mall/checkin', headers=h)
        self.assertEqual(r.status_code, 400)
    def test_buy_frame_idempotent_and_equip(self):
        uid, h = self._user(1000)
        body = {'goods_id': 4, 'idempotency_key': 'k1'}
        r = self.client.post('/api/mall/buy', json=body, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json()); self.assertEqual(r.get_json()['balance'], 700)
        r = self.client.post('/api/mall/buy', json=body, headers=h)
        self.assertTrue(r.get_json().get('duplicate')); self.assertEqual(r.get_json()['balance'], 700)
        r = self.client.post('/api/mall/buy', json={'goods_id': 4, 'idempotency_key': 'k2'}, headers=h)
        self.assertEqual(r.status_code, 400)  # 已拥有不可重复买
        home = self.client.get('/api/mall/home', headers=h).get_json()
        frame = [g for g in home['goods'] if g['id'] == 4][0]
        self.assertTrue(frame['owned']); self.assertTrue(frame['equipped'])
        r = self.client.post('/api/mall/equip', json={'sku': ''}, headers=h)
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/mall/equip', json={'sku': 'theme:forest'}, headers=h)
        self.assertEqual(r.status_code, 403)  # 没买的主题不能用
    def test_buy_theme_and_storage_quota(self):
        uid, h = self._user(3000)
        r = self.client.post('/api/mall/buy', json={'goods_id': 6, 'idempotency_key': 't1'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.post('/api/mall/equip', json={'sku': 'theme:forest'}, headers=h)
        self.assertEqual(r.get_json()['theme'], 'forest')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT limit_bytes FROM user_quota WHERE user_id=%s", (uid,))
                before = cur.fetchone()
                before = before['limit_bytes'] if before else 5368709120
        finally: conn.close()
        r = self.client.post('/api/mall/buy', json={'goods_id': 9, 'idempotency_key': 's1'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT limit_bytes FROM user_quota WHERE user_id=%s", (uid,))
                after = cur.fetchone()['limit_bytes']
        finally: conn.close()
        self.assertEqual(after - before, 1024 * 1024 * 1024)
    def test_insufficient_and_bills(self):
        uid, h = self._user(50)
        r = self.client.post('/api/mall/buy', json={'goods_id': 8}, headers=h)
        self.assertEqual(r.status_code, 400)
        self.client.post('/api/mall/checkin', headers=h)
        bills = self.client.get('/api/mall/bills', headers=h).get_json()
        self.assertEqual(bills['balance'], 60)
        self.assertEqual(bills['bills'][0]['label'], '每日签到')

    def test_bills_pagination_earn_caps_and_poor_message(self):
        uid, h = self._user(50)
        r = self.client.post('/api/mall/buy', json={'goods_id': 8}, headers=h)
        self.assertEqual(r.status_code, 400)
        self.assertIn('还差 950', r.get_json()['error'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for i in range(5):
                    cur.execute("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s,1,'checkin')", (uid,))
                cur.execute("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s,1,'some_new_reason')", (uid,))
            conn.commit()
        finally: conn.close()
        page1 = self.client.get('/api/mall/bills?limit=2&offset=0', headers=h).get_json()
        self.assertEqual(len(page1['bills']), 2)
        self.assertTrue(page1['has_more'])
        self.assertEqual(page1['bills'][0]['label'], '知屿币变动')  # 未知原因不漏英文
        page2 = self.client.get('/api/mall/bills?limit=2&offset=4', headers=h).get_json()
        self.assertEqual(len(page2['bills']), 2)
        self.assertFalse(page2['has_more'])
        home = self.client.get('/api/mall/home', headers=h).get_json()
        caps = {r['name']: r.get('cap') for r in home['earn_rules']}
        self.assertEqual(caps['专注满 25 分钟'], 60)
        self.assertEqual(caps['发布公开笔记'], 90)
        self.assertEqual(caps['笔记被收藏'], 50)

if __name__ == '__main__':
    unittest.main()
