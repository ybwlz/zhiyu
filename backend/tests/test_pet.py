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
