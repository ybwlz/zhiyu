# -*- coding: utf-8 -*-
"""网页商城/宠物四走：未领养不能喂食、换伙伴名字各自保留、
旧徽章/头像框在我的物品可见可重戴、旧兑换接口不重复扣徽章、
兑换码回余额。本地 MariaDB，跑完清理。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


class MallPet4Test(unittest.TestCase):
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
                    cur.execute("DELETE FROM redeem_codes WHERE used_by=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, points=0, **cols):
        name = 'mp4' + secrets.token_hex(4)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, points) "
                    "VALUES (%s,'x',%s,%s)", (name, name, points))
                uid = cur.lastrowid
                for k, v in cols.items():
                    cur.execute(f"UPDATE users SET {k}=%s WHERE id=%s", (v, uid))
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def test_pet_checkin_before_adopt_rejected(self):
        uid, h = self._user(0)
        r = self.client.post('/api/pet/checkin', headers=h)
        self.assertEqual(r.status_code, 400, r.get_json())
        pet = self.client.get('/api/pet', headers=h).get_json()['pet']
        self.assertEqual(pet['growth'], 0)
        self.assertFalse(pet['checked_in_today'])

    def test_switch_companion_keeps_each_name(self):
        uid, h = self._user(5000)
        r = self.client.post('/api/pet/adopt', json={'species': 'pixel_cat'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.post('/api/pet/rename', json={'name': '小名片'}, headers=h)
        self.assertEqual(r.get_json()['pet']['name'], '小名片')
        r = self.client.post('/api/pet/unlock', json={'species': 'ink_drop'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.post('/api/pet/adopt', json={'species': 'ink_drop'}, headers=h)
        self.assertEqual(r.get_json()['pet']['name'], '阿玄')
        r = self.client.post('/api/pet/rename', json={'name': '玄玄'}, headers=h)
        self.assertEqual(r.get_json()['pet']['name'], '玄玄')
        r = self.client.post('/api/pet/adopt', json={'species': 'pixel_cat'}, headers=h)
        self.assertEqual(r.get_json()['pet']['name'], '小名片',
                         '换回团团应恢复它自己的名字')
        r = self.client.post('/api/pet/adopt', json={'species': 'ink_drop'}, headers=h)
        self.assertEqual(r.get_json()['pet']['name'], '玄玄')

    def test_legacy_badge_frame_in_my_items_and_equip(self):
        uid, h = self._user(0, badge='scholar', avatar_frame='gold')
        items = self.client.get('/api/mall/my-items', headers=h).get_json()['items']
        skus = {i['sku']: i for i in items}
        self.assertIn('badge:scholar', skus, items)
        self.assertIn('avatar_frame:gold', skus, items)
        self.assertTrue(skus['badge:scholar']['equipped'])
        self.assertTrue(skus['avatar_frame:gold']['equipped'])
        # 正在戴的老徽章再点装备不该报还没有这个物品
        r = self.client.post('/api/mall/equip', json={'sku': 'badge:scholar'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.post('/api/mall/equip', json={'sku': 'avatar_frame:gold'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_legacy_exchange_badge_no_double_charge(self):
        uid, h = self._user(2000, badge='scholar')
        r = self.client.post('/api/mall/exchange', json={'goods_id': 3}, headers=h)
        self.assertEqual(r.status_code, 400, r.get_json())
        home = self.client.get('/api/mall/home', headers=h).get_json()
        self.assertEqual(home['balance'], 2000)

    def test_redeem_returns_balance(self):
        uid, h = self._user(100)
        code = 'MP4' + secrets.token_hex(4).upper()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO redeem_codes (code, amount, created_by) VALUES (%s,50,%s)",
                    (code, uid))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/mall/redeem', json={'code': code.lower()}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json().get('balance'), 150)


if __name__ == '__main__':
    unittest.main()
