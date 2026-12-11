# -*- coding: utf-8 -*-
"""宠物做复杂：性格预设/自定义真注入、心情涨落与标签。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_pet_complex.py -v
"""
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes.pet_routes import mood_of, pet_personality_prompt  # noqa: E402


class MoodUnitTest(unittest.TestCase):
    def test_labels(self):
        noon = datetime(2026, 12, 12, 12, 0)
        self.assertEqual(mood_of({'mood': 90}, noon)['label'], '开心')
        self.assertEqual(mood_of({'mood': 60}, noon)['label'], '平静')
        self.assertEqual(mood_of({'mood': 20}, noon)['label'], '想你')
        night = datetime(2026, 12, 12, 23, 30)
        self.assertEqual(mood_of({'mood': 60}, night)['label'], '困')
        hungry = {'mood': 90, 'last_fed_at': noon - timedelta(hours=30),
                  'last_interact_at': noon}
        m = mood_of(hungry, noon)
        self.assertEqual(m['label'], '饿')
        self.assertLessEqual(m['value'], 35)
        lonely = {'mood': 90, 'last_interact_at': noon - timedelta(hours=8),
                  'last_fed_at': noon}
        self.assertEqual(mood_of(lonely, noon)['label'], '想你')
        # 久未理衰减：48 小时扣满 40
        stale = {'mood': 90, 'last_interact_at': noon - timedelta(hours=48),
                 'last_fed_at': noon - timedelta(hours=1)}
        self.assertEqual(mood_of(stale, noon)['value'], 50)


class PetComplexTest(unittest.TestCase):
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
                    (f'petc-{suffix}', generate_password_hash('x'),
                     f'宠物{suffix}', f'petc-{suffix}@example.com',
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
        r = cls.client.post('/api/pet/adopt', headers=cls.headers,
                            json={'species': 'night_lamp', 'name': '耀'})
        assert r.status_code == 200, r.data

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for t in ('pet_feed_log', 'pet_state', 'tokens'):
                    cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (cls.uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def pet(self):
        r = self.client.get('/api/pet', headers=self.headers)
        self.assertEqual(r.status_code, 200, r.data)
        return r.get_json()['pet']

    def prompt(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                return pet_personality_prompt(cur, self.uid)
        finally:
            conn.close()

    def test_01_default_personality_and_mood_shape(self):
        p = self.pet()
        self.assertEqual(p['personality']['preset'], '')
        self.assertIn('小夜灯', p['personality']['prompt'])
        self.assertEqual(p['personality']['prompt'],
                         p['personality']['default_prompt'])
        labels = [x['label'] for x in p['personality']['presets']]
        self.assertEqual(labels, ['活泼', '安静', '傲娇', '软萌', '沉稳', '话多'])
        self.assertIn(p['mood']['label'], ('开心', '平静', '困', '想你', '饿'))
        self.assertTrue(p['mood']['desc'])

    def test_02_preset_then_custom_then_restore(self):
        r = self.client.post('/api/pet/personality', headers=self.headers,
                             json={'preset': 'lively'})
        self.assertEqual(r.status_code, 200, r.data)
        p = r.get_json()['pet']
        self.assertEqual(p['personality']['preset'], 'lively')
        self.assertIn('活泼外向', p['personality']['prompt'])
        self.assertIn('活泼外向', self.prompt())
        self.assertIn('宠物心情', self.prompt())

        r = self.client.post('/api/pet/personality', headers=self.headers,
                             json={'preset': 'custom',
                                   'custom': '你是一只叫{名字}的学霸灯，只讲干货。'})
        p = r.get_json()['pet']
        self.assertIn('学霸灯', p['personality']['prompt'])
        self.assertIn('耀', p['personality']['prompt'])
        self.assertIn('学霸灯', self.prompt())

        r = self.client.post('/api/pet/personality', headers=self.headers,
                             json={'preset': ''})
        p = r.get_json()['pet']
        self.assertEqual(p['personality']['prompt'],
                         p['personality']['default_prompt'])

        bad = self.client.post('/api/pet/personality', headers=self.headers,
                               json={'preset': 'nope'})
        self.assertEqual(bad.status_code, 400)
        empty = self.client.post('/api/pet/personality', headers=self.headers,
                                 json={'preset': 'custom', 'custom': '  '})
        self.assertEqual(empty.status_code, 400)

    def test_03_mood_rises_on_feed_and_tap(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE pet_state SET mood=40,"
                            "last_fed_at=NULL,last_interact_at=NULL "
                            "WHERE user_id=%s", (self.uid,))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/pet/checkin', headers=self.headers)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertGreaterEqual(r.get_json()['pet']['mood']['value'], 58)
        r = self.client.post('/api/pet/interact', headers=self.headers,
                             json={'kind': 'tap'})
        self.assertGreaterEqual(r.get_json()['pet']['mood']['value'], 64)


if __name__ == '__main__':
    unittest.main()
