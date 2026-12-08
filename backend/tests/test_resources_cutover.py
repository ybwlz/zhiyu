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
- 第三片（DOC_SELECT join 形态 + 剩余标题/计数 JOIN）：主页笔记/收藏/点赞、
  继续阅读、动态流（含 resources 软删后 feed 的 doc/like 项消失）、更新日志、MCP 按 key 读笔记、管理后台笔记列表/审核队列/
  评论标题、待复习列表与补种候选、句子收藏、排行榜、计划关联标题、通知、
  标签计数、每日汇总计数 SQL 形态
- 第四片（ai_routes 剩余读路径 join 形态）：全文 MATCH / LIKE 兜底、工具取笔记行、
  跳转 public_id 解析、学习计划提议（元数据+正文命中+取正文）、list_notes 工具、
  ai_chat 当前笔记上下文（按 id / 按 key）、ai_suggestions 开场卡片
- 第五片（search.py run_search + ai_routes type 读点 join 形态）：全文搜索
  （MATCH 仍走 docs 全文索引、LIKE 兜底）、type 过滤（join 下 d.type 谓词，
  不许翻译成 kind）、GROUP BY type 按分类统计
未切的路径（按 key/slug 查详情、正文 content、商城字段、hide_annotations）
不在本文件断言，见 resource_sync.py 头注释的再裁决与
~/workspace/tmp/resources-cutover-resume.md。
"""
import hashlib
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
from routes import sentence_routes, rankings_routes  # noqa: E402
from routes.review_routes import _seed_candidates  # noqa: E402
from routes.plans_routes import _load_plan_docs  # noqa: E402
from routes.ai_routes import run_ai_tool, _resolve_move_note_ids  # noqa: E402
from routes.ai_routes import _pending_tool_summary  # noqa: E402
from routes.ai_routes import _resolve_note_row, _like_search_rows, _fulltext_search_rows  # noqa: E402
from routes.ai_routes import _propose_study_plan, to_public_path, ensure_fulltext_indexes  # noqa: E402
from search import run_search, build_sql  # noqa: E402
from unittest import mock  # noqa: E402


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
                   ai_routes.bp, sentence_routes.bp, rankings_routes.bp):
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


    # ── 第三片：DOC_SELECT join 形态 + 剩余标题/计数 JOIN ──
    def test_user_notes_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/users/{uid_a}/notes'))
        self.assertEqual(a.status_code, 200, a.data)
        ja, jb = a.get_json(), b.get_json()
        self.assertEqual([r['id'] for r in ja], [r['id'] for r in jb])
        self.assertEqual(ja, jb)
        self.assertEqual({r['id'] for r in ja},
                         {pub, self.seed['docs']['pdf']})  # 公开 scope：只含两篇公开
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/users/{uid_a}/notes?scope=mine',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.get_json(), b.get_json())
        self.assertEqual(len(a.get_json()), 3)  # 自己的全部：公开/私密/PDF
        _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self.client.get(f'/api/users/{uid_a}/notes'))
        ja = [r for r in a.get_json() if r['id'] == pub][0]
        jb = [r for r in b.get_json() if r['id'] == pub][0]
        self.assertEqual(ja['title'], '切读公开笔记')
        self.assertEqual(jb['title'], '切读改名')

    def test_user_favorites_likes_from_resources(self):
        uid_b = self.seed['uid_b']
        pub = self.seed['docs']['pub']
        try:
            _exec("INSERT INTO note_favorites (user_id, doc_id) VALUES (%s, %s)",
                  (uid_b, pub))
            a, b = self._both_modes(
                lambda: self.client.get(f'/api/users/{uid_b}/favorites',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_b']}))
            self.assertEqual(a.status_code, 200, a.data)
            self.assertEqual(a.get_json(), b.get_json())
            self.assertEqual([r['id'] for r in a.get_json()], [pub])
            a, b = self._both_modes(
                lambda: self.client.get(f'/api/users/{uid_b}/likes',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_b']}))
            self.assertEqual(a.get_json(), b.get_json())
            self.assertEqual([r['id'] for r in a.get_json()], [pub])
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get(f'/api/users/{uid_b}/favorites',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_b']}))
            self.assertEqual(a.get_json()[0]['title'], '切读公开笔记')
            self.assertEqual(b.get_json()[0]['title'], '切读改名')
        finally:
            _exec("DELETE FROM note_favorites WHERE user_id=%s AND doc_id=%s",
                  (uid_b, pub))

    def test_reading_list_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        try:
            # 旧测试 test_reading_list_exists 走接口留下了 (uid_a, pub) 行，先清掉
            _exec("DELETE FROM reading_list WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))
            _exec("DELETE FROM reading_progress WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))
            _exec("INSERT INTO reading_list (user_id, doc_id, source) VALUES (%s, %s, 'square')",
                  (uid_a, pub))
            _exec("INSERT INTO reading_progress (user_id, doc_id, pct, finished) VALUES (%s, %s, 50, 0)",
                  (uid_a, pub))
            a, b = self._both_modes(
                lambda: self.client.get('/api/reading-list',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.status_code, 200, a.data)
            self.assertEqual(a.get_json(), b.get_json())
            self.assertEqual([r['id'] for r in a.get_json()], [pub])
            self.assertEqual(a.get_json()[0]['progress_pct'], 50)
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/reading-list',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.get_json()[0]['title'], '切读公开笔记')
            self.assertEqual(b.get_json()[0]['title'], '切读改名')
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/reading-list',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(len(a.get_json()), 1)
            self.assertEqual(b.get_json(), [])
        finally:
            _exec("DELETE FROM reading_progress WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))
            _exec("DELETE FROM reading_list WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))

    def test_feed_from_resources(self):
        pub = self.seed['docs']['pub']
        seed_ids = set(self.seed['docs'].values()) | {self.seed['doc_c']}
        a, b = self._both_modes(lambda: self.client.get('/api/feed'))
        self.assertEqual(a.status_code, 200, a.data)
        ja = sorted([r for r in a.get_json() if r['doc_id'] in seed_ids],
                    key=lambda r: (r['type'], r['doc_id']))
        jb = sorted([r for r in b.get_json() if r['doc_id'] in seed_ids],
                    key=lambda r: (r['type'], r['doc_id']))
        self.assertEqual(ja, jb)
        self.assertTrue(any(r['type'] == 'doc' and r['doc_id'] == pub for r in ja))
        self.assertTrue(any(r['type'] == 'like' and r['doc_id'] == pub for r in ja))
        _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
        a, b = self._both_modes(lambda: self.client.get('/api/feed'))
        ja = [r for r in a.get_json() if r['doc_id'] == pub]
        jb = [r for r in b.get_json() if r['doc_id'] == pub]
        self.assertTrue(all(r['doc_title'] == '切读公开笔记' for r in ja))
        self.assertTrue(all(r['doc_title'] == '切读改名' for r in jb))

    def test_feed_soft_deleted_resources_hidden(self):
        """B3 缺口：resources 里软删 pub 后，feed 里对应的 doc/like 项消失
        （resources 模式）；docs 模式不受影响（docs 行未动）。
        反向保证：若实现丢了 `AND r.deleted_at IS NULL`，本条在 resources
        模式下失败。setUp 会把 deleted_at 恢复为 NULL，无需本方法清理。"""
        pub = self.seed['docs']['pub']
        other = self.seed['docs']['other']
        a, b = self._both_modes(lambda: self.client.get('/api/feed'))
        self.assertEqual(a.status_code, 200, a.data)
        self.assertEqual(b.status_code, 200, b.data)
        ja = [r for r in a.get_json() if r['doc_id'] == pub]
        jb = [r for r in b.get_json() if r['doc_id'] == pub]
        self.assertTrue(any(r['type'] == 'doc' for r in ja))
        self.assertTrue(any(r['type'] == 'like' for r in ja))
        self.assertTrue(any(r['type'] == 'doc' for r in jb))
        self.assertTrue(any(r['type'] == 'like' for r in jb))
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(lambda: self.client.get('/api/feed'))
        ja = [r for r in a.get_json() if r['doc_id'] == pub]
        jb = [r for r in b.get_json() if r['doc_id'] == pub]
        self.assertTrue(any(r['type'] == 'doc' for r in ja),
                        'docs 模式：docs 未动，feed 应仍有 pub 的 doc 项')
        self.assertTrue(any(r['type'] == 'like' for r in ja),
                        'docs 模式：docs 未动，feed 应仍有 pub 的 like 项')
        self.assertEqual(jb, [], 'resources 模式：软删后 doc/like 项都应消失')
        # 未软删的他人公开笔记不受影响（排除“整个 feed 空了”的假通过）
        jb_other = [r for r in b.get_json() if r['doc_id'] == other]
        self.assertTrue(any(r['type'] == 'doc' for r in jb_other))

    def test_changelog_from_resources(self):
        pub = self.seed['docs']['pub']
        seed_ids = set(self.seed['docs'].values()) | {self.seed['doc_c']}
        try:
            _exec("INSERT INTO note_comments (doc_id, user_id, content) VALUES (%s, %s, '切读评论')",
                  (pub, self.seed['uid_b']))
            a, b = self._both_modes(lambda: self.client.get('/api/changelog'))
            self.assertEqual(a.status_code, 200, a.data)
            ja, jb = a.get_json(), b.get_json()
            da = sorted([r for r in ja['doc_updates'] if r['id'] in seed_ids],
                        key=lambda r: r['id'])
            db = sorted([r for r in jb['doc_updates'] if r['id'] in seed_ids],
                        key=lambda r: r['id'])
            self.assertEqual(da, db)
            self.assertIn(pub, [r['id'] for r in da])
            ca = [r for r in ja['comments'] if r['doc_id'] == pub]
            cb = [r for r in jb['comments'] if r['doc_id'] == pub]
            self.assertEqual(ca, cb)
            self.assertEqual(ca[0]['doc_title'], '切读公开笔记')
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(lambda: self.client.get('/api/changelog'))
            ja, jb = a.get_json(), b.get_json()
            da = [r for r in ja['doc_updates'] if r['id'] == pub][0]
            db = [r for r in jb['doc_updates'] if r['id'] == pub][0]
            self.assertEqual(da['title'], '切读公开笔记')
            self.assertEqual(db['title'], '切读改名')
            cb = [r for r in jb['comments'] if r['doc_id'] == pub][0]
            self.assertEqual(cb['doc_title'], '切读改名')
        finally:
            _exec("DELETE FROM note_comments WHERE doc_id=%s AND user_id=%s AND content='切读评论'",
                  (pub, self.seed['uid_b']))

    def test_mcp_get_note_from_resources(self):
        pub = self.seed['docs']['pub']
        token = mcp_server._current_auth.set(
            {'user': {'id': self.seed['uid_a'], 'role': 'user'}})
        try:
            resource_read.USE_RESOURCES = False
            a = mcp_server.get_note(None, str(pub))
            resource_read.USE_RESOURCES = True
            b = mcp_server.get_note(None, str(pub))
            self.assertEqual(a, b)
            self.assertEqual(a['title'], '切读公开笔记')
            resource_read.USE_RESOURCES = False
            a = mcp_server.get_note(None, 'co' + self.seed['suffix'] + 'pub')
            resource_read.USE_RESOURCES = True
            b = mcp_server.get_note(None, 'co' + self.seed['suffix'] + 'pub')
            self.assertEqual(a, b)
            self.assertEqual(a['id'], pub)
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            resource_read.USE_RESOURCES = False
            a = mcp_server.get_note(None, str(pub))
            resource_read.USE_RESOURCES = True
            b = mcp_server.get_note(None, str(pub))
            self.assertEqual(a['title'], '切读公开笔记')
            self.assertEqual(b['title'], '切读改名')
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            resource_read.USE_RESOURCES = False
            a = mcp_server.get_note(None, str(pub))
            resource_read.USE_RESOURCES = True
            b = mcp_server.get_note(None, str(pub))
            self.assertEqual(a['title'], '切读公开笔记')
            self.assertEqual(b, {'error': 'not_found'})
        finally:
            mcp_server._current_auth.reset(token)

    def test_admin_docs_list_from_resources(self):
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: self.client.get('/api/admin/docs?q=切读公开',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_admin']}))
        self.assertEqual(a.status_code, 200, a.data)
        ja, jb = a.get_json(), b.get_json()
        self.assertEqual(ja['total'], jb['total'])
        self.assertEqual(ja['items'], jb['items'])
        self.assertIn(pub, [r['id'] for r in ja['items']])
        _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
        # 改名后 q=切读公开 在 resources 模式搜不到 pub（标题已变），探针改用无 q 列表按 id 取
        a, b = self._both_modes(
            lambda: self.client.get('/api/admin/docs',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_admin']}))
        ja = [r for r in a.get_json()['items'] if r['id'] == pub][0]
        jb = [r for r in b.get_json()['items'] if r['id'] == pub][0]
        self.assertEqual(ja['title'], '切读公开笔记')
        self.assertEqual(jb['title'], '切读改名')

    def test_admin_audits_from_resources(self):
        pub = self.seed['docs']['pub']
        try:
            _exec("UPDATE docs SET audit_status='pending' WHERE id=%s", (pub,))
            _exec("UPDATE resources SET audit_status='pending' WHERE id=%s", (pub,))
            # UPDATE docs 会顶 updated_at（ON UPDATE），把 resources 的也抄过去，
            # 否则两模式 updated_at 差 1 秒（已知的计数 bump 不同步漂移，见断点说明）。
            _exec("UPDATE resources r JOIN docs d ON d.id=r.id SET r.updated_at=d.updated_at WHERE r.id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/admin/audits',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_admin']}))
            self.assertEqual(a.status_code, 200, a.data)
            ia = [r for r in a.get_json()['items'] if r['id'] == pub]
            ib = [r for r in b.get_json()['items'] if r['id'] == pub]
            self.assertEqual(len(ia), 1)
            self.assertEqual(ia, ib)
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/admin/audits',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_admin']}))
            ia = [r for r in a.get_json()['items'] if r['id'] == pub]
            ib = [r for r in b.get_json()['items'] if r['id'] == pub]
            self.assertEqual(len(ia), 1)
            self.assertEqual(ib, [])
        finally:
            _exec("UPDATE docs SET audit_status='' WHERE id=%s", (pub,))
            _exec("UPDATE resources SET audit_status='' WHERE id=%s", (pub,))

    def test_admin_comments_from_resources(self):
        pub = self.seed['docs']['pub']
        try:
            _exec("INSERT INTO note_comments (doc_id, user_id, content) VALUES (%s, %s, '切读管理评论')",
                  (pub, self.seed['uid_b']))
            a, b = self._both_modes(
                lambda: self.client.get('/api/admin/comments',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_admin']}))
            self.assertEqual(a.status_code, 200, a.data)
            ia = [r for r in a.get_json()['items'] if r['doc_id'] == pub]
            ib = [r for r in b.get_json()['items'] if r['doc_id'] == pub]
            self.assertEqual(ia, ib)
            self.assertEqual(ia[0]['doc_title'], '切读公开笔记')
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/admin/comments',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_admin']}))
            ib = [r for r in b.get_json()['items'] if r['doc_id'] == pub][0]
            self.assertEqual(ib['doc_title'], '切读改名')
        finally:
            _exec("DELETE FROM note_comments WHERE doc_id=%s AND user_id=%s AND content='切读管理评论'",
                  (pub, self.seed['uid_b']))

    def test_review_due_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        try:
            # 旧测试 test_review_add_exists 走接口留下了 (uid_a, pub) 行，先清掉
            _exec("DELETE FROM review_schedule WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))
            _exec("INSERT INTO review_schedule (user_id, doc_id, next_review_at, interval_days, ease, reps, lapses) "
                  "VALUES (%s, %s, NOW() - INTERVAL 1 HOUR, 1, 2.5, 0, 0)", (uid_a, pub))
            a, b = self._both_modes(
                lambda: self.client.get('/api/review/due',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.status_code, 200, a.data)
            self.assertEqual(a.get_json(), b.get_json())
            self.assertEqual([r['doc_id'] for r in a.get_json()['list']], [pub])
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/review/due',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.get_json()['list'][0]['title'], '切读公开笔记')
            self.assertEqual(b.get_json()['list'][0]['title'], '切读改名')
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/review/due',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(len(a.get_json()['list']), 1)
            self.assertEqual(b.get_json()['list'], [])
        finally:
            _exec("DELETE FROM review_schedule WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))

    def test_review_seed_candidates_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        try:
            # 旧测试 test_review_add_exists 走接口留下了 (uid_a, pub) 行，先清掉，
            # 否则 _seed_candidates 的 INSERT IGNORE 会返回 0（已存在不计入）
            _exec("DELETE FROM review_schedule WHERE user_id=%s", (uid_a,))
            _exec("INSERT INTO read_logs (user_id, doc_id, seconds) VALUES (%s, %s, 60)",
                  (uid_a, pub))
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    resource_read.USE_RESOURCES = False
                    na = _seed_candidates(cur, uid_a, set())
                    conn.commit()
                    _exec("DELETE FROM review_schedule WHERE user_id=%s", (uid_a,))
                    resource_read.USE_RESOURCES = True
                    nb = _seed_candidates(cur, uid_a, set())
                    conn.commit()
            finally:
                conn.close()
            self.assertEqual(na, 1)
            self.assertEqual(nb, 1)
            _exec("DELETE FROM review_schedule WHERE user_id=%s", (uid_a,))
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    resource_read.USE_RESOURCES = False
                    na = _seed_candidates(cur, uid_a, set())
                    conn.commit()
                    _exec("DELETE FROM review_schedule WHERE user_id=%s", (uid_a,))
                    resource_read.USE_RESOURCES = True
                    nb = _seed_candidates(cur, uid_a, set())
                    conn.commit()
            finally:
                conn.close()
            self.assertEqual(na, 1)  # docs 模式：读过的 pub 仍在
            self.assertEqual(nb, 0)  # resources 模式：pub 已软删，不补种
        finally:
            _exec("DELETE FROM review_schedule WHERE user_id=%s", (uid_a,))
            _exec("DELETE FROM read_logs WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))

    def test_sentence_favorites_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        try:
            h = hashlib.sha256('切读好句子'.encode('utf-8')).hexdigest()
            _exec("INSERT INTO sentence_favorites (user_id, doc_id, sentence, sentence_hash) VALUES (%s, %s, '切读好句子', %s)",
                  (uid_a, pub, h))
            a, b = self._both_modes(
                lambda: self.client.get('/api/sentence-favorites',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.status_code, 200, a.data)
            self.assertEqual(a.get_json(), b.get_json())
            self.assertEqual(a.get_json()[0]['title'], '切读公开笔记')
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/sentence-favorites',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.get_json()[0]['title'], '切读公开笔记')
            self.assertEqual(b.get_json()[0]['title'], '切读改名')
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/sentence-favorites',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(len(a.get_json()), 1)
            self.assertEqual(b.get_json(), [])
        finally:
            _exec("DELETE FROM sentence_favorites WHERE user_id=%s AND doc_id=%s",
                  (uid_a, pub))

    def test_rankings_from_resources(self):
        pub = self.seed['docs']['pub']
        try:
            _exec("UPDATE docs SET likes_count=5 WHERE id=%s", (pub,))
            # UPDATE docs 会顶 updated_at，把 resources 的也抄过去（同 admin_audits 的漂移处理）
            _exec("UPDATE resources r JOIN docs d ON d.id=r.id SET r.updated_at=d.updated_at WHERE r.id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/rankings?type=likes'))
            self.assertEqual(a.status_code, 200, a.data)
            ra = [r for r in a.get_json()['rankings'] if r['doc_id'] == pub]
            rb = [r for r in b.get_json()['rankings'] if r['doc_id'] == pub]
            self.assertEqual(len(ra), 1)
            self.assertEqual(ra, rb)
            self.assertEqual(ra[0]['title'], '切读公开笔记')
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/rankings?type=likes'))
            ra = [r for r in a.get_json()['rankings'] if r['doc_id'] == pub][0]
            rb = [r for r in b.get_json()['rankings'] if r['doc_id'] == pub][0]
            self.assertEqual(ra['title'], '切读公开笔记')
            self.assertEqual(rb['title'], '切读改名')
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/rankings?type=likes'))
            self.assertEqual(len([r for r in a.get_json()['rankings'] if r['doc_id'] == pub]), 1)
            self.assertEqual([r for r in b.get_json()['rankings'] if r['doc_id'] == pub], [])
        finally:
            _exec("UPDATE docs SET likes_count=0 WHERE id=%s", (pub,))

    def test_plan_docs_titles_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        plan_id = self.seed['plan_id']
        try:
            _exec("UPDATE plans SET doc_id=%s WHERE id=%s", (pub, plan_id))
            _exec("INSERT INTO plan_docs (plan_id, doc_id) VALUES (%s, %s)",
                  (plan_id, pub))
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    resource_read.USE_RESOURCES = False
                    a = _load_plan_docs(cur, [plan_id])
                    resource_read.USE_RESOURCES = True
                    b = _load_plan_docs(cur, [plan_id])
            finally:
                conn.close()
            self.assertEqual(a, b)
            self.assertEqual(a[plan_id][0]['title'], '切读公开笔记')
            a, b = self._both_modes(
                lambda: self.client.get('/api/plans',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            pa = [p for p in a.get_json()['plans'] if p['id'] == plan_id][0]
            pb = [p for p in b.get_json()['plans'] if p['id'] == plan_id][0]
            self.assertEqual(pa['doc_title'], '切读公开笔记')
            self.assertEqual(pb['doc_title'], '切读公开笔记')
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/plans',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            pa = [p for p in a.get_json()['plans'] if p['id'] == plan_id][0]
            pb = [p for p in b.get_json()['plans'] if p['id'] == plan_id][0]
            self.assertEqual(pa['doc_title'], '切读公开笔记')
            self.assertEqual(pb['doc_title'], '切读改名')
            self.assertEqual(pb['docs'][0]['title'], '切读改名')
        finally:
            _exec("DELETE FROM plan_docs WHERE plan_id=%s", (plan_id,))
            _exec("UPDATE plans SET doc_id=NULL WHERE id=%s", (plan_id,))

    def test_notifications_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        try:
            _exec("INSERT INTO notifications (user_id, actor_id, type, doc_id) VALUES (%s, %s, 'like', %s)",
                  (uid_a, self.seed['uid_b'], pub))
            a, b = self._both_modes(
                lambda: self.client.get('/api/notifications',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.status_code, 200, a.data)
            la = [r for r in a.get_json()['list'] if r['doc_id'] == pub]
            lb = [r for r in b.get_json()['list'] if r['doc_id'] == pub]
            self.assertEqual(la, lb)
            self.assertEqual(la[0]['doc_title'], '切读公开笔记')
            _exec("UPDATE resources SET title='切读改名' WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/notifications',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            la = [r for r in a.get_json()['list'] if r['doc_id'] == pub][0]
            lb = [r for r in b.get_json()['list'] if r['doc_id'] == pub][0]
            self.assertEqual(la['doc_title'], '切读公开笔记')
            self.assertEqual(lb['doc_title'], '切读改名')
        finally:
            _exec("DELETE FROM notifications WHERE user_id=%s AND doc_id=%s AND type='like'",
                  (uid_a, pub))

    def test_tags_list_counts_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        tag_id = None
        try:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO tags (user_id, name) VALUES (%s, '切读标签')",
                                (uid_a,))
                    tag_id = cur.lastrowid
                conn.commit()
            finally:
                conn.close()
            _exec("INSERT INTO note_tags (note_id, tag_id) VALUES (%s, %s)",
                  (pub, tag_id))
            a, b = self._both_modes(
                lambda: self.client.get('/api/tags',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            self.assertEqual(a.status_code, 200, a.data)
            ta = [t for t in a.get_json()['tags'] if t['id'] == tag_id][0]
            tb = [t for t in b.get_json()['tags'] if t['id'] == tag_id][0]
            self.assertEqual(ta, tb)
            self.assertEqual(ta['count'], 1)
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
            a, b = self._both_modes(
                lambda: self.client.get('/api/tags',
                                        headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
            ta = [t for t in a.get_json()['tags'] if t['id'] == tag_id][0]
            tb = [t for t in b.get_json()['tags'] if t['id'] == tag_id][0]
            self.assertEqual(ta['count'], 1)
            self.assertEqual(tb['count'], 0)
        finally:
            if tag_id:
                _exec("DELETE FROM note_tags WHERE tag_id=%s", (tag_id,))
                _exec("DELETE FROM tags WHERE id=%s", (tag_id,))

    def test_app_daily_count_sql_from_resources(self):
        # app.py 每日汇总线程的计数 SQL 形态验证（线程本身不单测）：
        # resources 模式计数 = docs 模式 + 同口径 resources 孤儿数。
        row = _q("SELECT COUNT(*) AS c FROM resources r LEFT JOIN docs d ON d.id=r.id "
                 "WHERE d.id IS NULL AND r.deleted_at IS NULL "
                 "AND r.updated_at >= CURDATE() - INTERVAL 1 DAY AND r.visibility='public'")
        orphans = int(row['c'])
        a = _q("SELECT COUNT(*) AS c FROM docs "
               "WHERE updated_at >= CURDATE() - INTERVAL 1 DAY AND visibility='public'")
        b = _q("SELECT COUNT(*) AS c FROM resources "
               "WHERE updated_at >= CURDATE() - INTERVAL 1 DAY AND visibility='public' AND deleted_at IS NULL")
        self.assertEqual(int(b['c']), int(a['c']) + orphans)

    # ── 第四片 B4：ai_routes 剩余读路径（join 形态） ──
    def _search_call(self, fn, *args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                return fn(cur, *args)
        finally:
            conn.close()

    def _stagger_seed_times(self):
        """让三枚种子笔记的 updated_at 各不相同（固定时刻，两表一致）：
        种子同秒插入时 ORDER BY updated_at DESC 的并列顺序在两种模式下
        本就未定义（原 SQL 亦然），错峰后双模式顺序才可严格比对。"""
        for key, ts in (('pub', '2026-12-07 10:00:00'),
                        ('priv', '2026-12-07 09:00:00'),
                        ('pdf', '2026-12-07 08:00:00')):
            did = self.seed['docs'][key]
            _exec("UPDATE docs SET updated_at=%s WHERE id=%s", (ts, did))
            _exec("UPDATE resources SET updated_at=%s WHERE id=%s", (ts, did))

    def test_fulltext_search_rows_from_resources(self):
        # 片 4（写重定向 A1）起 MATCH 切 resources 全文索引（r.*）：命中行集
        # 与 docs 模式一致（正文是 sync 的同值副本）；分数不做跨索引相等断言
        # ——两张表的 FT 索引 IDF 统计不同，分数天然不同（旧断言随裁决更新）。
        uid_a = self.seed['uid_a']
        suffix = self.seed['suffix']
        did = None
        try:
            ensure_fulltext_indexes()
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, content, format, "
                        "user_id, visibility) VALUES ('笔记', 'determinant guide', %s, %s, "
                        "'determinant calculation methods and examples.', 'md', %s, 'public')",
                        ('cutover-ft-' + suffix, 'co' + suffix + 'ft', uid_a))
                    did = cur.lastrowid
                    assert sync_doc(cur, did), '双写失败'
                conn.commit()
            finally:
                conn.close()
            a, b = self._both_modes(
                lambda: self._search_call(_fulltext_search_rows, uid_a, 'determinant', 8))
            self.assertIsNotNone(a)
            self.assertIsNotNone(b)
            self.assertEqual([r['id'] for r in a], [r['id'] for r in b])
            self.assertEqual([r['id'] for r in a], [did])
            _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (did,))
            a, b = self._both_modes(
                lambda: self._search_call(_fulltext_search_rows, uid_a, 'determinant', 8))
            self.assertIsNotNone(a)
            self.assertIsNone(b)
        finally:
            if did:
                _exec("DELETE FROM resources WHERE id=%s", (did,))
                _exec("DELETE FROM docs WHERE id=%s", (did,))

    def test_like_search_rows_from_resources(self):
        self._stagger_seed_times()
        uid_a = self.seed['uid_a']
        other = self.seed['docs']['other']
        a, b = self._both_modes(
            lambda: self._search_call(_like_search_rows, uid_a, ['切读'], 8))
        self.assertEqual([r['id'] for r in a], [r['id'] for r in b])
        self.assertEqual(set(r['id'] for r in a),
                         {self.seed['docs']['pub'], self.seed['docs']['priv'],
                          self.seed['docs']['pdf'], other, self.seed['doc_c']})
        pub = self.seed['docs']['pub']
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self._search_call(_like_search_rows, uid_a, ['切读'], 8))
        self.assertIn(pub, [r['id'] for r in a])
        self.assertNotIn(pub, [r['id'] for r in b])
        # 可见性探针：他人公开笔记在 resources 改私密后，resources 模式不再返回
        _exec("UPDATE resources SET deleted_at=NULL WHERE id=%s", (pub,))
        _exec("UPDATE resources SET visibility='private' WHERE id=%s", (other,))
        a, b = self._both_modes(
            lambda: self._search_call(_like_search_rows, uid_a, ['切读'], 8))
        self.assertIn(other, [r['id'] for r in a])
        self.assertNotIn(other, [r['id'] for r in b])

    def test_resolve_note_row_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        other = self.seed['docs']['other']
        user_a = {'id': uid_a}
        a, b = self._both_modes(lambda: _resolve_note_row(user_a, {'note_id': pub}))
        self.assertEqual(a, b)
        self.assertEqual(a['title'], '切读公开笔记')
        a, b = self._both_modes(
            lambda: _resolve_note_row(user_a, {'public_id': 'co' + self.seed['suffix'] + 'pub'}))
        self.assertEqual(a, b)
        self.assertEqual(a['id'], pub)
        # 只改 resources 标题：只影响 resources 模式
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (pub,))
        a, b = self._both_modes(lambda: _resolve_note_row(user_a, {'note_id': pub}))
        self.assertEqual(a['title'], '切读公开笔记')
        self.assertEqual(b['title'], '只改resources的标题')
        # 软删：resources 模式找不到
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(lambda: _resolve_note_row(user_a, {'note_id': pub}))
        self.assertIsNotNone(a)
        self.assertIsNone(b)
        # 可见性：他人公开笔记在 resources 改私密后，resources 模式不可见
        _exec("UPDATE resources SET deleted_at=NULL WHERE id=%s", (pub,))
        _exec("UPDATE resources SET visibility='private' WHERE id=%s", (other,))
        a, b = self._both_modes(lambda: _resolve_note_row(user_a, {'note_id': other}))
        self.assertIsNotNone(a)
        self.assertIsNone(b)

    def test_to_public_path_from_resources(self):
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        other = self.seed['docs']['other']
        user_a = {'id': uid_a}
        pub_pid = 'co' + self.seed['suffix'] + 'pub'
        other_pid = 'co' + self.seed['suffix'] + 'ot'
        a, b = self._both_modes(lambda: to_public_path('/notes/%d' % pub, user_a))
        self.assertEqual(a, '/notes/' + pub_pid)
        self.assertEqual(b, '/notes/' + pub_pid)
        # 可见性探针：他人公开笔记在 resources 改私密后，resources 模式不再解析出 public_id
        _exec("UPDATE resources SET visibility='private' WHERE id=%s", (other,))
        a, b = self._both_modes(lambda: to_public_path('/notes/%d' % other, user_a))
        self.assertEqual(a, '/notes/' + other_pid)
        self.assertEqual(b, '/notes/%d' % other)
        # 软删探针
        _exec("UPDATE resources SET visibility='public' WHERE id=%s", (other,))
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (other,))
        a, b = self._both_modes(lambda: to_public_path('/notes/%d' % other, user_a))
        self.assertEqual(a, '/notes/' + other_pid)
        self.assertEqual(b, '/notes/%d' % other)

    def test_propose_study_plan_from_resources(self):
        self._stagger_seed_times()
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: _propose_study_plan({'id': uid_a}, '切读公开笔记'))
        self.assertEqual(a, b)
        self.assertTrue(a['found'])
        self.assertEqual([n['id'] for n in a['notes']][:1], [pub])
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: _propose_study_plan({'id': uid_a}, '切读公开笔记'))
        ta = [n for n in a['notes'] if n['id'] == pub][0]['title']
        tb = [n for n in b['notes'] if n['id'] == pub][0]['title']
        self.assertEqual(ta, '切读公开笔记')
        self.assertEqual(tb, '只改resources的标题')
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: _propose_study_plan({'id': uid_a}, '切读公开笔记'))
        self.assertIn(pub, [n['id'] for n in a['notes']])
        self.assertNotIn(pub, [n['id'] for n in b['notes']])

    def _reset_note_refs(self, uid):
        for k in [k for k in ai_routes._NOTE_REFS if k[0] == uid]:
            del ai_routes._NOTE_REFS[k]
        ai_routes._NOTE_REF_SEQ[uid] = 0

    def test_list_notes_tool_from_resources(self):
        self._stagger_seed_times()
        uid_a = self.seed['uid_a']
        pub = self.seed['docs']['pub']
        def _call():
            self._reset_note_refs(uid_a)
            return run_ai_tool('list_notes', {}, {'id': uid_a})
        a, b = self._both_modes(_call)
        self.assertEqual(a, b)
        self.assertFalse(a[1])
        self.assertIn('共 3 篇', a[0])
        self.assertIn('切读公开笔记', a[0])
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (pub,))
        a, b = self._both_modes(_call)
        self.assertIn('切读公开笔记', a[0])
        self.assertIn('只改resources的标题', b[0])
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(_call)
        self.assertIn('共 3 篇', a[0])
        self.assertIn('共 2 篇', b[0])

    def _chat_capture(self, payload):
        """POST /api/ai/chat（非流式），mock 掉 Responses API 的 urlopen，
        捕获发给模型的 user_msg；返回 (response, captured)。"""
        captured = {}
        class _FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False
            def read(self):
                return json.dumps({
                    'status': 'completed',
                    'output': [{'type': 'message',
                                'content': [{'type': 'output_text', 'text': '模拟回答'}]}]}).encode('utf-8')
        def _fake_urlopen(req, timeout=None):
            captured['payload'] = json.loads(req.data.decode('utf-8'))
            return _FakeResp()
        _exec("UPDATE users SET ai_used=0 WHERE id=%s", (self.seed['uid_a'],))
        with mock.patch('urllib.request.urlopen', _fake_urlopen):
            with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'):
                r = self.client.post(
                    '/api/ai/chat', data=json.dumps(payload),
                    content_type='application/json',
                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']})
        _exec("DELETE FROM ai_chat_logs WHERE user_id=%s AND question=%s",
              (self.seed['uid_a'], payload.get('question')))
        return r, captured

    def test_ai_chat_note_ctx_by_id_from_resources(self):
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: self._chat_capture({'question': '请总结这篇笔记', 'note_id': pub}))
        self.assertEqual(a[0].status_code, 200, a[0].data)
        self.assertEqual(b[0].status_code, 200, b[0].data)
        ma = a[1]['payload']['input'][0]['content']
        mb = b[1]['payload']['input'][0]['content']
        self.assertIn('【用户正在阅读的笔记《切读公开笔记》', ma)
        self.assertIn('【用户正在阅读的笔记《切读公开笔记》', mb)
        self.assertIn('正文内容', ma)
        self.assertIn('正文内容', mb)
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self._chat_capture({'question': '请总结这篇笔记', 'note_id': pub}))
        ma = a[1]['payload']['input'][0]['content']
        mb = b[1]['payload']['input'][0]['content']
        self.assertIn('《切读公开笔记》', ma)
        self.assertIn('《只改resources的标题》', mb)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self._chat_capture({'question': '请总结这篇笔记', 'note_id': pub}))
        ma = a[1]['payload']['input'][0]['content']
        mb = b[1]['payload']['input'][0]['content']
        self.assertIn('【用户正在阅读的笔记', ma)
        self.assertNotIn('【用户正在阅读的笔记', mb)

    def test_ai_chat_note_ctx_by_key_from_resources(self):
        pub = self.seed['docs']['pub']
        pid = 'co' + self.seed['suffix'] + 'pub'
        a, b = self._both_modes(
            lambda: self._chat_capture({'question': '请总结这篇笔记', 'note_key': pid}))
        self.assertEqual(a[0].status_code, 200, a[0].data)
        self.assertEqual(b[0].status_code, 200, b[0].data)
        ma = a[1]['payload']['input'][0]['content']
        mb = b[1]['payload']['input'][0]['content']
        self.assertIn('【用户正在阅读的笔记《切读公开笔记》', ma)
        self.assertIn('【用户正在阅读的笔记《切读公开笔记》', mb)
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self._chat_capture({'question': '请总结这篇笔记', 'note_key': pid}))
        ma = a[1]['payload']['input'][0]['content']
        mb = b[1]['payload']['input'][0]['content']
        self.assertIn('《切读公开笔记》', ma)
        self.assertIn('《只改resources的标题》', mb)

    def test_ai_suggestions_from_resources(self):
        self._stagger_seed_times()
        pub = self.seed['docs']['pub']
        a, b = self._both_modes(
            lambda: self.client.get('/api/ai/suggestions',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertEqual(a.status_code, 200, a.data)
        self.assertEqual(a.get_json(), b.get_json())
        cards_a = a.get_json()['cards']
        self.assertEqual({c.get('doc_id') for c in cards_a if c.get('doc_id')},
                         {pub, self.seed['docs']['priv'], self.seed['docs']['pdf']})
        _exec("UPDATE resources SET title='只改resources的标题' WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self.client.get('/api/ai/suggestions',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        ta = [c for c in a.get_json()['cards'] if c.get('doc_id') == pub][0]['title']
        tb = [c for c in b.get_json()['cards'] if c.get('doc_id') == pub][0]['title']
        self.assertEqual(ta, '切读公开笔记')
        self.assertEqual(tb, '只改resources的标题')
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self.client.get('/api/ai/suggestions',
                                    headers={'Authorization': 'Bearer ' + self.seed['tok_a']}))
        self.assertIn(pub, [c.get('doc_id') for c in a.get_json()['cards']])
        self.assertNotIn(pub, [c.get('doc_id') for c in b.get_json()['cards']])

    # ── 第五片 B5：search.py run_search + ai_routes type 读点（join 形态） ──
    def _run_search_once(self, q, **kw):
        conn = get_conn()
        try:
            return run_search(conn, q, **kw)
        finally:
            conn.close()

    def _stagger_all_seed_times(self):
        """五枚种子全部错峰（含 other / doc_c），双模式顺序才可严格比对。"""
        for did, ts in ((self.seed['docs']['pub'], '2026-12-07 10:00:00'),
                        (self.seed['docs']['priv'], '2026-12-07 09:00:00'),
                        (self.seed['docs']['pdf'], '2026-12-07 08:00:00'),
                        (self.seed['docs']['other'], '2026-12-07 07:00:00'),
                        (self.seed['doc_c'], '2026-12-07 06:00:00')):
            _exec("UPDATE docs SET updated_at=%s WHERE id=%s", (ts, did))
            _exec("UPDATE resources SET updated_at=%s WHERE id=%s", (ts, did))

    def test_run_search_like_from_resources(self):
        self._stagger_all_seed_times()
        uid_a = self.seed['uid_a']
        user_a = {'id': uid_a}
        pub = self.seed['docs']['pub']
        priv = self.seed['docs']['priv']
        pdf = self.seed['docs']['pdf']
        other = self.seed['docs']['other']
        doc_c = self.seed['doc_c']
        want_order = [pub, priv, pdf, other, doc_c]
        # mixed：公开+自己的全部 5 篇，顺序/总数/整行一致
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a))
        (rows_a, eng_a, terms_a, total_a), (rows_b, eng_b, terms_b, total_b) = a, b
        self.assertEqual(eng_a, 'like')
        self.assertEqual(eng_b, 'like')
        self.assertEqual([r['id'] for r in rows_a], want_order)
        self.assertEqual([r['id'] for r in rows_b], want_order)
        self.assertEqual(total_a, 5)
        self.assertEqual(total_b, 5)
        self.assertEqual(rows_a, rows_b)
        # 摘要成型一致：excerpt 含命中词、content 即 excerpt_text
        self.assertIn('切读', rows_a[0]['excerpt_text'])
        self.assertEqual(rows_a[0]['content'], rows_a[0]['excerpt_text'])
        # 分页：limit=2 只回 2 行，总数仍 5
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a, limit=2))
        self.assertEqual(len(a[0]), 2)
        self.assertEqual(len(b[0]), 2)
        self.assertEqual(a[3], 5)
        self.assertEqual(b[3], 5)
        # type 过滤：走 join 下的 d.type 谓词，不许翻译成 kind
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a,
                                          type_filter='笔记'))
        self.assertEqual([r['id'] for r in a[0]], want_order)
        self.assertEqual([r['id'] for r in b[0]], want_order)
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a,
                                          type_filter='不存在的分类'))
        self.assertEqual(list(a[0]), [])
        self.assertEqual(list(b[0]), [])
        self.assertEqual(a[3], 0)
        self.assertEqual(b[3], 0)
        # scope=mine：只回甲的 3 篇；scope=public（游客）：只回公开 4 篇
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mine', user=user_a))
        self.assertEqual([r['id'] for r in a[0]], [pub, priv, pdf])
        self.assertEqual([r['id'] for r in b[0]], [pub, priv, pdf])
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='public', user=None))
        self.assertEqual([r['id'] for r in a[0]], [pub, pdf, other, doc_c])
        self.assertEqual([r['id'] for r in b[0]], [pub, pdf, other, doc_c])
        # 文件夹过滤：pub 移进主夹后夹内只剩 pub，未分类不含 pub
        _exec("UPDATE docs SET folder_id=%s WHERE id=%s", (self.seed['folder_main'], pub))
        _exec("UPDATE resources SET folder_id=%s WHERE id=%s", (self.seed['folder_main'], pub))
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a,
                                          folder_filter=str(self.seed['folder_main'])))
        self.assertEqual([r['id'] for r in a[0]], [pub])
        self.assertEqual([r['id'] for r in b[0]], [pub])
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a,
                                          folder_filter='root'))
        self.assertNotIn(pub, [r['id'] for r in a[0]])
        self.assertNotIn(pub, [r['id'] for r in b[0]])
        self.assertEqual(a[3], 4)
        self.assertEqual(b[3], 4)
        # 软删探针：resources 软删 pub 后 resources 模式不再返回
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a))
        self.assertIn(pub, [r['id'] for r in a[0]])
        self.assertNotIn(pub, [r['id'] for r in b[0]])
        self.assertEqual(a[3], 5)
        self.assertEqual(b[3], 4)
        # 可见性探针：他人公开笔记在 resources 改私密后 resources 模式不可见
        _exec("UPDATE resources SET deleted_at=NULL WHERE id=%s", (pub,))
        _exec("UPDATE resources SET visibility='private' WHERE id=%s", (other,))
        a, b = self._both_modes(
            lambda: self._run_search_once('切读', scope='mixed', user=user_a))
        self.assertIn(other, [r['id'] for r in a[0]])
        self.assertNotIn(other, [r['id'] for r in b[0]])

    def test_build_sql_resources_shape(self):
        # 纯 SQL 形态单测（不连库）：LIKE 与 FULLTEXT 两路的 resources 形态。
        vis = " AND (d.visibility='public' OR d.user_id=%s OR d.user_id IS NULL)"
        vis_r = vis.replace('d.', 'r.')
        sql, params, engine = build_sql(
            ['切读'], None, False, vis_r, [1], '', [], 20, use_res=True)
        self.assertEqual(engine, 'like')
        self.assertIn('FROM resources r JOIN docs d ON d.id=r.id', sql)
        self.assertIn('r.deleted_at IS NULL', sql)
        self.assertIn('r.updated_at DESC', sql)
        self.assertIn('d.title LIKE %s', sql)
        sql, params, engine = build_sql(
            ['切读'], ' +切读', True, vis_r, [1], '', [], 20, use_res=True)
        self.assertEqual(engine, 'fulltext')
        self.assertIn('FROM resources r JOIN docs d ON d.id=r.id', sql)
        # 片 4（写重定向 A1）起 resources 模式 MATCH 切 r.*（正文落点在
        # resources，配 ft_resources_body 索引，先建索引再切查询）；
        # 本断言随该裁决更新，旧形态的 d.* MATCH 已废止。
        self.assertIn('MATCH(r.title, r.content, r.extracted_md, r.type)', sql)
        self.assertIn('r.updated_at DESC', sql)
        # docs 形态不变：仍 FROM docs d、无 resources
        sql, _, _ = build_sql(['切读'], None, False, vis, [1], '', [], 20)
        self.assertIn('FROM docs d LEFT JOIN users u', sql)
        self.assertNotIn('resources', sql)

    def test_move_note_ids_category_from_resources(self):
        self._stagger_seed_times()
        pub = self.seed['docs']['pub']
        priv = self.seed['docs']['priv']
        pdf = self.seed['docs']['pdf']
        args = {'category': '笔记'}
        resource_read.USE_RESOURCES = False
        a, _ = self._resolve_ids(args)
        resource_read.USE_RESOURCES = True
        b, _ = self._resolve_ids(args)
        self.assertEqual(a, [pub, priv, pdf])
        self.assertEqual(b, [pub, priv, pdf])
        # 不存在的分类：两模式都空
        resource_read.USE_RESOURCES = False
        a, _ = self._resolve_ids({'category': '不存在的分类'})
        resource_read.USE_RESOURCES = True
        b, _ = self._resolve_ids({'category': '不存在的分类'})
        self.assertEqual(a, [])
        self.assertEqual(b, [])
        # 软删探针：resources 软删 priv 后 resources 模式只剩 pub/pdf
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (priv,))
        resource_read.USE_RESOURCES = False
        a, _ = self._resolve_ids(args)
        resource_read.USE_RESOURCES = True
        b, _ = self._resolve_ids(args)
        self.assertEqual(a, [pub, priv, pdf])
        self.assertEqual(b, [pub, pdf])

    def test_library_stats_by_type_from_resources(self):
        pub = self.seed['docs']['pub']
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('library_stats', {}, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('library_stats', {}, self._user_a())
        self.assertIn('按分类：笔记 3 篇', a, a)
        self.assertIn('按分类：笔记 3 篇', b, b)
        _exec("UPDATE resources SET deleted_at=NOW() WHERE id=%s", (pub,))
        resource_read.USE_RESOURCES = False
        a, _ = run_ai_tool('library_stats', {}, self._user_a())
        resource_read.USE_RESOURCES = True
        b, _ = run_ai_tool('library_stats', {}, self._user_a())
        self.assertIn('按分类：笔记 3 篇', a, a)
        self.assertIn('按分类：笔记 2 篇', b, b)

if __name__ == '__main__':
    unittest.main()
