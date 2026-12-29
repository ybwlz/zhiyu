# -*- coding: utf-8 -*-
"""计划删除/恢复（2026-12-30 网页复走：计划增删改缺删、归档误操作无恢复）。

假 cursor，不连库：DELETE 只删自己的并清 plan_docs、解绑 focus_sessions；
别人的 404 不动数据；restore 把 archived/done 拉回 active，别人的 404。
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auth  # noqa: E402
import routes.plans_routes as pr  # noqa: E402
from flask import Flask  # noqa: E402


class _Cur:
    def __init__(self, store):
        self.store = store
        self.result = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, args=None):
        args = args or ()
        s = ' '.join(sql.split())
        if s.startswith('SELECT * FROM plans WHERE id='):
            p = self.store['plans'].get(args[0])
            self.result = [p] if p and p['user_id'] == args[1] else []
        elif s.startswith('DELETE FROM plan_docs'):
            self.store['plan_docs'].pop(args[0], None)
            self.result = []
        elif s.startswith('UPDATE focus_sessions SET plan_id=NULL'):
            self.store['unbound'].append(args[0])
            self.result = []
        elif s.startswith('DELETE FROM plans'):
            self.store['plans'].pop(args[0], None)
            self.result = []
        elif s.startswith("UPDATE plans SET status='active'"):
            self.store['plans'][args[0]]['status'] = 'active'
            self.result = []
        else:
            raise AssertionError('未实现的 SQL: %r' % sql)

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return list(self.result)


class _Conn:
    def __init__(self, store):
        self.store = store

    def cursor(self):
        return _Cur(self.store)

    def commit(self):
        pass

    def close(self):
        pass


def _store():
    return {
        'plans': {
            10: {'id': 10, 'user_id': 1, 'status': 'archived', 'title': '我的'},
            11: {'id': 11, 'user_id': 2, 'status': 'active', 'title': '别人的'},
        },
        'plan_docs': {10: [5, 6], 11: [7]},
        'unbound': [],
    }


class TestDeleteRestore(unittest.TestCase):
    def setUp(self):
        self.store = _store()
        app = Flask(__name__)
        app.register_blueprint(pr.bp)
        self.client = app.test_client()
        self.patches = [
            mock.patch.object(pr, 'get_conn', lambda: _Conn(self.store)),
            mock.patch.object(auth, 'get_current_user',
                              lambda: {'id': 1, 'banned': False}),
            mock.patch.object(auth, 'get_current_session',
                              lambda: ({'id': 1, 'banned': False}, None)),
        ]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_delete_own_clears_docs_and_unbinds_sessions(self):
        r = self.client.delete('/api/plans/10')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(10, self.store['plans'])
        self.assertNotIn(10, self.store['plan_docs'])
        self.assertEqual(self.store['unbound'], [10])

    def test_delete_others_404_and_untouched(self):
        r = self.client.delete('/api/plans/11')
        self.assertEqual(r.status_code, 404)
        self.assertIn(11, self.store['plans'])
        self.assertEqual(self.store['plan_docs'][11], [7])
        self.assertEqual(self.store['unbound'], [])

    def test_restore_own_back_to_active(self):
        r = self.client.post('/api/plans/10/restore')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.store['plans'][10]['status'], 'active')

    def test_restore_others_404(self):
        r = self.client.post('/api/plans/11/restore')
        self.assertEqual(r.status_code, 404)


if __name__ == '__main__':
    unittest.main()
