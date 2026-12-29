# -*- coding: utf-8 -*-
"""后端盲区第四组（2026-12-29）：collect/subscribe/like/favorite/read/
reading-list删/groups leave/friends删/notifications删/plans done+archive/
review add+grade+删+due/sentence-favorites/series unfollow。
核真：未登录401、非本人404/403不泄露、私密不进复习队列、参数非字符串不500、幂等。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_blind7_1229.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app


class Blind7Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'b7' + secrets.token_hex(4)
        self.uids = []
        self.doc_ids = []
        self.author, self.ha = self._user()
        self.other, self.ho = self._user()
        self.third, self.ht = self._user()

    def tearDown(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # collect 产生的副本（origin_id 指向本批 doc）
                if self.doc_ids:
                    ph = ','.join(['%s'] * len(self.doc_ids))
                    cur.execute(f"SELECT id FROM docs WHERE origin_id IN ({ph})",
                                tuple(self.doc_ids))
                    copies = [r['id'] for r in cur.fetchall()]
                    for did in copies + self.doc_ids:
                        for t in ('note_likes', 'note_favorites', 'doc_subscriptions',
                                  'reading_list', 'review_schedule', 'read_logs',
                                  'sentence_favorites'):
                            cur.execute(f"DELETE FROM {t} WHERE doc_id=%s", (did,))
                        cur.execute("DELETE FROM notifications WHERE doc_id=%s", (did,))
                    for did in copies:
                        cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                        cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    for did in self.doc_ids:
                        cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                        cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for uid in self.uids:
                    cur.execute("DELETE FROM chat_group_members WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM chat_groups WHERE owner_id=%s", (uid,))
                    cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s",
                                (uid, uid))
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s",
                                (uid, uid))
                    cur.execute("DELETE FROM plans WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM series_follows WHERE user_id=%s", (uid,))
                    for t in ('tokens', 'point_logs', 'pet_feeds'):
                        try:
                            cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                        except Exception:
                            pass
                if self.uids:
                    cur.execute("DELETE FROM users WHERE id IN (%s)" %
                                ','.join(['%s'] * len(self.uids)), tuple(self.uids))
            conn.commit()
        finally:
            conn.close()

    def _user(self, role='user'):
        name = self.tag + secrets.token_hex(3)
        tok = secrets.token_hex(24)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, email, password_hash, nickname,"
                    " public_id, role) VALUES (%s,%s,'x',%s,%s,%s)",
                    (name, name + '@t.local', name,
                     self.tag + secrets.token_hex(3), role))
                uid = cur.lastrowid
                cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, {'Authorization': 'Bearer ' + tok}

    def _exec(self, sql, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                lid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return lid

    def _one(self, sql, args=()):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                return cur.fetchone()
        finally:
            conn.close()

    def _doc(self, owner, visibility='public', **cols):
        slug = self.tag + secrets.token_hex(3)
        did = self._exec(
            "INSERT INTO docs (type, title, slug, public_id, content, user_id,"
            " visibility, version) VALUES ('笔记',%s,%s,%s,%s,%s,%s,1)",
            (self.tag + '题', slug, self.tag + secrets.token_hex(3),
             self.tag + '正文秘密', owner, visibility))
        for k, v in cols.items():
            self._exec(f"UPDATE docs SET {k}=%s WHERE id=%s", (v, did))
        self.doc_ids.append(did)
        return did

    # ── collect ──
    def test_collect_privacy_idempotent_clone_off(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        nocopy = self._doc(self.author, 'public', allow_clone=0)
        c = self.client
        self.assertEqual(c.post(f'/api/docs/{pub}/collect').status_code, 401)
        r = c.post(f'/api/docs/{priv}/collect', headers=self.ho)
        self.assertIn(r.status_code, (403, 404))
        self.assertNotIn(self.tag, r.get_data(as_text=True))
        r = c.post(f'/api/docs/{nocopy}/collect', headers=self.ho)
        self.assertEqual(r.status_code, 403)
        r = c.post(f'/api/docs/{pub}/collect', headers=self.ho)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        copy_id = r.get_json()['id']
        self.assertTrue(r.get_json()['copied'])
        row = self._one("SELECT user_id, visibility, origin_id FROM docs WHERE id=%s",
                        (copy_id,))
        self.assertEqual((row['user_id'], row['visibility'], row['origin_id']),
                         (self.other, 'private', pub))
        r2 = c.post(f'/api/docs/{pub}/collect', headers=self.ho)
        self.assertEqual(r2.get_json()['id'], copy_id)
        self.assertFalse(r2.get_json()['copied'])

    # ── subscribe / unsubscribe ──
    def test_subscribe_unsubscribe(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.post(f'/api/docs/{pub}/subscribe').status_code, 401)
        self.assertEqual(c.delete(f'/api/docs/{pub}/subscribe').status_code, 401)
        self.assertEqual(c.post(f'/api/docs/{pub}/subscribe',
                                headers=self.ha).status_code, 400)
        # 口径：fetch_doc_visible 对他人私密统一 403（不带标题/正文），与 404 同为不泄露
        self.assertIn(c.post(f'/api/docs/{priv}/subscribe',
                             headers=self.ho).status_code, (403, 404))
        r = c.post(f'/api/docs/{pub}/subscribe', headers=self.ho)
        self.assertEqual((r.status_code, r.get_json()['subscriber_count']), (200, 1))
        r = c.post(f'/api/docs/{pub}/subscribe', headers=self.ho)
        self.assertEqual(r.get_json()['subscriber_count'], 1)  # 幂等不重复计数
        c.post(f'/api/docs/{pub}/subscribe', headers=self.ht)
        r = c.delete(f'/api/docs/{pub}/subscribe', headers=self.ho)
        self.assertEqual(r.get_json()['subscriber_count'], 1)  # 只删自己的
        r = c.delete(f'/api/docs/{pub}/subscribe', headers=self.ho)
        self.assertEqual(r.status_code, 200)  # 幂等

    # ── like / unlike ──
    def test_like_unlike(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.post(f'/api/notes/{pub}/like').status_code, 401)
        self.assertEqual(c.delete(f'/api/notes/{pub}/like').status_code, 401)
        self.assertIn(c.post(f'/api/notes/{priv}/like',
                             headers=self.ho).status_code, (403, 404))
        self.assertEqual(c.post(f'/api/notes/{pub}/like',
                                headers=self.ho).status_code, 200)
        self.assertEqual(c.post(f'/api/notes/{pub}/like',
                                headers=self.ho).status_code, 409)
        self.assertEqual(self._one(
            "SELECT likes_count FROM docs WHERE id=%s", (pub,))['likes_count'], 1)
        # 没点过赞的人取消不许把计数扣负、也不许删别人的
        self.assertEqual(c.delete(f'/api/notes/{pub}/like',
                                  headers=self.ht).status_code, 200)
        self.assertEqual(self._one(
            "SELECT likes_count FROM docs WHERE id=%s", (pub,))['likes_count'], 1)
        c.delete(f'/api/notes/{pub}/like', headers=self.ho)
        c.delete(f'/api/notes/{pub}/like', headers=self.ho)
        self.assertEqual(self._one(
            "SELECT likes_count FROM docs WHERE id=%s", (pub,))['likes_count'], 0)

    # ── favorite / unfavorite ──
    def test_favorite_unfavorite(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.post(f'/api/notes/{pub}/favorite').status_code, 401)
        self.assertIn(c.post(f'/api/notes/{priv}/favorite',
                             headers=self.ho).status_code, (403, 404))
        self.assertEqual(c.post(f'/api/notes/{pub}/favorite',
                                headers=self.ho).status_code, 200)
        self.assertEqual(c.post(f'/api/notes/{pub}/favorite',
                                headers=self.ho).status_code, 409)
        c.delete(f'/api/notes/{pub}/favorite', headers=self.ht)
        self.assertEqual(self._one(
            "SELECT favorites_count FROM docs WHERE id=%s", (pub,))['favorites_count'], 1)
        c.delete(f'/api/notes/{pub}/favorite', headers=self.ho)
        c.delete(f'/api/notes/{pub}/favorite', headers=self.ho)
        self.assertEqual(self._one(
            "SELECT favorites_count FROM docs WHERE id=%s", (pub,))['favorites_count'], 0)

    # ── read 上报 ──
    def test_note_read_params_and_privacy(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.post(f'/api/notes/{pub}/read',
                                json={'seconds': 60}).status_code, 401)
        self.assertIn(c.post(f'/api/notes/{priv}/read', headers=self.ho,
                             json={'seconds': 60}).status_code, (403, 404))
        for bad in ('abc', [60], {'x': 1}, -5, None):
            r = c.post(f'/api/notes/{pub}/read', headers=self.ho,
                       json={'seconds': bad})
            self.assertEqual(r.status_code, 200, repr(bad))
        before = self._one("SELECT read_seconds FROM users WHERE id=%s",
                           (self.other,))['read_seconds'] or 0
        r = c.post(f'/api/notes/{pub}/read', headers=self.ho,
                   json={'seconds': 999999})
        self.assertEqual(r.status_code, 200)
        after = self._one("SELECT read_seconds FROM users WHERE id=%s",
                          (self.other,))['read_seconds'] or 0
        self.assertLessEqual(after - before, 3600)  # 单次封顶
        self.assertLessEqual(r.get_json().get('points_granted', 0), 60)

    # ── reading-list 删除 + source 非字符串 ──
    def test_reading_list_remove_and_source_type(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.delete(f'/api/reading-list/{pub}').status_code, 401)
        self.assertIn(c.post('/api/reading-list', headers=self.ho,
                             json={'doc_id': priv}).status_code, (403, 404))
        for bad in (123, ['x'], {'x': 1}):
            r = c.post('/api/reading-list', headers=self.ho,
                       json={'doc_id': pub, 'source': bad})
            self.assertNotEqual(r.status_code, 500, repr(bad))
        self._exec("INSERT IGNORE INTO reading_list (user_id, doc_id, source) "
                   "VALUES (%s,%s,'square')", (self.third, pub))
        c.delete(f'/api/reading-list/{pub}', headers=self.ho)
        self.assertIsNotNone(self._one(
            "SELECT 1 AS x FROM reading_list WHERE user_id=%s AND doc_id=%s",
            (self.third, pub)))  # 只删自己的
        r = c.delete(f'/api/reading-list/{pub}', headers=self.ho)
        self.assertEqual(r.status_code, 200)  # 幂等

    # ── groups leave ──
    def test_group_leave_owner_transfer_and_dissolve(self):
        c = self.client
        gid = self._exec("INSERT INTO chat_groups (name, owner_id) VALUES (%s,%s)",
                         (self.tag + '群', self.author))
        for uid in (self.author, self.other, self.third):
            self._exec("INSERT INTO chat_group_members (group_id, user_id) "
                       "VALUES (%s,%s)", (gid, uid))
        self.assertEqual(c.post(f'/api/groups/{gid}/leave').status_code, 401)
        self.assertEqual(c.post('/api/groups/999999999/leave',
                                headers=self.ho).status_code, 404)
        outsider, hout = self._user()
        self.assertEqual(c.post(f'/api/groups/{gid}/leave',
                                headers=hout).status_code, 403)
        # 群主退群 → 转给最早入群的成员
        self.assertEqual(c.post(f'/api/groups/{gid}/leave',
                                headers=self.ha).status_code, 200)
        self.assertEqual(self._one(
            "SELECT owner_id FROM chat_groups WHERE id=%s", (gid,))['owner_id'],
            self.other)
        c.post(f'/api/groups/{gid}/leave', headers=self.ho)
        # 最后一人退群 → 群解散
        self.assertEqual(c.post(f'/api/groups/{gid}/leave',
                                headers=self.ht).status_code, 200)
        self.assertIsNone(self._one(
            "SELECT id FROM chat_groups WHERE id=%s", (gid,)))

    # ── friends 删除 ──
    def test_friend_remove_third_party(self):
        rid = self._exec(
            "INSERT INTO friendships (user_id, friend_id, status) "
            "VALUES (%s,%s,'accepted')", (self.author, self.other))
        c = self.client
        self.assertEqual(c.delete(f'/api/friends/{rid}').status_code, 401)
        self.assertEqual(c.delete(f'/api/friends/{rid}',
                                  headers=self.ht).status_code, 404)
        self.assertIsNotNone(self._one(
            "SELECT id FROM friendships WHERE id=%s", (rid,)))
        self.assertEqual(c.delete(f'/api/friends/{rid}',
                                  headers=self.ho).status_code, 200)
        self.assertEqual(c.delete(f'/api/friends/{rid}',
                                  headers=self.ho).status_code, 404)

    # ── notifications 删除 ──
    def test_notification_delete_own_only(self):
        nid = self._exec(
            "INSERT INTO notifications (user_id, actor_id, type) VALUES (%s,%s,'like')",
            (self.author, self.other))
        c = self.client
        self.assertEqual(c.delete(f'/api/notifications/{nid}').status_code, 401)
        self.assertEqual(c.delete(f'/api/notifications/{nid}',
                                  headers=self.ho).status_code, 404)
        self.assertIsNotNone(self._one(
            "SELECT id FROM notifications WHERE id=%s", (nid,)))
        self.assertEqual(c.delete(f'/api/notifications/{nid}',
                                  headers=self.ha).status_code, 200)
        self.assertEqual(c.delete(f'/api/notifications/{nid}',
                                  headers=self.ha).status_code, 404)

    # ── plans done / archive ──
    def test_plan_done_archive_own_only(self):
        pid = self._exec("INSERT INTO plans (user_id, title) VALUES (%s,%s)",
                         (self.author, self.tag + '计划'))
        c = self.client
        self.assertEqual(c.post(f'/api/plans/{pid}/done').status_code, 401)
        self.assertEqual(c.post(f'/api/plans/{pid}/archive').status_code, 401)
        self.assertEqual(c.post(f'/api/plans/{pid}/done',
                                headers=self.ho).status_code, 404)
        self.assertEqual(c.post(f'/api/plans/{pid}/archive',
                                headers=self.ho).status_code, 404)
        self.assertEqual(self._one(
            "SELECT status FROM plans WHERE id=%s", (pid,))['status'], 'active')
        self.assertEqual(c.post(f'/api/plans/{pid}/done',
                                headers=self.ha).status_code, 200)
        self.assertEqual(c.post(f'/api/plans/{pid}/done',
                                headers=self.ha).status_code, 200)  # 幂等
        self.assertEqual(c.post(f'/api/plans/{pid}/archive',
                                headers=self.ha).status_code, 200)
        self.assertEqual(self._one(
            "SELECT status FROM plans WHERE id=%s", (pid,))['status'], 'archived')

    # ── review add：他人私密不许入队（曾可借 due 读全文）──
    def test_review_add_privacy(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        own_priv = self._doc(self.other, 'private')
        c = self.client
        self.assertEqual(c.post(f'/api/review/{pub}/add').status_code, 401)
        r = c.post(f'/api/review/{priv}/add', headers=self.ho)
        self.assertIn(r.status_code, (403, 404))
        self.assertIsNone(self._one(
            "SELECT id FROM review_schedule WHERE user_id=%s AND doc_id=%s",
            (self.other, priv)))
        self.assertEqual(c.post('/api/review/999999999/add',
                                headers=self.ho).status_code, 404)
        self.assertEqual(c.post(f'/api/review/{pub}/add',
                                headers=self.ho).status_code, 200)
        self.assertEqual(c.post(f'/api/review/{own_priv}/add',
                                headers=self.ho).status_code, 200)

    # ── review due：存量排期指向他人私密也不许吐全文 ──
    def test_review_due_no_private_leak(self):
        priv = self._doc(self.author, 'private')
        self._exec("INSERT INTO review_schedule (user_id, doc_id, next_review_at) "
                   "VALUES (%s,%s,NOW()-INTERVAL 1 HOUR)", (self.other, priv))
        r = self.client.get('/api/review/due', headers=self.ho)
        self.assertEqual(r.status_code, 200)
        items = r.get_json()['list']
        self.assertEqual([i for i in items if i['doc_id'] == priv], [])

    # ── review grade / 删除 ──
    def test_review_grade_params_and_remove(self):
        pub = self._doc(self.author, 'public')
        c = self.client
        self.assertEqual(c.post(f'/api/review/{pub}/grade',
                                json={'grade': 'good'}).status_code, 401)
        for bad in (123, ['good'], {'x': 1}, 'great', ''):
            r = c.post(f'/api/review/{pub}/grade', headers=self.ho,
                       json={'grade': bad})
            self.assertEqual(r.status_code, 400, repr(bad))
        # 不在自己队列 → 404（哪怕别人在队列里）
        c.post(f'/api/review/{pub}/add', headers=self.ht)
        self.assertEqual(c.post(f'/api/review/{pub}/grade', headers=self.ho,
                                json={'grade': 'good'}).status_code, 404)
        c.post(f'/api/review/{pub}/add', headers=self.ho)
        r = c.post(f'/api/review/{pub}/grade', headers=self.ho,
                   json={'grade': 'good'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c.delete(f'/api/review/{pub}').status_code, 401)
        c.delete(f'/api/review/{pub}', headers=self.ho)
        self.assertIsNotNone(self._one(
            "SELECT id FROM review_schedule WHERE user_id=%s AND doc_id=%s",
            (self.third, pub)))  # 只删自己的
        r = c.delete(f'/api/review/{pub}', headers=self.ho)
        self.assertEqual(r.status_code, 200)  # 幂等

    # ── sentence-favorites ──
    def test_sentence_favorite_params_privacy(self):
        pub = self._doc(self.author, 'public')
        priv = self._doc(self.author, 'private')
        c = self.client
        self.assertEqual(c.post('/api/sentence-favorites',
                                json={'doc_id': pub, 'sentence': 'x'}).status_code, 401)
        for bad in (123, ['x'], {'x': 1}):
            r = c.post('/api/sentence-favorites', headers=self.ho,
                       json={'doc_id': pub, 'sentence': bad})
            self.assertEqual(r.status_code, 400, repr(bad))
        self.assertIn(c.post('/api/sentence-favorites', headers=self.ho,
                             json={'doc_id': priv, 'sentence': '偷句'}).status_code,
                      (403, 404))
        r = c.post('/api/sentence-favorites', headers=self.ho,
                   json={'doc_id': pub, 'sentence': self.tag + '好句'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        fid = r.get_json()['id']
        r2 = c.post('/api/sentence-favorites', headers=self.ho,
                    json={'doc_id': pub, 'sentence': self.tag + '好句'})
        self.assertEqual(r2.get_json()['id'], fid)
        self.assertTrue(r2.get_json().get('duplicated'))
        self.assertEqual(c.delete(f'/api/sentence-favorites/{fid}').status_code, 401)
        c.delete(f'/api/sentence-favorites/{fid}', headers=self.ht)
        self.assertIsNotNone(self._one(
            "SELECT id FROM sentence_favorites WHERE id=%s", (fid,)))
        c.delete(f'/api/sentence-favorites/{fid}', headers=self.ho)
        self.assertIsNone(self._one(
            "SELECT id FROM sentence_favorites WHERE id=%s", (fid,)))

    # ── series unfollow ──
    def test_series_unfollow_own_only_idempotent(self):
        sid = 900000000 + secrets.randbelow(999999)
        for uid in (self.other, self.third):
            self._exec("INSERT INTO series_follows (user_id, series_id) "
                       "VALUES (%s,%s)", (uid, sid))
        c = self.client
        self.assertEqual(c.delete(f'/api/series/{sid}/follow').status_code, 401)
        r = c.delete(f'/api/series/{sid}/follow', headers=self.ho)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertFalse(r.get_json()['data']['is_following']
                         if 'data' in r.get_json() else r.get_json()['is_following'])
        self.assertIsNotNone(self._one(
            "SELECT 1 AS x FROM series_follows WHERE user_id=%s AND series_id=%s",
            (self.third, sid)))
        r = c.delete(f'/api/series/{sid}/follow', headers=self.ho)
        self.assertEqual(r.status_code, 200)  # 幂等


if __name__ == '__main__':
    unittest.main()
