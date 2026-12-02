# -*- coding: utf-8 -*-
"""标签系统：建标签 / 重名幂等 / 校验 400 / 贴多个 / 替换 / 摘掉 /
删标签级联 / 按标签筛 / 别人笔记 404。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_tags.py -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '标签甲')", ('tg-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '标签乙')", ('tg-b-' + suffix,))
            uid_b = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '标签测试笔记一', %s, %s, '# 一\\n正文。', %s, 'private')",
                ('tg-doc-a1-' + suffix, secrets.token_hex(8), uid_a))
            doc_a1 = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '标签测试笔记二', %s, %s, '# 二\\n正文。', %s, 'private')",
                ('tg-doc-a2-' + suffix, secrets.token_hex(8), uid_a))
            doc_a2 = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '标签测试笔记乙', %s, %s, '# 乙\\n正文。', %s, 'private')",
                ('tg-doc-b1-' + suffix, secrets.token_hex(8), uid_b))
            doc_b1 = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {
        'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b,
        'tok_a': tok_a, 'tok_b': tok_b,
        'doc_a1': doc_a1, 'doc_a2': doc_a2, 'doc_b1': doc_b1,
    }


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM note_tags WHERE note_id IN "
                            "(SELECT id FROM docs WHERE user_id=%s)", (uid,))
                cur.execute("DELETE FROM tags WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
            for doc_id in (seed['doc_a1'], seed['doc_a2'], seed['doc_b1']):
                cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
            for uid in (seed['uid_a'], seed['uid_b']):
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class TagsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()  # 建 tags / note_tags 表（幂等）
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    # ── 创建 ──
    def test_create_and_list(self):
        """建标签 + 列表返回，count 初始为 0"""
        r = self.client.post('/api/tags', json={'name': ' 数学 '}, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        tag = r.get_json()['tag']
        self.assertEqual(tag['name'], '数学')  # 去首尾空白
        data = self.client.get('/api/tags', headers=self.h_a).get_json()
        row = next(t for t in data['tags'] if t['id'] == tag['id'])
        self.assertEqual(row['count'], 0)
        # 别人的列表里看不到我的标签
        data_b = self.client.get('/api/tags', headers=self.h_b).get_json()
        self.assertFalse(any(t['id'] == tag['id'] for t in data_b['tags']))
        self.tag_math = tag['id']

    def test_create_duplicate_idempotent(self):
        """重名幂等：返回已有的，不报错、不建第二条"""
        r1 = self.client.post('/api/tags', json={'name': '物理'}, headers=self.h_a)
        r2 = self.client.post('/api/tags', json={'name': '物理'}, headers=self.h_a)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r1.get_json()['tag']['id'], r2.get_json()['tag']['id'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM tags WHERE user_id=%s AND name='物理'",
                            (self.seed['uid_a'],))
                self.assertEqual(cur.fetchone()['c'], 1)
        finally:
            conn.close()

    def test_create_validation(self):
        """空名 400、超 20 字 400"""
        r = self.client.post('/api/tags', json={'name': '   '}, headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/tags', json={'name': 'x' * 21}, headers=self.h_a)
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/tags', json={'name': 'x' * 20}, headers=self.h_a)
        self.assertEqual(r.status_code, 200)

    def test_create_requires_login(self):
        r = self.client.post('/api/tags', json={'name': '未登录'})
        self.assertEqual(r.status_code, 401)

    # ── 贴标签 ──
    def test_set_multiple_and_get(self):
        """一篇笔记贴多个标签；GET 取回；不存在的标签名自动建"""
        r = self.client.post(f"/api/notes/{self.seed['doc_a1']}/tags",
                             json={'tags': ['数学', '高数', '  ' + 'x' * 21]}, headers=self.h_a)
        self.assertEqual(r.status_code, 200, r.data[:300])
        names = [t['name'] for t in r.get_json()['tags']]
        self.assertEqual(names, ['数学', '高数'])  # 超长跳过、按名字正序
        r = self.client.get(f"/api/notes/{self.seed['doc_a1']}/tags", headers=self.h_a)
        self.assertEqual([t['name'] for t in r.get_json()['tags']], ['数学', '高数'])

    def test_set_replace_clears_old(self):
        """替换：旧标签被清掉；count 跟着变"""
        self.client.post(f"/api/notes/{self.seed['doc_a1']}/tags",
                         json={'tags': ['数学', '高数']}, headers=self.h_a)
        r = self.client.post(f"/api/notes/{self.seed['doc_a1']}/tags",
                             json={'tags': ['线代']}, headers=self.h_a)
        self.assertEqual([t['name'] for t in r.get_json()['tags']], ['线代'])
        data = self.client.get('/api/tags', headers=self.h_a).get_json()
        by_name = {t['name']: t['count'] for t in data['tags']}
        self.assertEqual(by_name.get('线代'), 1)
        self.assertEqual(by_name.get('数学', 0), 0)
        self.assertEqual(by_name.get('高数', 0), 0)

    def test_set_dedup_and_cap(self):
        """去重、去空白、最多 10 个"""
        names = [f'标签{i}' for i in range(12)] + ['标签0', '  ', '']
        r = self.client.post(f"/api/notes/{self.seed['doc_a2']}/tags",
                             json={'tags': names}, headers=self.h_a)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()['tags']), 10)

    def test_set_empty_clears_all(self):
        """传空数组 = 摘掉全部标签"""
        self.client.post(f"/api/notes/{self.seed['doc_a2']}/tags",
                         json={'tags': ['临时']}, headers=self.h_a)
        r = self.client.post(f"/api/notes/{self.seed['doc_a2']}/tags",
                             json={'tags': []}, headers=self.h_a)
        self.assertEqual(r.get_json()['tags'], [])
        r = self.client.get(f"/api/notes/{self.seed['doc_a2']}/tags", headers=self.h_a)
        self.assertEqual(r.get_json()['tags'], [])

    def test_other_user_note_404(self):
        """别人的笔记：GET/POST 标签都 404"""
        r = self.client.get(f"/api/notes/{self.seed['doc_b1']}/tags", headers=self.h_a)
        self.assertEqual(r.status_code, 404)
        r = self.client.post(f"/api/notes/{self.seed['doc_b1']}/tags",
                             json={'tags': ['偷贴']}, headers=self.h_a)
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/notes/999999999/tags', headers=self.h_a)
        self.assertEqual(r.status_code, 404)

    # ── 删标签 ──
    def test_delete_tag_cascades(self):
        """删标签级联清掉 note_tags 关联；笔记本身还在"""
        r = self.client.post('/api/tags', json={'name': '待删'}, headers=self.h_a)
        tag_id = r.get_json()['tag']['id']
        self.client.post(f"/api/notes/{self.seed['doc_a1']}/tags",
                         json={'tags': ['待删', '保留']}, headers=self.h_a)
        r = self.client.delete(f'/api/tags/{tag_id}', headers=self.h_a)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json().get('ok'))
        r = self.client.get(f"/api/notes/{self.seed['doc_a1']}/tags", headers=self.h_a)
        self.assertEqual([t['name'] for t in r.get_json()['tags']], ['保留'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM note_tags WHERE tag_id=%s", (tag_id,))
                self.assertEqual(cur.fetchone()['c'], 0)
                cur.execute("SELECT COUNT(*) AS c FROM tags WHERE id=%s", (tag_id,))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()

    def test_delete_other_user_tag_404(self):
        """删别人的标签 404（且标签还在）"""
        r = self.client.post('/api/tags', json={'name': '乙的标签'}, headers=self.h_b)
        tag_id = r.get_json()['tag']['id']
        r = self.client.delete(f'/api/tags/{tag_id}', headers=self.h_a)
        self.assertEqual(r.status_code, 404)
        data = self.client.get('/api/tags', headers=self.h_b).get_json()
        self.assertTrue(any(t['id'] == tag_id for t in data['tags']))
        self.client.delete(f'/api/tags/{tag_id}', headers=self.h_b)
        r = self.client.delete('/api/tags/999999999', headers=self.h_a)
        self.assertEqual(r.status_code, 404)

    # ── 列表筛选 + 列表带标签 ──
    def test_list_filter_by_tag(self):
        """按标签筛：只返回贴了该标签的笔记；列表每篇带 tags 数组"""
        self.client.post(f"/api/notes/{self.seed['doc_a1']}/tags",
                         json={'tags': ['筛子']}, headers=self.h_a)
        rows = self.client.get('/api/docs?scope=mine&tag=筛子', headers=self.h_a).get_json()
        ids = [r['id'] for r in rows]
        self.assertIn(self.seed['doc_a1'], ids)
        self.assertNotIn(self.seed['doc_a2'], ids)
        row = next(r for r in rows if r['id'] == self.seed['doc_a1'])
        self.assertIn('筛子', row['tags'])
        # 不存在的标签名 → 空列表
        rows = self.client.get('/api/docs?scope=mine&tag=不存在的标签', headers=self.h_a).get_json()
        self.assertEqual(rows, [])
        # 不筛时：每篇都有 tags 字段，没标签就是空数组
        rows = self.client.get('/api/docs?scope=mine', headers=self.h_a).get_json()
        row2 = next(r for r in rows if r['id'] == self.seed['doc_a2'])
        self.assertIn('tags', row2)
        self.assertIsInstance(row2['tags'], list)

    def test_list_tags_order(self):
        """GET /api/tags 按 count 倒序、name 正序"""
        self.client.post('/api/tags', json={'name': '乙标签'}, headers=self.h_b)
        self.client.post(f"/api/notes/{self.seed['doc_a1']}/tags",
                         json={'tags': ['热门', '冷门']}, headers=self.h_a)
        self.client.post(f"/api/notes/{self.seed['doc_a2']}/tags",
                         json={'tags': ['热门']}, headers=self.h_a)
        data = self.client.get('/api/tags', headers=self.h_a).get_json()
        by_name = {t['name']: t for t in data['tags']}
        self.assertEqual(by_name['热门']['count'], 2)
        self.assertEqual(by_name['冷门']['count'], 1)
        # 排序：count 大的在前
        counts = [t['count'] for t in data['tags']]
        self.assertEqual(counts, sorted(counts, reverse=True))

    def test_single_doc_carries_tags(self):
        """单篇接口（by-key / by-id）也带 tags：阅读器标签行靠它"""
        self.client.post(f"/api/notes/{self.seed['doc_a1']}/tags",
                         json={'tags': ['单篇']}, headers=self.h_a)
        r = self.client.get(f"/api/docs/{self.seed['doc_a1']}", headers=self.h_a)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json().get('tags'), ['单篇'])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT public_id FROM docs WHERE id=%s", (self.seed['doc_a1'],))
                key = cur.fetchone()['public_id']
        finally:
            conn.close()
        r = self.client.get(f'/api/docs/by-key/{key}', headers=self.h_a)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json().get('tags'), ['单篇'])


if __name__ == '__main__':
    unittest.main()
