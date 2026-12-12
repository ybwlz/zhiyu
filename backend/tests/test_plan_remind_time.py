# -*- coding: utf-8 -*-
"""计划自设提醒时间 remind_time（30 步第 29 条剩余）。

真实路径：建计划带 remind_time → 返回体带回 → 改时间 → 清除回 null
（=沿用截止日默认提醒）；格式不对人话 400；旧行没这列不崩（null）。
假 cursor，不连库。
"""
import os
import re
import sys
import unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auth  # noqa: E402
import routes.plans_routes as pr  # noqa: E402
from flask import Flask  # noqa: E402


class _FakeCursor:
    def __init__(self, store):
        self.store = store
        self.result = []
        self._lastrowid = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    @property
    def lastrowid(self):
        return self._lastrowid

    def execute(self, sql, args=None):
        args = tuple(args or ())
        s = ' '.join(sql.split())
        if 'FROM docs WHERE id=' in s or 'FROM resources WHERE id=' in s:
            d = self.store['docs'].get(args[0])
            self.result = [d] if d else []
        elif 'FROM plan_docs pd' in s:
            self.result = []
        elif s.startswith('DELETE FROM plan_docs'):
            self.result = []
        elif s.startswith('INSERT INTO plans'):
            cols = re.search(r'\(([^)]+)\)', s).group(1)
            cols = [c.strip() for c in cols.split(',')]
            vals = re.search(r'VALUES \(([^)]+)\)', s).group(1)
            vals = [v.strip() for v in vals.split(',')]
            row = {'id': 99, 'doc_title': None, 'docs': [],
                   'created_at': '2026-12-12 10:00:00',
                   'updated_at': '2026-12-12 10:00:00'}
            ai = 0
            for c, v in zip(cols, vals):
                if v == '%s':
                    row[c] = args[ai]
                    ai += 1
                else:
                    row[c] = v.strip("'")
            self.store['plans'][99] = row
            self._lastrowid = 99
            self.result = []
        elif s.startswith('UPDATE plans SET'):
            body = s[len('UPDATE plans SET '):].split(' WHERE ')[0]
            cols = [p.split('=')[0].strip() for p in body.split(',')]
            pid = args[-1]
            for c, v in zip(cols, args[:-1]):
                self.store['plans'][pid][c] = v
            self.result = []
        elif 'FROM plans' in s:
            p = self.store['plans'].get(args[0])
            if p and len(args) > 1 and p['user_id'] != args[1]:
                p = None
            self.result = [dict(p)] if p else []
        else:
            raise AssertionError('未实现的 SQL: %r' % s)

    def executemany(self, sql, seq):
        pass

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return list(self.result)


class _FakeConn:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return _FakeCursor(self.store)

    def commit(self):
        pass

    def close(self):
        pass


def _row(**over):
    row = {'id': 10, 'user_id': 1, 'title': '背单词', 'doc_id': None,
           'doc_title': None, 'folder': None, 'target_type': 'minutes',
           'target_value': 600, 'current_value': 0, 'deadline': None,
           'daily_tomatoes': 0, 'status': 'active',
           'created_at': '2026-12-12 10:00:00',
           'updated_at': '2026-12-12 10:00:00', 'docs': []}
    row.update(over)
    return row


class TestParseRemindTime(unittest.TestCase):
    def test_empty_means_none(self):
        self.assertIsNone(pr._parse_remind_time(None))
        self.assertIsNone(pr._parse_remind_time(''))

    def test_iso_and_space_formats(self):
        self.assertEqual(pr._parse_remind_time('2026-12-20T08:30:00'),
                         datetime(2026, 12, 20, 8, 30))
        self.assertEqual(pr._parse_remind_time('2026-12-20 08:30'),
                         datetime(2026, 12, 20, 8, 30))

    def test_bad_format_false(self):
        for bad in ('明天早上', '2026-13-01T08:00', '08:30', 12345, {}):
            self.assertIs(pr._parse_remind_time(bad), False, bad)


class TestShapeRemindTime(unittest.TestCase):
    def test_datetime_serialized(self):
        plan = pr._shape_plan(_row(remind_time=datetime(2026, 12, 20, 8, 30)))
        self.assertEqual(plan['remind_time'], '2026-12-20T08:30:00')

    def test_old_row_without_column_null(self):
        self.assertIsNone(pr._shape_plan(_row())['remind_time'])


class TestEndpoints(unittest.TestCase):
    def setUp(self):
        self.store = {'docs': {}, 'plans': {10: _row()}}
        app = Flask(__name__)
        app.register_blueprint(pr.bp)
        self.client = app.test_client()
        self.patches = [
            mock.patch.object(auth, 'get_current_user',
                              lambda: {'id': 1, 'banned': False}),
            mock.patch.object(auth, 'get_current_session',
                              lambda: ({'id': 1, 'banned': False}, None)),
            mock.patch.object(pr, 'get_conn', lambda: _FakeConn(self.store)),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_create_with_remind_time_roundtrip(self):
        r = self.client.post('/api/plans', json={
            'title': '新计划', 'target_type': 'minutes', 'target_value': 300,
            'deadline': '2026-12-25', 'remind_time': '2026-12-20T08:30:00'})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['plan']['remind_time'],
                         '2026-12-20T08:30:00')

    def test_create_without_remind_time_null(self):
        r = self.client.post('/api/plans', json={
            'title': '新计划', 'target_type': 'minutes', 'target_value': 300})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertIsNone(r.get_json()['plan']['remind_time'])

    def test_create_bad_remind_time_human_400(self):
        r = self.client.post('/api/plans', json={
            'title': '新计划', 'target_type': 'minutes', 'target_value': 300,
            'remind_time': '明天早上八点'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('提醒时间', r.get_json()['error'])

    def test_update_set_then_clear(self):
        r = self.client.put('/api/plans/10',
                            json={'remind_time': '2026-12-21 07:45'})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['plan']['remind_time'],
                         '2026-12-21T07:45:00')
        r = self.client.put('/api/plans/10', json={'remind_time': None})
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertIsNone(r.get_json()['plan']['remind_time'])
        self.assertIsNone(self.store['plans'][10]['remind_time'])

    def test_update_bad_remind_time_400_unchanged(self):
        self.store['plans'][10]['remind_time'] = datetime(2026, 12, 21, 7, 45)
        r = self.client.put('/api/plans/10', json={'remind_time': '25:99'})
        self.assertEqual(r.status_code, 400)
        self.assertIn('提醒时间', r.get_json()['error'])
        self.assertEqual(self.store['plans'][10]['remind_time'],
                         datetime(2026, 12, 21, 7, 45))


if __name__ == '__main__':
    unittest.main()
