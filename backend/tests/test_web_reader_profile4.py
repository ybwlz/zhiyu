# -*- coding: utf-8 -*-
"""2026-12-31 网页阅读页/个人主页四走后端核真：
- 被封禁用户：收藏/点赞列表与阅读热力图对外隐藏（笔记/合集/动态已隐藏，
  这三处漏了），主页简介/喜好/币数不外露（计数已归零、资料没遮）。
- 主页不公开：动态（?user_id=）与按作者合集列表对外隐藏
  （笔记/收藏/热力已隐藏，这两处漏了）。
本人/站长仍可看自己的。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_web_reader_profile4.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class ReaderProfile4Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.viewer, cls.vtok = cls._mkuser('viewer')
        cls.banned, cls.btok = cls._mkuser('banned', banned=1)
        cls.private, cls.ptok = cls._mkuser('private', profile_visible=0)
        cls.author, cls.atok = cls._mkuser('author')
        cls.doc = cls._mkdoc(cls.author, '四走后端样本公开笔记')
        for uid in (cls.banned, cls.private):
            cls._fav_like(uid, cls.doc)
            cls._heat(uid, cls.doc)
            own = cls._mkdoc(uid, '四走后端样本本人笔记%d' % uid)
            cls._series(uid, own)

    @classmethod
    def _mkuser(cls, tag, banned=0, profile_visible=1):
        username = 'rp4-%s-%s' % (tag, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,role,"
                    "bio,interests,points,banned,profile_visible) "
                    "VALUES (%s,'x',%s,'user','样本简介','样本喜好',99,%s,%s)",
                    (username, username, banned, profile_visible))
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
    def _mkdoc(cls, uid, title):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,"
                    "user_id,visibility) VALUES ('数学',%s,%s,%s,'正文',%s,"
                    "'public')",
                    (title, title + secrets.token_hex(3),
                     secrets.token_hex(5), uid))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return did

    @classmethod
    def _fav_like(cls, uid, doc):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_favorites (user_id,doc_id)"
                            " VALUES (%s,%s)", (uid, doc))
                cur.execute("INSERT INTO note_likes (user_id,doc_id)"
                            " VALUES (%s,%s)", (uid, doc))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def _heat(cls, uid, doc):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds)"
                            " VALUES (%s,%s,1800)", (uid, doc))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def _series(cls, uid, doc):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_series (user_id,title,"
                            "description) VALUES (%s,'四走样本合集','x')",
                            (uid,))
                sid = cur.lastrowid
                cur.execute("INSERT INTO note_series_items (series_id,"
                            "doc_id,sort_order) VALUES (%s,%s,0)",
                            (sid, doc))
            conn.commit()
        finally:
            conn.close()
        return sid

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ph = ','.join(['%s'] * len(cls.uids))
                for sql in (
                        "DELETE FROM note_series_items WHERE series_id IN "
                        "(SELECT id FROM note_series WHERE user_id IN (%s))" % ph,
                        "DELETE FROM note_series WHERE user_id IN (%s)" % ph,
                        "DELETE FROM read_logs WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_favorites WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_likes WHERE user_id IN (%s)" % ph,
                        "DELETE FROM docs WHERE user_id IN (%s)" % ph,
                        "DELETE FROM tokens WHERE user_id IN (%s)" % ph,
                        "DELETE FROM users WHERE id IN (%s)" % ph):
                    cur.execute(sql, cls.uids)
            conn.commit()
        finally:
            conn.close()

    def _get(self, path, tok=None):
        headers = {'Authorization': 'Bearer ' + (tok or self.vtok)}
        return self.client.get(path, headers=headers)

    def test_banned_fav_like_heat_hidden_from_others(self):
        for path in ('/api/users/%d/favorites' % self.banned,
                     '/api/users/%d/likes' % self.banned):
            r = self._get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertEqual(r.get_json(), [], path)
            r = self._get(path + '?page=1&limit=20')
            self.assertEqual(r.get_json()['total'], 0, path)
        r = self._get('/api/user/heatmap?uid=%d' % self.banned)
        self.assertEqual(r.get_json()['data'], [])

    def test_banned_profile_fields_masked(self):
        d = self._get('/api/users/%d' % self.banned).get_json()
        self.assertFalse(d.get('bio'))
        self.assertFalse(d.get('interests'))
        self.assertEqual(d.get('points'), 0)
        self.assertEqual(d.get('read_seconds'), 0)

    def test_private_feed_and_series_hidden_from_others(self):
        r = self._get('/api/feed?user_id=%d' % self.private)
        self.assertEqual(r.get_json(), [])
        r = self._get('/api/series?author_id=%d' % self.private)
        self.assertEqual(r.get_json()['data']['total'], 0)

    def test_self_still_sees_own(self):
        r = self._get('/api/users/%d/favorites' % self.banned, self.btok)
        self.assertEqual(len(r.get_json()), 1)
        r = self._get('/api/feed?user_id=%d' % self.private, self.ptok)
        self.assertTrue(len(r.get_json()) > 0)
        r = self._get('/api/series?author_id=%d' % self.private, self.ptok)
        self.assertEqual(r.get_json()['data']['total'], 1)


if __name__ == '__main__':
    unittest.main()
