# -*- coding: utf-8 -*-
"""后端接口权限与私密泄露深走（2026-12-26）。

核真成立的真问题（先红后绿）：
①无主私密笔记进 mixed 列表/搜索（标题+正文预览泄露，与详情 admin-only 口径冲突）
②评分接口不查可见性：私密/回收站笔记可查评分、可越权评分得币
③更新日志评论不查可见性：私密/回收站笔记评论正文+标题给游客；动态流回收站标题泄露
④批注/旧墨迹列表不查回收站：已删公开笔记批注仍公开
⑤管理员隐藏合集可经 by-doc/collect/follow 绕过
⑥公开引用判定不查回收站/隐藏合集：已删笔记图、隐藏合集封面无签名可读
⑦头像/封面只查扩展名不查魔数（伪图片落盘进天生公开目录）
⑧找回密码后 MCP 令牌不失效（盗号恢复后外部接入仍可用）
⑨关注/粉丝列表回对方 bio/币数不看主页隐私；搜人回已注销昵称
⑩公开 site-config 全表回（未来内部键会跟着泄露），只回备案白名单
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_security_1226.py -v
"""
import io
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from werkzeug.security import generate_password_hash  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
import routes.auth_routes as auth_routes  # noqa: E402


class BeSecurityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.sfx = secrets.token_hex(4)
        cls.secret = 'SECMARK-' + cls.sfx
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.users = {}
                for name, role in (('owner', 'user'), ('other', 'user'),
                                   ('admin', 'admin'), ('mod', 'moderator')):
                    uname = 'bsec-%s-%s' % (name, cls.sfx)
                    cur.execute(
                        "INSERT INTO users (username,password_hash,nickname,role,email,"
                        "email_verified,public_id,bio,points,profile_visible) "
                        "VALUES (%s,%s,%s,%s,%s,1,%s,%s,777,%s)",
                        (uname, generate_password_hash('Pass12345'),
                         '安全' + name, role, uname + '@example.com',
                         secrets.token_hex(8), 'bio-' + cls.secret,
                         0 if name == 'owner' else 1))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                                "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
                owner = cls.users['owner'][0]
                cls.docs = {}
                specs = (
                    ('priv', owner, 'private', None),
                    ('pub', owner, 'public', None),
                    ('trashed', owner, 'public', 'NOW()'),
                    ('syspriv', None, 'private', None),
                )
                for key, uid, vis, trash in specs:
                    cur.execute(
                        "INSERT INTO docs (user_id,title,slug,public_id,content,"
                        "visibility,type,cover,trashed_at) VALUES "
                        "(%s,%s,%s,%s,%s,%s,'note',%s," +
                        (trash if trash else 'NULL') + ")",
                        (uid, 'bsec-%s-%s' % (key, cls.sfx),
                         'bsec-%s-%s' % (key, cls.sfx), secrets.token_hex(8),
                         '正文 ' + cls.secret + ' ' + key, vis,
                         '/uploads/images/bsec-%s-%s.png' % (key, cls.sfx)))
                    cls.docs[key] = cur.lastrowid
                # 私密/回收站笔记上的评论（更新日志泄露面）
                for key in ('priv', 'trashed'):
                    cur.execute(
                        "INSERT INTO note_comments (doc_id,user_id,content) "
                        "VALUES (%s,%s,%s)",
                        (cls.docs[key], owner, '评论' + cls.secret + key))
                # 回收站笔记的批注/墨迹
                cur.execute(
                    "INSERT INTO note_annotations (doc_id,user_id,strokes,kind,"
                    "note_text,audit_status) VALUES (%s,%s,'[]','note',%s,'approved')",
                    (cls.docs['trashed'], owner, '批注' + cls.secret))
                cur.execute(
                    "INSERT INTO note_inks (note_id,user_id,block_id,strokes) "
                    "VALUES (%s,%s,%s,'[]')",
                    (cls.docs['trashed'], owner, 'blk-' + cls.sfx))
                # 管理员隐藏合集 + 公开章节
                cur.execute(
                    "INSERT INTO note_series (user_id,title,cover,description,hidden) "
                    "VALUES (%s,%s,%s,%s,1)",
                    (owner, '隐藏合集' + cls.secret,
                     '/uploads/images/bsec-series-%s.png' % cls.sfx,
                     '简介' + cls.secret))
                cls.series_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO note_series_items (series_id,doc_id,sort_order) "
                    "VALUES (%s,%s,0)", (cls.series_id, cls.docs['pub']))
                # 粉丝关系：other 关注 owner（owner 主页不公开）
                cur.execute("INSERT INTO follows (follower_id,followee_id) "
                            "VALUES (%s,%s)",
                            (cls.users['other'][0], owner))
                cur.execute("INSERT INTO follows (follower_id,followee_id) "
                            "VALUES (%s,%s)",
                            (owner, cls.users['other'][0]))
                # site_config 内部键
                cur.execute("INSERT INTO site_config (k,v) VALUES (%s,%s) "
                            "ON DUPLICATE KEY UPDATE v=VALUES(v)",
                            ('bsec_internal_' + cls.sfx, cls.secret))
                # MCP 令牌（找回密码后应失效）
                cur.execute(
                    "INSERT INTO mcp_tokens (user_id,name,token_hash,token_prefix) "
                    "VALUES (%s,'t',%s,'x')",
                    (cls.users['other'][0], secrets.token_hex(16)))
                cls.mcp_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                uids = [u for u, _ in cls.users.values()]
                ph = ','.join(['%s'] * len(uids))
                dids = list(cls.docs.values())
                dph = ','.join(['%s'] * len(dids))
                cur.execute("DELETE FROM note_series_items WHERE series_id=%s",
                            (cls.series_id,))
                cur.execute("DELETE FROM note_series WHERE id=%s", (cls.series_id,))
                for t, col in (('note_comments', 'doc_id'),
                               ('note_annotations', 'doc_id'),
                               ('note_inks', 'note_id'),
                               ('note_ratings', 'doc_id'),
                               ('note_rating_tags', 'doc_id')):
                    cur.execute("DELETE FROM %s WHERE %s IN (%s)" % (t, col, dph), dids)
                cur.execute("DELETE FROM docs WHERE id IN (%s)" % dph, dids)
                cur.execute("DELETE FROM follows WHERE follower_id IN (%s) "
                            "OR followee_id IN (%s)" % (ph, ph), uids + uids)
                cur.execute("DELETE FROM site_config WHERE k=%s",
                            ('bsec_internal_' + cls.sfx,))
                cur.execute("DELETE FROM mcp_tokens WHERE user_id IN (%s)" % ph, uids)
                cur.execute("DELETE FROM point_logs WHERE user_id IN (%s)" % ph, uids)
                cur.execute("DELETE FROM tokens WHERE user_id IN (%s)" % ph, uids)
                cur.execute("DELETE FROM users WHERE id IN (%s)" % ph, uids)
            conn.commit()
        finally:
            conn.close()

    def _h(self, name):
        return {'Authorization': 'Bearer ' + self.users[name][1]}

    def test_01_system_private_not_in_mixed_list_or_search(self):
        for headers in (None, self._h('other')):
            kw = {'headers': headers} if headers else {}
            r = self.client.get('/api/docs?scope=mixed&limit=100', **kw)
            self.assertNotIn(('bsec-syspriv-' + self.sfx).encode(), r.data)
            r = self.client.get('/api/search?q=' + self.secret, **kw)
            self.assertNotIn(b'syspriv', r.data)
            self.assertNotIn(b'bsec-priv', r.data)

    def test_02_rating_requires_visible_doc(self):
        for key in ('priv', 'trashed'):
            r = self.client.get('/api/notes/%d/rating' % self.docs[key])
            self.assertIn(r.status_code, (403, 404), (key, r.data[:200]))
            r = self.client.post(
                '/api/notes/%d/rating' % self.docs[key],
                json={'professional': 5, 'practical': 5, 'readable': 5,
                      'insight': 5}, headers=self._h('other'))
            self.assertIn(r.status_code, (403, 404), (key, r.data[:200]))
        r = self.client.get('/api/notes/%d/rating' % self.docs['pub'])
        self.assertEqual(r.status_code, 200)

    def test_03_changelog_and_feed_no_private_or_trashed(self):
        r = self.client.get('/api/changelog?days=7')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(self.secret.encode(), r.data)
        r = self.client.get('/api/feed')
        self.assertNotIn(('bsec-trashed-' + self.sfx).encode(), r.data)
        self.assertNotIn(self.secret.encode(), r.data)

    def test_04_annotations_inks_trashed_hidden(self):
        r = self.client.get('/api/notes/%d/annotations' % self.docs['trashed'])
        self.assertIn(r.status_code, (403, 404))
        self.assertNotIn(self.secret.encode(), r.data)
        r = self.client.get('/api/notes/%d/inks' % self.docs['trashed'])
        self.assertIn(r.status_code, (403, 404))

    def test_05_hidden_series_no_bypass(self):
        r = self.client.get('/api/series/by-doc/%d' % self.docs['pub'])
        self.assertNotIn(self.secret.encode(), r.data)
        r = self.client.post('/api/series/%d/collect' % self.series_id,
                             headers=self._h('other'))
        self.assertEqual(r.status_code, 404, r.data[:200])
        r = self.client.post('/api/series/%d/follow' % self.series_id,
                             headers=self._h('other'))
        self.assertEqual(r.status_code, 404, r.data[:200])
        # 作者本人仍可整本收藏自己的隐藏合集
        r = self.client.post('/api/series/%d/collect' % self.series_id,
                             headers=self._h('owner'))
        self.assertEqual(r.status_code, 200, r.data[:200])

    def test_06_public_reference_trashed_and_hidden(self):
        from signed_uploads import has_public_reference, _public_ref_cache
        _public_ref_cache.clear()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.assertFalse(has_public_reference(
                    cur, 'images/bsec-trashed-%s.png' % self.sfx))
                self.assertFalse(has_public_reference(
                    cur, 'images/bsec-series-%s.png' % self.sfx))
                self.assertTrue(has_public_reference(
                    cur, 'images/bsec-pub-%s.png' % self.sfx))
        finally:
            conn.close()

    def test_07_avatar_cover_magic_check(self):
        fake = (io.BytesIO(b'<html><script>alert(1)</script></html>'), 'x.png')
        r = self.client.post('/api/user/avatar', data={'avatar': fake},
                             content_type='multipart/form-data',
                             headers=self._h('other'))
        self.assertEqual(r.status_code, 400, r.data[:200])
        fake = (io.BytesIO(b'<html>hi</html>'), 'x.jpg')
        r = self.client.post('/api/user/cover', data={'cover': fake},
                             content_type='multipart/form-data',
                             headers=self._h('other'))
        self.assertEqual(r.status_code, 400, r.data[:200])

    def test_08_reset_password_revokes_mcp(self):
        uid, _tok = self.users['other']
        email = 'bsec-other-%s@example.com' % self.sfx
        auth_routes.EMAIL_CODES[email] = {
            'code': '123456', 'expires': datetime.now() + timedelta(minutes=5),
            'last_sent': datetime.now(), 'tries': 0}
        r = self.client.post('/api/auth/reset-password', json={
            'email': email, 'code': '123456', 'new_password': 'NewPass123'})
        self.assertEqual(r.status_code, 200, r.data[:200])
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT revoked_at FROM mcp_tokens WHERE id=%s",
                            (self.mcp_id,))
                self.assertIsNotNone(cur.fetchone()['revoked_at'])
        finally:
            conn.close()

    def test_09_follow_lists_respect_profile_privacy(self):
        owner = self.users['owner'][0]
        other = self.users['other'][0]
        # 粉丝列表里 owner 是 other 的关注对象：bio/币数不露
        r = self.client.get('/api/users/%d/following' % other)
        self.assertNotIn(self.secret.encode(), r.data)
        for row in r.get_json():
            if row['id'] == owner:
                self.assertIn(row.get('points'), (0, None))
        r = self.client.get('/api/users/%d/followers' % other)
        self.assertNotIn(self.secret.encode(), r.data)

    def test_10_public_site_config_whitelist(self):
        r = self.client.get('/api/site-config')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(self.secret.encode(), r.data)
        self.assertNotIn(('bsec_internal_' + self.sfx).encode(), r.data)

    def test_11b_banned_user_treated_as_guest_for_private(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET banned=1 WHERE id=%s",
                            (self.users['owner'][0],))
            conn.commit()
            r = self.client.get('/api/docs/%d' % self.docs['priv'],
                                headers=self._h('owner'))
            self.assertIn(r.status_code, (403, 404))
            r = self.client.get('/api/search?q=' + self.secret,
                                headers=self._h('owner'))
            self.assertNotIn(b'bsec-priv', r.data)
        finally:
            with conn.cursor() as cur:
                cur.execute("UPDATE users SET banned=0 WHERE id=%s",
                            (self.users['owner'][0],))
            conn.commit()
            conn.close()

    def test_11_admin_guest_and_user_blocked(self):
        for path in ('/api/admin/users', '/api/admin/docs',
                     '/api/admin/series', '/api/admin/mall/orders',
                     '/api/admin/logs', '/api/admin/feedback',
                     '/api/admin/custom-pets'):
            self.assertEqual(self.client.get(path).status_code, 401, path)
            r = self.client.get(path, headers=self._h('owner'))
            self.assertEqual(r.status_code, 403, path)
            self.assertNotIn(self.secret.encode(), r.data)


if __name__ == '__main__':
    unittest.main()
