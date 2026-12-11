# -*- coding: utf-8 -*-
"""历史版本接口定向测试（2026-12-11）。

doc_versions 每次保存前自动备份旧版，本批补读入口：
列表（折叠连续重复、仅本人）、预览全文、恢复（先备份当前版再写新版）。
写开关两态各跑一遍。
"""
import secrets
import unittest

import resource_read
import resource_write
from db import get_conn


def _mk_user(cur, name):
    cur.execute(
        "INSERT INTO users (username, email, password_hash, nickname, role, points) "
        "VALUES (%s, %s, 'x', %s, 'user', 0)",
        (name, f'{name}@t.local', name))
    uid = cur.lastrowid
    token = secrets.token_hex(16)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class _Base(unittest.TestCase):
    WRITE = False

    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.docs_routes import bp as docs_bp
        app = Flask(__name__)
        app.register_blueprint(docs_bp)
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
                self.u1, self.t1 = _mk_user(cur, 'dv1' + self.tag)
                self.u2, self.t2 = _mk_user(cur, 'dv2' + self.tag)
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
                    cur.execute("DELETE FROM doc_versions WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s,%s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    def _h(self, token):
        return {'Authorization': f'Bearer {token}'}

    def _create(self, title, content):
        r = self.client.post('/api/docs', headers=self._h(self.t1), json={
            'title': title, 'content': content, 'type': '笔记',
            'visibility': 'private'})
        self.assertIn(r.status_code, (200, 201), r.get_json())
        did = r.get_json()['id']
        self.doc_ids.append(did)
        return did

    def _update(self, did, title, content):
        r = self.client.put(f'/api/docs/{did}', headers=self._h(self.t1), json={
            'title': title, 'content': content, 'type': '笔记'})
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_list_preview_restore(self):
        did = self._create('第一版标题', '# 第一章\n旧内容甲')
        self._update(did, '第二版标题', '# 第一章\n新内容乙')
        self._update(did, '第二版标题', '# 第一章\n新内容乙')  # 连着同内容保存
        self._update(did, '第三版标题', '第三版正文丙')

        r = self.client.get(f'/api/docs/{did}/versions', headers=self._h(self.t1))
        self.assertEqual(r.status_code, 200, r.get_json())
        vs = r.get_json()['versions']
        # 三次保存备份了 第一版/第二版/第二版(重复)，折叠后剩两条
        self.assertEqual(len(vs), 2, vs)
        self.assertEqual(vs[0]['title'], '第二版标题')
        self.assertEqual(vs[1]['title'], '第一版标题')
        self.assertIn('旧内容甲', vs[1]['preview'])
        self.assertNotIn('#', vs[1]['preview'])

        # 他人看不到
        r = self.client.get(f'/api/docs/{did}/versions', headers=self._h(self.t2))
        self.assertEqual(r.status_code, 403)
        r = self.client.get(f'/api/docs/{did}/versions/{vs[1]["id"]}',
                            headers=self._h(self.t2))
        self.assertEqual(r.status_code, 403)

        # 预览全文
        r = self.client.get(f'/api/docs/{did}/versions/{vs[1]["id"]}',
                            headers=self._h(self.t1))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['content'], '# 第一章\n旧内容甲')

        # 恢复到第一版：当前第三版先被备份，不丢
        r = self.client.post(
            f'/api/docs/{did}/versions/{vs[1]["id"]}/restore',
            headers=self._h(self.t1))
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['title'], '第一版标题')
        r = self.client.get(f'/api/docs/{did}/versions', headers=self._h(self.t1))
        titles = [v['title'] for v in r.get_json()['versions']]
        self.assertIn('第三版标题', titles)

        # 恢复不存在的版本 404
        r = self.client.post(f'/api/docs/{did}/versions/999999999/restore',
                             headers=self._h(self.t1))
        self.assertEqual(r.status_code, 404)


class TestDocVersionsWriteOff(_Base):
    WRITE = False


class TestDocVersionsWriteOn(_Base):
    WRITE = True


if __name__ == '__main__':
    unittest.main()
