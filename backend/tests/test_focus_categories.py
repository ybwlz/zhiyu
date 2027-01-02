# -*- coding: utf-8 -*-
"""专注重做（2026-12-10）：分类 + 与笔记脱钩 + 全年统计。

yao 定性：旧番茄绑死笔记——背单词、看网课、看纸质书根本不在笔记里，
绑笔记的番茄没人用得上；且没有按分类的时间统计、没有全年维度记录。

只测端点逻辑 + 假 cursor，不连数据库、不起服务：
    cd backend && venv/bin/python -m pytest tests/test_focus_categories.py -v

覆盖：
(a) 分类：首次 GET 自动种 5 个预置（背单词/网课/刷题/看书/写作业），
    不重复种；自建 / 改名 / 删除；重名 400、空名 400、超长 400；
    别人的分类一律 404；改名同步历史记录的分类名快照；删除后历史
    记录保留分类名、只解绑 category_id。
(b) 开始专注：不传 plan/doc、只传分类就能开；分类名快照落进会话；
    传别人的分类 404；不传分类也能开（category 字段为空）。
(c) 全年总览 /api/focus/overview：今日 / 本周 / 全年三档分钟与次数、
    按分类汇总与总数对得上、全年按天 0 填充且天数和与全年总数一致、
    去年数据不进全年、放弃的会话不计入统计、连续天数口径与旧 stats 一致。
(d) 记录 /api/focus/records：已结束的会话倒序、含放弃原因与分类名、
    未结束的不出现、limit 生效。
"""
import os
import sys
import unittest
from datetime import date, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auth  # noqa: E402
import routes.plans_routes as pr  # noqa: E402
from flask import Flask  # noqa: E402


# ── 假 cursor / 假 conn ──────────────────────────────────────────────

class _FakeCursor:
    """plans_routes（专注部分）需要的最小 cursor 替身。

    内存小表：docs / plans / categories / sessions。
    只实现本测试用到的 SQL（按关键片段分发）；没实现过的直接报错，
    防止代码悄悄多查了库而测试没发现。"""

    def __init__(self, store):
        self.store = store
        self.result = []
        self.executed = []
        self._lastrowid = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    # -- 小工具 ------------------------------------------------------
    def _cats_of(self, user_id):
        rows = [c for c in self.store['categories'].values()
                if c['user_id'] == user_id]
        return sorted(rows, key=lambda c: (c['sort_order'], c['id']))

    def _sessions_of(self, user_id):
        return [s for s in self.store['sessions'] if s['user_id'] == user_id]

    # -- 主分发 ------------------------------------------------------
    def execute(self, sql, args=None):
        args = args or ()
        self.executed.append((sql, tuple(args)))
        s = ' '.join(sql.split())
        if 'FROM users' in s and 'FOR UPDATE' in s:
            self.result = [{'id': args[0]}]
        elif 'FROM focus_categories' in s and 'ORDER BY sort_order' in s:
            self.result = self._cats_of(args[0])
        elif 'FROM focus_categories' in s and 'user_id=%s AND name=%s' in s:
            self.result = [c for c in self._cats_of(args[0])
                           if c['name'] == args[1]]
        elif 'FROM focus_categories' in s and 'id=%s AND user_id=%s' in s:
            c = self.store['categories'].get(args[0])
            self.result = [c] if c and c['user_id'] == args[1] else []
        elif 'MAX(sort_order)' in s:
            cats = self._cats_of(args[0])
            self.result = [{'max_sort': max([c['sort_order'] for c in cats],
                                            default=-1)}]
        elif s.startswith('INSERT INTO focus_categories'):
            cid = self.store['next_cat_id']
            self.store['next_cat_id'] += 1
            self.store['categories'][cid] = {
                'id': cid, 'user_id': args[0], 'name': args[1],
                'sort_order': args[2],
            }
            self._lastrowid = cid
            self.result = []
        elif s.startswith('UPDATE focus_categories SET name='):
            self.store['categories'][args[1]]['name'] = args[0]
            self.result = []
        elif s.startswith('UPDATE focus_sessions SET category_name='):
            for sess in self._sessions_of(args[1]):
                if sess['category_id'] == args[2]:
                    sess['category_name'] = args[0]
            self.result = []
        elif s.startswith('UPDATE focus_sessions SET category_id=NULL'):
            for sess in self._sessions_of(args[0]):
                if sess['category_id'] == args[1]:
                    sess['category_id'] = None
            self.result = []
        elif s.startswith('DELETE FROM focus_categories'):
            self.store['categories'].pop(args[0], None)
            self.result = []
        elif 'FROM plans WHERE id=' in s:
            p = self.store['plans'].get(args[0])
            self.result = [p] if p and p['user_id'] == args[1] else []
        elif 'FROM docs WHERE id=' in s:
            d = self.store['docs'].get(args[0])
            self.result = [d] if d else []
        elif 'ended_at IS NULL' in s and s.startswith('UPDATE focus_sessions'):
            for sess in self._sessions_of(args[0]):
                if sess['ended_at'] is None:
                    sess['status'] = 'interrupted'
                    sess['ended_at'] = sess['started_at']
                    sess['actual_min'] = 0
            self.result = []
        elif s.startswith('INSERT INTO focus_sessions'):
            sid = self.store['next_session_id']
            self.store['next_session_id'] += 1
            row = {
                'id': sid, 'user_id': args[0], 'plan_id': args[1],
                'doc_id': args[2], 'duration_min': args[3],
                'category_id': args[4], 'category_name': args[5],
                'actual_min': None, 'status': None,
                'started_at': '2026-12-10 08:00:00', 'ended_at': None,
                'interrupt_reason': None,
            }
            self.store['sessions'].append(row)
            self._lastrowid = sid
            self.result = []
        elif 'FROM focus_sessions' in s and 'WHERE id=%s' in s:
            self.result = [x for x in self.store['sessions']
                           if x['id'] == args[0]]
        elif 'SELECT DISTINCT DATE(started_at)' in s:
            days = sorted({x['started_at'][:10]
                           for x in self._sessions_of(args[0])
                           if x['status'] == 'done'}, reverse=True)
            self.result = [{'d': d} for d in days[:400]]
        elif 'AS started_at, actual_min, category_name' in s:
            rows = [x for x in self._sessions_of(args[0])
                    if x['status'] == 'done' and x['started_at'] >= args[1]]
            rows.sort(key=lambda x: x['started_at'])
            self.result = [{'started_at': x['started_at'],
                            'actual_min': x['actual_min'],
                            'category_name': x['category_name']}
                           for x in rows]
        elif 'FROM focus_sessions fs' in s:
            rows = [x for x in self._sessions_of(args[0])
                    if x['ended_at'] is not None]
            rows.sort(key=lambda x: x['started_at'], reverse=True)
            out = []
            for x in rows[:args[1]]:
                plan = self.store['plans'].get(x['plan_id'] or 0) or {}
                out.append({
                    'id': x['id'], 'category_name': x['category_name'],
                    'plan_id': x['plan_id'],
                    'plan_title': plan.get('title'),
                    'doc_id': x['doc_id'], 'duration_min': x['duration_min'],
                    'actual_min': x['actual_min'], 'status': x['status'],
                    'interrupt_reason': x['interrupt_reason'],
                    'started_at': x['started_at'],
                    'ended_at': x['ended_at'],
                })
            self.result = out
        elif 'SELECT id, title FROM docs WHERE id IN' in s:
            self.result = [{'id': d, 'title': self.store['docs'][d]['title']}
                           for d in args if d in self.store['docs']]
        elif 'SELECT id, title FROM resources WHERE id IN' in s:
            self.result = [{'id': d, 'title': self.store['docs'][d]['title']}
                           for d in args if d in self.store['docs']]
        else:
            raise AssertionError('未实现的 SQL: %r' % sql)

    def executemany(self, sql, seq):
        seq = list(seq)
        self.executed.append((sql, seq))
        s = ' '.join(sql.split())
        if s.startswith('INSERT INTO focus_categories'):
            for user_id, name, sort_order in seq:
                cid = self.store['next_cat_id']
                self.store['next_cat_id'] += 1
                self.store['categories'][cid] = {
                    'id': cid, 'user_id': user_id, 'name': name,
                    'sort_order': sort_order,
                }
            self.result = []
        else:
            raise AssertionError('未实现的 executemany SQL: %r' % sql)

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return list(self.result)

    @property
    def lastrowid(self):
        return self._lastrowid


class _FakeConn:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return _FakeCursor(self.store)

    def commit(self):
        pass

    def close(self):
        pass


def _make_store():
    return {
        'docs': {
            5: {'id': 5, 'user_id': 1, 'visibility': 'private',
                'title': '笔记五'},
        },
        'plans': {
            10: {'id': 10, 'user_id': 1, 'doc_id': 5, 'title': '408 计划',
                 'status': 'active'},
        },
        'categories': {},
        'next_cat_id': 1,
        'sessions': [],
        'next_session_id': 1,
    }


def _session(store, started, minutes, category=None, status='done',
             reason=None, plan_id=None, doc_id=None, category_id=None,
             duration=25, hour=8):
    sid = store['next_session_id']
    store['next_session_id'] += 1
    row = {
        'id': sid, 'user_id': 1, 'plan_id': plan_id, 'doc_id': doc_id,
        'duration_min': duration, 'actual_min': minutes, 'status': status,
        'started_at': '%s %02d:00:00' % (started, hour),
        'ended_at': '%s %02d:25:00' % (started, hour),
        'interrupt_reason': reason, 'category_id': category_id,
        'category_name': category,
    }
    store['sessions'].append(row)
    return row


class _EndpointBase(unittest.TestCase):
    user_id = 1

    def setUp(self):
        self.store = _make_store()
        app = Flask(__name__)
        app.register_blueprint(pr.bp)
        self.client = app.test_client()
        uid = self.user_id
        self._patch_user = mock.patch.object(
            auth, 'get_current_user',
            lambda: {'id': uid, 'banned': False})
        self._patch_session = mock.patch.object(
            auth, 'get_current_session',
            lambda: ({'id': uid, 'banned': False}, None))
        self._patch_conn = mock.patch.object(
            pr, 'get_conn', lambda: _FakeConn(self.store))
        self._patch_user.start()
        self._patch_session.start()
        self._patch_conn.start()

    def tearDown(self):
        self._patch_user.stop()
        self._patch_session.stop()
        self._patch_conn.stop()


# ── (a) 分类 CRUD ────────────────────────────────────────────────────

class TestFocusCategories(_EndpointBase):
    def test_first_get_seeds_presets_in_order(self):
        r = self.client.get('/api/focus/categories')
        self.assertEqual(r.status_code, 200, r.data[:300])
        names = [c['name'] for c in r.get_json()['categories']]
        self.assertEqual(names, ['背单词', '网课', '刷题', '看书', '写作业'])

    def test_second_get_does_not_reseed(self):
        self.client.get('/api/focus/categories')
        r = self.client.get('/api/focus/categories')
        self.assertEqual(len(r.get_json()['categories']), 5)
        self.assertEqual(len(self.store['categories']), 5)

    def test_create_custom_category(self):
        self.client.get('/api/focus/categories')
        r = self.client.post('/api/focus/categories', json={'name': '晨读'})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['category']['name'], '晨读')
        names = [c['name'] for c in
                 self.client.get('/api/focus/categories')
                 .get_json()['categories']]
        self.assertEqual(names[-1], '晨读')

    def test_create_duplicate_400(self):
        self.client.get('/api/focus/categories')
        r = self.client.post('/api/focus/categories', json={'name': '网课'})
        self.assertEqual(r.status_code, 400)

    def test_create_empty_or_long_400(self):
        self.client.get('/api/focus/categories')
        self.assertEqual(self.client.post(
            '/api/focus/categories', json={'name': '  '}).status_code, 400)
        self.assertEqual(self.client.post(
            '/api/focus/categories',
            json={'name': '一二三四五六七八九十甲乙丙丁戊己庚'}).status_code,
            400)

    def _seed_and_get(self, name):
        self.client.get('/api/focus/categories')
        cats = self.client.get('/api/focus/categories').get_json()['categories']
        return [c for c in cats if c['name'] == name][0]

    def test_rename_updates_session_snapshots(self):
        cat = self._seed_and_get('背单词')
        sess = _session(self.store, '2026-12-09', 25, category='背单词',
                        category_id=cat['id'])
        r = self.client.put('/api/focus/categories/%d' % cat['id'],
                            json={'name': '记单词'})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['category']['name'], '记单词')
        self.assertEqual(sess['category_name'], '记单词')

    def test_rename_to_existing_400(self):
        cat = self._seed_and_get('背单词')
        r = self.client.put('/api/focus/categories/%d' % cat['id'],
                            json={'name': '网课'})
        self.assertEqual(r.status_code, 400)

    def test_delete_keeps_history_name_detaches_id(self):
        cat = self._seed_and_get('刷题')
        sess = _session(self.store, '2026-12-09', 30, category='刷题',
                        category_id=cat['id'])
        r = self.client.delete('/api/focus/categories/%d' % cat['id'])
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertIsNone(sess['category_id'])
        self.assertEqual(sess['category_name'], '刷题')
        names = [c['name'] for c in
                 self.client.get('/api/focus/categories')
                 .get_json()['categories']]
        self.assertNotIn('刷题', names)


class TestFocusCategoriesOtherUser(_EndpointBase):
    user_id = 2

    def setUp(self):
        super().setUp()
        # user 1 先种下预置并自建一个
        self.store['categories'][101] = {
            'id': 101, 'user_id': 1, 'name': '背单词', 'sort_order': 0}
        self.store['next_cat_id'] = 102

    def test_other_users_category_404(self):
        self.assertEqual(self.client.put(
            '/api/focus/categories/101', json={'name': '改名'}).status_code,
            404)
        self.assertEqual(self.client.delete(
            '/api/focus/categories/101').status_code, 404)
        self.assertEqual(self.store['categories'][101]['name'], '背单词')


# ── (b) 开始专注脱钩 ─────────────────────────────────────────────────

class TestFocusStartDecoupled(_EndpointBase):
    def test_start_with_category_only(self):
        self.client.get('/api/focus/categories')
        cats = self.client.get('/api/focus/categories').get_json()['categories']
        cat = [c for c in cats if c['name'] == '网课'][0]
        r = self.client.post('/api/focus/start', json={
            'category_id': cat['id'], 'duration_min': 25})
        self.assertEqual(r.status_code, 200, r.data[:300])
        sess = self.store['sessions'][-1]
        self.assertEqual(sess['category_id'], cat['id'])
        self.assertEqual(sess['category_name'], '网课')
        self.assertIsNone(sess['plan_id'])
        self.assertIsNone(sess['doc_id'])
        body = r.get_json()['session']
        self.assertEqual(body['category_id'], cat['id'])
        self.assertEqual(body['category_name'], '网课')

    def test_start_without_anything(self):
        r = self.client.post('/api/focus/start', json={'duration_min': 15})
        self.assertEqual(r.status_code, 200, r.data[:300])
        sess = self.store['sessions'][-1]
        self.assertIsNone(sess['category_id'])
        self.assertIsNone(sess['category_name'])

    def test_start_with_other_users_category_404(self):
        self.store['categories'][201] = {
            'id': 201, 'user_id': 2, 'name': '别人的', 'sort_order': 0}
        r = self.client.post('/api/focus/start', json={
            'category_id': 201, 'duration_min': 25})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.store['sessions'], [])


# ── (c) 全年总览 ─────────────────────────────────────────────────────

class TestFocusOverview(_EndpointBase):
    def setUp(self):
        super().setUp()
        today = date.today()
        self.today = today
        jan1 = date(today.year, 1, 1)
        # 今日：两类共 55 分钟；放弃的不算
        _session(self.store, str(today), 25, category='背单词')
        _session(self.store, str(today), 30, category='网课')
        _session(self.store, str(today), 10, category='网课',
                 status='interrupted', reason='分心')
        # 连续三天（含今日）→ streak 3；第四天断掉
        _session(self.store, str(today - timedelta(days=1)), 20,
                 category='背单词')
        _session(self.store, str(today - timedelta(days=2)), 20,
                 category='刷题')
        _session(self.store, str(today - timedelta(days=4)), 40,
                 category='看书')
        # 年初一笔（保证全年天数列从 1 月 1 日起）
        if jan1 != today:
            _session(self.store, str(jan1), 15, category=None)
        # 去年一笔：不许进全年口径
        _session(self.store, '%d-12-31' % (today.year - 1), 99,
                 category='背单词')

    def test_today_totals_and_categories(self):
        body = self.client.get('/api/focus/overview').get_json()
        self.assertEqual(body['today']['minutes'], 55)
        self.assertEqual(body['today']['sessions'], 2)
        by_cat = {c['name']: c['minutes']
                  for c in body['today']['by_category']}
        self.assertEqual(by_cat, {'背单词': 25, '网课': 30})

    def test_week_matches_monday_rule(self):
        body = self.client.get('/api/focus/overview').get_json()
        monday = self.today - timedelta(days=self.today.weekday())
        expect = sum(s['actual_min'] for s in self.store['sessions']
                     if s['status'] == 'done'
                     and monday <= date.fromisoformat(s['started_at'][:10])
                     <= self.today)
        self.assertEqual(body['week']['minutes'], expect)
        self.assertEqual(len(body['week']['by_day']),
                         self.today.weekday() + 1)
        self.assertEqual(
            sum(d['minutes'] for d in body['week']['by_day']), expect)

    def test_year_days_zero_filled_and_sum_matches(self):
        body = self.client.get('/api/focus/overview').get_json()
        year = body['year']
        days = year['days']
        self.assertEqual(days[0]['date'], '%d-01-01' % self.today.year)
        self.assertEqual(days[-1]['date'], str(self.today))
        self.assertEqual(len(days),
                         (self.today - date(self.today.year, 1, 1)).days + 1)
        self.assertEqual(sum(d['minutes'] for d in days), year['minutes'])
        by_cat_total = sum(c['minutes'] for c in year['by_category'])
        self.assertEqual(by_cat_total, year['minutes'])
        # 去年的 99 分钟不许混进来
        expect = sum(s['actual_min'] for s in self.store['sessions']
                     if s['status'] == 'done'
                     and s['started_at'][:4] == str(self.today.year))
        self.assertEqual(year['minutes'], expect)
        self.assertEqual(year['active_days'],
                         len({d['date'] for d in days if d['minutes'] > 0}))

    def test_streak_three(self):
        body = self.client.get('/api/focus/overview').get_json()
        self.assertEqual(body['streak'], 3)

    def test_best_hour_slots_sum_to_year(self):
        # setUp 的会话全在 8 点开始（放弃的不算、去年的不算）：
        # 12 个两小时段齐全、分钟之和 == 全年总数，最佳段是 8–10 点。
        body = self.client.get('/api/focus/overview').get_json()
        slots = body['by_hour']
        self.assertEqual([s['start_hour'] for s in slots],
                         list(range(0, 24, 2)))
        self.assertEqual(sum(s['minutes'] for s in slots),
                         body['year']['minutes'])
        self.assertEqual(body['best_hour']['start_hour'], 8)
        self.assertEqual(body['best_hour']['end_hour'], 10)
        self.assertEqual(body['best_hour']['minutes'],
                         body['year']['minutes'])


class TestFocusBestHour(_EndpointBase):
    def test_evening_wins_and_interrupted_ignored(self):
        today = str(date.today())
        _session(self.store, today, 25, hour=8)
        _session(self.store, today, 25, hour=20)
        _session(self.store, today, 30, hour=21)
        # 放弃的晚间会话不许把最佳时段带偏
        _session(self.store, today, 99, hour=14, status='interrupted',
                 reason='分心')
        body = self.client.get('/api/focus/overview').get_json()
        self.assertEqual(body['best_hour'],
                         {'start_hour': 20, 'end_hour': 22,
                          'minutes': 55, 'sessions': 2})

    def test_no_sessions_best_hour_null(self):
        body = self.client.get('/api/focus/overview').get_json()
        self.assertIsNone(body['best_hour'])
        self.assertEqual(len(body['by_hour']), 12)
        self.assertTrue(all(s['minutes'] == 0 for s in body['by_hour']))


# ── (d) 记录列表 ─────────────────────────────────────────────────────

class TestFocusRecords(_EndpointBase):
    def test_records_desc_with_reason_and_category(self):
        _session(self.store, '2026-12-08', 25, category='背单词')
        _session(self.store, '2026-12-09', 12, category='网课',
                 status='interrupted', reason='临时有事')
        _session(self.store, '2026-12-09', 25, category=None,
                 plan_id=10, doc_id=5)
        # 未结束的会话不出现
        open_sess = _session(self.store, '2026-12-10', None)
        open_sess['ended_at'] = None
        open_sess['status'] = None
        body = self.client.get('/api/focus/records').get_json()
        recs = body['records']
        self.assertEqual(len(recs), 3)
        self.assertEqual(recs[0]['category'], '网课')
        self.assertEqual(recs[0]['interrupt_reason'], '临时有事')
        self.assertEqual(recs[0]['status'], 'interrupted')
        self.assertEqual(recs[-1]['category'], '背单词')
        plan_rec = [r for r in recs if r['plan_id'] == 10][0]
        self.assertEqual(plan_rec['plan_title'], '408 计划')
        self.assertEqual(plan_rec['doc_title'], '笔记五')

    def test_records_limit(self):
        for i in range(5):
            _session(self.store, '2026-12-0%d' % (i + 1), 10)
        body = self.client.get('/api/focus/records?limit=2').get_json()
        self.assertEqual(len(body['records']), 2)


if __name__ == '__main__':
    unittest.main()
