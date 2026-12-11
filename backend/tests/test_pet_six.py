# -*- coding: utf-8 -*-
"""六宠物后端真实路径：领养只能一只/解锁扣币与余额不足/切换未拥有拒绝/
改名/亲密度涨与每日上限/喂食免费与扣币/老用户 growth 继承/未登录 401。

跑法（backend 目录）：
  DB_HOST=127.0.0.1 <venv>/python -m pytest tests/test_pet_six.py -v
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
from routes.pet_routes import (  # noqa: E402
    SPECIES, active_pet_system_prompt, intimacy_level_of)


class PetSixTest(unittest.TestCase):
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
                    "email, email_verified, public_id, points) "
                    "VALUES (%s,%s,%s,%s,1,%s,0)",
                    (f'pet6-{suffix}', generate_password_hash('x'),
                     f'六宠{suffix}', f'pet6-{suffix}@example.com',
                     secrets.token_hex(8)))
                cls.uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, cls.uid))
                cls.headers = {'Authorization': 'Bearer ' + tok}
                # 老用户：光晕版已有成长值、没选过物种
                cur.execute(
                    "INSERT INTO pet_state (user_id, growth) VALUES (%s, 120)",
                    (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for t in ('pet_interact_log', 'user_pets', 'pet_feed_log',
                          'pet_state', 'point_logs', 'tokens'):
                    cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    # ---------- helpers ----------
    def pet(self):
        r = self.client.get('/api/pet', headers=self.headers)
        self.assertEqual(r.status_code, 200, r.data)
        return r.get_json()

    def one(self, data, species):
        return next(p for p in data['pets'] if p['species'] == species)

    def set_points(self, points):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET points=%s WHERE id=%s",
                            (points, self.uid))
            conn.commit()
        finally:
            conn.close()

    # ---------- tests（顺序执行，共享同一账号走完整旅程） ----------
    def test_01_unauth_401(self):
        self.assertEqual(self.client.get('/api/pet').status_code, 401)
        for path in ('/api/pet/adopt', '/api/pet/unlock',
                     '/api/pet/switch', '/api/pet/interact'):
            self.assertEqual(
                self.client.post(path, json={}).status_code, 401, path)
        self.assertEqual(
            self.client.put('/api/pet/name', json={}).status_code, 401)

    def test_02_before_adopt_shape_and_growth_kept(self):
        d = self.pet()
        self.assertFalse(d['adopted'])
        self.assertIsNone(d['active_species'])
        self.assertEqual(d['growth'], 120)      # 老成长值保留
        self.assertEqual(d['stage'], 2)
        self.assertEqual(d['next_stage_at'], 300)
        self.assertEqual(d['balance'], 0)
        self.assertEqual([p['species'] for p in d['pets']],
                         [s['species'] for s in SPECIES])
        for p in d['pets']:
            self.assertFalse(p['owned'])
            self.assertFalse(p['active'])
            self.assertEqual(p['name'], p['default_name'])
            self.assertEqual(p['price'], 600)
            self.assertEqual(p['intimacy'], 0)
            self.assertEqual(p['intimacy_level'], 1)
            self.assertEqual(p['next_level_at'], 50)
            self.assertTrue(p['personality'])
            self.assertTrue(p['system_prompt'])
        self.assertEqual(self.one(d, 'tuantuan')['default_name'], '团团')
        self.assertEqual(self.one(d, 'yao')['default_name'], '耀')

    def test_03_before_adopt_rejections(self):
        h = self.headers
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': 'qingqing'})
        self.assertEqual(r.status_code, 400, r.data)   # 先领养再解锁
        r = self.client.post('/api/pet/switch', headers=h,
                             json={'species': 'qingqing'})
        self.assertEqual(r.status_code, 400, r.data)
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'tap'})
        self.assertEqual(r.status_code, 400, r.data)
        r = self.client.put('/api/pet/name', headers=h,
                            json={'species': 'tuantuan', 'name': '团子'})
        self.assertEqual(r.status_code, 400, r.data)
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': 'nope'})
        self.assertEqual(r.status_code, 400, r.data)

    def test_04_adopt_only_once_and_inherits_growth(self):
        h = self.headers
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': 'tuantuan'})
        self.assertEqual(r.status_code, 200, r.data)
        d = r.get_json()['pet']
        self.assertTrue(d['adopted'])
        self.assertEqual(d['active_species'], 'tuantuan')
        self.assertEqual(d['growth'], 120)      # 领养后继承老成长值
        self.assertTrue(self.one(d, 'tuantuan')['owned'])
        self.assertTrue(self.one(d, 'tuantuan')['active'])
        r = self.client.post('/api/pet/adopt', headers=h,
                             json={'species': 'qingqing'})
        self.assertEqual(r.status_code, 409, r.data)   # 免费领养只能一次
        self.assertIn('已经有宠物', r.get_json()['error'])

    def test_05_unlock_costs_600_and_balance_guard(self):
        h = self.headers
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': 'qingqing'})
        self.assertEqual(r.status_code, 400, r.data)   # 余额 0 不足
        self.assertIn('知屿币不够', r.get_json()['error'])
        self.set_points(1000)
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': 'qingqing'})
        self.assertEqual(r.status_code, 200, r.data)
        d = r.get_json()['pet']
        self.assertEqual(d['balance'], 400)            # 1000-600
        self.assertTrue(self.one(d, 'qingqing')['owned'])
        self.assertEqual(d['active_species'], 'tuantuan')  # 解锁不自动切换
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT delta, reason FROM point_logs WHERE user_id=%s "
                    "ORDER BY id DESC LIMIT 1", (self.uid,))
                log = cur.fetchone()
        finally:
            conn.close()
        self.assertEqual((log['delta'], log['reason']), (-600, 'pet_unlock'))
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': 'qingqing'})
        self.assertEqual(r.status_code, 409, r.data)   # 已拥有
        r = self.client.post('/api/pet/unlock', headers=h,
                             json={'species': 'rongrong'})
        self.assertEqual(r.status_code, 400, r.data)   # 400 < 600
        self.assertEqual(self.pet()['balance'], 400)   # 失败不扣币

    def test_06_switch_only_owned(self):
        h = self.headers
        r = self.client.post('/api/pet/switch', headers=h,
                             json={'species': 'rongrong'})
        self.assertEqual(r.status_code, 400, r.data)   # 未拥有拒绝
        r = self.client.post('/api/pet/switch', headers=h,
                             json={'species': 'qingqing'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['pet']['active_species'], 'qingqing')
        r = self.client.post('/api/pet/switch', headers=h,
                             json={'species': 'tuantuan'})
        self.assertEqual(r.status_code, 200, r.data)

    def test_07_rename(self):
        h = self.headers
        r = self.client.put('/api/pet/name', headers=h,
                            json={'species': 'tuantuan', 'name': '团子'})
        self.assertEqual(r.status_code, 200, r.data)
        p = self.one(r.get_json()['pet'], 'tuantuan')
        self.assertEqual(p['name'], '团子')
        self.assertEqual(p['default_name'], '团团')
        for bad in ('', '   ', '一二三四五六七八九十甲乙丙'):
            r = self.client.put('/api/pet/name', headers=h,
                                json={'species': 'tuantuan', 'name': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data))
        r = self.client.put('/api/pet/name', headers=h,
                            json={'species': 'rongrong', 'name': '茸茸球'})
        self.assertEqual(r.status_code, 400, r.data)   # 未拥有不能改名

    def test_08_interact_intimacy_and_feed_cost(self):
        h = self.headers
        before = self.pet()
        inti0 = self.one(before, 'tuantuan')['intimacy']
        growth0, balance0 = before['growth'], before['balance']

        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'tap'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['intimacy_gain'], 2)
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'chat'})
        self.assertEqual(r.get_json()['intimacy_gain'], 3)

        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'feed'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['cost'], 0)      # 每日第 1 次免费
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'feed'})
        self.assertEqual(r.get_json()['cost'], 10)     # 之后 10 币/次

        d = self.pet()
        self.assertEqual(self.one(d, 'tuantuan')['intimacy'],
                         inti0 + 2 + 3 + 8 + 8)
        self.assertEqual(d['growth'], growth0 + 10)    # 喂食成长 +5×2
        self.assertEqual(d['balance'], balance0 - 10)
        self.assertEqual(d['logs'][0]['label'], '喂食')

        # 余额不足喂食：400 且不吃掉当日次数，补币后还能喂
        self.set_points(5)
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'feed'})
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(self.pet()['balance'], 5)
        self.set_points(100)
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'feed'})
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['today_count'], 3)
        self.assertEqual(self.pet()['balance'], 90)

        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'dance'})
        self.assertEqual(r.status_code, 400, r.data)

    def test_09_daily_caps(self):
        h = self.headers
        # tap 已用 1 次，再 9 次到上限 10，第 11 次拒绝且亲密度不动
        for _ in range(9):
            r = self.client.post('/api/pet/interact', headers=h,
                                 json={'kind': 'tap'})
            self.assertEqual(r.status_code, 200, r.data)
        inti = self.one(self.pet(), 'tuantuan')['intimacy']
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'tap'})
        self.assertEqual(r.status_code, 400, r.data)
        self.assertIn('次数用完', r.get_json()['error'])
        self.assertEqual(self.one(self.pet(), 'tuantuan')['intimacy'], inti)
        # chat 已用 1 次，上限 5
        for _ in range(4):
            r = self.client.post('/api/pet/interact', headers=h,
                                 json={'kind': 'chat'})
            self.assertEqual(r.status_code, 200, r.data)
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'chat'})
        self.assertEqual(r.status_code, 400, r.data)
        # feed 已用 3 次，上限 5（每次扣 10 币，余额 90 够）
        for _ in range(2):
            r = self.client.post('/api/pet/interact', headers=h,
                                 json={'kind': 'feed'})
            self.assertEqual(r.status_code, 200, r.data)
        r = self.client.post('/api/pet/interact', headers=h,
                             json={'kind': 'feed'})
        self.assertEqual(r.status_code, 400, r.data)
        self.assertEqual(self.pet()['balance'], 70)

    def test_10_checkin_also_raises_intimacy(self):
        h = self.headers
        before = self.pet()
        inti0 = self.one(before, 'tuantuan')['intimacy']
        r = self.client.post('/api/pet/checkin', headers=h)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.get_json()['fed'], 5)
        d = self.pet()
        self.assertEqual(self.one(d, 'tuantuan')['intimacy'], inti0 + 5)
        self.assertEqual(d['growth'], before['growth'] + 5)
        r = self.client.post('/api/pet/checkin', headers=h)
        self.assertEqual(r.get_json()['fed'], 0)       # 重复签到不重复涨
        self.assertEqual(self.one(self.pet(), 'tuantuan')['intimacy'],
                         inti0 + 5)

    def test_11_intimacy_levels_and_prompt(self):
        self.assertEqual([intimacy_level_of(v) for v in
                          (0, 49, 50, 149, 150, 349, 350, 699, 700, 9999)],
                         [1, 1, 2, 2, 3, 3, 4, 4, 5, 5])
        prompt = active_pet_system_prompt(self.uid)
        self.assertIn('团子', prompt)        # 用户改的名字
        self.assertIn('傲娇', prompt)        # 团团性格
        # 切到青青后注入跟着换
        self.client.post('/api/pet/switch', headers=self.headers,
                         json={'species': 'qingqing'})
        self.assertIn('青青', active_pet_system_prompt(self.uid))


if __name__ == '__main__':
    unittest.main()
