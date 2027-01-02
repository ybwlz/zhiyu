# -*- coding: utf-8 -*-
"""网页商城/宠物六走（2027-01-02 真后端走查实测）：
① 老数据戴着头像框（users.avatar_frame 有值、无拥有记录）时商城
   显示已拥有，但 /mall/buy 只挡了徽章重买、没挡头像框——能再花
   300 买同一只框。应拒绝重复扣币。
② 置顶幂等键换一篇笔记重试回 duplicate 成功——第二篇没置顶
   却报成功，假成功。应明说冲突、不扣币。
③ 宠物解锁账单只写「解锁宠物」，分不清解锁的哪只（商城购买
   五走已带商品名，宠物解锁对齐，中英文都说）。
④ 领养/换养与解锁并发：领养读 unlocked 后整表覆盖，解锁刚付
   费加进的伙伴会被冲掉。领养/改名须锁 pet_state 行串行化。
本地 MariaDB，跑完清理。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


class MallPet6Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client(); cls.uids = []
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in cls.doc_ids:
                    for tbl in ('docs', 'resources'):
                        try:
                            cur.execute(f"DELETE FROM {tbl} WHERE id=%s", (did,))
                        except Exception:
                            pass
                for uid in cls.uids:
                    for t in ('user_items', 'mall_orders', 'point_logs',
                              'user_quota', 'tokens', 'pet_feed_log',
                              'pet_state', 'notifications'):
                        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, points=0, avatar_frame=None):
        name = 'mp6' + secrets.token_hex(4)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, "
                    "points, avatar_frame) VALUES (%s,'x',%s,%s,%s)",
                    (name, name, points, avatar_frame))
                uid = cur.lastrowid
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _public_doc(self, uid, title):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # docs/resources 双表口径：两张都建，buy 读哪张都认
                cur.execute(
                    "INSERT INTO docs (user_id, title, content, visibility, type, slug) "
                    "VALUES (%s,%s,'x','public','note',%s)",
                    (uid, title, 'mp6-' + secrets.token_hex(6)))
                did = cur.lastrowid
                try:
                    cur.execute(
                        "INSERT INTO resources (id, user_id, title, content, "
                        "visibility, type) VALUES (%s,%s,%s,'x','public',"
                        "'note')", (did, uid, title))
                except Exception:
                    pass
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def test_worn_legacy_frame_not_rebuyable(self):
        uid, h = self._user(2000, avatar_frame='bronze')
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 4, 'idempotency_key': 'mp6-frame'})
        self.assertNotEqual(r.status_code, 200, r.get_json())
        home = self.client.get('/api/mall/home', headers=h).get_json()
        self.assertEqual(home['balance'], 2000, '重复买戴着的框不许扣币')

    def test_pin_idempotency_key_other_doc_not_fake_success(self):
        uid, h = self._user(2000)
        d1 = self._public_doc(uid, 'mp6 pin one')
        d2 = self._public_doc(uid, 'mp6 pin two')
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 2, 'doc_id': d1, 'idempotency_key': 'mp6-pin'})
        self.assertEqual(r.status_code, 200, r.get_json())
        # 同键换一篇：不许回成功（第二篇没置顶）
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 2, 'doc_id': d2, 'idempotency_key': 'mp6-pin'})
        self.assertNotEqual(r.status_code, 200, r.get_json())
        home = self.client.get('/api/mall/home', headers=h).get_json()
        self.assertEqual(home['balance'], 1800, '冲突请求不许扣币')
        # 同键同篇重试仍幂等成功、不重复扣
        r = self.client.post('/api/mall/buy', headers=h, json={
            'goods_id': 2, 'doc_id': d1, 'idempotency_key': 'mp6-pin'})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertTrue(r.get_json().get('duplicate'))
        home = self.client.get('/api/mall/home', headers=h).get_json()
        self.assertEqual(home['balance'], 1800)

    def test_pet_unlock_bill_names_the_pet(self):
        uid, h = self._user(5000)
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': 'pixel_cat'})
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': 'night_lamp'})
        self.assertEqual(r.status_code, 200, r.get_json())
        bills = self.client.get('/api/mall/bills', headers=h).get_json()['bills']
        unlock = [b for b in bills if str(b.get('reason', '')).startswith('pet_unlock:')]
        self.assertTrue(unlock, bills)
        self.assertIn('耀', unlock[0]['label'])
        self.assertIn('Yao', unlock[0]['label_en'])

    def test_adopt_and_rename_lock_pet_state_row(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), 'routes', 'pet_routes.py'),
            encoding='utf-8').read()
        adopt = src.split("def pet_adopt")[1].split("@bp.route")[0]
        rename = src.split("def pet_rename")[1].split("@bp.route")[0]
        self.assertIn('FOR UPDATE', adopt)
        self.assertIn('FOR UPDATE', rename)


if __name__ == '__main__':
    unittest.main()
