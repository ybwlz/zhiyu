# -*- coding: utf-8 -*-
"""AI 助手宠物后端：成长值/阶段/签到/专注与计划喂养/防重复。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_pet.py -v
连本地 MariaDB 开发库，测试账号自建自清，不在生产库跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes.pet_routes import stage_of  # noqa: E402


class PetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, "
                    "email, email_verified, public_id) VALUES (%s,%s,%s,%s,1,%s)",
                    (f'pet-{suffix}', generate_password_hash('x'),
                     f'宠物{suffix}', f'pet-{suffix}@example.com',
                     secrets.token_hex(8)))
                cls.uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, cls.uid))
                cls.headers = {'Authorization': 'Bearer ' + tok}
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for t in ('pet_feed_log', 'pet_state', 'focus_sessions',
                          'plans', 'tokens'):
                    cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def pet(self):
        r = self.client.get('/api/pet', headers=self.headers)
        self.assertEqual(r.status_code, 200, r.data)
        return r.get_json()['pet']

    def test_01_stage_thresholds(self):
        self.assertEqual(stage_of(0), 1)
        self.assertEqual(stage_of(99), 1)
        self.assertEqual(stage_of(100), 2)
        self.assertEqual(stage_of(299), 2)
        self.assertEqual(stage_of(300), 3)

    def test_02_unauth_401(self):
        self.assertEqual(self.client.get('/api/pet').status_code, 401)

    def test_03_checkin_once_a_day(self):
        # 四走口径：先领养再喂食（未领养喂食 400，见 test_web_mall_pet4_1231）
        self.client.post('/api/pet/adopt', headers=self.headers,
                         json={'species': 'pixel_cat'})
        p0 = self.pet()
        r = self.client.post('/api/pet/checkin', headers=self.headers)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['fed'], 5)
        r2 = self.client.post('/api/pet/checkin', headers=self.headers)
        self.assertEqual(r2.get_json()['fed'], 0)
        p1 = self.pet()
        self.assertEqual(p1['growth'], p0['growth'] + 5)
        self.assertTrue(p1['checked_in_today'])
        self.assertEqual(p1['logs'][0]['label'], '每日签到')

    def test_04_focus_and_plan_feed(self):
        before = self.pet()['growth']
        r = self.client.post('/api/focus/start', headers=self.headers,
                             json={'duration_min': 25})
        self.assertEqual(r.status_code, 200, r.data)
        sid = r.get_json()['session']['id']
        r = self.client.post('/api/focus/finish', headers=self.headers,
                             json={'session_id': sid, 'status': 'done'})
        self.assertEqual(r.status_code, 200, r.data)
        # 实际分钟按服务端时间算（刚开始≈0 分钟）→ 普通专注 +10
        self.assertEqual(self.pet()['growth'], before + 10)
        r = self.client.post('/api/plans', headers=self.headers,
                             json={'title': '宠物测试计划',
                                   'target_type': 'minutes',
                                   'target_value': 60})
        self.assertIn(r.status_code, (200, 201), r.data)
        plan = r.get_json().get('plan') or r.get_json()
        pid = plan['id']
        r = self.client.post(f'/api/plans/{pid}/done', headers=self.headers)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.pet()['growth'], before + 25)
        # 重复标完成不再喂
        self.client.post(f'/api/plans/{pid}/done', headers=self.headers)
        self.assertEqual(self.pet()['growth'], before + 25)


if __name__ == '__main__':
    unittest.main()


class PetSixTest(unittest.TestCase):
    """六只改版：领养只能先选一只、其余用知屿币解锁（2026-12-11
    yao 定案取代成长门槛）、改名、亲密度。"""
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, "
                    "email, email_verified, public_id) VALUES (%s,%s,%s,%s,1,%s)",
                    (f'pet6-{suffix}', generate_password_hash('x'),
                     f'六只{suffix}', f'pet6-{suffix}@example.com',
                     secrets.token_hex(8)))
                cls.uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, cls.uid))
                cls.headers = {'Authorization': 'Bearer ' + tok}
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for t in ('pet_feed_log', 'pet_state', 'point_logs', 'tokens'):
                    cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def pet(self):
        r = self.client.get('/api/pet', headers=self.headers)
        self.assertEqual(r.status_code, 200, r.data)
        return r.get_json()['pet']

    def test_01_catalog_six_unadopted(self):
        p = self.pet()
        self.assertFalse(p['adopted'])
        self.assertEqual(len(p['catalog']), 6)
        names = {c['species']: c['default_name'] for c in p['catalog']}
        self.assertEqual(names, {
            'pixel_cat': '团团', 'pixel_moss': '青青', 'cartoon_moss': '茸茸',
            'ink_drop': '阿玄', 'book_page': '小卷', 'night_lamp': '耀'})
        # 未领养时六只都可选（初始只能选一只，但选哪只自由）
        self.assertTrue(all(not c['locked'] for c in p['catalog']))
        # 解锁价定案（yao 2026-12-11 18:51）：按稀有度 600–1500 币、六只不重价
        prices = {c['species']: c['unlock_coins'] for c in p['catalog']}
        self.assertEqual(prices, {
            'pixel_cat': 600, 'pixel_moss': 700, 'cartoon_moss': 900,
            'ink_drop': 1100, 'book_page': 1300, 'night_lamp': 1500})

    def test_02_adopt_one_then_others_locked(self):
        r = self.client.post('/api/pet/adopt', headers=self.headers,
                             json={'species': 'pixel_cat'})
        self.assertEqual(r.status_code, 200, r.data)
        p = r.get_json()['pet']
        self.assertTrue(p['adopted'])
        self.assertEqual(p['species'], 'pixel_cat')
        self.assertEqual(p['name'], '团团')
        locked = {c['species']: c['locked'] for c in p['catalog']}
        self.assertFalse(locked['pixel_cat'])
        self.assertTrue(locked['night_lamp'])
        # 成长没到门槛，换养锁定的被拒（诚实锁定，不假装解锁）
        r2 = self.client.post('/api/pet/adopt', headers=self.headers,
                              json={'species': 'night_lamp'})
        self.assertEqual(r2.status_code, 403, r2.data)
        self.assertEqual(self.pet()['species'], 'pixel_cat')
        # 不存在的种类 400
        r3 = self.client.post('/api/pet/adopt', headers=self.headers,
                              json={'species': 'dragon'})
        self.assertEqual(r3.status_code, 400)

    def test_03_rename_and_intimacy(self):
        r = self.client.post('/api/pet/rename', headers=self.headers,
                             json={'name': '团子'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['pet']['name'], '团子')
        r = self.client.post('/api/pet/rename', headers=self.headers,
                             json={'name': '  '})
        self.assertEqual(r.status_code, 400)
        before = self.pet()['intimacy']
        r = self.client.post('/api/pet/interact', headers=self.headers,
                             json={'kind': 'tap'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertGreater(r.get_json()['pet']['intimacy'], before)
        # 同一小时重复互动不刷亲密度
        mid = self.pet()['intimacy']
        self.client.post('/api/pet/interact', headers=self.headers,
                         json={'kind': 'tap'})
        self.assertEqual(self.pet()['intimacy'], mid)
        p = self.pet()
        self.assertGreaterEqual(p['intimacy_level'], 1)
        self.assertIn('next_intimacy_at', p)

    def test_04_growth_no_longer_unlocks(self):
        # 成长门槛口径废弃：成长值再高，没花知屿币解锁的仍锁定。
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE pet_state SET growth=1000 WHERE user_id=%s",
                            (self.uid,))
            conn.commit()
        finally:
            conn.close()
        p = self.pet()
        lamp = next(c for c in p['catalog'] if c['species'] == 'night_lamp')
        self.assertTrue(lamp['locked'])
        self.assertGreater(lamp['unlock_coins'], 0)
        self.assertIn('coins', p)
        r = self.client.post('/api/pet/adopt', headers=self.headers,
                             json={'species': 'night_lamp'})
        self.assertEqual(r.status_code, 403, r.data)
        self.assertEqual(r.get_json()['unlock_coins'], lamp['unlock_coins'])
        self.assertIn('知屿币', r.get_json()['error'])
        self.assertEqual(self.pet()['species'], 'pixel_cat')

    def test_05_unlock_with_coins(self):
        price = next(c['unlock_coins'] for c in self.pet()['catalog']
                     if c['species'] == 'night_lamp')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET points=%s WHERE id=%s",
                            (price - 1, self.uid))
            conn.commit()
        finally:
            conn.close()
        # 余额不足：人话拒绝、不扣币、不解锁、不记流水
        r = self.client.post('/api/pet/unlock', headers=self.headers,
                             json={'species': 'night_lamp'})
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('知屿币不够', r.get_json()['error'])
        self.assertEqual(self.pet()['coins'], price - 1)
        # 补足后解锁：真扣币、记流水、目录变已解锁
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET points=%s WHERE id=%s",
                            (price + 50, self.uid))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/pet/unlock', headers=self.headers,
                             json={'species': 'night_lamp'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['charged'], price)
        p = r.get_json()['pet']
        self.assertEqual(p['coins'], 50)
        lamp = next(c for c in p['catalog'] if c['species'] == 'night_lamp')
        self.assertFalse(lamp['locked'])
        # 重复解锁幂等：不重复扣费
        r2 = self.client.post('/api/pet/unlock', headers=self.headers,
                              json={'species': 'night_lamp'})
        self.assertEqual(r2.status_code, 200, r2.data)
        self.assertEqual(r2.get_json()['charged'], 0)
        self.assertEqual(self.pet()['coins'], 50)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT delta, reason FROM point_logs WHERE user_id=%s "
                    "AND reason LIKE 'pet_unlock%%'", (self.uid,))
                rows = cur.fetchall()
        finally:
            conn.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['delta'], -price)
        self.assertEqual(rows[0]['reason'], 'pet_unlock:night_lamp')
        # 解锁后可切换；不存在的种类 400
        r3 = self.client.post('/api/pet/adopt', headers=self.headers,
                              json={'species': 'night_lamp'})
        self.assertEqual(r3.status_code, 200, r3.data)
        self.assertEqual(r3.get_json()['pet']['species'], 'night_lamp')
        r4 = self.client.post('/api/pet/unlock', headers=self.headers,
                              json={'species': 'dragon'})
        self.assertEqual(r4.status_code, 400)
