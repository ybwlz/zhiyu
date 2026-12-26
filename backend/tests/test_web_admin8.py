# -*- coding: utf-8 -*-
"""管理后台第八刀后端：自定义宠物审核搜索 + 仪表盘待审宠物数口径。
跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest tests/test_web_admin8.py -v
"""
import os
import secrets
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DB_HOST', '127.0.0.1')

from werkzeug.security import generate_password_hash  # noqa: E402

import custom_pets  # noqa: E402
from app import app  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from tests.test_custom_pet import make_package  # noqa: E402


class WebAdmin8Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(3)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for tag, role in (('author', 'user'), ('admin', 'admin')):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " email, email_verified, public_id, role)"
                        " VALUES (%s,%s,%s,%s,1,%s,%s)",
                        (f'wa8-{tag}-{cls.suffix}',
                         generate_password_hash('x'), f'第八刀{tag}',
                         f'wa8-{tag}-{cls.suffix}@example.com',
                         secrets.token_hex(8), role))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at)"
                        " VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[tag] = {'id': uid, 'role': role,
                                      'headers': {'Authorization': 'Bearer ' + tok}}
            conn.commit()
        finally:
            conn.close()
        manifest, sprites = make_package(f'custom_wa8_{cls.suffix}',
                                         default_name='第八刀宠')
        r = custom_pets.submit_package(cls.users['author']['id'],
                                       manifest, sprites)
        assert 'error' not in r, r
        cls.pid = manifest['id']

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT pet_id FROM custom_pets WHERE author_id=%s",
                            (cls.users['author']['id'],))
                for r in cur.fetchall():
                    shutil.rmtree(os.path.join(custom_pets.UPLOAD_ROOT,
                                               r['pet_id']),
                                  ignore_errors=True)
                for u in cls.users.values():
                    for t, col in (('custom_pets', 'author_id'),
                                   ('tokens', 'user_id')):
                        cur.execute(f"DELETE FROM {t} WHERE {col}=%s",
                                    (u['id'],))
                    cur.execute("DELETE FROM users WHERE id=%s", (u['id'],))
            conn.commit()
        finally:
            conn.close()

    def test_search_by_name_and_author(self):
        admin = self.users['admin']['headers']
        for q in ('第八刀宠', f'wa8-author-{self.suffix}', self.pid):
            r = self.client.get('/api/admin/custom-pets',
                                query_string={'status': 'pending_review',
                                              'q': q}, headers=admin)
            self.assertEqual(r.status_code, 200, r.data)
            self.assertIn(self.pid,
                          [i['id'] for i in r.get_json()['items']], q)
        r = self.client.get('/api/admin/custom-pets',
                            query_string={'status': 'pending_review',
                                          'q': '绝不存在的名字xyz'},
                            headers=admin)
        self.assertEqual(r.get_json()['total'], 0)

    def test_stats_custom_pet_pending_matches_queue(self):
        admin = self.users['admin']['headers']
        r = self.client.get('/api/admin/stats', headers=admin)
        self.assertEqual(r.status_code, 200, r.data)
        stats = r.get_json()
        self.assertIn('custom_pet_pending', stats)
        q = self.client.get('/api/admin/custom-pets',
                            query_string={'status': 'pending_review',
                                          'size': 1}, headers=admin)
        self.assertEqual(stats['custom_pet_pending'],
                         q.get_json()['total'])

    def test_moderator_with_audit_may_view_pending_sprite(self):
        import signed_uploads
        rel = f'custom_pets/{self.pid}/1.0.0/sprites/idle_01.png'
        mod = {'id': 999999, 'role': 'moderator',
               'admin_perms': '["audit"]'}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.assertTrue(
                    signed_uploads.user_may_access(cur, rel, mod))
                mod2 = {'id': 999999, 'role': 'moderator',
                        'admin_perms': '["coins"]'}
                self.assertFalse(
                    signed_uploads.user_may_access(cur, rel, mod2))
        finally:
            conn.close()

    def test_unauthenticated_401_not_404(self):
        r = self.client.get('/api/admin/custom-pets')
        self.assertEqual(r.status_code, 401)


if __name__ == '__main__':
    unittest.main()
