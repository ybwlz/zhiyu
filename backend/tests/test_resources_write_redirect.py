# -*- coding: utf-8 -*-
"""第 23 步片 4：写重定向（RESOURCES_WRITE）定向测试。

每组用例在两种写模式下各跑一遍（读开关与写开关同置，模拟部署契约
RESOURCES_WRITE=1 必须与 RESOURCES_READ=1 同开）：
- 写关（现状基线）：写 docs + sync 镜像 resources，两边关键字段一致；
- 写开（目标态）：写只落 resources——新建无 docs 行、更新/删除不动 docs，
  读回（resources 读）结果与写关模式一致。

另含全文索引切换（search.build_sql 前缀 + ensure 建 resources 索引 +
MariaDB MATCH 双表同命中）与 insert_resource 的无主断言。
"""
import io
import unittest

import resource_read
import resource_write
from db import get_conn
from resource_sync import sync_doc
from resource_write import insert_resource


def _mk_user(cur, name, role='user', points=0):
    cur.execute(
        "INSERT INTO users (username, email, password_hash, nickname, role, points) "
        "VALUES (%s, %s, 'x', %s, %s, %s)",
        (name, f'{name}@t.local', name, role, points))
    uid = cur.lastrowid
    token = f'wtest-{name}'
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class _Base(unittest.TestCase):
    WRITE = False

    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.docs_routes import bp as docs_bp
        from routes.folders_routes import bp as folders_bp
        from routes.ai_account_routes import bp as ai_account_bp
        from routes.import_routes import bp as import_bp
        from routes.admin_routes import bp as admin_bp
        from routes.misc_routes import bp as misc_bp
        from routes.notes_routes import bp as notes_bp
        app = Flask(__name__)
        for b in (docs_bp, folders_bp, ai_account_bp, import_bp,
                  admin_bp, misc_bp, notes_bp):
            app.register_blueprint(b)
        cls.app = app
        cls.client = app.test_client()

    def setUp(self):
        self._old_read = resource_read.USE_RESOURCES
        self._old_write = resource_write.USE_RESOURCES_WRITE
        resource_read.USE_RESOURCES = self.WRITE
        resource_write.USE_RESOURCES_WRITE = self.WRITE
        self.tag = f"{'on' if self.WRITE else 'off'}{abs(hash(self.id())) % 100000}"
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, 'wu1' + self.tag, points=1000)
                self.u2, self.t2 = _mk_user(cur, 'wu2' + self.tag)
                self.admin, self.tadmin = _mk_user(cur, 'wadm' + self.tag, role='admin')
            conn.commit()
        finally:
            conn.close()
        self.doc_ids = []

    def tearDown(self):
        resource_read.USE_RESOURCES = self._old_read
        resource_write.USE_RESOURCES_WRITE = self._old_write
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in self.doc_ids:
                    for t in ('doc_drafts', 'doc_versions', 'note_likes',
                              'note_favorites', 'note_shares', 'note_comments',
                              'note_annotations', 'reading_list', 'handwriting_pages'):
                        cur.execute(f"DELETE FROM {t} WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM note_tags WHERE note_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for uid in (self.u1, self.u2, self.admin):
                    cur.execute("DELETE FROM folders WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM resources WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM point_logs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    # ── helpers ──
    def _hdr(self, token):
        return {'Authorization': f'Bearer {token}'}

    def _create(self, token, title, content='正文内容', **kw):
        payload = {'title': title, 'content': content,
                   'type': kw.pop('type', '学习笔记'),
                   'visibility': kw.pop('visibility', 'private')}
        payload.update(kw)
        r = self.client.post('/api/docs', json=payload, headers=self._hdr(token))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.doc_ids.append(d['id'])
        return d

    def _seed_doc(self, uid, title, content='正文', visibility='private'):
        """SQL 直种 docs 笔记 + sync 镜像（docs-backed 行），返回 id。
        给前置取数仍走 JOIN/docs 读路径的用例用（copy/collect 的
        fetch_doc_visible、like 的 fetch_doc_visible、ai delete 的
        _resolve_note_row）：写分支对这类行同样生效；resources 原生行
        对这些读路径的可达性归片 5 去 JOIN，不在本批范围。"""
        from utils import gen_public_id, make_slug
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                slug = make_slug(title) + '-' + self.tag
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                    "visibility, format) VALUES ('学习笔记', %s, %s, %s, %s, %s, %s, 'md')",
                    (title, slug, gen_public_id(), content, uid, visibility))
                did = cur.lastrowid
                sync_doc(cur, did)
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _row(self, table, did):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(f"SELECT * FROM {table} WHERE id=%s", (did,))
                return cur.fetchone()
        finally:
            conn.close()

    def _sql(self, sql, params=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()


# ────────────────── ① 新建组 ──────────────────
class _InsertCases:
    def test_create_lands(self):
        d = self._create(self.t1, '片4新建' + self.tag, 'hello 片4')
        res = self._row('resources', d['id'])
        doc = self._row('docs', d['id'])
        self.assertIsNotNone(res)
        self.assertEqual(res['title'], '片4新建' + self.tag)
        self.assertEqual(res['content'], 'hello 片4')
        self.assertEqual(res['kind'], 'note')
        self.assertEqual(res['audit_status'], '')
        self.assertEqual(res['slug'], d['slug'])
        self.assertEqual(res['public_id'], d['public_id'])
        self.assertIsNotNone(res['created_at'])
        if self.WRITE:
            self.assertIsNone(doc)  # 写开：docs 无行
        else:
            self.assertIsNotNone(doc)
            self.assertEqual(doc['title'], res['title'])
            self.assertEqual(doc['content'], res['content'])
            self.assertEqual(doc['slug'], res['slug'])
        r = self.client.get(f"/api/docs/{d['id']}", headers=self._hdr(self.t1))
        if self.WRITE:
            # 已知分阶段限制：读路径仍是 JOIN 形态（resources JOIN docs），
            # resources 原生行（无 docs 行）暂时读不到——去 JOIN 归片 5
            # （停双写批）；片 5 落地后此断言应改为 200 + 正文一致。
            self.assertEqual(r.status_code, 404)
        else:
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_json()['content'], 'hello 片4')

    def test_slug_unique_against_write_table(self):
        d1 = self._create(self.t1, '同名标题' + self.tag)
        d2 = self._create(self.t1, '同名标题' + self.tag)
        self.assertNotEqual(d1['slug'], d2['slug'])
        self.assertTrue(d2['slug'].endswith('-2'), d2['slug'])

    def test_copy_lands(self):
        src_id = self._seed_doc(self.u1, '源笔记' + self.tag, '源正文', visibility='public')
        r = self.client.post(f"/api/docs/{src_id}/copy-to-studio", headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        nid = r.get_json()['id']
        self.doc_ids.append(nid)
        res = self._row('resources', nid)
        self.assertEqual(res['user_id'], self.u2)
        self.assertEqual(res['visibility'], 'private')
        self.assertEqual(res['content'], '源正文')
        if self.WRITE:
            self.assertIsNone(self._row('docs', nid))

    def test_collect_lands_with_origin(self):
        src_id = self._seed_doc(self.u1, '被收藏' + self.tag, '藏正文', visibility='public')
        r = self.client.post(f"/api/docs/{src_id}/collect", headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        nid = r.get_json()['id']
        self.doc_ids.append(nid)
        res = self._row('resources', nid)
        self.assertEqual(res['origin_resource_id'], src_id)
        if self.WRITE:
            self.assertIsNone(self._row('docs', nid))
        r2 = self.client.post(f"/api/docs/{src_id}/collect", headers=self._hdr(self.t2))
        self.assertEqual(r2.status_code, 200)
        # 幂等：第二次收藏返回同一副本 id 且 copied=False（不重复新建）
        self.assertEqual(r2.get_json().get('id'), nid)
        self.assertEqual(r2.get_json().get('copied'), False)

    def test_import_lands(self):
        # 文件名带 tag：标题/slug 随之唯一——套件里其他用例（如 test_quota）
        # 会留 slug='imp' 的行与 resources 孤儿，固定名会撞 sync 唯一键。
        # 正文也带 tag：/api/import 按内容 sha256 去重（files 表是共用
        # 开发库、uploads/ 却各 checkout 一份），固定正文会在别处
        # checkout 跑出的 files 行上命中去重、复用那个 checkout 的
        # uploads/imports/<随机名>.md——本机没有那个文件就 400。
        # 正文带 tag 后每次 sha 都不同、每次都新落盘，不再跨 checkout 耦合。
        data = {'file': (io.BytesIO(('# 导入标题\n\n导入正文 abc ' + self.tag).encode('utf-8')),
                         f'imp{self.tag}.md')}
        r = self.client.post('/api/import', data=data, headers=self._hdr(self.t1),
                             content_type='multipart/form-data')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        nid = r.get_json()['id']
        self.doc_ids.append(nid)
        res = self._row('resources', nid)
        self.assertIn('导入正文 abc', res['extracted_md'])
        self.assertEqual(res['audit_status'], '')
        self.assertEqual(res['visibility'], 'private')
        if self.WRITE:
            self.assertIsNone(self._row('docs', nid))

    def test_ai_save_note_lands(self):
        r = self.client.post('/api/ai/save-note',
                             json={'title': 'AI存' + self.tag, 'content': 'AI 正文'},
                             headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        nid = r.get_json()['id']
        self.doc_ids.append(nid)
        res = self._row('resources', nid)
        self.assertEqual(res['type'], 'AI 笔记')
        # 台账拍板：新建统一显式写 ''（不走 resources 列默认 'pass'）
        self.assertEqual(res['audit_status'], '')
        if self.WRITE:
            self.assertIsNone(self._row('docs', nid))


# ────────────────── ② 编辑保存组 ──────────────────
class _UpdateCases:
    def test_edit_save_and_version(self):
        d = self._create(self.t1, '待编辑' + self.tag, '第一版正文')
        r = self.client.put(f"/api/docs/{d['id']}",
                            json={'title': '已编辑' + self.tag, 'content': '第二版正文',
                                  'type': '学习笔记', 'version': 1},
                            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['version'], 2)
        res = self._row('resources', d['id'])
        self.assertEqual(res['content'], '第二版正文')
        self.assertEqual(res['title'], '已编辑' + self.tag)
        self.assertEqual(res['version'], 2)
        # doc_versions 备份的是改前正文（备份源按写模式取表，两边都须对）
        rows = self._sql("SELECT content FROM doc_versions WHERE doc_id=%s", (d['id'],))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['content'], '第一版正文')
        if self.WRITE:
            self.assertIsNone(self._row('docs', d['id']))

    def test_edit_conflict_409(self):
        d = self._create(self.t1, '冲突' + self.tag, 'v1')
        r = self.client.put(f"/api/docs/{d['id']}",
                            json={'title': '冲突' + self.tag, 'content': 'v2',
                                  'type': '学习笔记', 'version': 99},
                            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertEqual(r.get_json().get('error'), 'version_conflict')
        self.assertEqual(self._row('resources', d['id'])['content'], 'v1')

    def test_edit_same_title_slug_parity(self):
        # 基线实测语义（双模式必须一致）：同名保存时 ensure_unique_slug 会
        # 数到笔记自己那一行，slug 顺延为 <base>-2——这是现状行为，本批
        # 只保证写开关开/关两边完全一致，不改这个既有语义。
        d = self._create(self.t1, '同名保存' + self.tag, 'v1')
        r = self.client.put(f"/api/docs/{d['id']}",
                            json={'title': '同名保存' + self.tag, 'content': 'v2',
                                  'type': '学习笔记'},
                            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['slug'], d['slug'] + '-2')
        self.assertEqual(self._row('resources', d['id'])['slug'], d['slug'] + '-2')

    def test_edit_cover_folder_hide(self):
        f = self.client.post('/api/folders', json={'name': '夹' + self.tag},
                             headers=self._hdr(self.t1))
        fid = f.get_json()['id']
        d = self._create(self.t1, '封面' + self.tag, 'v1')
        r = self.client.put(f"/api/docs/{d['id']}",
                            json={'title': '封面' + self.tag, 'content': 'v1',
                                  'type': '学习笔记', 'cover': '/uploads/c.png',
                                  'folder_id': fid, 'hide_annotations': 1},
                            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = self._row('resources', d['id'])
        self.assertEqual(res['cover'], '/uploads/c.png')
        self.assertEqual(res['folder_id'], fid)
        self.assertEqual(res['hide_annotations'], 1)


# ────────────────── ③ 移动组 ──────────────────
class _MoveCases:
    def test_folder_move_endpoint(self):
        f = self.client.post('/api/folders', json={'name': '移夹' + self.tag},
                             headers=self._hdr(self.t1))
        fid = f.get_json()['id']
        d = self._create(self.t1, '待移动' + self.tag)
        r = self.client.post(f"/api/docs/{d['id']}/move", json={'folder_id': fid},
                             headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._row('resources', d['id'])['folder_id'], fid)
        if not self.WRITE:
            self.assertEqual(self._row('docs', d['id'])['folder_id'], fid)

    def test_ai_move_tool(self):
        f = self.client.post('/api/folders', json={'name': 'AI移夹' + self.tag},
                             headers=self._hdr(self.t1))
        fid = f.get_json()['id']
        d = self._create(self.t1, 'AI待移动' + self.tag)
        from routes.ai_routes import run_ai_tool
        msg, ok = run_ai_tool('move_notes_to_folder',
                              {'note_ids': [d['id']], 'folder_id': fid},
                              {'id': self.u1, 'role': 'user'})
        self.assertTrue(ok, msg)
        self.assertEqual(self._row('resources', d['id'])['folder_id'], fid)
        if not self.WRITE:
            self.assertEqual(self._row('docs', d['id'])['folder_id'], fid)


# ────────────────── ④ 管理组 ──────────────────
class _AdminCases:
    def _seed_pending(self, did):
        self._sql("UPDATE docs SET audit_status='pending' WHERE id=%s", (did,))
        self._sql("UPDATE resources SET audit_status='pending' WHERE id=%s", (did,))

    def test_admin_unpublish(self):
        d = self._create(self.t1, '待下架' + self.tag, '公开正文', visibility='public')
        r = self.client.post(f"/api/admin/docs/{d['id']}/unpublish",
                             headers=self._hdr(self.tadmin))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._row('resources', d['id'])['visibility'], 'private')
        if self.WRITE:
            self.assertIsNone(self._row('docs', d['id']))
        else:
            self.assertEqual(self._row('docs', d['id'])['visibility'], 'private')

    def test_admin_approve_reject(self):
        # 2026-12-27 admin11 口径：审核只对 pending 生效，非 pending
        # 回 409（防 audit 权限下架任意已过审笔记）。approve 与 reject
        # 各用一篇待审，另断言已处理再 reject 是 409 不是假成功。
        d = self._create(self.t1, '待审' + self.tag, '正文', visibility='public')
        self._seed_pending(d['id'])
        r = self.client.post(f"/api/admin/audits/{d['id']}/approve",
                             headers=self._hdr(self.tadmin))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._row('resources', d['id'])['audit_status'], 'approved')
        r = self.client.post(f"/api/admin/audits/{d['id']}/reject",
                             json={'reason': '测试驳回'}, headers=self._hdr(self.tadmin))
        self.assertEqual(r.status_code, 409, r.get_data(as_text=True))
        self.assertEqual(self._row('resources', d['id'])['audit_status'], 'approved')
        d2 = self._create(self.t1, '待驳' + self.tag, '正文', visibility='public')
        self._seed_pending(d2['id'])
        r = self.client.post(f"/api/admin/audits/{d2['id']}/reject",
                             json={'reason': '测试驳回'}, headers=self._hdr(self.tadmin))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = self._row('resources', d2['id'])
        self.assertEqual(res['audit_status'], 'blocked')
        self.assertEqual(res['visibility'], 'private')

    def test_admin_delete_doc(self):
        d = self._create(self.t1, '管理删' + self.tag, '正文')
        r = self.client.delete(f"/api/admin/docs/{d['id']}",
                               headers=self._hdr(self.tadmin))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        # 管理员删除是审核移除：彻底真删，不进作者回收站（2026-12-11）
        self.assertIsNone(self._row('resources', d['id']))
        self.assertIsNone(self._row('docs', d['id']))

    def test_admin_delete_user_hard_deletes_notes(self):
        # 2026-12-27 口径更正：确认文案「全部笔记/评论/数据将被清除」
        # 是硬删，笔记两表本体一并真删（旧软删留孤儿行，见
        # test_admin_delete_cascade.py 逐表核真）。
        victim, vtok = None, None
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                victim, vtok = _mk_user(cur, 'wvic' + self.tag)
            conn.commit()
        finally:
            conn.close()
        d = self._create(vtok, '受害者笔记' + self.tag, '正文')
        r = self.client.delete(f"/api/admin/users/{victim}",
                               headers=self._hdr(self.tadmin))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIsNone(self._row('users', victim))
        self.assertIsNone(self._row('resources', d['id']))
        self.assertIsNone(self._row('docs', d['id']))
        self._sql("DELETE FROM tokens WHERE user_id=%s", (victim,))

    def test_admin_delete_comment_count(self):
        d = self._create(self.t1, '评论计数' + self.tag, '正文')
        self._sql("UPDATE docs SET comments_count=1 WHERE id=%s", (d['id'],))
        self._sql("UPDATE resources SET comments_count=1 WHERE id=%s", (d['id'],))
        rows = self._sql(
            "INSERT INTO note_comments (doc_id, user_id, content) VALUES (%s, %s, 'hi')",
            (d['id'], self.u2))
        cid = self._sql("SELECT id FROM note_comments WHERE doc_id=%s", (d['id'],))[0]['id']
        r = self.client.delete(f"/api/admin/comments/{cid}",
                               headers=self._hdr(self.tadmin))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        if self.WRITE:
            self.assertEqual(self._row('resources', d['id'])['comments_count'], 0)
        else:
            self.assertEqual(self._row('docs', d['id'])['comments_count'], 0)


# ────────────────── ⑤ 删除组 ──────────────────
class _DeleteCases:
    def test_delete_doc_soft_in_write_mode(self):
        # 2026-12-11 起删笔记 = 软删进回收站保留 30 天：关联数据不动，
        # 本体行保留只打 trashed_at（resources 另打 deleted_at 供切读隐藏）
        d = self._create(self.t1, '待删' + self.tag, '正文')
        self._sql("INSERT INTO note_likes (doc_id, user_id) VALUES (%s, %s)",
                  (d['id'], self.u2))
        r = self.client.delete(f"/api/docs/{d['id']}", headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = self._row('resources', d['id'])
        self.assertIsNotNone(res['deleted_at'])
        self.assertIsNotNone(res['trashed_at'])
        # 不级联清理（恢复要原样回来）
        self.assertEqual(len(self._sql("SELECT id FROM note_likes WHERE doc_id=%s",
                                       (d['id'],))), 1)
        if self.WRITE:
            self.assertIsNone(self._row('docs', d['id']))  # 本就无 docs 行
        else:
            self.assertIsNotNone(self._row('docs', d['id'])['trashed_at'])
        # 读不到 + 再删 404（双模式一致）
        g = self.client.get(f"/api/docs/{d['id']}", headers=self._hdr(self.t1))
        self.assertEqual(g.status_code, 404)
        r2 = self.client.delete(f"/api/docs/{d['id']}", headers=self._hdr(self.t1))
        self.assertEqual(r2.status_code, 404)

    def test_delete_other_forbidden(self):
        d = self._create(self.t1, '别人的' + self.tag, '正文')
        r = self.client.delete(f"/api/docs/{d['id']}", headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 403)
        self.assertIsNone(self._row('resources', d['id'])['deleted_at'])

    def test_ai_delete_note_tool(self):
        did = self._seed_doc(self.u1, 'AI删' + self.tag, '正文')
        from routes.ai_routes import run_ai_tool
        msg, ok = run_ai_tool('delete_note', {'note_id': did},
                              {'id': self.u1, 'role': 'user'}, allow_delete_note=True)
        self.assertTrue(ok, msg)
        # AI 删笔记同口径：软删进回收站（2026-12-11），两表打 trashed_at
        self.assertIsNotNone(self._row('resources', did)['deleted_at'])
        self.assertIsNotNone(self._row('resources', did)['trashed_at'])
        self.assertIsNotNone(self._row('docs', did)['trashed_at'])


# ────────────────── ⑥ 计数/置顶组 ──────────────────
class _CountsPinCases:
    def test_like_favorite_counts(self):
        did = self._seed_doc(self.u1, '计数' + self.tag, '正文', visibility='public')
        r = self.client.post(f"/api/notes/{did}/like", headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.post(f"/api/notes/{did}/favorite", headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        res = self._row('resources', did)
        doc = self._row('docs', did)
        # 计数两表双写（2026-12-12 半成品收口定案）：写开写关都一样，
        # docs 与 resources 的计数一起涨，防止切读后读到旧计数漂移。
        self.assertEqual(res['likes_count'], 1)
        self.assertEqual(res['favorites_count'], 1)
        self.assertEqual(doc['likes_count'], 1)
        self.assertEqual(doc['favorites_count'], 1)
        r = self.client.delete(f"/api/notes/{did}/like", headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        # 取消点赞同样两表一起落回 0
        self.assertEqual(self._row('resources', did)['likes_count'], 0)
        self.assertEqual(self._row('docs', did)['likes_count'], 0)

    def test_pin_and_guard(self):
        d = self._create(self.t1, '置顶' + self.tag, '正文', visibility='public')
        pts0 = self._sql("SELECT points FROM users WHERE id=%s", (self.u1,))[0]['points']
        r = self.client.post('/api/mall/exchange',
                             json={'goods_id': 2, 'doc_id': d['id']},
                             headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        if self.WRITE:
            self.assertIsNotNone(self._row('resources', d['id'])['pinned_until'])
        else:
            # 写关（现状）：置顶只写 docs（此路径历史上无 sync），resources 不跟
            self.assertIsNotNone(self._row('docs', d['id'])['pinned_until'])
        # 守卫修复：置顶中再次兑换必须被拦（修复前两模式都拦不住，会二次扣费）
        r2 = self.client.post('/api/mall/exchange',
                              json={'goods_id': 2, 'doc_id': d['id']},
                              headers=self._hdr(self.t1))
        self.assertEqual(r2.status_code, 400, r2.get_data(as_text=True))
        self.assertIn('已在置顶中', r2.get_json().get('error', ''))
        pts = self._sql("SELECT points FROM users WHERE id=%s", (self.u1,))[0]['points']
        self.assertEqual(pts, pts0 - 200)  # 只扣一次 200（二次兑换被守卫拦下）


class TestWriteOff(_InsertCases, _UpdateCases, _MoveCases, _AdminCases,
                   _DeleteCases, _CountsPinCases, _Base):
    WRITE = False


class TestWriteOn(_InsertCases, _UpdateCases, _MoveCases, _AdminCases,
                  _DeleteCases, _CountsPinCases, _Base):
    WRITE = True


# ────────────────── 全文索引切换 ──────────────────
class TestFulltextSwitch(unittest.TestCase):
    def test_build_sql_match_prefix(self):
        from search import build_sql
        sql_r, _, eng = build_sql(['x'], '+x', True, '', [], '', [], 10, use_res=True)
        self.assertEqual(eng, 'fulltext')
        self.assertIn('MATCH(r.title', sql_r)
        self.assertIn('MATCH(r.title, r.content, r.extracted_md, r.type)', sql_r)
        sql_d, _, _ = build_sql(['x'], '+x', True, '', [], '', [], 10, use_res=False)
        self.assertIn('MATCH(d.title', sql_d)
        self.assertIn('MATCH(d.title, d.content, d.extracted_md, d.type)', sql_d)

    def test_ensure_creates_resources_indexes(self):
        from routes.ai_routes import ensure_fulltext_indexes
        ensure_fulltext_indexes()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT index_name FROM information_schema.statistics "
                    "WHERE table_schema=DATABASE() AND table_name='resources' "
                    "AND index_name IN ('ft_resources_title','ft_resources_body')")
                names = {r['index_name'] for r in cur.fetchall()}
        finally:
            conn.close()
        self.assertEqual(names, {'ft_resources_title', 'ft_resources_body'})

    def test_match_parity_english_keyword(self):
        from routes.ai_routes import ensure_fulltext_indexes
        ensure_fulltext_indexes()
        conn = get_conn()
        did = None
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM users LIMIT 1")
                uid = cur.fetchone()['id']
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                    "visibility, format) VALUES ('学习笔记', 'ftparity', 'ftparity-t', "
                    "'ftpar00001', 'photosynthesis basics and details', %s, 'private', 'md')",
                    (uid,))
                did = cur.lastrowid
                sync_doc(cur, did)
            conn.commit()
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id FROM docs WHERE MATCH(title, content, extracted_md, type) "
                    "AGAINST ('photosynthesis' IN NATURAL LANGUAGE MODE)")
                docs_hits = {r['id'] for r in cur.fetchall()}
                cur.execute(
                    "SELECT id FROM resources WHERE MATCH(title, content, extracted_md, type) "
                    "AGAINST ('photosynthesis' IN NATURAL LANGUAGE MODE)")
                res_hits = {r['id'] for r in cur.fetchall()}
            self.assertIn(did, docs_hits)
            self.assertIn(did, res_hits)
        finally:
            if did:
                with conn.cursor() as cur:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                conn.commit()
            conn.close()


class TestInsertResourceUnit(unittest.TestCase):
    def test_none_user_raises(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                with self.assertRaises(ValueError):
                    insert_resource(cur, user_id=None, title='x')
            conn.rollback()
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
