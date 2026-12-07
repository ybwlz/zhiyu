# -*- coding: utf-8 -*-
"""resources 切读（对账 30 步第 23 步段 2）：详情按 id、列表、ai/tasks 版本读，
第二片：纯元数据单行探针 + 计数（见 ~/workspace/tmp/resources-cutover-resume.md）。

跑法（在 backend 目录下）：
    ~/workspace/zhiyu-work/zhiyu/backend/venv/bin/python -m pytest tests/test_resources_cutover.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。

覆盖的切读点（每条先断言“两种模式返回一致”，再断言“只改 resources 就只影响
resources 模式”——后者证明读确实走了 resources，而不是两种模式恰好都读 docs）：
- 第一片：GET /api/docs/<id>（shared.fetch_doc_visible 按 id 分支）、
  GET /api/docs 列表（docs_routes.list_docs 非搜索路径）、
  POST /api/ai/tasks 建任务取 version、GET /api/ai/tasks/<id> 的 stale 判定
- 第二片（单行探针）：收藏幂等 origin、更新归属+version、草稿归属、ink 两路取笔记、
  计划关联可见性、阅读进度/书单存在性、商城置顶、复习加入、标签归属、移文件夹、
  AI save_draft/write_note 归属、挂起确认标题
- 第二片（计数/IN）：AI 移笔记解析、移文件夹工具、笔记库统计、用户主页计数、
  author_levels、文件夹计数与删文件夹守卫、成就 writer/liked、周对比新增、
  推荐用户 EXISTS、MCP 文件夹计数、管理后台统计（孤儿差值感知断言）
未切的路径（按 key/slug 查详情、全文搜索、正文 content、商城字段、hide_annotations、
type 分类）不在本文件断言，见 resource_sync.py 头注释的再裁决与
~/workspace/tmp/resources-cutover-resume.md。
"""
import json
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
import resource_read  # noqa: E402
from db import get_conn  # noqa: E402
from resource_sync import sync_doc  # noqa: E402
import achievements  # noqa: E402
import mcp_server  # noqa: E402
from utils import author_levels  # noqa: E402
from routes import docs_routes, ai_task_routes  # noqa: E402
from routes import ink_routes, ink_api_routes  # noqa: E402
from routes import plans_routes, misc_routes  # noqa: E402
from routes import review_routes, tags_routes  # noqa: E402
from routes import folders_routes, users_routes  # noqa: E402
from routes import social_routes, admin_routes  # noqa: E402
from routes import ai_routes  # noqa: E402
from routes.ai_routes import run_ai_tool, _resolve_move_note_ids  # noqa: E402
from routes.ai_routes import _pending_tool_summary  # noqa: E402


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
            # 第三用户：公开笔记一枚（推荐用户测试用）
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '切读丙')", ('cutover-c-' + suffix,))
            uid_c = cur.lastrowid
            tok_c = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok_c, uid_c))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, format, "
                "user_id, visibility) VALUES ('笔记', %s, %s, %s, %s, 'md', %s, 'public')",
                ('切读丙公开', 'cutover-c-' + suffix, 'co' + suffix + 'c3',
                 '# 丙\n正文。', uid_c))
            doc_c = cur.lastrowid
            assert sync_doc(cur, doc_c), '双写失败 doc_c=%s' % doc_c
            # 管理员（管理后台统计测试用）
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, role) "
                "VALUES (%s, 'x', '切读管', 'admin')", ('cutover-adm-' + suffix,))
            uid_admin = cur.lastrowid
            tok_admin = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok_admin, uid_admin))
            # 文件夹两枚（列表计数 / 删文件夹守卫各一枚）
            cur.execute(
                "INSERT INTO folders (user_id, name) VALUES (%s, '切读主夹')",
                (uid_a,))
            folder_main = cur.lastrowid
            cur.execute(
                "INSERT INTO folders (user_id, name) VALUES (%s, '切读守卫夹')",
                (uid_a,))
            folder_guard = cur.lastrowid
            # 计划一枚（计划关联可见性测试用）
            cur.execute(
                "INSERT INTO plans (user_id, title, target_type, target_value, status) "
                "VALUES (%s, '切读计划', 'notes', 10, 'active')", (uid_a,))
            plan_id = cur.lastrowid
            # 乙点赞甲的公开笔记（主页被赞数 / 成就 liked 指标）
            cur.execute(
                "INSERT INTO note_likes (user_id, doc_id) VALUES (%s, %s)",
                (uid_b, docs['pub']))
            # 甲积分 1000（商城置顶商品 200 一枚）
            cur.execute("UPDATE users SET points=1000 WHERE id=%s", (uid_a,))
        conn.commit()
    finally:
        conn.close()
    return {'uid_a': uid_a, 'uid_b': uid_b, 'uid_c': uid_c,
            'uid_admin': uid_admin,
            'tok_a': tok_a, 'tok_b': tok_b, 'tok_c': tok_c,
            'tok_admin': tok_admin,
            'docs': docs, 'doc_c': doc_c,
            'folder_main': folder_main, 'folder_guard': folder_guard,
            'plan_id': plan_id, 'suffix': suffix}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = list(seed['docs'].values())
            uids = (seed['uid_a'], seed['uid_b'], seed['uid_c'], seed['uid_admin'])
            uid_ph = ','.join(['%s'] * len(uids))
            ph = ','.join(['%s'] * len(ids))
            cur.execute(f"DELETE FROM ai_tasks WHERE user_id IN (%s, %s)",
                        (seed['uid_a'], seed['uid_b']))
            cur.execute("DELETE FROM doc_drafts WHERE doc_id IN ("
                        f"{ph}) OR doc_id IN (SELECT id FROM docs WHERE user_id IN ({uid_ph}) AND id NOT IN ({ph}))",
                        ids + list(uids) + ids)
            cur.execute("DELETE FROM doc_versions WHERE doc_id IN (" + ph + ")", ids)
            cur.execute("DELETE FROM review_schedule WHERE user_id IN (" + uid_ph + ")", list(uids))
            cur.execute("DELETE FROM reading_progress WHERE user_id IN (" + uid_ph + ")", list(uids))
            cur.execute("DELETE FROM reading_list WHERE user_id IN (" + uid_ph + ")", list(uids))
            cur.execute("DELETE FROM note_tags WHERE note_id IN (" + ph + ")", ids)
            cur.execute("DELETE FROM tags WHERE user_id IN (" + uid_ph + ")", list(uids))
            cur.execute("DELETE FROM plan_docs WHERE plan_id=%s", (seed['plan_id'],))
            cur.execute("DELETE FROM plans WHERE id=%s", (seed['plan_id'],))
            cur.execute("DELETE FROM note_likes WHERE user_id IN (" + uid_ph + ")", list(uids))
            cur.execute("DELETE FROM ink_strokes WHERE resource_id IN (" + ph + ")", ids)
            cur.execute("DELETE FROM point_logs WHERE user_id IN (" + uid_ph + ")", list(uids))
            # 收藏测试产生的副本（乙收藏甲的公开笔记）：先清副本再清种子
            cur.execute("DELETE FROM resources WHERE id IN (SELECT id FROM docs "
                        "WHERE user_id IN (" + uid_ph + ") AND id NOT IN (" + ph + ") "
                        "AND id<>%s)",
                        list(uids) + ids + [seed['doc_c']])
            cur.execute("DELETE FROM docs WHERE user_id IN (" + uid_ph + ") "
                        "AND id NOT IN (" + ph + ") AND id<>%s",
                        list(uids) + ids + [seed['doc_c']])
            cur.execute(f"DELETE FROM resources WHERE id IN ({ph}) OR id=%s",
                        ids + [seed['doc_c']])
            cur.execute(f"DELETE FROM docs WHERE id IN ({ph}) OR id=%s",
                        ids + [seed['doc_c']])
            cur.execute("DELETE FROM folders WHERE user_id IN (" + uid_ph + ")", list(uids))
            cur.execute("DELETE FROM tokens WHERE user_id IN (" + uid_ph + ")", list(uids))
            cur.execute("DELETE FROM users WHERE id IN (" + uid_ph + ")", list(uids))
        conn.commit()
    finally:
        conn.close()


class TestResourcesCutover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        app = Flask(__name__)
        for bp in (docs_routes.bp, ai_task_routes.bp, ink_routes.bp,
                   ink_api_routes.bp, plans_routes.bp, misc_routes.bp,
                   review_routes.bp, tags_routes.bp, folders_routes.bp,
                   users_routes.bp, social_routes.bp, admin_routes.bp,
                   ai_routes.bp):
            app.register_blueprint(bp)
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def setUp(self):
        self._saved_flag = resource_read.USE_RESOURCES
        # docs 侧写测试留下的改动先复位（标题/正文/版本/文件夹/置顶/slug）。
        # 注意：docs.updated_at 有 ON UPDATE，每次 UPDATE 都会顶上去，
        # 所以复位必须在 resources 恢复之前做，恢复时把 updated_at 也抄过去。
        _exec("UPDATE docs SET title='切读公开笔记', content='# 标题\\n正文内容。', "
              "version=1, folder_id=NULL, pinned_until=NULL, slug=%s WHERE id=%s",
              ('cutover-pub-' + self.seed['suffix'], self.seed['docs']['pub']))
        _exec("UPDATE docs SET title='切读私密笔记', content='# 标题\\n正文内容。', "
              "version=1, folder_id=NULL, slug=%s WHERE id=%s",
              ('cutover-priv-' + self.seed['suffix'], self.seed['docs']['priv']))
        # 再把 resources 行恢复成与 docs 一致（只改本批种子行）
        all_ids = list(self.seed['docs'].values()) + [self.seed['doc_c']]
        for did in all_ids:
            _exec("UPDATE resources r JOIN docs d ON d.id=r.id SET "
                  "r.title=d.title, r.version=d.version, r.folder_id=d.folder_id, "
                  "r.visibility=d.visibility, r.user_id=d.user_id, "
                  "r.origin_resource_id=d.origin_id, r.deleted_at=NULL, "
                  "r.updated_at=d.updated_at, r.created_at=d.created_at "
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


    # ── 第二片 B1：单行探针 ──
    def _post(self, path, tok, payload):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        return self.client.post(path, data=json.dumps(payload),
                                content_type='application/json', headers=headers)

    def _put(self, path, tok, payload):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        return self.client.put(path, data=json.dumps(payload),
                               content_type='application/json', headers=headers)

    def _user_a(self):
        return {'id': self.seed['uid_a']}

    def test_collect_origin_from_resources(self):
        # 乙收藏甲的公开笔记：第一次建副本，第二次幂等
        pub = self.seed['docs']['pub']
        r1 = self._post(f'/api/docs/{pub}/collect', self.seed['tok_b'], {})
        self.assertEqual(r1.status_code, 200, r1.data)
        copy_id = r1.get_json()['id']
        self.assertTrue(r1.get_json()['copied'])
        try:
            a, b = self._both_modes(
                lambda: self._post(f'/api/docs/{pub}/collect', self.seed['tok_b'], {}))
            self.assertEqual(a.get_json(), {'id': copy_id, 'copied': False,
                                            'title': '切读公开笔记'})
            self.assertEqual(b.get_json(), a.get_json())
            # 只改 resources：副本的 origin 抹掉 → resources 模式认不出已有副本
            _exec("UPDATE resources SET origin_resource_id=NULL WHERE id=%s", (copy_id,))
            resource_read.USE_RESOURCES = False
            a = self._post(f'/api/docs/{pub}/collect', self.seed['tok_b'], {})
            resource_read.USE_RESOURCES = True
            b = self._post(f'/api/docs/{pub}/collect', self.seed['tok_b'], {})
            self.assertFalse(a.get_json()['copied'])
            self.assertTrue(b.get_json()['copied'])
            self.assertNotEqual(b.get_json()['id'], copy_id)
            new_id = b.get_json()['id']
            _exec("DELETE FROM reading_list WHERE user_id=%s AND doc_id=%s",
                  (self.seed['uid_b'], new_id))
            _exec("DELETE FROM resources WHERE id=%s", (new_id,))
            _exec("DELETE FROM docs WHERE id=%s", (new_id,))
        finally:
            _exec("DELETE FROM reading_list WHERE user_id=%s AND doc_id=%s",
                  (self.seed['uid_b'], copy_id))
            _exec("DELETE FROM resources WHERE id=%s", (copy_id,))
            _exec("DELETE FROM docs WHERE id=%s", (copy_id,))

    def test_update_version_from_resources(self):
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET version=99 WHERE id=%s", (pub,))
        payload = {'type': '笔记', 'title': '切读公开笔记改',
                   'content': '# 改\n改后正文。', 'version': 1}
        try:
            resource_read.USE_RESOURCES = True
            b = self._put(f'/api/docs/{pub}', self.seed['tok_a'], payload)
            resource_read.USE_RESOURCES = False
            a = self._put(f'/api/docs/{pub}', self.seed['tok_a'], payload)
            self.assertEqual(b.status_code, 409, b.data)
            self.assertEqual(b.get_json()['version'], 99)
            self.assertEqual(a.status_code, 200, a.data)
        finally:
            _exec("DELETE FROM doc_versions WHERE doc_id=%s", (pub,))

    def test_draft_owner_from_resources(self):
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/docs/{pub}/draft',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.status_code, 200)
        self.assertEqual(b.status_code, 200)
        _exec("UPDATE resources SET user_id=%s WHERE id=%s",
              (self.seed['uid_b'], pub))
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/docs/{pub}/draft',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.status_code, 200)   # docs 模式：仍是本人
        self.assertEqual(b.status_code, 403)   # resources 模式：已不是本人

    def test_ink_api_fetch_from_resources(self):
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/inks?note_id={pub}',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.status_code, 200, a.data)
        self.assertEqual(b.status_code, 200, b.data)
        self.assertEqual(a.get_json(), b.get_json())
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/inks?note_id={pub}',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.status_code, 200)
        self.assertEqual(b.status_code, 404)

    def test_note_inks_visibility_from_resources(self):
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(lambda: self.client.get(f'/api/notes/{pub}/inks'))
        self.assertEqual(a.status_code, 200, a.data)
        self.assertEqual(b.status_code, 200, b.data)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(lambda: self.client.get(f'/api/notes/{pub}/inks'))
        self.assertEqual(a.status_code, 200)
        self.assertEqual(b.status_code, 404)

    def test_plan_visible_doc_from_resources(self):
        plan = self.seed['plan_id']
        other = self.seed['docs']['other']
        a, b = self._both_modes(
            lambda: self._put(f'/api/plans/{plan}/docs', self.seed['tok_a'],
                              {'doc_ids': [other]}))
        self.assertEqual(a.status_code, 200, a.data)
        self.assertEqual(b.status_code, 200, b.data)
        _exec("UPDATE resources SET visibility='private' WHERE id=%s", (other,))
        a, b = self._both_modes(
            lambda: self._put(f'/api/plans/{plan}/docs', self.seed['tok_a'],
                              {'doc_ids': [other]}))
        self.assertEqual(a.status_code, 200)   # docs 模式：他人公开笔记可关联
        self.assertEqual(b.status_code, 404)   # resources 模式：已变私密，不可见
        _exec("DELETE FROM plan_docs WHERE plan_id=%s", (plan,))
        _exec("UPDATE plans SET doc_id=NULL WHERE id=%s", (plan,))

    def test_reading_progress_exists_from_resources(self):
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = True
        b = self._post('/api/reading-progress', self.seed['tok_a'],
                       {'doc_id': pub, 'pct': 50})
        resource_read.USE_RESOURCES = False
        a = self._post('/api/reading-progress', self.seed['tok_a'],
                       {'doc_id': pub, 'pct': 50})
        self.assertEqual(b.status_code, 404)
        self.assertEqual(a.status_code, 200, a.data)

    def test_reading_list_exists_from_resources(self):
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = True
        b = self._post('/api/reading-list', self.seed['tok_a'], {'doc_id': pub})
        resource_read.USE_RESOURCES = False
        a = self._post('/api/reading-list', self.seed['tok_a'], {'doc_id': pub})
        self.assertEqual(b.status_code, 404)
        self.assertEqual(a.status_code, 200, a.data)

    def test_mall_pin_exists_from_resources(self):
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        try:
            resource_read.USE_RESOURCES = True
            b = self._post('/api/mall/exchange', self.seed['tok_a'],
                           {'goods_id': 2, 'doc_id': pub})
            resource_read.USE_RESOURCES = False
            a = self._post('/api/mall/exchange', self.seed['tok_a'],
                           {'goods_id': 2, 'doc_id': pub})
            self.assertEqual(b.status_code, 404)
            self.assertEqual(a.status_code, 200, a.data)
            self.assertTrue(a.get_json()['success'])
        finally:
            _exec("UPDATE docs SET pinned_until=NULL WHERE id=%s", (pub,))
            _exec("UPDATE users SET points=1000 WHERE id=%s", (self.seed['uid_a'],))

    def test_review_add_exists_from_resources(self):
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = True
        b = self._post(f'/api/review/{pub}/add', self.seed['tok_a'], {})
        resource_read.USE_RESOURCES = False
        a = self._post(f'/api/review/{pub}/add', self.seed['tok_a'], {})
        self.assertEqual(b.status_code, 404)
        self.assertEqual(a.status_code, 200, a.data)

    def test_tags_own_doc_from_resources(self):
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = True
        b = self._post(f'/api/notes/{pub}/tags', self.seed['tok_a'],
                       {'tags': ['切读标签']})
        resource_read.USE_RESOURCES = False
        a = self._post(f'/api/notes/{pub}/tags', self.seed['tok_a'],
                       {'tags': ['切读标签']})
        self.assertEqual(b.status_code, 404)
        self.assertEqual(a.status_code, 200, a.data)

    def test_move_doc_exists_from_resources(self):
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = True
        b = self._post(f'/api/docs/{pub}/move', self.seed['tok_a'],
                       {'folder_id': self.seed['folder_main']})
        resource_read.USE_RESOURCES = False
        a = self._post(f'/api/docs/{pub}/move', self.seed['tok_a'],
                       {'folder_id': self.seed['folder_main']})
        self.assertEqual(b.status_code, 404)
        self.assertEqual(a.status_code, 200, a.data)

    def test_ai_save_draft_owner_from_resources(self):
        pub = self.seed['docs']['pub']
        args = {'note_id': pub, 'content': '草稿内容'}
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('save_draft', args, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('save_draft', args, self._user_a())
        self.assertIn('草稿已保存', a)
        self.assertIn('草稿已保存', b)
        _exec("UPDATE resources SET user_id=%s WHERE id=%s",
              (self.seed['uid_b'], pub))
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('save_draft', args, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('save_draft', args, self._user_a())
        self.assertIn('草稿已保存', a)          # docs 模式：仍是本人
        self.assertIn('找不到该笔记或无权限', b)  # resources 模式：已不是本人

    def test_ai_write_note_owner_from_resources(self):
        pub = self.seed['docs']['pub']
        args = {'note_id': pub, 'content': '写入内容'}
        _exec("UPDATE resources SET user_id=%s WHERE id=%s",
              (self.seed['uid_b'], pub))
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('write_note', args, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('write_note', args, self._user_a())
        self.assertIn('修改内容已存为草稿', a)
        self.assertIn('找不到该笔记或无权限', b)

    def test_pending_summary_title_from_resources(self):
        pub = self.seed['docs']['pub']
        args = {'note_id': pub}
        resource_read.USE_RESOURCES = False
        ta, _sa = _pending_tool_summary('save_draft', args, self._user_a())
        resource_read.USE_RESOURCES = True
        tb, _sb = _pending_tool_summary('save_draft', args, self._user_a())
        self.assertEqual(ta, '切读公开笔记')
        self.assertEqual(tb, '切读公开笔记')
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = False
        ta, _sa = _pending_tool_summary('save_draft', args, self._user_a())
        resource_read.USE_RESOURCES = True
        tb, _sb = _pending_tool_summary('save_draft', args, self._user_a())
        self.assertEqual(ta, '切读公开笔记')
        self.assertEqual(tb, '只改resources的标题')

    # ── 第二片 B2：计数 / IN ──
    def _resolve_ids(self, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                return _resolve_move_note_ids(cur, self._user_a(), args)
        finally:
            conn.close()

    def test_resolve_move_note_ids_from_resources(self):
        pub = self.seed['docs']['pub']
        priv = self.seed['docs']['priv']
        other = self.seed['docs']['other']
        args = {'note_ids': [pub, priv, other]}
        resource_read.USE_RESOURCES = False
        a, _ = self._resolve_ids(args)
        resource_read.USE_RESOURCES = True
        b, _ = self._resolve_ids(args)
        self.assertEqual(sorted(a), sorted([pub, priv]))  # 他人的 other 被 user 过滤
        self.assertEqual(sorted(b), sorted([pub, priv]))
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (priv,))
        resource_read.USE_RESOURCES = False
        a, _ = self._resolve_ids(args)
        resource_read.USE_RESOURCES = True
        b, _ = self._resolve_ids(args)
        self.assertEqual(sorted(a), sorted([pub, priv]))
        self.assertEqual(sorted(b), [pub])

    def test_move_notes_to_folder_from_resources(self):
        pub = self.seed['docs']['pub']
        priv = self.seed['docs']['priv']
        # 两模式各用一个目标夹：写操作互相干扰（先跑的模式已移走），须隔离
        fname_a = '切读移动甲-' + self.seed['suffix']
        fname_b = '切读移动乙-' + self.seed['suffix']
        try:
            resource_read.USE_RESOURCES = False
            a, _ = run_ai_tool('move_notes_to_folder',
                               {'folder_name': fname_a, 'note_ids': [pub, priv]},
                               self._user_a())
            self.assertIn('2 篇笔记移到文件夹', a, a)
            _exec("UPDATE docs SET folder_id=NULL WHERE id IN (%s, %s)", (pub, priv))
            _exec("UPDATE resources SET folder_id=NULL WHERE id IN (%s, %s)", (pub, priv))
            resource_read.USE_RESOURCES = True
            b, _ = run_ai_tool('move_notes_to_folder',
                               {'folder_name': fname_b, 'note_ids': [pub, priv]},
                               self._user_a())
            self.assertIn('2 篇笔记移到文件夹', b, b)
            _exec("UPDATE docs SET folder_id=NULL WHERE id IN (%s, %s)", (pub, priv))
            _exec("UPDATE resources SET folder_id=NULL WHERE id IN (%s, %s)", (pub, priv))
            # 只改 resources：priv 软删 → resources 模式只移得动 pub
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (priv,))
            resource_read.USE_RESOURCES = False
            a, _ = run_ai_tool('move_notes_to_folder',
                               {'folder_name': fname_a, 'note_ids': [pub, priv]},
                               self._user_a())
            self.assertIn('2 篇笔记移到文件夹', a, a)
            _exec("UPDATE docs SET folder_id=NULL WHERE id IN (%s, %s)", (pub, priv))
            _exec("UPDATE resources SET folder_id=NULL WHERE id IN (%s, %s)", (pub, priv))
            # 注意：上面 docs 模式的移动会走双写 sync_docs，upsert 把
            # resources.deleted_at 置 NULL，priv 的软删已被复活；探针要在
            # resources 模式调用前一刻把软删重打一次，否则测不到排除逻辑。
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (priv,))
            resource_read.USE_RESOURCES = True
            b, _ = run_ai_tool('move_notes_to_folder',
                               {'folder_name': fname_b, 'note_ids': [pub, priv]},
                               self._user_a())
            self.assertIn('1 篇笔记移到文件夹', b, b)
        finally:
            _exec("UPDATE docs SET folder_id=NULL WHERE id IN (%s, %s)", (pub, priv))
            _exec("DELETE FROM folders WHERE user_id=%s AND name IN (%s, %s)",
                  (self.seed['uid_a'], fname_a, fname_b))

    def test_count_notes_from_resources(self):
        pub = self.seed['docs']['pub']
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('count_notes', {}, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('count_notes', {}, self._user_a())
        self.assertIn('一共写了 3 篇笔记', a, a)
        self.assertIn('一共写了 3 篇笔记', b, b)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('count_notes', {}, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('count_notes', {}, self._user_a())
        self.assertIn('一共写了 3 篇笔记', a, a)
        self.assertIn('一共写了 2 篇笔记', b, b)

    def test_library_stats_from_resources(self):
        pub = self.seed['docs']['pub']
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('library_stats', {}, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('library_stats', {}, self._user_a())
        self.assertIn('未分类 3 篇', a, a)
        self.assertIn('未分类 3 篇', b, b)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('library_stats', {}, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('library_stats', {}, self._user_a())
        self.assertIn('未分类 3 篇', a, a)
        self.assertIn('未分类 2 篇', b, b)

    def test_user_profile_counts_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/users/{uid_a}',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.status_code, 200, a.data)
        ja, jb = a.get_json(), b.get_json()
        self.assertEqual(ja['total_notes'], 3)
        self.assertEqual(ja['public_notes'], 2)
        self.assertEqual(ja['received_likes'], 1)
        self.assertEqual(ja, jb)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/users/{uid_a}',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        ja, jb = a.get_json(), b.get_json()
        self.assertEqual(ja['total_notes'], 3)
        self.assertEqual(jb['total_notes'], 2)
        self.assertEqual(ja['public_notes'], 2)
        self.assertEqual(jb['public_notes'], 1)
        self.assertEqual(ja['received_likes'], 1)
        self.assertEqual(jb['received_likes'], 0)

    def test_author_levels_from_resources(self):
        pub = self.seed['docs']['pub']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                resource_read.USE_RESOURCES = False
                a = author_levels(cur, [self.seed['uid_a']])
                resource_read.USE_RESOURCES = True
                b = author_levels(cur, [self.seed['uid_a']])
        finally:
            conn.close()
        # 3 篇笔记 + 1 个被赞：3*10+1*2=32
        self.assertEqual(a[self.seed['uid_a']]['score'], 32)
        self.assertEqual(b[self.seed['uid_a']]['score'], 32)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                resource_read.USE_RESOURCES = False
                a = author_levels(cur, [self.seed['uid_a']])
                resource_read.USE_RESOURCES = True
                b = author_levels(cur, [self.seed['uid_a']])
        finally:
            conn.close()
        self.assertEqual(a[self.seed['uid_a']]['score'], 32)
        # 软删的是 pub，而种子里唯一的赞就在 pub 上；resources 模式的赞是
        # JOIN 可见 resources 计的，pub 被删后赞也不计：2 篇*10 + 0 赞*2 = 20。
        self.assertEqual(b[self.seed['uid_a']]['score'], 20)

    def test_folders_counts_from_resources(self):
        pub = self.seed['docs']['pub']
        folder = self.seed['folder_main']
        try:
            resource_read.USE_RESOURCES = False
            mv = self._post(f'/api/docs/{pub}/move', self.seed['tok_a'],
                            {'folder_id': folder})
            self.assertEqual(mv.status_code, 200, mv.data)
            a, b = self._both_modes(
                lambda: self.client.get('/api/folders',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.status_code, 200, a.data)
            ja = [n for n in a.get_json() if n['id'] == folder][0]
            jb = [n for n in b.get_json() if n['id'] == folder][0]
            self.assertEqual(ja['doc_count'], 1)
            self.assertEqual(jb['doc_count'], 1)
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/folders',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            ja = [n for n in a.get_json() if n['id'] == folder][0]
            jb = [n for n in b.get_json() if n['id'] == folder][0]
            self.assertEqual(ja['doc_count'], 1)
            self.assertEqual(jb['doc_count'], 0)
        finally:
            _exec("UPDATE docs SET folder_id=NULL WHERE id=%s", (pub,))

    def test_folder_delete_guard_from_resources(self):
        priv = self.seed['docs']['priv']
        folder = self.seed['folder_guard']
        try:
            resource_read.USE_RESOURCES = False
            mv = self._post(f'/api/docs/{priv}/move', self.seed['tok_a'],
                            {'folder_id': folder})
            self.assertEqual(mv.status_code, 200, mv.data)
            resource_read.USE_RESOURCES = False
            a = self.client.delete(f'/api/folders/{folder}',
                                   headers={'Authorization': 'Bearer ' + self.seed['tok_a']})
            resource_read.USE_RESOURCES = True
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (priv,))
            b = self.client.delete(f'/api/folders/{folder}',
                                   headers={'Authorization': 'Bearer ' + self.seed['tok_a']})
            self.assertEqual(a.status_code, 400, a.data)  # docs 模式：夹里有笔记
            self.assertEqual(b.status_code, 200, b.data)  # resources 模式：夹已空
        finally:
            _exec("UPDATE docs SET folder_id=NULL WHERE id=%s", (priv,))
            _exec("DELETE FROM folders WHERE id=%s", (folder,))

    def test_achievements_writer_liked_from_resources(self):
        pub = self.seed['docs']['pub']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                resource_read.USE_RESOURCES = False
                wa = achievements._metric_writer(cur, self.seed['uid_a'])
                la = achievements._metric_liked(cur, self.seed['uid_a'])
                resource_read.USE_RESOURCES = True
                wb = achievements._metric_writer(cur, self.seed['uid_a'])
                lb = achievements._metric_liked(cur, self.seed['uid_a'])
        finally:
            conn.close()
        self.assertEqual((wa, la), (3, 1))
        self.assertEqual((wb, lb), (3, 1))
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                resource_read.USE_RESOURCES = False
                wa = achievements._metric_writer(cur, self.seed['uid_a'])
                la = achievements._metric_liked(cur, self.seed['uid_a'])
                resource_read.USE_RESOURCES = True
                wb = achievements._metric_writer(cur, self.seed['uid_a'])
                lb = achievements._metric_liked(cur, self.seed['uid_a'])
        finally:
            conn.close()
        self.assertEqual((wa, la), (3, 1))
        self.assertEqual((wb, lb), (2, 0))

    def test_week_compare_new_notes_from_resources(self):
        pub = self.seed['docs']['pub']
        conn = get_conn()
        try:
            resource_read.USE_RESOURCES = False
            a = achievements.week_compare(conn, self.seed['uid_a'])
            resource_read.USE_RESOURCES = True
            b = achievements.week_compare(conn, self.seed['uid_a'])
        finally:
            conn.close()
        self.assertEqual(a['this_week']['new_notes'], 3)
        self.assertEqual(b['this_week']['new_notes'], 3)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        conn = get_conn()
        try:
            resource_read.USE_RESOURCES = False
            a = achievements.week_compare(conn, self.seed['uid_a'])
            resource_read.USE_RESOURCES = True
            b = achievements.week_compare(conn, self.seed['uid_a'])
        finally:
            conn.close()
        self.assertEqual(a['this_week']['new_notes'], 3)
        self.assertEqual(b['this_week']['new_notes'], 2)

    def test_recommended_exists_from_resources(self):
        uid_c = self.seed['uid_c']
        doc_c = self.seed['doc_c']
        a, b = self._both_modes(
            lambda: self.client.get('/api/users/recommended',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.status_code, 200, a.data)
        ids_a = [u['id'] for u in a.get_json()]
        ids_b = [u['id'] for u in b.get_json()]
        self.assertIn(uid_c, ids_a)
        self.assertIn(uid_c, ids_b)
        _exec("UPDATE resources SET visibility='private' WHERE id=%s", (doc_c,))
        a, b = self._both_modes(
            lambda: self.client.get('/api/users/recommended',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        ids_a = [u['id'] for u in a.get_json()]
        ids_b = [u['id'] for u in b.get_json()]
        self.assertIn(uid_c, ids_a)       # docs 模式：丙仍有公开笔记
        self.assertNotIn(uid_c, ids_b)    # resources 模式：丙已无公开笔记

    def test_mcp_list_folders_from_resources(self):
        pub = self.seed['docs']['pub']
        folder = self.seed['folder_main']
        token = mcp_server._current_auth.set({'user': {'id': self.seed['uid_a']}})
        try:
            resource_read.USE_RESOURCES = False
            mv = self._post(f'/api/docs/{pub}/move', self.seed['tok_a'],
                            {'folder_id': folder})
            self.assertEqual(mv.status_code, 200, mv.data)
            resource_read.USE_RESOURCES = False
            a = mcp_server.list_folders(None)
            resource_read.USE_RESOURCES = True
            b = mcp_server.list_folders(None)
            na = [n for n in a['folders'] if n['id'] == folder][0]
            nb = [n for n in b['folders'] if n['id'] == folder][0]
            self.assertEqual(na['doc_count'], 1)
            self.assertEqual(nb['doc_count'], 1)
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            resource_read.USE_RESOURCES = False
            a = mcp_server.list_folders(None)
            resource_read.USE_RESOURCES = True
            b = mcp_server.list_folders(None)
            na = [n for n in a['folders'] if n['id'] == folder][0]
            nb = [n for n in b['folders'] if n['id'] == folder][0]
            self.assertEqual(na['doc_count'], 1)
            self.assertEqual(nb['doc_count'], 0)
        finally:
            mcp_server._current_auth.reset(token)
            _exec("UPDATE docs SET folder_id=NULL WHERE id=%s", (pub,))

    def test_admin_stats_from_resources(self):
        # 全局计数：本地库有 35 行 resources 孤儿（旧测试残留，docs 已删），
        # resources 模式的计数 = docs 模式 + 同口径孤儿数；先量孤儿差值再断言。
        bound = datetime.now() - timedelta(days=6)
        row = _q("SELECT COUNT(*) AS total, "
                 "COALESCE(SUM(r.visibility='public'),0) AS pub, "
                 "COALESCE(SUM(r.visibility='private'),0) AS priv, "
                 "COALESCE(SUM(r.audit_status='pending'),0) AS pend, "
                 "COALESCE(SUM(r.created_at>=%s),0) AS d7 "
                 "FROM resources r LEFT JOIN docs d ON d.id=r.id "
                 "WHERE d.id IS NULL AND r.deleted_at IS NULL", (bound,))
        a, b = self._both_modes(
            lambda: self.client.get('/api/admin/stats',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_admin']}))
        self.assertEqual(a.status_code, 200, a.data)
        self.assertEqual(b.status_code, 200, b.data)
        ja, jb = a.get_json(), b.get_json()
        self.assertEqual(jb['docs'], ja['docs'] + int(row['total']))
        self.assertEqual(jb['docs_public'], ja['docs_public'] + int(row['pub']))
        self.assertEqual(jb['docs_private'], ja['docs_private'] + int(row['priv']))
        self.assertEqual(jb['audit_pending'], ja['audit_pending'] + int(row['pend']))
        sa = sum(r['count'] for r in ja['docs_7'])
        sb = sum(r['count'] for r in jb['docs_7'])
        self.assertEqual(sb, sa + int(row['d7']))


if __name__ == '__main__':
    unittest.main()
