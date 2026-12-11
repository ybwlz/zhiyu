# -*- coding: utf-8 -*-
"""编辑器草稿机制（yao 2026-12-08 21:51 定案）定向测试。

覆盖：
- 草稿箱（note_drafts）：新建只进草稿箱不进书房、空草稿不落库、
  自动保存更新、全删空自动消失、单删/全清、他人隔离、完成转正。
- 已发布笔记编辑草稿（doc_drafts 扩 title/base_version）：存草稿不碰
  线上版、更新发布走既有 PUT（快照+1、version+1、草稿行被清）、
  丢弃无变化、旧 base 发布 409、AI 草稿兼容回归。

写开关两态各跑一遍（部署契约：RESOURCES_WRITE 与 RESOURCES_READ 同开同关）。
"""
import unittest

import resource_read
import resource_write
from db import get_conn


def _mk_user(cur, name, role='user', points=0):
    cur.execute(
        "INSERT INTO users (username, email, password_hash, nickname, role, points) "
        "VALUES (%s, %s, 'x', %s, %s, %s)",
        (name, f'{name}@t.local', name, role, points))
    uid = cur.lastrowid
    import secrets as _s
    token = 'tok_' + _s.token_hex(8) + name
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class _Base(unittest.TestCase):
    WRITE = False

    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.docs_routes import bp as docs_bp
        from routes.draft_routes import bp as draft_bp
        app = Flask(__name__)
        app.register_blueprint(docs_bp)
        app.register_blueprint(draft_bp)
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
                self.u1, self.t1 = _mk_user(cur, 'ed1' + self.tag)
                self.u2, self.t2 = _mk_user(cur, 'ed2' + self.tag)
            conn.commit()
        finally:
            conn.close()
        self.doc_ids = []
        self.draft_ids = []

    def tearDown(self):
        resource_read.USE_RESOURCES = self._old_read
        resource_write.USE_RESOURCES_WRITE = self._old_write
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in self.doc_ids:
                    for t in ('doc_drafts', 'doc_versions', 'note_likes',
                              'note_favorites', 'note_shares', 'note_comments'):
                        cur.execute(f"DELETE FROM {t} WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                cur.execute("DELETE FROM note_drafts WHERE user_id IN (%s, %s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    # ── helpers ──
    def _hdr(self, token):
        return {'Authorization': f'Bearer {token}'}

    def _sql(self, q, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(q, args)
                return list(cur.fetchall())
        finally:
            conn.close()

    def _mk_draft(self, token=None, title='草稿标题', content='草稿正文内容',
                  type_='笔记', folder_id=None):
        payload = {'title': title, 'content': content, 'type': type_}
        if folder_id is not None:
            payload['folder_id'] = folder_id
        r = self.client.post('/api/drafts', json=payload,
                             headers=self._hdr(token or self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.draft_ids.append(did)
        return did

    def _mk_public_doc(self, token=None, title='已发布笔记', content='线上版正文'):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': title, 'content': content,
            'visibility': 'public'}, headers=self._hdr(token or self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.doc_ids.append(did)
        return did

    def _get_doc(self, doc_id, token=None):
        r = self.client.get(f'/api/docs/{doc_id}',
                            headers=self._hdr(token or self.t1))
        if r.status_code == 404 and self.WRITE:
            # 片 4 已知分阶段限制（test_resources_write_redirect 同口径
            # 断言）：RESOURCES_WRITE 开时新建的是 resources 原生行，
            # 没有 docs 行，JOIN 形态的读路径在片 5 去 JOIN 前读不到
            # （GET 回 404）。WRITE 模式下改用 SQL 直查 resources
            # 验证线上状态；OFF 模式（当前生产形态）仍走 GET 断言。
            rows = self._sql(
                "SELECT title, content, version, visibility "
                "FROM resources WHERE id=%s", (doc_id,))
            self.assertEqual(len(rows), 1)
            return rows[0]
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()


class DraftBoxTests(_Base):
    """草稿箱：note_drafts 的建/读/改/删/转正。"""

    def test_create_lands_in_draftbox_not_study(self):
        did = self._mk_draft()
        r = self.client.get('/api/drafts', headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)
        ids = [d['id'] for d in r.get_json()['drafts']]
        self.assertIn(did, ids)
        # 书房侧：docs / resources 都不许有这篇（标题唯一可查）
        rows = self._sql("SELECT id FROM docs WHERE user_id=%s AND title=%s",
                         (self.u1, '草稿标题'))
        self.assertEqual(rows, [])
        rows = self._sql(
            "SELECT id FROM resources WHERE user_id=%s AND title=%s AND deleted_at IS NULL",
            (self.u1, '草稿标题'))
        self.assertEqual(rows, [])

    def test_list_word_count_and_doc_drafts(self):
        # 草稿箱做厚：列表带字数；改已发布笔记的草稿副本一并列出
        # （标 doc_id），AI 草稿（base_version 空）不进草稿箱。
        self._mk_draft(content='一二三四五')
        doc_id = self._mk_public_doc()
        r = self.client.put(f'/api/docs/{doc_id}/draft', json={
            'content': '改了一半的正文', 'title': '改名草稿',
            'base_version': 1}, headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        ai_doc = self._mk_public_doc(title='AI 草稿的笔记')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO doc_drafts (doc_id, content) VALUES (%s, %s)",
                    (ai_doc, 'AI 写的草稿'))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get('/api/drafts', headers=self._hdr(self.t1))
        body = r.get_json()
        self.assertEqual(body['drafts'][0]['word_count'], 5)
        self.assertEqual(len(body['doc_drafts']), 1)
        dd = body['doc_drafts'][0]
        self.assertEqual(dd['doc_id'], doc_id)
        self.assertEqual(dd['title'], '改名草稿')
        self.assertEqual(dd['word_count'], 7)
        # 他人看不到
        r = self.client.get('/api/drafts', headers=self._hdr(self.t2))
        self.assertEqual(r.get_json()['doc_drafts'], [])

    def test_create_empty_rejected(self):
        for payload in ({'title': '', 'content': ''},
                        {'title': '  ', 'content': ' \n '},
                        {}):
            r = self.client.post('/api/drafts', json=payload,
                                 headers=self._hdr(self.t1))
            self.assertEqual(r.status_code, 400, payload)
        rows = self._sql("SELECT id FROM note_drafts WHERE user_id=%s", (self.u1,))
        self.assertEqual(rows, [])

    def test_autosave_update_and_empty_out_deletes(self):
        did = self._mk_draft()
        r = self.client.put(f'/api/drafts/{did}', json={
            'title': '改过的标题', 'content': '改过的正文', 'type': '笔记'},
            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get(f'/api/drafts/{did}', headers=self._hdr(self.t1))
        self.assertEqual(r.get_json()['draft']['content'], '改过的正文')
        # 全删空 → 行自动消失（空草稿不留痕）
        r = self.client.put(f'/api/drafts/{did}', json={
            'title': '', 'content': '', 'type': '笔记'},
            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json().get('deleted'))
        r = self.client.get(f'/api/drafts/{did}', headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 404)
        rows = self._sql("SELECT id FROM note_drafts WHERE id=%s", (did,))
        self.assertEqual(rows, [])

    def test_delete_single_and_clear_all(self):
        d1 = self._mk_draft(title='草稿一', content='一')
        d2 = self._mk_draft(title='草稿二', content='二')
        r = self.client.delete(f'/api/drafts/{d1}', headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)
        r = self.client.get('/api/drafts', headers=self._hdr(self.t1))
        ids = [d['id'] for d in r.get_json()['drafts']]
        self.assertEqual(ids, [d2])
        r = self.client.delete('/api/drafts', headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)
        r = self.client.get('/api/drafts', headers=self._hdr(self.t1))
        self.assertEqual(r.get_json()['drafts'], [])

    def test_other_user_isolated(self):
        did = self._mk_draft()
        r = self.client.get(f'/api/drafts/{did}', headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 404)
        r = self.client.put(f'/api/drafts/{did}', json={
            'title': 'x', 'content': 'y', 'type': '笔记'},
            headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 404)
        r = self.client.delete(f'/api/drafts/{did}', headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/drafts', headers=self._hdr(self.t2))
        self.assertEqual(r.get_json()['drafts'], [])
        # 原草稿完好
        r = self.client.get(f'/api/drafts/{did}', headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)

    def test_publish_converts_to_doc(self):
        did = self._mk_draft(title='待转正', content='转正正文')
        r = self.client.post(f'/api/drafts/{did}/publish', json={},
                             headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        body = r.get_json()
        self.assertTrue(body.get('public_id'))
        doc_id = body['id']
        self.doc_ids.append(doc_id)
        doc = self._get_doc(doc_id)
        self.assertEqual(doc['title'], '待转正')
        self.assertEqual(doc['content'], '转正正文')
        self.assertEqual(doc['visibility'], 'private')
        # 草稿行已删
        r = self.client.get(f'/api/drafts/{did}', headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 404)
        # 转正后再转正 → 404，不许重复建
        r = self.client.post(f'/api/drafts/{did}/publish', json={},
                             headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 404)

    def test_publish_other_user_404(self):
        did = self._mk_draft()
        r = self.client.post(f'/api/drafts/{did}/publish', json={},
                             headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 404)
        rows = self._sql("SELECT id FROM docs WHERE user_id=%s", (self.u2,))
        self.assertEqual(rows, [])


class PublishedDraftTests(_Base):
    """已发布笔记的编辑草稿：doc_drafts 扩 title/base_version。"""

    def test_put_draft_keeps_online_bytes(self):
        doc_id = self._mk_public_doc()
        before = self._get_doc(doc_id)
        r = self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': '草稿新标题', 'content': '草稿新正文', 'base_version': 1},
            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        after = self._get_doc(doc_id)
        self.assertEqual(after['title'], before['title'])
        self.assertEqual(after['content'], before['content'])
        self.assertEqual(after['version'], before['version'])
        rows = self._sql("SELECT title, content, base_version FROM doc_drafts "
                         "WHERE doc_id=%s", (doc_id,))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['content'], '草稿新正文')
        self.assertEqual(rows[0]['title'], '草稿新标题')
        self.assertEqual(rows[0]['base_version'], 1)

    def test_get_draft_returns_meta(self):
        doc_id = self._mk_public_doc()
        self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': '草稿新标题', 'content': '草稿新正文', 'base_version': 1},
            headers=self._hdr(self.t1))
        r = self.client.get(f'/api/docs/{doc_id}/draft',
                            headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertEqual(body['draft'], '草稿新正文')
        self.assertEqual(body['title'], '草稿新标题')
        self.assertEqual(body['base_version'], 1)

    def test_base_version_sticks_on_repeat_saves(self):
        doc_id = self._mk_public_doc()
        self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': 't1', 'content': 'c1', 'base_version': 1},
            headers=self._hdr(self.t1))
        # 后续自动保存不带 base（或带了也不许刷新 base）
        self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': 't2', 'content': 'c2'}, headers=self._hdr(self.t1))
        rows = self._sql("SELECT base_version, content FROM doc_drafts "
                         "WHERE doc_id=%s", (doc_id,))
        self.assertEqual(rows[0]['base_version'], 1)
        self.assertEqual(rows[0]['content'], 'c2')

    def test_publish_flow_replaces_snapshots_and_clears(self):
        doc_id = self._mk_public_doc()
        self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': '草稿新标题', 'content': '草稿新正文', 'base_version': 1},
            headers=self._hdr(self.t1))
        n0 = self._sql("SELECT COUNT(*) AS c FROM doc_versions WHERE doc_id=%s",
                       (doc_id,))[0]['c']
        # 更新发布 = 既有 PUT（version=base_version）
        r = self.client.put(f'/api/docs/{doc_id}', json={
            'type': '笔记', 'title': '草稿新标题', 'content': '草稿新正文',
            'version': 1}, headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['version'], 2)
        doc = self._get_doc(doc_id)
        self.assertEqual(doc['content'], '草稿新正文')
        self.assertEqual(doc['title'], '草稿新标题')
        self.assertEqual(doc['version'], 2)
        n1 = self._sql("SELECT COUNT(*) AS c FROM doc_versions WHERE doc_id=%s",
                       (doc_id,))[0]['c']
        self.assertEqual(n1, n0 + 1)
        snap = self._sql("SELECT content FROM doc_versions WHERE doc_id=%s "
                         "ORDER BY id DESC LIMIT 1", (doc_id,))
        self.assertEqual(snap[0]['content'], '线上版正文')
        # 草稿行已被既有 PUT 消费
        rows = self._sql("SELECT doc_id FROM doc_drafts WHERE doc_id=%s",
                         (doc_id,))
        self.assertEqual(rows, [])

    def test_discard_draft_keeps_online(self):
        doc_id = self._mk_public_doc()
        self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': '草稿新标题', 'content': '草稿新正文', 'base_version': 1},
            headers=self._hdr(self.t1))
        r = self.client.delete(f'/api/docs/{doc_id}/draft',
                               headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        doc = self._get_doc(doc_id)
        self.assertEqual(doc['content'], '线上版正文')
        self.assertEqual(doc['version'], 1)
        r = self.client.get(f'/api/docs/{doc_id}/draft',
                            headers=self._hdr(self.t1))
        self.assertIsNone(r.get_json()['draft'])

    def test_stale_base_publish_conflicts(self):
        doc_id = self._mk_public_doc()
        self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': '草稿新标题', 'content': '草稿新正文', 'base_version': 1},
            headers=self._hdr(self.t1))
        # 另一端先直存（version 1 → 2）
        r = self.client.put(f'/api/docs/{doc_id}', json={
            'type': '笔记', 'title': '已发布笔记', 'content': '另一端的新正文',
            'version': 1}, headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)
        # 注意：上面这次 PUT 已按既有行为清掉草稿行；重新以旧 base 存草稿再发布
        self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': '草稿新标题', 'content': '草稿新正文', 'base_version': 1},
            headers=self._hdr(self.t1))
        r = self.client.put(f'/api/docs/{doc_id}', json={
            'type': '笔记', 'title': '草稿新标题', 'content': '草稿新正文',
            'version': 1}, headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()['error'], 'version_conflict')
        doc = self._get_doc(doc_id)
        self.assertEqual(doc['content'], '另一端的新正文')

    def test_doc_draft_owner_only(self):
        doc_id = self._mk_public_doc()
        r = self.client.put(f'/api/docs/{doc_id}/draft', json={
            'title': 'x', 'content': 'y', 'base_version': 1},
            headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 403)
        r = self.client.delete(f'/api/docs/{doc_id}/draft',
                               headers=self._hdr(self.t2))
        self.assertEqual(r.status_code, 403)

    def test_ai_draft_compat(self):
        doc_id = self._mk_public_doc()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO doc_drafts (doc_id, content) "
                            "VALUES (%s, %s)", (doc_id, 'AI 草稿正文'))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get(f'/api/docs/{doc_id}/draft',
                            headers=self._hdr(self.t1))
        body = r.get_json()
        self.assertEqual(body['draft'], 'AI 草稿正文')
        self.assertIsNone(body['title'])
        self.assertIsNone(body['base_version'])
        # 既有行为回归：正常 PUT 保存后草稿行被清
        r = self.client.put(f'/api/docs/{doc_id}', json={
            'type': '笔记', 'title': '已发布笔记', 'content': 'AI 草稿正文',
            'version': 1}, headers=self._hdr(self.t1))
        self.assertEqual(r.status_code, 200)
        rows = self._sql("SELECT doc_id FROM doc_drafts WHERE doc_id=%s",
                         (doc_id,))
        self.assertEqual(rows, [])


class DraftBoxTestsWriteOn(DraftBoxTests):
    WRITE = True


class PublishedDraftTestsWriteOn(PublishedDraftTests):
    WRITE = True


if __name__ == '__main__':
    unittest.main()
