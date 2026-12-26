# -*- coding: utf-8 -*-
"""成就扩容 + 知屿币奖励领取 + 阅读足迹。

跑法（backend 目录下）：DB_HOST=127.0.0.1 venv/bin/python -m pytest \
    tests/test_achievements_footprint.py -v
连本地 MariaDB 开发库，自建自清测试数据，不在生产库跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn  # noqa: E402
from app import app  # noqa: E402


def _mk_user(cur, name, points=0):
    cur.execute("INSERT INTO users (username, password_hash, nickname, points) "
                "VALUES (%s, 'x', %s, %s)", (name, name, points))
    uid = cur.lastrowid
    tok = secrets.token_hex(24)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
    return uid, tok


def _mk_doc(cur, uid, title, slug):
    cur.execute("INSERT INTO docs (type, title, slug, content, user_id, visibility) "
                "VALUES ('note', %s, %s, '正文', %s, 'public')", (title, slug, uid))
    return cur.lastrowid


def _seed():
    sfx = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # A：富数据用户（扩成就 + 足迹）；B：合集作者
            a, tok_a = _mk_user(cur, 'af-a-' + sfx, points=100)
            b, _ = _mk_user(cur, 'af-b-' + sfx)
            others = [_mk_user(cur, 'af-o%d-' % i + sfx)[0] for i in range(4)]
            # 领取专用用户 F、新达成用户 D、空数据用户 E
            f, tok_f = _mk_user(cur, 'af-f-' + sfx, points=100)
            d, tok_d = _mk_user(cur, 'af-d-' + sfx)
            e, tok_e = _mk_user(cur, 'af-e-' + sfx)

            docs = [_mk_doc(cur, b, '足迹篇%d' % i, 'af-%s-%d' % (sfx, i))
                    for i in range(6)]
            # B 的合集装前 5 篇，A 全部读完 -> series_reader 铜
            cur.execute("INSERT INTO note_series (user_id, title) VALUES (%s, '足迹合集')", (b,))
            series_b = cur.lastrowid
            for i, doc_id in enumerate(docs[:5]):
                cur.execute("INSERT INTO note_series_items (series_id, doc_id, sort_order) "
                            "VALUES (%s, %s, %s)", (series_b, doc_id, i))
                cur.execute("INSERT INTO reading_progress (user_id, doc_id, pct, finished) "
                            "VALUES (%s, %s, 100, 1)", (a, doc_id))
            # A 自建合集 1 个 -> series_author 铜
            cur.execute("INSERT INTO note_series (user_id, title) VALUES (%s, '我的合集')", (a,))
            series_a = cur.lastrowid
            # A 关注 5 人 -> social 铜
            for followee in [b] + others:
                cur.execute("INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                            (a, followee))
            # A 评论 10 条 -> commenter 铜
            for i in range(10):
                cur.execute("INSERT INTO note_comments (doc_id, user_id, content) "
                            "VALUES (%s, %s, %s)", (docs[0], a, '评论%d' % i))
            # A 专注 300 分钟 -> focus 铜
            cur.execute("INSERT INTO focus_sessions (user_id, duration_min, actual_min, status, ended_at) "
                        "VALUES (%s, 300, 300, 'done', NOW())", (a,))
            # A 阅读：今天 doc0 18000 秒、昨天 doc5 600 秒 -> reading_time 铜（310 分钟）
            cur.execute("INSERT INTO read_logs (user_id, doc_id, seconds, created_at) "
                        "VALUES (%s, %s, 18000, UTC_TIMESTAMP())", (a, docs[0]))
            cur.execute("INSERT INTO read_logs (user_id, doc_id, seconds, created_at) "
                        "VALUES (%s, %s, 600, UTC_TIMESTAMP() - INTERVAL 1 DAY)", (a, docs[5]))
            # 历史已达成但无奖励行（writer 铜）-> 结算应补建 pending
            cur.execute("INSERT INTO user_achievements (user_id, achievement_key, tier) "
                        "VALUES (%s, 'writer', 1)", (a,))
            # F / D：专注 300 分钟
            for uid in (f, d):
                cur.execute("INSERT INTO focus_sessions (user_id, duration_min, actual_min, status, ended_at) "
                            "VALUES (%s, 300, 300, 'done', NOW())", (uid,))
        conn.commit()
    finally:
        conn.close()
    return {'sfx': sfx, 'a': a, 'b': b, 'others': others, 'f': f, 'd': d, 'e': e,
            'tok_a': tok_a, 'tok_f': tok_f, 'tok_d': tok_d, 'tok_e': tok_e,
            'docs': docs, 'series_b': series_b, 'series_a': series_a}


def _cleanup(seed):
    uids = [seed['a'], seed['b'], seed['f'], seed['d'], seed['e']] + seed['others']
    ph = ','.join(['%s'] * len(uids))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for table, col in (('achievement_rewards', 'user_id'),
                               ('user_achievements', 'user_id'),
                               ('point_logs', 'user_id'), ('read_logs', 'user_id'),
                               ('reading_progress', 'user_id'),
                               ('focus_sessions', 'user_id'),
                               ('note_comments', 'user_id'), ('tokens', 'user_id')):
                try:
                    cur.execute("DELETE FROM %s WHERE %s IN (%s)" % (table, col, ph), uids)
                except Exception:
                    pass
            cur.execute("DELETE FROM follows WHERE follower_id IN (%s) OR followee_id IN (%s)"
                        % (ph, ph), uids + uids)
            cur.execute("DELETE FROM note_series_items WHERE series_id IN (%s, %s)",
                        (seed['series_b'], seed['series_a']))
            cur.execute("DELETE FROM note_series WHERE id IN (%s, %s)",
                        (seed['series_b'], seed['series_a']))
            cur.execute("DELETE FROM docs WHERE id IN (%s)"
                        % ','.join(['%s'] * len(seed['docs'])), seed['docs'])
            cur.execute("DELETE FROM users WHERE id IN (%s)" % ph, uids)
        conn.commit()
    finally:
        conn.close()


class AchievementsFootprintTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        cls.client = app.test_client()
        cls.h = {k: {'Authorization': 'Bearer ' + cls.seed['tok_' + k]}
                 for k in ('a', 'f', 'd', 'e')}

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _ach(self, who='a'):
        r = self.client.get('/api/achievements', headers=self.h[who])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_unauthorized_401(self):
        self.assertEqual(self.client.get('/api/achievements').status_code, 401)
        self.assertEqual(self.client.post('/api/achievements/claim',
                                          json={'key': 'focus', 'tier': 1}).status_code, 401)
        self.assertEqual(self.client.get('/api/achievements/rewards').status_code, 401)
        self.assertEqual(self.client.get('/api/reading/footprint').status_code, 401)

    def test_expanded_achievements_and_rewards_state(self):
        data = self._ach('a')
        items = {i['key']: i for i in data['achievements']}
        for key in ('streak', 'reader', 'writer', 'quiz', 'collector', 'liked',
                    'focus', 'reading_time', 'series_reader', 'series_author',
                    'commenter', 'social'):
            self.assertIn(key, items)
        self.assertEqual(items['focus']['category'], 'focus')
        self.assertEqual(items['reading_time']['category'], 'reading')
        self.assertEqual(items['series_reader']['category'], 'series')
        self.assertEqual(items['series_author']['category'], 'series')
        self.assertEqual(items['commenter']['category'], 'social')
        self.assertEqual(items['social']['category'], 'social')
        self.assertEqual(items['writer']['category'], 'writing')
        # 档位奖励币与状态
        for key in ('focus', 'reading_time', 'series_reader', 'series_author',
                    'commenter', 'social'):
            t1 = items[key]['tiers'][0]
            self.assertTrue(t1['earned'], key)
            self.assertEqual(t1['reward_coins'], 50, key)
            self.assertEqual(t1['reward_state'], 'claimable', key)
            self.assertEqual(items[key]['tiers'][1]['reward_coins'], 200)
            self.assertEqual(items[key]['tiers'][2]['reward_coins'], 200)
            self.assertEqual(items[key]['tiers'][1]['reward_state'], 'none')
        # 历史已达成补建 pending
        self.assertEqual(items['writer']['tiers'][0]['reward_state'], 'claimable')
        self.assertEqual(data['coin_balance'], 100)
        self.assertEqual(data['claimable_total'], 350)  # 7 档铜 × 50（普通档定案）
        self.assertEqual(data['linkage']['pet']['status'], 'reserved')
        self.assertEqual(data['linkage']['shop']['status'], 'reserved')
        self.assertIn('宠物', data['linkage']['pet']['note'])
        # 等级称号随成就回包（网页成就页头部展示，与主页口径一致）
        self.assertIn('level', data)
        self.assertTrue(data['level']['title'])
        self.assertGreaterEqual(data['level']['level'], 1)
        self.assertIn('商城', data['linkage']['shop']['note'])

    def test_newly_carries_reward_coins(self):
        data = self._ach('d')
        newly = [n for n in data['newly'] if n['key'] == 'focus' and n['tier'] == 1]
        self.assertEqual(len(newly), 1)
        self.assertEqual(newly[0]['reward_coins'], 50)

    def test_claim_idempotent_and_rewards_ledger(self):
        self._ach('f')  # 先结算建 pending
        r = self.client.post('/api/achievements/claim',
                             json={'key': 'focus', 'tier': 1}, headers=self.h['f'])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['coins'], 50)
        self.assertEqual(body['balance'], 150)
        self.assertFalse(body['already_claimed'])
        # 重复领取：不重复发币
        r2 = self.client.post('/api/achievements/claim',
                              json={'key': 'focus', 'tier': 1}, headers=self.h['f'])
        self.assertEqual(r2.status_code, 200)
        body2 = r2.get_json()
        self.assertTrue(body2['already_claimed'])
        self.assertEqual(body2['balance'], 150)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM point_logs WHERE user_id=%s "
                            "AND reason='achievement'", (self.seed['f'],))
                self.assertEqual(cur.fetchone()['c'], 1)
                cur.execute("SELECT points FROM users WHERE id=%s", (self.seed['f'],))
                self.assertEqual(cur.fetchone()['points'], 150)
        finally:
            conn.close()
        # 流水
        r3 = self.client.get('/api/achievements/rewards', headers=self.h['f'])
        self.assertEqual(r3.status_code, 200)
        rewards = r3.get_json()['rewards']
        claimed = [x for x in rewards if x['key'] == 'focus' and x['tier'] == 1]
        self.assertEqual(len(claimed), 1)
        self.assertEqual(claimed[0]['status'], 'claimed')
        self.assertEqual(claimed[0]['coins'], 50)
        self.assertTrue(claimed[0]['claimed_at'])
        # 领取后状态变 claimed
        items = {i['key']: i for i in self._ach('f')['achievements']}
        self.assertEqual(items['focus']['tiers'][0]['reward_state'], 'claimed')

    def test_claim_not_earned_and_invalid(self):
        r = self.client.post('/api/achievements/claim',
                             json={'key': 'focus', 'tier': 3}, headers=self.h['e'])
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/achievements/claim',
                             json={'key': 'nope', 'tier': 1}, headers=self.h['e'])
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/achievements/claim',
                             json={'key': 'focus', 'tier': 9}, headers=self.h['e'])
        self.assertEqual(r.status_code, 400)

    def test_footprint_aggregation(self):
        r = self.client.get('/api/reading/footprint?days=182', headers=self.h['a'])
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()
        self.assertEqual(len(data['heatmap']), 182)
        self.assertEqual(data['heatmap'][-1]['seconds'], 18000)
        self.assertEqual(data['heatmap'][-1]['docs'], 1)
        self.assertEqual(data['heatmap'][-2]['seconds'], 600)
        self.assertEqual(data['heatmap'][0]['seconds'], 0)  # 含 0 天
        self.assertIn('早期阅读可能没有记录', data['heatmap_note'])
        self.assertEqual(len(data['timeline']), 2)
        today_items = data['timeline'][0]['items']
        self.assertEqual(today_items[0]['doc_id'], self.seed['docs'][0])
        self.assertEqual(today_items[0]['title'], '足迹篇0')
        self.assertEqual(today_items[0]['seconds'], 18000)
        self.assertTrue(today_items[0]['finished'])
        self.assertEqual(today_items[0]['pct'], 100)
        self.assertTrue(today_items[0]['last_read_at'])
        series = {s['series_id']: s for s in data['series']}
        self.assertIn(self.seed['series_b'], series)
        sb = series[self.seed['series_b']]
        self.assertEqual(sb['title'], '足迹合集')
        self.assertEqual(sb['total'], 5)
        self.assertEqual(sb['read'], 5)
        self.assertEqual(sb['finished'], 5)
        self.assertEqual(sb['progress_pct'], 100)
        summary = data['summary']
        self.assertEqual(summary['total_docs'], 2)
        self.assertEqual(summary['finished_docs'], 1)
        self.assertEqual(summary['total_minutes'], 310)
        self.assertEqual(summary['active_days'], 2)

    def test_claim_errors_are_human_readable(self):
        # 2026-12-27 网页走查：领取失败不许把英文错误码直出给用户
        r = self.client.post('/api/achievements/claim',
                             json={'key': 'focus', 'tier': 3}, headers=self.h['e'])
        self.assertEqual(r.status_code, 400)
        err = r.get_json().get('error') or ''
        self.assertNotIn(err, ('not_earned', 'invalid_achievement', 'invalid_tier'))
        self.assertTrue(any('\u4e00' <= c <= '\u9fff' for c in err), err)
        r = self.client.post('/api/achievements/claim',
                             json={'key': 'nope', 'tier': 1}, headers=self.h['e'])
        err = r.get_json().get('error') or ''
        self.assertTrue(any('\u4e00' <= c <= '\u9fff' for c in err), err)

    def test_footprint_timeline_carries_public_id_and_rewards_total(self):
        # 足迹条目点进阅读要 public_id；流水要 total 才能明说截断
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE docs SET public_id='afpub0000001' WHERE id=%s",
                            (self.seed['docs'][0],))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/reading/footprint?days=182', headers=self.h['a'])
        item = r.get_json()['timeline'][0]['items'][0]
        self.assertEqual(item.get('public_id'), 'afpub0000001')
        r3 = self.client.get('/api/achievements/rewards', headers=self.h['a'])
        body = r3.get_json()
        self.assertIn('total', body)
        self.assertGreaterEqual(body['total'], len(body['rewards']))

    def test_footprint_days_clamp_and_empty(self):
        r = self.client.get('/api/reading/footprint?days=9999', headers=self.h['e'])
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertEqual(len(data['heatmap']), 365)
        self.assertEqual(data['timeline'], [])
        self.assertEqual(data['series'], [])
        self.assertTrue(all(h['seconds'] == 0 and h['docs'] == 0 for h in data['heatmap']))
        self.assertEqual(data['summary'], {'total_docs': 0, 'finished_docs': 0,
                                           'total_minutes': 0, 'active_days': 0})


if __name__ == '__main__':
    unittest.main()
