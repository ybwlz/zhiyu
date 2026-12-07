# -*- coding: utf-8 -*-
"""resources 切读（对账 30 步第 23 步段 2）：详情按 id、列表、ai/tasks 版本读。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_resources_cutover.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。

覆盖的切读点（每条先断言“两种模式返回一致”，再断言“只改 resources 就只影响
resources 模式”——后者证明读确实走了 resources，而不是两种模式恰好都读 docs）：
- GET /api/docs/<id>（shared.fetch_doc_visible 按 id 分支）
- GET /api/docs 列表（docs_routes.list_docs 非搜索路径）
- POST /api/ai/tasks 建任务取 version、GET /api/ai/tasks/<id> 的 stale 判定
未切的路径（按 key/slug 查详情、全文搜索、正文 content）不在本文件断言，
见 resource_sync.py 头注释的再裁决与 ~/workspace/tmp/resources-cutover-resume.md。
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
import resource_read  # noqa: E402
from db import get_conn  # noqa: E402
from resource_sync import sync_doc  # noqa: E402
from routes import docs_routes, ai_task_routes  # noqa: E402


def _q(sql, params=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()
    finally:
        conn.close()


def _exec(sql, params=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()
    finally:
        conn.close()


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '切读甲')", ('cutover-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '切读乙')", ('cutover-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            docs = {}
            for key, fmt, vis, title in (
                    ('pub', 'md', 'public', '切读公开笔记'),
                    ('priv', 'md', 'private', '切读私密笔记'),
                    ('pdf', 'pdf', 'public', '切读PDF笔记')):
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, format, "
                    "user_id, visibility) VALUES ('笔记', %s, %s, %s, %s, %s, %s, %s)",
                    (title, 'cutover-' + key + '-' + suffix,
                     'co' + suffix + key, '# 标题\n正文内容。', fmt, uid_a, vis))
                docs[key] = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, format, "
                "user_id, visibility) VALUES ('笔记', %s, %s, %s, %s, %s, %s, %s)",
                ('切读他人公开', 'cutover-other-' + suffix, 'co' + suffix + 'ot',
                 '# 他人\n正文。', 'md', uid_b, 'public'))
            docs['other'] = cur.lastrowid
            for did in docs.values():
                assert sync_doc(cur, did), '双写失败 doc=%s' % did
        conn.commit()
    finally:
        conn.close()
    return {'uid_a': uid_a, 'uid_b': uid_b, 'tok_a': tok_a, 'tok_b': tok_b,
            'docs': docs, 'suffix': suffix}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = list(seed['docs'].values())
            ph = ','.join(['%s'] * len(ids))
            cur.execute(f"DELETE FROM ai_tasks WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            cur.execute(f"DELETE FROM resources WHERE id IN ({ph})", ids)
            cur.execute(f"DELETE FROM docs WHERE id IN ({ph})", ids)
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
        conn.commit()
    finally:
        conn.close()


class TestResourcesCutover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        app = Flask(__name__)
        app.register_blueprint(docs_routes.bp)
        app.register_blueprint(ai_task_routes.bp)
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def setUp(self):
        self._saved_flag = resource_read.USE_RESOURCES
        # 每测前把 resources 行恢复成与 docs 一致（只改本批种子行）
        for did in self.seed['docs'].values():
            _exec("UPDATE resources r JOIN docs d ON d.id=r.id SET "
                  "r.title=d.title, r.version=d.version, r.deleted_at=NULL "
                  "WHERE r.id=%s", (did,))

    def tearDown(self):
        resource_read.USE_RESOURCES = self._saved_flag

    # ── helpers ──
    def _get_doc(self, doc_id, tok=None):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        return self.client.get(f'/api/docs/{doc_id}', headers=headers)

    def _list(self, qs, tok=None):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        return self.client.get('/api/docs?' + qs, headers=headers)

    def _both_modes(self, fn):
        """fn() 在两种模式各跑一次，返回 (docs模式结果, resources模式结果)。"""
        resource_read.USE_RESOURCES = False
        a = fn()
        resource_read.USE_RESOURCES = True
        b = fn()
        return a, b

    # ── 详情按 id ──
    def test_detail_same_both_modes(self):
        for key, tok in (('pub', self.seed['tok_a']), ('priv', self.seed['tok_a']),
                         ('pub', None), ('other', None)):
            did = self.seed['docs'][key]
            a, b = self._both_modes(lambda: self._get_doc(did, tok))
            self.assertEqual(a.status_code, 200, (key, a.data))
            self.assertEqual(b.status_code, 200, (key, b.data))
            self.assertEqual(a.get_json(), b.get_json(), key)

    def test_detail_private_forbidden_both_modes(self):
        did = self.seed['docs']['priv']
        a, b = self._both_modes(lambda: self._get_doc(did, self.seed['tok_b']))
        self.assertEqual(a.status_code, 403)
        self.assertEqual(b.status_code, 403)

    def test_detail_reads_version_from_resources(self):
        did = self.seed['docs']['pub']
        _exec("UPDATE resources SET version=99 WHERE id=%s", (did,))
        a, b = self._both_modes(lambda: self._get_doc(did, self.seed['tok_a']))
        self.assertEqual(a.get_json()['version'], 1)   # docs 模式：docs.version
        self.assertEqual(b.get_json()['version'], 99)  # resources 模式：resources.version

    def test_detail_reads_title_from_resources(self):
        did = self.seed['docs']['pub']
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (did,))
        a, b = self._both_modes(lambda: self._get_doc(did, self.seed['tok_a']))
        self.assertEqual(a.get_json()['title'], '切读公开笔记')
        self.assertEqual(b.get_json()['title'], '只改resources的标题')

    def test_detail_soft_deleted_resources_404(self):
        did = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (did,))
        a, b = self._both_modes(lambda: self._get_doc(did, self.seed['tok_a']))
        self.assertEqual(a.status_code, 200)  # docs 模式：docs 行还在
        self.assertEqual(b.status_code, 404)  # resources 模式：软删即不存在

    def test_detail_content_still_from_docs(self):
        # content 列 resources 没有：两种模式都应返回 docs 的正文
        did = self.seed['docs']['pub']
        a, b = self._both_modes(lambda: self._get_doc(did, self.seed['tok_a']))
        self.assertIn('正文内容', a.get_json()['content'])
        self.assertIn('正文内容', b.get_json()['content'])

    # ── 列表 ──
    def test_list_same_both_modes(self):
        for qs, tok in (('scope=mine', self.seed['tok_a']),
                        ('scope=public', None),
                        ('scope=mixed', self.seed['tok_a'])):
            a, b = self._both_modes(lambda: self._list(qs, tok))
            self.assertEqual(a.status_code, 200, (qs, a.data))
            self.assertEqual(b.status_code, 200, (qs, b.data))
            ja, jb = a.get_json(), b.get_json()
            self.assertEqual([r['id'] for r in ja], [r['id'] for r in jb], qs)
            self.assertEqual(ja, jb, qs)

    def test_list_reads_title_from_resources(self):
        did = self.seed['docs']['pub']
        _exec("UPDATE resources SET title='列表只改resources' WHERE id=%s", (did,))
        a, b = self._both_modes(lambda: self._list('scope=public', None))
        ta = [r for r in a.get_json() if r['id'] == did][0]['title']
        tb = [r for r in b.get_json() if r['id'] == did][0]['title']
        self.assertEqual(ta, '切读公开笔记')
        self.assertEqual(tb, '列表只改resources')

    def test_list_soft_deleted_resources_hidden(self):
        did = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (did,))
        a, b = self._both_modes(lambda: self._list('scope=public', None))
        self.assertIn(did, [r['id'] for r in a.get_json()])
        self.assertNotIn(did, [r['id'] for r in b.get_json()])

    # ── ai/tasks 版本读 ──
    def _create_task(self, doc_id, tok):
        return self.client.post(
            '/api/ai/tasks',
            data=json.dumps({'kind': 'quiz', 'resource_id': doc_id}),
            content_type='application/json',
            headers={'Authorization': 'Bearer ' + tok})

    def test_ai_task_create_version_from_resources(self):
        did = self.seed['docs']['pub']
        _exec("UPDATE resources SET version=7 WHERE id=%s", (did,))
        resource_read.USE_RESOURCES = False
        r = self._create_task(did, self.seed['tok_a'])
        self.assertEqual(r.status_code, 200, r.data)
        tid_a = int(r.get_json()['data']['task_id'][2:])
        resource_read.USE_RESOURCES = True
        r = self._create_task(did, self.seed['tok_a'])
        self.assertEqual(r.status_code, 200, r.data)
        tid_b = int(r.get_json()['data']['task_id'][2:])
        va = json.loads(_q("SELECT input_ref FROM ai_tasks WHERE id=%s",
                           (tid_a,))['input_ref'])['version']
        vb = json.loads(_q("SELECT input_ref FROM ai_tasks WHERE id=%s",
                           (tid_b,))['input_ref'])['version']
        self.assertEqual(va, 1)   # docs 模式：docs.version
        self.assertEqual(vb, 7)   # resources 模式：resources.version

    def test_ai_task_stale_from_resources(self):
        did = self.seed['docs']['pub']
        resource_read.USE_RESOURCES = False
        r = self._create_task(did, self.seed['tok_a'])
        self.assertEqual(r.status_code, 200, r.data)
        tid = r.get_json()['data']['task_id']
        # 只改 resources.version：docs 模式不 stale，resources 模式 stale
        _exec("UPDATE resources SET version=5 WHERE id=%s", (did,))
        resource_read.USE_RESOURCES = False
        a = self.client.get(f'/api/ai/tasks/{tid}',
                            headers={'Authorization': 'Bearer ' + self.seed['tok_a']})
        resource_read.USE_RESOURCES = True
        b = self.client.get(f'/api/ai/tasks/{tid}',
                            headers={'Authorization': 'Bearer ' + self.seed['tok_a']})
        self.assertFalse(a.get_json()['data']['stale'])
        self.assertTrue(b.get_json()['data']['stale'])


if __name__ == '__main__':
    unittest.main()
