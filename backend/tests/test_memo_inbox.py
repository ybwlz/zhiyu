# -*- coding: utf-8 -*-
"""随手记收件箱第一片：快速记一条 -> 收件箱列表 -> 归档/整理成笔记/删除。

与草稿箱分工：草稿是没写完的笔记（进编辑器续编）；随手记是碎片，
先扔进收件箱，之后再决定归档、删掉，还是整理成一篇正式笔记。
"""
import secrets
import unittest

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


class MemoInboxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.memo_routes import bp as memo_bp
        app = Flask(__name__)
        app.register_blueprint(memo_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = str(abs(hash(self.id())) % 100000)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, 'memo1' + self.tag)
                self.u2, self.t2 = _mk_user(cur, 'memo2' + self.tag)
            conn.commit()
        finally:
            conn.close()
        self.doc_ids = []

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in self.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                cur.execute("DELETE FROM memo_items WHERE user_id IN (%s, %s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)",
                            (self.u1, self.u2))
                cur.execute("DELETE FROM users WHERE id IN (%s, %s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    def _h(self, token):
        return {'Authorization': f'Bearer {token}'}

    def test_unauthenticated_401(self):
        self.assertEqual(self.client.get('/api/memos').status_code, 401)
        self.assertEqual(
            self.client.post('/api/memos', json={'content': 'x'}).status_code,
            401)

    def test_quick_capture_list_archive_convert_delete(self):
        h = self._h(self.t1)
        # 空内容不落库
        r = self.client.post('/api/memos', json={'content': '  '}, headers=h)
        self.assertEqual(r.status_code, 400)

        r = self.client.post('/api/memos',
                             json={'content': '明天问老师傅里叶变换的边界条件'},
                             headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        mid = r.get_json()['memo']['id']
        r = self.client.post('/api/memos',
                             json={'content': '买一本信号与系统习题集'},
                             headers=h)
        mid2 = r.get_json()['memo']['id']

        r = self.client.get('/api/memos', headers=h)
        body = r.get_json()
        self.assertEqual(body['inbox_count'], 2)
        self.assertEqual(body['archived_count'], 0)
        contents = [m['content'] for m in body['memos']]
        self.assertIn('明天问老师傅里叶变换的边界条件', contents)

        # 归档后不在收件箱、在已归档里
        r = self.client.patch(f'/api/memos/{mid2}',
                              json={'status': 'archived'}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        body = self.client.get('/api/memos', headers=h).get_json()
        self.assertEqual([m['id'] for m in body['memos']], [mid])
        body = self.client.get('/api/memos?status=archived',
                               headers=h).get_json()
        self.assertEqual([m['id'] for m in body['memos']], [mid2])

        # 他人看不到、动不了
        h2 = self._h(self.t2)
        self.assertEqual(
            self.client.get('/api/memos', headers=h2).get_json()['memos'], [])
        self.assertEqual(self.client.patch(
            f'/api/memos/{mid}', json={'status': 'archived'},
            headers=h2).status_code, 404)
        self.assertEqual(
            self.client.delete(f'/api/memos/{mid}', headers=h2).status_code,
            404)

        # 整理成笔记：建私密正式笔记、随手记消失、重复整理 404
        r = self.client.post(f'/api/memos/{mid}/convert', json={}, headers=h)
        self.assertEqual(r.status_code, 200, r.get_json())
        doc_id = r.get_json()['id']
        self.doc_ids.append(doc_id)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT title, content, visibility FROM docs "
                            "WHERE id=%s", (doc_id,))
                row = cur.fetchone()
                if row is None:  # resources 写重定向开时正文在 resources
                    cur.execute("SELECT title, content, visibility FROM "
                                "resources WHERE id=%s", (doc_id,))
                    row = cur.fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row)
        self.assertIn('傅里叶', row['content'])
        self.assertEqual(row['visibility'], 'private')
        self.assertEqual(self.client.post(
            f'/api/memos/{mid}/convert', json={}, headers=h).status_code, 404)
        body = self.client.get('/api/memos', headers=h).get_json()
        self.assertEqual(body['inbox_count'], 0)

        # 删除归档条
        self.assertEqual(
            self.client.delete(f'/api/memos/{mid2}', headers=h).status_code,
            200)
        body = self.client.get('/api/memos?status=archived',
                               headers=h).get_json()
        self.assertEqual(body['memos'], [])


if __name__ == '__main__':
    unittest.main()
