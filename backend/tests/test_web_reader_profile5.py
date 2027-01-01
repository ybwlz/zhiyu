# -*- coding: utf-8 -*-
"""2027-01-01 网页阅读页/个人主页五走后端核真：
- 性别/生日/地区编辑页明说「仅自己可见」，主页接口却原样回给他人/游客。
- 评分传非数字/小数/布尔直接 500 或被截断成星数，应明说 400。
- 已注销用户的评论昵称遮了，username/头像还露着（主页口径是全遮）。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_web_reader_profile5.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class ReaderProfile5Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.viewer, cls.vtok = cls._mkuser('viewer')
        cls.target, cls.ttok = cls._mkuser('target', private_fields=True)
        cls.gone, cls.gtok = cls._mkuser('gone', cancelled=True)
        cls.doc = cls._mkdoc(cls.target)
        cls._comment(cls.gone, cls.doc, '五走样本注销评论')

    @classmethod
    def _mkuser(cls, tag, private_fields=False, cancelled=False):
        username = 'rp5-%s-%s' % (tag, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,role,"
                    "avatar,gender,birthday,region,cancelled_at) VALUES "
                    "(%s,'x',%s,'user','/uploads/rp5.png',%s,%s,%s,%s)",
                    (username, username,
                     '女' if private_fields else None,
                     '2000-01-02' if private_fields else None,
                     '贵州 · 贵阳' if private_fields else None,
                     '2027-01-01 00:00:00' if cancelled else None))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at)"
                            " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok

    @classmethod
    def _mkdoc(cls, uid):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                title = '五走后端样本公开笔记' + secrets.token_hex(3)
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,"
                    "user_id,visibility) VALUES ('数学',%s,%s,%s,'正文',%s,"
                    "'public')",
                    (title, title, secrets.token_hex(5), uid))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return did

    @classmethod
    def _comment(cls, uid, doc, content):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_comments (doc_id,user_id,"
                            "content) VALUES (%s,%s,%s)", (doc, uid, content))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ph = ','.join(['%s'] * len(cls.uids))
                for sql in (
                        "DELETE FROM note_ratings WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_rating_tags WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_comments WHERE user_id IN (%s)" % ph,
                        "DELETE FROM docs WHERE user_id IN (%s)" % ph,
                        "DELETE FROM tokens WHERE user_id IN (%s)" % ph,
                        "DELETE FROM users WHERE id IN (%s)" % ph):
                    cur.execute(sql, cls.uids)
            conn.commit()
        finally:
            conn.close()

    def _get(self, path, tok=None):
        headers = {'Authorization': 'Bearer ' + tok} if tok else {}
        return self.client.get(path, headers=headers)

    def test_private_fields_not_leaked_to_others_or_guest(self):
        for tok in (self.vtok, None):
            d = self._get('/api/users/%d' % self.target, tok).get_json()
            self.assertFalse(d.get('gender'), d)
            self.assertFalse(d.get('birthday'), d)
            self.assertFalse(d.get('region'), d)
        d = self._get('/api/users/%d' % self.target, self.ttok).get_json()
        self.assertEqual(d.get('gender'), '女')
        self.assertTrue(str(d.get('birthday')).startswith('2000-01-02'))
        self.assertEqual(d.get('region'), '贵州 · 贵阳')

    def test_rating_rejects_non_integer_stars(self):
        url = '/api/notes/%d/rating' % self.doc
        headers = {'Authorization': 'Bearer ' + self.vtok}
        base = {'professional': 5, 'practical': 4, 'readable': 4,
                'insight': 4, 'tags': []}
        for bad in ('abc', 3.9, True, [5], {'v': 5}):
            r = self.client.post(url, json={**base, 'professional': bad},
                                 headers=headers)
            self.assertEqual(r.status_code, 400, (bad, r.get_json()))
        r = self.client.post(url, json={**base, 'tags': '简洁明了'},
                             headers=headers)
        self.assertEqual(r.status_code, 400, r.get_json())
        r = self.client.post(url, json=base, headers=headers)
        self.assertEqual(r.status_code, 200, r.get_json())

    def test_cancelled_commenter_identity_masked(self):
        r = self._get('/api/notes/%d/comments?limit=30&offset=0' % self.doc)
        items = r.get_json()['items']
        mine = [c for c in items if c['content'] == '五走样本注销评论']
        self.assertEqual(len(mine), 1)
        c = mine[0]
        self.assertEqual(c['nickname'], '已注销用户')
        self.assertFalse(c.get('username'), c)
        self.assertFalse(c.get('avatar'), c)


if __name__ == '__main__':
    unittest.main()
