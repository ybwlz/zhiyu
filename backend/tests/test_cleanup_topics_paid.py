# -*- coding: utf-8 -*-
"""下线话题 + 付费文档（2026-12-12）：话题/购买接口不存在，
原收费仅预览笔记全文可见可下载，新建传价归零。"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app
from tests.test_series import _seed_users


class CleanupTopicsPaidTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db(); cls.client = app.test_client()
        cls.users = _seed_users(); cls.a, cls.atok = cls.users['a']; cls.b, cls.btok = cls.users['b']
        suffix = secrets.token_hex(6)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 存量收费仅预览笔记（迁移归零前形态）：正文 >500 字
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, user_id, "
                    "visibility, price, preview_only) VALUES ('笔记','原收费笔记',%s,%s,%s,%s,'public',5,1)",
                    ('pay-' + suffix, 'pay' + suffix, '长' * 800, cls.a))
                cls.doc = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM docs WHERE user_id IN (%s,%s)", (cls.a, cls.b))
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s,%s)", (cls.a, cls.b))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)", (cls.a, cls.b))
            conn.commit()
        finally:
            conn.close()

    def test_topics_and_purchase_gone(self):
        h = {'Authorization': 'Bearer ' + self.btok}
        self.assertEqual(self.client.get('/api/topics').status_code, 404)
        self.assertEqual(self.client.post('/api/topics', json={'title': 'x'}, headers=h).status_code, 404)
        self.assertEqual(self.client.post(f'/api/docs/{self.doc}/purchase', headers=h).status_code, 404)

    def test_former_paywall_full_text_and_download(self):
        h = {'Authorization': 'Bearer ' + self.btok}
        r = self.client.get(f'/api/docs/{self.doc}', headers=h)
        self.assertEqual(r.status_code, 200, r.data[:200])
        body = r.get_json()
        content = (body.get('data') or body).get('content') or ''
        self.assertEqual(len(content), 800)  # 不再截 500 字预览
        r = self.client.post(f'/api/notes/{self.doc}/download', headers=h)
        self.assertEqual(r.status_code, 200, r.data[:200])

    def test_create_with_price_forced_zero(self):
        h = {'Authorization': 'Bearer ' + self.atok}
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': '传价新建', 'content': '正文', 'visibility': 'public',
            'price': 99, 'preview_only': 1}, headers=h)
        self.assertIn(r.status_code, (200, 201), r.data[:200])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT price, preview_only FROM docs WHERE user_id=%s AND title='传价新建'", (self.a,))
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertEqual((row['price'], row['preview_only']), (0, 0))


if __name__ == '__main__':
    unittest.main()
