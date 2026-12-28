# -*- coding: utf-8 -*-
"""后端盲区第三组收尾（2026-12-29）：ai/logs、docs/by-slug、focus/stats、
messages/presence、messages/typing、user/cover/apply、user/cover/reset、
user/covers、user/heatmap、user/points、user/today、users/by-key。
核真权限/私密泄露/非字符串500/分页边界。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_blind6_1229.py -v
"""
import os
import secrets
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app
from routes import messages_routes


class Blind6Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'b6' + secrets.token_hex(4)
        self.uids = []
        self.doc_ids = []
        self.group_ids = []
        self.log_ids = []
        self.author, self.ha = self._user()
        self.other, self.ho = self._user()
        self.admin, self.hadm = self._user(role='admin')
        messages_routes._typing.clear()
        messages_routes._presence.clear()

    def tearDown(self):
        messages_routes._typing.clear()
        messages_routes._presence.clear()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in self.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for gid in self.group_ids:
                    cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
                for lid in self.log_ids:
                    cur.execute("DELETE FROM ai_chat_logs WHERE id=%s", (lid,))
                for uid in self.uids:
                    for t in ('tokens', 'user_covers', 'point_logs', 'read_logs',
                              'focus_sessions'):
                        cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                if self.uids:
                    cur.execute(
                        "DELETE FROM users WHERE id IN (%s)" %
                        ','.join(['%s'] * len(self.uids)), tuple(self.uids))
            conn.commit()
        finally:
            conn.close()

    def _user(self, role='user', **cols):
        name = self.tag + secrets.token_hex(3)
        tok = secrets.token_hex(24)
        pub = self.tag + secrets.token_hex(3)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash, nickname,"
                    " public_id, role) VALUES (%s,%s,'x',%s,%s,%s)",
                    (name, name + '@t.local', name, pub, role))
                uid = cur.lastrowid
                for k, v in cols.items():
                    cur.execute(f"UPDATE users SET {k}=%s WHERE id=%s", (v, uid))
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _exec(self, sql, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                lid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return lid

    def _doc(self, owner, visibility='public', trashed=False):
        slug = self.tag + secrets.token_hex(3)
        did = self._exec(
            "INSERT INTO docs (type, title, slug, public_id, content, user_id,"
            " visibility, version, trashed_at) VALUES ('笔记',%s,%s,%s,%s,%s,%s,1,%s)",
            (self.tag + '题', slug, self.tag + secrets.token_hex(3),
             self.tag + '正文秘密', owner, visibility,
             '2026-01-01 00:00:00' if trashed else None))
        self.doc_ids.append(did)
        return did, slug

    # ── ai/logs ──
    def test_ai_logs_admin_only_and_limit_clamp(self):
        for i in range(3):
            lid = self._exec(
                "INSERT INTO ai_chat_logs (user_id, question, answer) VALUES (%s,%s,'a')",
                (self.author, self.tag + str(i)))
            self.log_ids.append(lid)
        self.assertEqual(self.client.get('/api/ai/logs').status_code, 401)
        self.assertEqual(
            self.client.get('/api/ai/logs', headers=self.ha).status_code, 403)
        r = self.client.get('/api/ai/logs?limit=2', headers=self.hadm)
        self.assertEqual(r.status_code, 200)
        logs = r.get_json()['logs']
        self.assertEqual(len(logs), 2)
        self.assertEqual(logs[0]['question'], self.tag + '2')
        for q in ('limit=abc', 'limit=', 'limit=0', 'limit=-5', 'limit=99999',
                  'limit=1.5'):
            r = self.client.get('/api/ai/logs?' + q, headers=self.hadm)
            self.assertEqual(r.status_code, 200, q)
            self.assertLessEqual(len(r.get_json()['logs']), 100, q)
        r = self.client.get('/api/ai/logs?limit=0', headers=self.hadm)
        self.assertEqual(len(r.get_json()['logs']), 1)

    # ── docs/by-slug ──
    def test_by_slug_visibility(self):
        _, slug_pub = self._doc(self.author, 'public')
        _, slug_priv = self._doc(self.author, 'private')
        _, slug_trash = self._doc(self.author, 'public', trashed=True)
        r = self.client.get('/api/docs/by-slug/' + slug_pub)
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.tag + '正文秘密', r.get_json()['content'])
        for hdr in (None, self.ho):
            r = self.client.get('/api/docs/by-slug/' + slug_priv, headers=hdr)
            self.assertIn(r.status_code, (403, 404))
            self.assertNotIn(self.tag.encode(), r.data)
        r = self.client.get('/api/docs/by-slug/' + slug_priv, headers=self.ha)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            self.client.get('/api/docs/by-slug/' + slug_trash).status_code, 404)
        self.assertEqual(
            self.client.get('/api/docs/by-slug/' + self.tag + 'nope').status_code,
            404)

    # ── focus/stats ──
    def test_focus_stats_own_done_only(self):
        self.assertEqual(self.client.get('/api/focus/stats').status_code, 401)
        self._exec("INSERT INTO focus_sessions (user_id, actual_min, status,"
                   " started_at) VALUES (%s,25,'done',NOW())", (self.author,))
        self._exec("INSERT INTO focus_sessions (user_id, actual_min, status,"
                   " started_at) VALUES (%s,999,'abandoned',NOW())", (self.author,))
        self._exec("INSERT INTO focus_sessions (user_id, actual_min, status,"
                   " started_at) VALUES (%s,777,'done',NOW())", (self.other,))
        self._exec("INSERT INTO focus_sessions (user_id, actual_min, status,"
                   " started_at) VALUES (%s,10,'done',NOW()-INTERVAL 1 DAY)",
                   (self.author,))
        r = self.client.get('/api/focus/stats', headers=self.ha)
        self.assertEqual(r.status_code, 200)
        d = r.get_json()
        self.assertEqual(d['today'], {'minutes': 25, 'sessions': 1})
        self.assertEqual(d['streak'], 2)
        self.assertEqual(len(d['week']['by_day']), date.today().weekday() + 1)
        self.assertEqual(d['week']['by_day'][-1]['minutes'], 25)

    # ── messages/presence + typing ──
    def test_presence(self):
        self.assertEqual(
            self.client.post('/api/messages/presence').status_code, 401)
        r = self.client.post('/api/messages/presence', headers=self.ha)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()['online'])
        self.assertIn(self.author, messages_routes._presence)

    def test_typing_direct_group_and_bad_types(self):
        self.assertEqual(self.client.post(
            '/api/messages/typing', json={'scope': 'direct',
            'peer_id': self.other}).status_code, 401)
        r = self.client.post('/api/messages/typing', headers=self.ha,
                             json={'scope': 'direct', 'peer_id': self.other})
        self.assertEqual(r.status_code, 200)
        gid = self._exec("INSERT INTO chat_groups (name, owner_id) VALUES (%s,%s)",
                         (self.tag, self.author))
        self.group_ids.append(gid)
        self._exec("INSERT INTO chat_group_members (group_id, user_id)"
                   " VALUES (%s,%s)", (gid, self.author))
        r = self.client.post('/api/messages/typing', headers=self.ha,
                             json={'scope': 'group', 'group_id': gid})
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/messages/typing', headers=self.ho,
                             json={'scope': 'group', 'group_id': gid})
        self.assertEqual(r.status_code, 403)
        bad = [
            {'scope': 'direct', 'peer_id': self.author},
            {'scope': 'direct', 'peer_id': {'x': 1}},
            {'scope': 'direct', 'peer_id': [self.other]},
            {'scope': 'direct', 'peer_id': '9' * 5000},
            {'scope': 'direct', 'peer_id': True},
            {'scope': 'group', 'group_id': 'abc'},
            {'scope': 'group', 'group_id': {'x': 1}},
            {'scope': 'group', 'group_id': [gid]},
            {'scope': 'group', 'group_id': True},
            {'scope': 'group', 'group_id': 1.5},
            {'scope': 'group', 'group_id': '9' * 5000},
            {'scope': ['direct'], 'peer_id': self.other},
            {'scope': 'nope'},
            {},
        ]
        for body in bad:
            r = self.client.post('/api/messages/typing', headers=self.ha,
                                 json=body)
            self.assertIn(r.status_code, (400, 403), (body, r.status_code))
        for body in ([1, 2], 'x', 123):
            r = self.client.post('/api/messages/typing', headers=self.ha,
                                 json=body)
            self.assertEqual(r.status_code, 400, (body, r.status_code))

    # ── user/covers + cover/apply + cover/reset ──
    def test_covers_apply_reset(self):
        mine = '/uploads/covers/' + self.tag + '.png'
        theirs = '/uploads/covers/' + self.tag + 'other.png'
        self._exec("INSERT INTO user_covers (user_id, cover) VALUES (%s,%s)",
                   (self.author, mine))
        self._exec("INSERT INTO user_covers (user_id, cover) VALUES (%s,%s)",
                   (self.other, theirs))
        self._exec("UPDATE users SET cover=%s WHERE id=%s", (mine, self.author))
        self.assertEqual(self.client.get('/api/user/covers').status_code, 401)
        r = self.client.get('/api/user/covers', headers=self.ha)
        covers = r.get_json()['covers']
        self.assertEqual([c['cover'] for c in covers], [mine])
        self.assertTrue(covers[0]['current'])
        # apply: 本人历史 / 预设 OK，他人 / 穿越 / 非字符串不行
        self.assertEqual(self.client.post(
            '/api/user/cover/apply', json={'cover': mine}).status_code, 401)
        for ok in (mine, '/uploads/presets/preset_1.png'):
            r = self.client.post('/api/user/cover/apply', headers=self.ha,
                                 json={'cover': ok})
            self.assertEqual(r.status_code, 200, ok)
        for bad in (theirs, '/uploads/presets/../covers/x.png',
                    '/uploads/presets/%2e%2e/covers/x.png',
                    '/uploads/presets/preset_1.png?x=1',
                    '/uploads/presets/evil.html',
                    '/uploads/presets/sub/preset_1.png',
                    'https://evil.example/x.png', '', '   '):
            r = self.client.post('/api/user/cover/apply', headers=self.ha,
                                 json={'cover': bad})
            self.assertIn(r.status_code, (400, 403), (bad, r.status_code))
        for bad in (123, 1.5, True, ['/uploads/presets/preset_1.png'],
                    {'cover': mine}, None):
            r = self.client.post('/api/user/cover/apply', headers=self.ha,
                                 json={'cover': bad})
            self.assertEqual(r.status_code, 400, (bad, r.status_code))
        for body in ([1], 'x', 123):
            r = self.client.post('/api/user/cover/apply', headers=self.ha,
                                 json=body)
            self.assertEqual(r.status_code, 400, (body, r.status_code))
        # reset 只清自己
        self._exec("UPDATE users SET cover=%s WHERE id=%s", (theirs, self.other))
        self.assertEqual(
            self.client.post('/api/user/cover/reset').status_code, 401)
        r = self.client.post('/api/user/cover/reset', headers=self.ha)
        self.assertEqual(r.status_code, 200)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, cover FROM users WHERE id IN (%s,%s)",
                            (self.author, self.other))
                rows = {x['id']: x['cover'] for x in cur.fetchall()}
        finally:
            conn.close()
        self.assertIsNone(rows[self.author])
        self.assertEqual(rows[self.other], theirs)

    # ── user/today + user/points ──
    def test_today_and_points(self):
        self.assertEqual(self.client.get('/api/user/today').status_code, 401)
        self.assertEqual(self.client.get('/api/user/points').status_code, 401)
        self._exec("UPDATE users SET points=321, ai_used=7, ai_quota_bonus=5"
                   " WHERE id=%s", (self.author,))
        self._exec("INSERT INTO read_logs (user_id, doc_id, seconds, created_at)"
                   " VALUES (%s,1,3600,NOW())", (self.author,))
        self._exec("INSERT INTO read_logs (user_id, doc_id, seconds, created_at)"
                   " VALUES (%s,1,7200,NOW()-INTERVAL 1 DAY)", (self.author,))
        self._exec("INSERT INTO read_logs (user_id, doc_id, seconds, created_at)"
                   " VALUES (%s,1,99999,NOW())", (self.other,))
        r = self.client.get('/api/user/today', headers=self.ha)
        d = r.get_json()
        self.assertEqual(d['points'], 321)
        self.assertEqual(d['ai_used'], 7)
        self.assertEqual(d['today_read_min'], 60)
        self.assertGreaterEqual(d['ai_quota'], 5)
        # points: 只看自己、最新在前（同秒按 id 倒序）、最多 50
        for i in range(55):
            self._exec("INSERT INTO point_logs (user_id, delta, reason,"
                       " created_at) VALUES (%s,%s,%s,'2026-01-01 00:00:00')",
                       (self.author, i, self.tag + str(i)))
        self._exec("INSERT INTO point_logs (user_id, delta, reason)"
                   " VALUES (%s,999,%s)", (self.other, self.tag + 'other'))
        r = self.client.get('/api/user/points', headers=self.ha)
        d = r.get_json()
        self.assertEqual(d['points'], 321)
        self.assertEqual(len(d['logs']), 50)
        self.assertEqual(d['logs'][0]['reason'], self.tag + '54')
        self.assertNotIn(self.tag + 'other',
                         [x['reason'] for x in d['logs']])

    # ── user/heatmap ──
    def test_heatmap_privacy_and_window(self):
        self.assertEqual(self.client.get('/api/user/heatmap').status_code, 401)
        today = date.today()
        for days_ago, secs in ((0, 600), (89, 300), (90, 9999)):
            self._exec("INSERT INTO read_logs (user_id, doc_id, seconds,"
                       " created_at) VALUES (%s,1,%s,%s)",
                       (self.author, secs,
                        str(today - timedelta(days=days_ago)) + ' 12:00:00'))
        r = self.client.get('/api/user/heatmap', headers=self.ha)
        d = r.get_json()
        self.assertEqual(d['days'], 90)
        by_date = {x['date']: x['seconds'] for x in d['data']}
        self.assertEqual(by_date[str(today)], 600)
        self.assertEqual(by_date[str(today - timedelta(days=89))], 300)
        # 90 天窗口含今天共 90 天：90 天前那天不该进来（91 天）
        self.assertNotIn(str(today - timedelta(days=90)), by_date)
        # 他人公开主页可看；主页关了不许绕过看阅读活动
        r = self.client.get(f'/api/user/heatmap?uid={self.author}',
                            headers=self.ho)
        self.assertTrue(r.get_json()['data'])
        self._exec("UPDATE users SET profile_visible=0 WHERE id=%s",
                   (self.author,))
        r = self.client.get(f'/api/user/heatmap?uid={self.author}',
                            headers=self.ho)
        self.assertEqual(r.get_json()['data'], [])
        # 本人照常
        r = self.client.get(f'/api/user/heatmap?uid={self.author}',
                            headers=self.ha)
        self.assertTrue(r.get_json()['data'])
        # 非法 uid 不许悄悄当成本人
        for q in ('uid=abc', 'uid=-1', 'uid=1.5', 'uid=' + '9' * 30):
            r = self.client.get('/api/user/heatmap?' + q, headers=self.ha)
            self.assertEqual(r.status_code, 400, (q, r.status_code))
        r = self.client.get('/api/user/heatmap?uid=999999999', headers=self.ha)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['data'], [])

    # ── users/by-key ──
    def test_by_key_resolution_and_privacy(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT username, public_id, email FROM users"
                            " WHERE id=%s", (self.author,))
                me = cur.fetchone()
        finally:
            conn.close()
        for key in (me['public_id'], me['username'], str(self.author)):
            r = self.client.get('/api/users/by-key/' + key, headers=self.ho)
            self.assertEqual(r.status_code, 200, key)
            self.assertEqual(r.get_json()['id'], self.author)
            self.assertNotIn('email', r.get_json())
        # 数字前缀不许被 MySQL 隐式转换匹配到 id
        r = self.client.get(f'/api/users/by-key/{self.author}abc',
                            headers=self.ho)
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/users/by-key/' + self.tag + 'nope')
        self.assertEqual(r.status_code, 404)
        # public_id 优先于同名 username
        clash = self.tag + 'clash'
        uid_a, _ = self._user()
        uid_b, _ = self._user()
        self._exec("UPDATE users SET username=%s WHERE id=%s", (clash, uid_a))
        self._exec("UPDATE users SET public_id=%s WHERE id=%s", (clash, uid_b))
        r = self.client.get('/api/users/by-key/' + clash, headers=self.ho)
        self.assertEqual(r.get_json()['id'], uid_b)
        # 主页不公开：简介/币不露
        self._exec("UPDATE users SET profile_visible=0, bio=%s, points=888"
                   " WHERE id=%s", (self.tag + 'bio', self.author))
        r = self.client.get('/api/users/by-key/' + me['public_id'],
                            headers=self.ho)
        d = r.get_json()
        self.assertIsNone(d['bio'])
        self.assertEqual(d['points'], 0)
        self.assertNotIn(self.tag + 'bio', r.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
