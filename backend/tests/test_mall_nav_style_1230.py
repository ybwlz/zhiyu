# -*- coding: utf-8 -*-
"""导航栏样式商城（2026-12-30 yao）：四款样式上架、定价对齐权益档、
兑换真扣币、没买不能装备、买了装备放行、经典款免费换回、重复买拦截。
本地 MariaDB，跑完清理。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

EXPECTED = {
    10: ('nav_style:floating_island', 500),
    11: ('nav_style:ink_link', 800),
    12: ('nav_style:stretch_label', 800),
    13: ('nav_style:spotlight', 1000),
}


class MallNavStyleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    for t in ('user_items', 'mall_orders', 'point_logs', 'tokens'):
                        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, points=0):
        name = 'nav' + secrets.token_hex(4)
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
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def test_catalog_has_four_nav_styles_priced_on_existing_tiers(self):
        goods = self.client.get('/api/mall/goods').get_json()
        nav = {g['id']: g for g in goods if g['type'] == 'nav_style'}
        self.assertEqual(set(nav), set(EXPECTED))
        for gid, (sku, cost) in EXPECTED.items():
            self.assertEqual(nav[gid]['sku'], sku)
            self.assertEqual(nav[gid]['cost'], cost)

    def test_buy_ink_link_deducts_equip_validates_classic_free(self):
        uid, h = self._user(2000)
        # 没买不能装备
        r = self.client.post('/api/mall/equip',
                             json={'sku': 'nav_style:ink_link'}, headers=h)
        self.assertEqual(r.status_code, 403)
        # 经典款免费换回，不查拥有
        r = self.client.post('/api/mall/equip',
                             json={'sku': 'nav_style:classic'}, headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['nav_style'], 'classic')
        # 兑换墨滴相连：扣 800
        r = self.client.post('/api/mall/buy',
                             json={'goods_id': 11, 'idempotency_key': 'nav1'},
                             headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['balance'], 1200)
        self.assertEqual(r.get_json()['sku'], 'nav_style:ink_link')
        # 幂等重放不重扣；换钥匙重复买拦截
        r = self.client.post('/api/mall/buy',
                             json={'goods_id': 11, 'idempotency_key': 'nav1'},
                             headers=h)
        self.assertTrue(r.get_json().get('duplicate'))
        self.assertEqual(r.get_json()['balance'], 1200)
        r = self.client.post('/api/mall/buy',
                             json={'goods_id': 11, 'idempotency_key': 'nav2'},
                             headers=h)
        self.assertEqual(r.status_code, 400)
        # 装备放行；home/my-items 拥有态真
        r = self.client.post('/api/mall/equip',
                             json={'sku': 'nav_style:ink_link'}, headers=h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['nav_style'], 'ink_link')
        home = self.client.get('/api/mall/home', headers=h).get_json()
        item = [g for g in home['goods'] if g['id'] == 11][0]
        self.assertTrue(item['owned'])
        items = self.client.get('/api/mall/my-items', headers=h).get_json()['items']
        self.assertIn('nav_style:ink_link', [i['sku'] for i in items])

    def test_insufficient_coins_no_deduct(self):
        uid, h = self._user(100)
        r = self.client.post('/api/mall/buy',
                             json={'goods_id': 13, 'idempotency_key': 'nav3'},
                             headers=h)
        self.assertEqual(r.status_code, 400)
        self.assertIn('还差 900', r.get_json()['error'])


if __name__ == '__main__':
    unittest.main()
