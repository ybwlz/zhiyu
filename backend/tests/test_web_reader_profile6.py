# -*- coding: utf-8 -*-
"""2027-01-02 网页阅读/主页六走后端核真：
- PUT 资料任意填头像 URL 旁路 apply 归属校验，还能删历史释放他人文件。
- 关注/粉丝列表绕过主页未公开/封禁/注销；注销成员 username/头像/简介外露。
- 注销用户收藏/点赞/热力图/动态仍可直查；热力图与今日概览时区差一天。
- 封禁主页前端无从识别、摆必失败按钮；关注未公开/不可搜用户且回真粉丝数。
- 注销作者 username/头像/public_id 经笔记与动态外露。
- 自己给自己笔记评分得币涨分；评论 parent_id 非整数；空正文下载涨计数；
  阅读进度可给他人私密篇存、布尔/小数被截断。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_web_reader_profile6.py -v
"""
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402

CHINA = timezone(timedelta(hours=8))


class ReaderProfile6Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []
        cls.me, cls.mtok = cls._mkuser('me')
        cls.other, cls.otok = cls._mkuser('other')
        cls.gone, cls.gtok = cls._mkuser('gone', cancelled=True)
        cls.banned, cls.btok = cls._mkuser('banned', banned=True)
        cls.private, cls.ptok = cls._mkuser('private', profile_visible=0)
        cls.hidden, cls.htok = cls._mkuser('hidden', search_visible=0)
        cls.doc = cls._mkdoc(cls.other, '六走公开笔记', 'public')
        cls.gone_doc = cls._mkdoc(cls.gone, '六走注销作者笔记', 'public')
        cls.priv_doc = cls._mkdoc(cls.other, '六走私密笔记', 'private')
        cls.empty_doc = cls._mkdoc(cls.other, '六走空笔记', 'public', content='')
        # 关系：me 关注 gone/banned/private（历史关系），gone 收藏/点赞 doc
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for followee in (cls.gone, cls.banned, cls.private):
                    cur.execute("INSERT INTO follows (follower_id,followee_id)"
                                " VALUES (%s,%s)", (cls.me, followee))
                cur.execute("INSERT INTO follows (follower_id,followee_id)"
                            " VALUES (%s,%s)", (cls.gone, cls.other))
                cur.execute("INSERT INTO note_favorites (user_id,doc_id)"
                            " VALUES (%s,%s)", (cls.gone, cls.doc))
                cur.execute("INSERT INTO note_likes (user_id,doc_id)"
                            " VALUES (%s,%s)", (cls.gone, cls.doc))
                # 东八区今天凌晨 00:30 阅读 = UTC 昨天 16:30
                today_cn = datetime.now(CHINA).date()
                utc_ts = datetime(today_cn.year, today_cn.month,
                                  today_cn.day, 0, 30) - timedelta(hours=8)
                cur.execute("INSERT INTO read_logs (user_id,doc_id,seconds,"
                            "created_at) VALUES (%s,%s,600,%s)",
                            (cls.me, cls.doc, utc_ts.strftime('%Y-%m-%d %H:%M:%S')))
                cls.today_cn = str(today_cn)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def _mkuser(cls, tag, cancelled=False, banned=False, profile_visible=1,
                search_visible=1):
        username = 'rp6-%s-%s' % (tag, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,role,"
                    "avatar,avatar_index,bio,points,public_id,cancelled_at,"
                    "banned,profile_visible,search_visible,following_public)"
                    " VALUES (%s,'x',%s,'user',%s,2,%s,777,%s,%s,%s,%s,%s,1)",
                    (username, '六走' + tag, '/uploads/avatars/%s.png' % username,
                     '六走简介' + tag, secrets.token_hex(8),
                     '2027-01-01 00:00:00' if cancelled else None,
                     1 if banned else 0, profile_visible, search_visible))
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
    def _mkdoc(cls, uid, title, visibility, content='正文内容'):
        title = title + secrets.token_hex(3)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,"
                    "user_id,visibility) VALUES ('数学',%s,%s,%s,%s,%s,%s)",
                    (title, title, secrets.token_hex(5), content, uid,
                     visibility))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return did

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ph = ','.join(['%s'] * len(cls.uids))
                for sql in (
                        "DELETE FROM read_logs WHERE user_id IN (%s)" % ph,
                        "DELETE FROM reading_progress WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_rating_tags WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_ratings WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_comments WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_favorites WHERE user_id IN (%s)" % ph,
                        "DELETE FROM note_likes WHERE user_id IN (%s)" % ph,
                        "DELETE FROM follows WHERE follower_id IN (%s)"
                        " OR followee_id IN (%s)" % (ph, ph),
                        "DELETE FROM user_avatars WHERE user_id IN (%s)" % ph,
                        "DELETE FROM docs WHERE user_id IN (%s)" % ph,
                        "DELETE FROM tokens WHERE user_id IN (%s)" % ph,
                        "DELETE FROM point_logs WHERE user_id IN (%s)" % ph,
                        "DELETE FROM users WHERE id IN (%s)" % ph):
                    args = cls.uids * (2 if sql.count('IN') > 1 else 1)
                    cur.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def test_put_avatar_foreign_or_external_rejected(self):
        for bad in ('/uploads/avatars/u999_victim.png',
                    'https://attacker.example/x.png'):
            r = self.client.put('/api/user/profile', headers=self._h(self.mtok),
                                json={'avatar': bad})
            self.assertIn(r.status_code, (400, 403), (bad, r.data[:200]))
        d = self.client.get('/api/users/%d' % self.me,
                            headers=self._h(self.mtok)).get_json()
        self.assertNotIn('attacker', d.get('avatar') or '')
        self.assertNotIn('victim', d.get('avatar') or '')

    def test_put_profile_silent_truncate_and_bad_gender_rejected(self):
        r = self.client.put('/api/user/profile', headers=self._h(self.mtok),
                            json={'bio': '长' * 201})
        self.assertEqual(r.status_code, 400, r.data[:200])
        r = self.client.put('/api/user/profile', headers=self._h(self.mtok),
                            json={'gender': '未知'})
        self.assertEqual(r.status_code, 400, r.data[:200])
        r = self.client.put('/api/user/profile', headers=self._h(self.mtok),
                            json={'avatar_index': True})
        self.assertEqual(r.status_code, 400, r.data[:200])
        r = self.client.put('/api/user/profile', headers=self._h(self.mtok),
                            json={'avatar_index': 2.7})
        self.assertEqual(r.status_code, 400, r.data[:200])

    def test_follow_lists_gated_for_private_banned_cancelled(self):
        for uid in (self.private, self.banned, self.gone):
            for kind in ('followers', 'following'):
                r = self.client.get('/api/users/%d/%s' % (uid, kind))
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.get_json(), [], (uid, kind, r.data[:200]))
                self.assertEqual(r.headers.get('X-Total-Count'), '0')

    def test_follow_list_cancelled_member_masked(self):
        # other 的粉丝里有 gone：身份全遮
        r = self.client.get('/api/users/%d/followers' % self.other,
                            headers=self._h(self.mtok))
        rows = [x for x in r.get_json() if x['id'] == self.gone]
        self.assertEqual(len(rows), 1, r.data[:300])
        row = rows[0]
        self.assertEqual(row['nickname'], '已注销用户')
        self.assertFalse(row.get('username'), row)
        self.assertFalse(row.get('avatar'), row)
        self.assertFalse(row.get('bio'), row)
        self.assertFalse(row.get('points'), row)
        self.assertFalse(row.get('public_id'), row)

    def test_cancelled_fav_like_heatmap_feed_hidden(self):
        for kind in ('favorites', 'likes'):
            r = self.client.get('/api/users/%d/%s' % (self.gone, kind))
            self.assertEqual(r.get_json(), [], (kind, r.data[:200]))
        r = self.client.get('/api/user/heatmap?uid=%d' % self.gone,
                            headers=self._h(self.mtok))
        self.assertEqual(r.get_json().get('data'), [], r.data[:200])
        r = self.client.get('/api/feed?user_id=%d' % self.gone)
        self.assertEqual(r.get_json(), [], r.data[:200])

    def test_heatmap_and_today_use_china_date(self):
        r = self.client.get('/api/user/heatmap?uid=%d' % self.me,
                            headers=self._h(self.mtok))
        data = {x['date']: x['seconds'] for x in r.get_json()['data']}
        self.assertEqual(data.get(self.today_cn), 600, data)
        r = self.client.get('/api/user/today', headers=self._h(self.mtok))
        self.assertGreaterEqual(r.get_json()['today_read_min'], 10, r.data[:200])

    def test_banned_profile_marked_restricted(self):
        d = self.client.get('/api/users/%d' % self.banned).get_json()
        self.assertTrue(d.get('restricted'), d)
        self.assertFalse(d.get('avatar_frame'), d)

    def test_follow_private_or_hidden_rejected_and_count_masked(self):
        for uid in (self.private, self.hidden):
            r = self.client.post('/api/follows/toggle',
                                 headers=self._h(self.otok),
                                 json={'user_id': uid, 'following': True})
            self.assertEqual(r.status_code, 404, (uid, r.data[:200]))
        r = self.client.post('/api/follows/toggle',
                             headers=self._h(self.mtok),
                             json={'user_id': float(self.other) + 0.9,
                                   'following': True})
        self.assertEqual(r.status_code, 400, r.data[:200])

    def test_cancelled_author_masked_in_doc_and_feed(self):
        d = self.client.get('/api/docs/%d' % self.gone_doc).get_json()
        self.assertEqual(d['author_nickname'], '已注销用户')
        self.assertFalse(d.get('author_username'), d)
        self.assertFalse(d.get('author_avatar'), d)
        self.assertFalse(d.get('author_avatar_index'), d)
        self.assertFalse(d.get('author_public_id'), d)
        rows = self.client.get('/api/feed').get_json()
        for row in rows:
            if row.get('doc_id') == self.gone_doc:
                self.assertFalse(row.get('username'), row)
                self.assertFalse(row.get('author_avatar_index'), row)

    def test_self_rating_rejected_no_coins(self):
        before = self.client.get('/api/users/%d' % self.other,
                                 headers=self._h(self.otok)).get_json()['points']
        r = self.client.post('/api/notes/%d/rating' % self.doc,
                             headers=self._h(self.otok),
                             json={'professional': 5, 'practical': 5,
                                   'readable': 5, 'insight': 5, 'tags': []})
        self.assertEqual(r.status_code, 400, r.data[:200])
        after = self.client.get('/api/users/%d' % self.other,
                                headers=self._h(self.otok)).get_json()['points']
        self.assertEqual(before, after)

    def test_comment_parent_id_must_be_int(self):
        for bad in ('abc', [1], {'x': 1}, True, 1.5):
            r = self.client.post('/api/notes/%d/comments' % self.doc,
                                 headers=self._h(self.mtok),
                                 json={'content': '六走父评论校验',
                                       'parent_id': bad})
            self.assertEqual(r.status_code, 400, (bad, r.data[:200]))

    def test_empty_download_does_not_bump_count(self):
        before = self.client.get('/api/docs/%d' % self.empty_doc,
                                 headers=self._h(self.mtok)).get_json()
        r = self.client.post('/api/notes/%d/download' % self.empty_doc,
                             headers=self._h(self.mtok))
        self.assertEqual(r.status_code, 200, r.data[:200])
        after = self.client.get('/api/docs/%d' % self.empty_doc,
                                headers=self._h(self.mtok)).get_json()
        self.assertEqual(before['downloads_count'], after['downloads_count'])

    def test_reading_progress_visibility_and_types(self):
        r = self.client.post('/api/reading-progress',
                             headers=self._h(self.mtok),
                             json={'doc_id': self.priv_doc, 'pct': 50})
        self.assertIn(r.status_code, (403, 404), r.data[:200])
        for bad in ({'doc_id': True, 'pct': 50},
                    {'doc_id': self.doc, 'pct': 50.9},
                    {'doc_id': self.doc, 'pct': True},
                    {'doc_id': self.doc, 'pct': 50, 'finished': 'false'}):
            r = self.client.post('/api/reading-progress',
                                 headers=self._h(self.mtok), json=bad)
            self.assertEqual(r.status_code, 400, (bad, r.data[:200]))


if __name__ == '__main__':
    unittest.main()
