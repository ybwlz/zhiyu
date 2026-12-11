# -*- coding: utf-8 -*-
"""广场分页后端参数（2026-12-11 未开功能全开）：GET /api/docs 可选
page/limit 分页。带参数时响应仍是裸列表（老客户端不破），总数与
是否还有下一页走 X-Total-Count / X-Has-More 头；不带参数行为不变。

跑法（backend 目录）：venv/bin/python -m pytest tests/test_docs_pagination.py -v
连本地 MariaDB 开发库，用完清理自建数据；不要在生产库跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class DocsPaginationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        cls.type_name = '分页测' + cls.suffix
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname) "
                    "VALUES (%s, 'x', '分页测')",
                    ('paging-' + cls.suffix,))
                cls.uid = cur.lastrowid
                cls.doc_ids = []
                for i in range(5):
                    s = secrets.token_hex(6)
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, "
                        "content, user_id, visibility) VALUES "
                        "(%s, %s, %s, %s, '正文', %s, 'public')",
                        (cls.type_name, '分页第%d篇' % (i + 1),
                         'paging-' + s, 'pg' + s, cls.uid))
                    cls.doc_ids.append(cur.lastrowid)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _get(self, qs):
        return self.client.get(
            '/api/docs?scope=public&type=%s%s' % (self.type_name, qs))

    def test_no_params_unchanged(self):
        r = self._get('')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()), 5)

    def test_page_limit_and_headers(self):
        r1 = self._get('&page=1&limit=2')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(len(r1.get_json()), 2)
        self.assertEqual(r1.headers.get('X-Total-Count'), '5')
        self.assertEqual(r1.headers.get('X-Has-More'), '1')
        r3 = self._get('&page=3&limit=2')
        self.assertEqual(len(r3.get_json()), 1)
        self.assertEqual(r3.headers.get('X-Has-More'), '0')
        ids = [d['id'] for d in r1.get_json()] + \
            [d['id'] for d in self._get('&page=2&limit=2').get_json()] + \
            [d['id'] for d in r3.get_json()]
        self.assertEqual(sorted(ids), sorted(self.doc_ids))

    def test_limit_clamped_and_bad_page_400(self):
        r = self._get('&page=1&limit=999')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get('X-Limit'), '100')
        self.assertEqual(self._get('&page=abc').status_code, 400)
        self.assertEqual(self._get('&limit=0').status_code, 400)


if __name__ == '__main__':
    unittest.main()
