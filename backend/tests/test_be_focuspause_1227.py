# -*- coding: utf-8 -*-
"""专注暂停/恢复（2026-12-27）：暂停冻结剩余、恢复续走、current 带
paused+剩余、暂停中不过期误收尾、finish 封顶且不算暂停时长、
重复暂停/恢复幂等明说、他人/不存在 404、已结束 400、未登录 401。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_focuspause_1227.py -v
"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

SUF = secrets.token_hex(4)

def _user(name):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username,password_hash,nickname) VALUES (%s,'x',%s)",
                        ('focuspause-' + name + '-' + SUF, '暂停' + name))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok

def _q(sql, args=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        conn.commit()
        return rows
    finally:
        conn.close()

class FocusPauseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.a, cls.ta = _user('a'); cls.b, cls.tb = _user('b')

    @classmethod
    def tearDownClass(cls):
        uids = [cls.a, cls.b]
        ph = ','.join(['%s'] * len(uids))
        for sql in [
            f"DELETE FROM focus_sessions WHERE user_id IN ({ph})",
            f"DELETE FROM pet_feed_log WHERE user_id IN ({ph})",
            f"DELETE FROM pet_state WHERE user_id IN ({ph})",
            f"DELETE FROM points_log WHERE user_id IN ({ph})",
            f"DELETE FROM tokens WHERE user_id IN ({ph})",
            f"DELETE FROM users WHERE id IN ({ph})",
        ]:
            try:
                _q(sql, tuple(uids))
            except Exception:
                pass

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _start(self, tok, mins=25):
        r = self.client.post('/api/focus/start', json={'duration_min': mins}, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.data)
        return r.get_json()['session']['id']

    def test_pause_freeze_resume_idempotent(self):
        self.assertEqual(self.client.post('/api/focus/pause', json={}).status_code, 401)
        self.assertEqual(self.client.post('/api/focus/resume', json={}).status_code, 401)
        sid = self._start(self.ta)
        # 已专注 10 分钟，剩约 15 分钟
        _q("UPDATE focus_sessions SET started_at=NOW()-INTERVAL 10 MINUTE WHERE id=%s", (sid,))
        r = self.client.post('/api/focus/pause', json={'session_id': sid}, headers=self._h(self.ta))
        self.assertEqual(r.status_code, 200, r.data)
        s = r.get_json()['session']
        self.assertTrue(s['paused'])
        self.assertFalse(s['expired'])
        self.assertTrue(880 <= s['remaining_sec'] <= 905, s)
        # 重复暂停幂等明说，剩余不变
        r2 = self.client.post('/api/focus/pause', json={'session_id': sid}, headers=self._h(self.ta))
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.get_json().get('already_paused'))
        self.assertAlmostEqual(r2.get_json()['session']['remaining_sec'], s['remaining_sec'], delta=2)
        # 暂停中时间流逝不扣剩余、不过期：把开始与暂停时刻一起往前挪 60 分钟
        _q("UPDATE focus_sessions SET started_at=started_at-INTERVAL 60 MINUTE,"
           " paused_at=paused_at-INTERVAL 60 MINUTE WHERE id=%s", (sid,))
        cur = self.client.get('/api/focus/current', headers=self._h(self.ta)).get_json()['session']
        self.assertTrue(cur['paused'])
        self.assertFalse(cur['expired'])
        self.assertAlmostEqual(cur['remaining_sec'], s['remaining_sec'], delta=2)
        # 他人暂停 404
        self.assertEqual(self.client.post('/api/focus/pause', json={'session_id': sid},
                                          headers=self._h(self.tb)).status_code, 404)
        # 恢复续走：剩余仍约 15 分钟，paused_total 记下约 60 分钟
        r3 = self.client.post('/api/focus/resume', json={'session_id': sid}, headers=self._h(self.ta))
        self.assertEqual(r3.status_code, 200, r3.data)
        s3 = r3.get_json()['session']
        self.assertFalse(s3['paused'])
        self.assertTrue(870 <= s3['remaining_sec'] <= 905, s3)
        self.assertTrue(3590 <= s3['paused_total_sec'] <= 3610, s3)
        # 重复恢复幂等明说
        r4 = self.client.post('/api/focus/resume', json={'session_id': sid}, headers=self._h(self.ta))
        self.assertEqual(r4.status_code, 200)
        self.assertTrue(r4.get_json().get('already_running'))
        # finish：实际分钟只算专注的约 10 分钟，不算暂停的 60 分钟
        rf = self.client.post('/api/focus/finish', json={'session_id': sid, 'status': 'done'},
                              headers=self._h(self.ta))
        self.assertEqual(rf.status_code, 200, rf.data)
        self.assertTrue(9 <= rf.get_json()['actual_min'] <= 11, rf.get_json())
        # 已结束再暂停/恢复 400
        self.assertEqual(self.client.post('/api/focus/pause', json={'session_id': sid},
                                          headers=self._h(self.ta)).status_code, 400)
        self.assertEqual(self.client.post('/api/focus/resume', json={'session_id': sid},
                                          headers=self._h(self.ta)).status_code, 400)

    def test_pause_expired_and_finish_cap(self):
        sid = self._start(self.tb, mins=25)
        _q("UPDATE focus_sessions SET started_at=NOW()-INTERVAL 40 MINUTE WHERE id=%s", (sid,))
        # 已过期未暂停：暂停明说到时间了，不冻结成假暂停
        r = self.client.post('/api/focus/pause', json={'session_id': sid}, headers=self._h(self.tb))
        self.assertEqual(r.status_code, 400, r.data)
        cur = self.client.get('/api/focus/current', headers=self._h(self.tb)).get_json()['session']
        self.assertTrue(cur['expired'])
        self.assertFalse(cur['paused'])
        # finish 封顶计划时长
        rf = self.client.post('/api/focus/finish', json={'session_id': sid, 'status': 'done'},
                              headers=self._h(self.tb))
        self.assertEqual(rf.get_json()['actual_min'], 25)
        # 不存在 404、缺 session_id 400
        self.assertEqual(self.client.post('/api/focus/pause', json={'session_id': 999999999},
                                          headers=self._h(self.tb)).status_code, 404)
        self.assertEqual(self.client.post('/api/focus/pause', json={},
                                          headers=self._h(self.tb)).status_code, 400)

    def test_start_interrupts_paused_without_counting_pause(self):
        sid = self._start(self.ta, mins=25)
        _q("UPDATE focus_sessions SET started_at=NOW()-INTERVAL 70 MINUTE WHERE id=%s", (sid,))
        # 手工造暂停态：专注 10 分钟后暂停、已暂停 60 分钟
        _q("UPDATE focus_sessions SET paused_at=NOW()-INTERVAL 60 MINUTE WHERE id=%s", (sid,))
        sid2 = self._start(self.ta, mins=15)
        row = _q("SELECT status, actual_min FROM focus_sessions WHERE id=%s", (sid,))[0]
        self.assertEqual(row['status'], 'interrupted')
        self.assertTrue(9 <= row['actual_min'] <= 11, row)
        cur = self.client.get('/api/focus/current', headers=self._h(self.ta)).get_json()['session']
        self.assertEqual(cur['id'], sid2)
        self.assertFalse(cur['paused'])
        self.client.post('/api/focus/finish', json={'session_id': sid2, 'status': 'interrupted'},
                         headers=self._h(self.ta))

if __name__ == '__main__':
    unittest.main()
