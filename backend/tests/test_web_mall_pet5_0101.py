# -*- coding: utf-8 -*-
"""网页商城/宠物五走（2027-01-01 真后端走查实测）：
① 同一幂等键拿去买另一件商品，旧逻辑回 duplicate 成功——前端弹
   「兑换成功」但东西没到账、币也没扣，假成功。应明说冲突、不发东西。
② 账单三条「商城购买」分不清买了啥（主题/头像框/扩容全同名）：
   流水 reason 带 sku，账单/兑换记录说清买的哪件，中英文都说。
本地 MariaDB，跑完清理。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


class MallPet5Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    for t in ('user_items', 'mall_orders', 'point_logs',
                              'user_quota', 'tokens', 'pet_feed_log',
                              'pet_state', 'notifications'):
                        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, points=0):
        name = 'mp5' + secrets.token_hex(4)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, points) "
                    "VALUES (%s,'x',%s,%s)", (name, name, points))
                uid = cur.lastrowid
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def test_idempotency_key_reused_for_other_goods_not_fake_success(self):
        uid, h = self._user(2000)
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 6, 'idempotency_key': 'mp5-k1'})
        self.assertEqual(r.status_code, 200, r.get_json())
        # 同键买另一件：不许回成功
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 4, 'idempotency_key': 'mp5-k1'})
        self.assertNotEqual(r.status_code, 200, r.get_json())
        self.assertIn('error', r.get_json())
        items = self.client.get('/api/mall/my-items', headers=h).get_json()['items']
        self.assertNotIn('avatar_frame:bronze', {i['sku'] for i in items})
        home = self.client.get('/api/mall/home', headers=h).get_json()
        self.assertEqual(home['balance'], 1500, '冲突请求不许扣币')
        # 同键同商品重试仍是幂等成功、不重复扣
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 6, 'idempotency_key': 'mp5-k1'})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json().get('duplicate'))
        home = self.client.get('/api/mall/home', headers=h).get_json()
        self.assertEqual(home['balance'], 1500)

    def test_bills_name_the_goods_bought(self):
        uid, h = self._user(2000)
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 6, 'idempotency_key': 'mp5-k2'})
        self.assertEqual(r.status_code, 200, r.get_json())
        bills = self.client.get('/api/mall/bills', headers=h).get_json()['bills']
        buy = [b for b in bills if b['delta'] == -500]
        self.assertEqual(len(buy), 1, bills)
        self.assertIn('墨绿', buy[0]['label'], buy[0])
        self.assertIn('Ink Green', buy[0]['label_en'], buy[0])
        ex = self.client.get('/api/mall/exchanges', headers=h).get_json()
        self.assertTrue(any('墨绿' in (e.get('goods_name') or '') for e in ex), ex)
        self.assertTrue(any('Ink Green' in (e.get('goods_name_en') or '')
                            for e in ex), ex)


if __name__ == '__main__':
    unittest.main()
