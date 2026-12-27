# -*- coding: utf-8 -*-
"""计划关联多篇笔记（build 52，plan_docs 关联表）。

只测纯逻辑 + 假 cursor，不连数据库、不起服务：
    cd backend && venv/bin/python -m pytest tests/test_plan_docs.py -v
    cd backend && venv/bin/python tests/test_plan_docs.py

覆盖：
(a) _shape_plan 挂 docs 后的返回体形状（docs / doc_id / doc_title 一致）；
(b) doc_ids 校验 / 去重 / 上限 50；
(c) _replace_plan_docs / _load_plan_docs / _attach_plan_docs（假 cursor）；
(d) GET/PUT /api/plans/<id>/docs 两个新端点（Flask test client + 假 conn，
    auth.get_current_user 打补丁绕过登录）。

背景：plans 表只有一个 doc_id，一个计划只能挂一篇笔记；yao 要求一个计划
能挂多篇（408 计划要挂 12 篇）。plan_docs 是关联表，plans.doc_id 保留，
恒等于关联的第一篇（主笔记），老客户端与 focus/read 进度逻辑继续走它。
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import auth  # noqa: E402
import routes.plans_routes as pr  # noqa: E402
from flask import Flask  # noqa: E402


# ── 假 cursor / 假 conn ──────────────────────────────────────────────

class _FakeCursor:
    """plans_routes 需要的最小 cursor 替身。

    三张内存小表：docs {id: row}、plans {id: row}、plan_docs {plan_id: [doc_id]}。
    只实现本测试用到的 SQL（按关键片段分发）；遇到没实现过的 SQL 直接报错，
    防止代码悄悄多查了库而测试没发现。
    注意：_load_plan_docs 在真库里按 (created_at, doc_id) 排序，同秒插入时
    created_at 全一样，实际就是 doc_id 顺序——这里直接按 doc_id 排，保持一致。
    """

    def __init__(self, store):
        self.store = store
        self.result = []
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, args=None):
        args = args or ()
        self.executed.append((sql, tuple(args)))
        if 'FROM docs WHERE id=' in sql:
            # _visible_doc
            d = self.store['docs'].get(args[0])
            self.result = [d] if d else []
        elif 'FROM plans WHERE id=' in sql:
            # _own_plan
            p = self.store['plans'].get(args[0])
            self.result = [p] if p and p['user_id'] == args[1] else []
        elif 'FROM plan_docs pd' in sql:
            # _load_plan_docs：args 是 plan_id 元组
            rows = []
            for pid in sorted(args):
                for did in sorted(self.store['plan_docs'].get(pid, [])):
                    d = self.store['docs'].get(did)
                    rows.append({'plan_id': pid, 'id': did,
                                 'title': d['title'] if d else None,
                                 'owner_id': d['user_id'] if d else None,
                                 'visibility': d['visibility'] if d else None,
                                 'gone': 0 if d else 1})
            self.result = rows
        elif sql.startswith('DELETE FROM plan_docs'):
            self.store['plan_docs'][args[0]] = []
            self.result = []
        elif sql.startswith('UPDATE plans SET doc_id='):
            self.store['plans'][args[1]]['doc_id'] = args[0]
            self.result = []
        else:
            raise AssertionError('未实现的 SQL: %r' % sql)

    def executemany(self, sql, seq):
        self.executed.append((sql, list(seq)))
        if sql.startswith('INSERT INTO plan_docs'):
            for plan_id, doc_id in seq:
                self.store['plan_docs'].setdefault(plan_id, []).append(doc_id)
        else:
            raise AssertionError('未实现的 SQL: %r' % sql)

    def fetchone(self):
        return self.result[0] if self.result else None

    def fetchall(self):
        return list(self.result)

    @property
    def lastrowid(self):
        return 0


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
    """user 1 的计划 10（主笔记 5，关联 [5, 6]）；计划 11 是 user 2 的。"""
    return {
        'docs': {
            5: {'id': 5, 'user_id': 1, 'visibility': 'private', 'title': '笔记五'},
            6: {'id': 6, 'user_id': 1, 'visibility': 'private', 'title': '笔记六'},
            7: {'id': 7, 'user_id': 2, 'visibility': 'public', 'title': '公开七'},
            8: {'id': 8, 'user_id': 2, 'visibility': 'private', 'title': '他人私密'},
        },
        'plans': {
            10: {'id': 10, 'user_id': 1, 'doc_id': 5, 'title': '408 计划'},
            11: {'id': 11, 'user_id': 2, 'doc_id': 7, 'title': '别人的计划'},
        },
        'plan_docs': {10: [5, 6], 11: [7]},
    }


def _plan_row(**over):
    row = {
        'id': 10, 'title': '408 计划', 'doc_id': 5, 'doc_title': None,
        'folder': '408', 'target_type': 'read', 'target_value': 100,
        'current_value': 25, 'deadline': None, 'daily_tomatoes': 0,
        'status': 'active', 'created_at': '2026-12-02 10:00:00',
        'updated_at': '2026-12-02 10:00:00',
    }
    row.update(over)
    return row


# ── (b) doc_ids 解析：去重 / 丢非法值 / 上限 ─────────────────────────

class TestParseDocIds(unittest.TestCase):
    def test_none_means_not_provided(self):
        ids, err = pr._parse_doc_ids(None)
        self.assertIsNone(ids)
        self.assertIsNone(err)

    def test_non_list_rejected(self):
        for bad in (5, '5', {'a': 1}, True):
            ids, err = pr._parse_doc_ids(bad)
            self.assertIsNone(ids)
            self.assertIsNotNone(err, bad)

    def test_dedup_and_drop_invalid(self):
        ids, err = pr._parse_doc_ids(['3', 2, 3, 0, -1, 'x', None, 2])
        self.assertIsNone(err)
        self.assertEqual(ids, [3, 2])  # 去重保序；0/负数/非数字丢弃

    def test_empty_list_ok(self):
        ids, err = pr._parse_doc_ids([])
        self.assertIsNone(err)
        self.assertEqual(ids, [])

    def test_cap_50_ok_51_rejected(self):
        ids, err = pr._parse_doc_ids(list(range(1, 51)))
        self.assertIsNone(err)
        self.assertEqual(len(ids), 50)
        ids, err = pr._parse_doc_ids(list(range(1, 52)))
        self.assertIsNone(ids)
        self.assertIn('50', err)


# ── (b) doc_ids 可见性校验 ───────────────────────────────────────────

class TestCheckDocIdsVisible(unittest.TestCase):
    def setUp(self):
        self.cur = _FakeCursor(_make_store())

    def test_all_visible_passes(self):
        # 自己的私密 + 别人的公开都可以关联
        self.assertIsNone(pr._check_doc_ids_visible(self.cur, [5, 6, 7], 1))

    def test_first_bad_id_returned(self):
        self.assertEqual(pr._check_doc_ids_visible(self.cur, [5, 8, 6], 1), 8)
        self.assertEqual(pr._check_doc_ids_visible(self.cur, [999, 5], 1), 999)

    def test_empty_passes(self):
        self.assertIsNone(pr._check_doc_ids_visible(self.cur, [], 1))


# ── (c) 关联写 / 读 / 挂载 ───────────────────────────────────────────

class TestPlanDocsStore(unittest.TestCase):
    def setUp(self):
        self.store = _make_store()
        self.cur = _FakeCursor(self.store)

    def test_replace_then_load(self):
        pr._replace_plan_docs(self.cur, 10, [6, 5, 7])
        grouped = pr._load_plan_docs(self.cur, [10])
        # 读回按 (created_at, doc_id) 排：同秒 → doc_id 顺序
        self.assertEqual([d['id'] for d in grouped[10]], [5, 6, 7])

    def test_replace_empty_clears(self):
        pr._replace_plan_docs(self.cur, 10, [])
        self.assertEqual(pr._load_plan_docs(self.cur, [10]).get(10, []), [])
        self.assertEqual(self.store['plan_docs'][10], [])

    def test_load_groups_by_plan(self):
        grouped = pr._load_plan_docs(self.cur, [10, 11])
        self.assertEqual([d['id'] for d in grouped[10]], [5, 6])
        self.assertEqual([d['id'] for d in grouped[11]], [7])
        self.assertEqual(pr._load_plan_docs(self.cur, []), {})

    def test_attach_moves_main_first(self):
        rows = [_plan_row(id=10, doc_id=6)]
        pr._attach_plan_docs(self.cur, rows)
        # 主笔记是 6，虽然后读到，也要排到 docs[0]
        self.assertEqual([d['id'] for d in rows[0]['docs']], [6, 5])

    def test_main_first_noop(self):
        docs = [{'id': 5, 'title': '五'}, {'id': 6, 'title': '六'}]
        self.assertEqual(pr._main_first(docs, 5), docs)
        self.assertEqual(pr._main_first(docs, 999), docs)
        self.assertEqual(pr._main_first([], 5), [])


# ── (a) _shape_plan 返回体形状 ───────────────────────────────────────

class TestShapePlan(unittest.TestCase):
    def test_docs_attached(self):
        row = _plan_row(docs=[{'id': 5, 'title': '笔记五'},
                              {'id': 6, 'title': '笔记六'}])
        plan = pr._shape_plan(row)
        self.assertEqual(plan['docs'], [{'id': 5, 'title': '笔记五', 'available': True},
                                        {'id': 6, 'title': '笔记六', 'available': True}])
        self.assertEqual(plan['doc_id'], 5)        # 主笔记不变
        self.assertEqual(plan['doc_title'], '笔记五')  # create 路径没 JOIN 时由 docs 补
        self.assertEqual(plan['progress'], 0.25)

    def test_join_title_wins_when_present(self):
        # 列表/详情路径：LEFT JOIN 已给出 doc_title，与 docs[0] 一致
        row = _plan_row(doc_title='笔记五',
                        docs=[{'id': 5, 'title': '笔记五'}])
        self.assertEqual(pr._shape_plan(row)['doc_title'], '笔记五')

    def test_no_docs_key_backward_compat(self):
        # 没挂 docs 的旧调用路径：docs 为空数组，其余字段照常
        plan = pr._shape_plan(_plan_row())
        self.assertEqual(plan['docs'], [])
        self.assertEqual(plan['doc_id'], 5)
        self.assertIsNone(plan['doc_title'])

    def test_no_docs_at_all(self):
        plan = pr._shape_plan(_plan_row(doc_id=None, docs=[]))
        self.assertEqual(plan['docs'], [])
        self.assertIsNone(plan['doc_id'])
        self.assertIsNone(plan['doc_title'])


# ── (d) GET/PUT /api/plans/<id>/docs 端点 ───────────────────────────

class TestPlanDocsEndpoints(unittest.TestCase):
    def setUp(self):
        self.store = _make_store()
        app = Flask(__name__)
        app.register_blueprint(pr.bp)
        self.client = app.test_client()
        self._patch_user = mock.patch.object(
            auth, 'get_current_user', lambda: {'id': 1, 'banned': False})
        self._patch_session = mock.patch.object(
            auth, 'get_current_session',
            lambda: ({'id': 1, 'banned': False}, None))
        self._patch_conn = mock.patch.object(
            pr, 'get_conn', lambda: _FakeConn(self.store))
        self._patch_user.start()
        self._patch_session.start()
        self._patch_conn.start()

    def tearDown(self):
        self._patch_user.stop()
        self._patch_session.stop()
        self._patch_conn.stop()

    def test_get_docs(self):
        r = self.client.get('/api/plans/10/docs')
        self.assertEqual(r.status_code, 200, r.data[:300])
        self.assertEqual(r.get_json()['docs'],
                         [{'id': 5, 'title': '笔记五', 'available': True}, {'id': 6, 'title': '笔记六', 'available': True}])

    def test_get_other_user_plan_404(self):
        self.assertEqual(self.client.get('/api/plans/11/docs').status_code, 404)
        self.assertEqual(self.client.get('/api/plans/999/docs').status_code, 404)

    def test_put_docs_replace_dedup_main_first(self):
        r = self.client.put('/api/plans/10/docs', json={'doc_ids': [6, 5, 6]})
        self.assertEqual(r.status_code, 200, r.data[:300])
        # 去重后 [6, 5]；第一篇 6 是主笔记，排首位、同步进 plans.doc_id
        self.assertEqual(r.get_json()['docs'],
                         [{'id': 6, 'title': '笔记六', 'available': True}, {'id': 5, 'title': '笔记五', 'available': True}])
        self.assertEqual(self.store['plan_docs'][10], [6, 5])
        self.assertEqual(self.store['plans'][10]['doc_id'], 6)

    def test_put_docs_empty_clears(self):
        r = self.client.put('/api/plans/10/docs', json={'doc_ids': []})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['docs'], [])
        self.assertEqual(self.store['plan_docs'][10], [])
        self.assertIsNone(self.store['plans'][10]['doc_id'])

    def test_put_docs_invisible_404_and_unchanged(self):
        r = self.client.put('/api/plans/10/docs', json={'doc_ids': [5, 8]})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.store['plan_docs'][10], [5, 6])  # 没动
        self.assertEqual(self.store['plans'][10]['doc_id'], 5)

    def test_put_docs_over_cap_400(self):
        r = self.client.put('/api/plans/10/docs',
                            json={'doc_ids': list(range(1, 52))})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.store['plan_docs'][10], [5, 6])

    def test_put_docs_missing_400(self):
        r = self.client.put('/api/plans/10/docs', json={})
        self.assertEqual(r.status_code, 400)

    def test_put_other_user_plan_404(self):
        r = self.client.put('/api/plans/11/docs', json={'doc_ids': [5]})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.store['plan_docs'][11], [7])


if __name__ == '__main__':
    unittest.main()
