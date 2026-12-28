# -*- coding: utf-8 -*-
"""后端/网页遗留组九（2026-12-28）：评论 @ 候选含作者 + 静音群 @ 口径。

核真结论（改前）：
- 评论 @ 候选无接口：App/网页只能从已加载评论里凑参与者，笔记作者
  没评论时 @ 不到作者。补轻量接口
  GET /api/notes/<doc_id>/comments/mention-candidates：
  参与者 + 作者去重（作者置顶 is_author），排除自己/已注销/被封，
  游客 401，私密笔记非作者 403 不泄露、作者本人也回空
  （私密笔记 @ 本就不生成提醒，给候选只会误导）。
- 群聊普通消息不生成通知（只有 @ 生成 mention）；静音群 @ 仍提醒
  （免打扰只压普通消息，@ 是点名；通知偏好「评论与回复」关掉则不发）。
  界面文案此前说「不再弹通知」与 @ 仍提醒打架，本批改文案对齐，
  这里锁行为口径防回潮。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_legacy9_1228.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Legacy9Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.sfx = secrets.token_hex(4)
        cls.uids, cls.doc_ids, cls.gids = [], [], []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for gid in cls.gids:
                    cur.execute("DELETE FROM group_messages WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_group_members WHERE group_id=%s", (gid,))
                    cur.execute("DELETE FROM conversation_prefs WHERE scope='group' AND target_id=%s", (gid,))
                    cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM note_comments WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM notifications WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM user_notification_prefs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, nickname, cancelled=False):
        uname = f"l9-{secrets.token_hex(4)}"
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,cancelled_at) "
                    "VALUES (%s,'x',%s,%s)",
                    (uname, nickname, '2026-01-01 00:00:00' if cancelled else None))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, uname, {'Authorization': 'Bearer ' + tok}

    def _doc(self, author, visibility='public'):
        s = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) "
                    "VALUES ('note',%s,%s,%s,'# 正文',%s,%s)",
                    ('遗留九' + s, 'l9-' + s, 'l9p' + s, author, visibility))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _comment(self, did, uid, content='说一句'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_comments (doc_id,user_id,content) "
                            "VALUES (%s,%s,%s)", (did, uid, content))
                cid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return cid

    def _candidates(self, did, headers=None):
        return self.client.get(
            f'/api/notes/{did}/comments/mention-candidates', headers=headers or {})

    def test_candidates_include_author_who_never_commented(self):
        author, aname, _ = self._user('作者' + self.sfx)
        talker, tname, _ = self._user('参与者' + self.sfx)
        me, _, mh = self._user('我' + self.sfx)
        did = self._doc(author)
        self._comment(did, talker)
        self._comment(did, talker, '再说一句')  # 重复参与只出现一次
        self._comment(did, me)  # 自己不进候选
        r = self._candidates(did, mh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        items = r.get_json()['items']
        ids = [i['id'] for i in items]
        self.assertEqual(ids[0], author)  # 作者置顶，哪怕没评论过
        self.assertTrue(items[0]['is_author'])
        self.assertEqual(items[0]['username'], aname)
        self.assertEqual(ids.count(talker), 1)
        self.assertNotIn(me, ids)
        talker_row = [i for i in items if i['id'] == talker][0]
        self.assertFalse(talker_row['is_author'])
        self.assertEqual(talker_row['username'], tname)

    def test_author_who_commented_appears_once_as_author(self):
        author, _, _ = self._user('作者乙' + self.sfx)
        me, _, mh = self._user('我乙' + self.sfx)
        did = self._doc(author)
        self._comment(did, author, '作者自己也评论')
        items = self._candidates(did, mh).get_json()['items']
        self.assertEqual([i['id'] for i in items], [author])
        self.assertTrue(items[0]['is_author'])

    def test_cancelled_participant_excluded(self):
        author, _, _ = self._user('作者丙' + self.sfx)
        gone, _, _ = self._user('已注销' + self.sfx, cancelled=True)
        me, _, mh = self._user('我丙' + self.sfx)
        did = self._doc(author)
        self._comment(did, gone)
        ids = [i['id'] for i in self._candidates(did, mh).get_json()['items']]
        self.assertNotIn(gone, ids)
        self.assertIn(author, ids)

    def test_guest_401_and_missing_doc_404(self):
        author, _, ah = self._user('作者丁' + self.sfx)
        did = self._doc(author)
        self.assertEqual(self._candidates(did).status_code, 401)
        self.assertEqual(self._candidates(999999999, ah).status_code, 404)

    def test_private_note_does_not_leak_candidates(self):
        author, _, ah = self._user('作者戊' + self.sfx)
        other, _, oh = self._user('外人' + self.sfx)
        did = self._doc(author, visibility='private')
        self._comment(did, author)
        r = self._candidates(did, oh)
        self.assertIn(r.status_code, (403, 404))
        self.assertNotIn('items', r.get_json() or {})
        # 作者本人：私密笔记 @ 不生成提醒，候选回空不误导
        r2 = self._candidates(did, ah)
        self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True))
        self.assertEqual(r2.get_json()['items'], [])

    def test_group_normal_message_no_notification_muted_mention_still_notifies(self):
        sender, _, sh = self._user('群友甲' + self.sfx)
        muted, mname, _ = self._user('静音群友' + self.sfx)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO chat_groups (name,owner_id) VALUES (%s,%s)",
                            ('遗留九群' + self.sfx, sender))
                gid = cur.lastrowid
                for uid in (sender, muted):
                    cur.execute("INSERT INTO chat_group_members (group_id,user_id) "
                                "VALUES (%s,%s)", (gid, uid))
                cur.execute("INSERT INTO conversation_prefs "
                            "(user_id,scope,target_id,pinned,muted) "
                            "VALUES (%s,'group',%s,0,1)", (muted, gid))
            conn.commit()
        finally:
            conn.close()
        self.gids.append(gid)

        def notis():
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT type FROM notifications WHERE user_id=%s "
                                "ORDER BY id", (muted,))
                    return [r['type'] for r in cur.fetchall()]
            finally:
                conn.close()

        r = self.client.post(f'/api/groups/{gid}/messages',
                             json={'content': '普通消息不打扰'}, headers=sh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(notis(), [])  # 普通群消息不生成通知
        r = self.client.post(f'/api/groups/{gid}/messages',
                             json={'content': f'@{mname} 点名看一下'}, headers=sh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(notis(), ['mention'])  # 静音群 @ 仍提醒


if __name__ == '__main__':
    unittest.main()
