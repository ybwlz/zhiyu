# -*- coding: utf-8 -*-
"""@提醒生成侧（2026-12-28）。

核真结论（改前）：全仓无 @ 提醒生成侧——评论/群聊里 @ 人谁都收不到，
types 白名单含 mention 只回空；网页/App 均无 @ 选人入口，文本里
@昵称/@用户名 原样存。改后口径：
- 评论（公开笔记）：@用户名（唯一）或 @昵称（全站唯一才认，重名不乱发）
  → 被 @ 者收 mention 通知，extra 带 comment_id 可跳评论；不给自己发；
  同一条评论里重复 @ 同一人只一条；笔记作者/被回复者已有 comment/reply
  通知的不再叠 mention。
- 私密笔记评论 @ 第三人：不发（通知会带出私密标题）；作者本人被 @ 也不叠。
- 群聊：只通知群成员里的被 @ 者，extra 带 group_id/message_id；群外人不发。
- 私信 @ 第三人：不发（私密会话不外泄）。
- 偏好：mention 归「评论与回复」类，关掉不生成、列表不显。
- 防刷：单条内容最多通知 5 人；同一发送者 1 小时内 mention 通知上限 30 条。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_mention_1228.py -v
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class MentionTest(unittest.TestCase):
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
                    cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM note_comments WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM notifications WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s", (uid, uid))
                    cur.execute("DELETE FROM user_notification_prefs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, nickname):
        uname = f"mt-{secrets.token_hex(4)}"
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO users (username,password_hash,nickname) "
                            "VALUES (%s,'x',%s)", (uname, nickname))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token,user_id,expires_at) "
                            "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return uid, uname, {'Authorization': 'Bearer ' + tok}

    def _doc(self, author, visibility='public', title='公开笔记'):
        s = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility) "
                    "VALUES ('note',%s,%s,%s,'# 正文',%s,%s)",
                    (title + s, 'mt-' + s, 'mtp' + s, author, visibility))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _notis(self, uid, typ='mention'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM notifications WHERE user_id=%s AND type=%s "
                            "ORDER BY id", (uid, typ))
                return list(cur.fetchall())
        finally:
            conn.close()

    def _comment(self, did, h, content, parent_id=None):
        body = {'content': content}
        if parent_id:
            body['parent_id'] = parent_id
        r = self.client.post(f'/api/notes/{did}/comments', json=body, headers=h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['id']

    def test_comment_mention_by_unique_nickname_and_username(self):
        author, _, _ = self._user('作者甲' + self.sfx)
        target, tuname, th = self._user('小明' + self.sfx)
        commenter, cname, ch = self._user('评论者' + self.sfx)
        did = self._doc(author)
        cid = self._comment(did, ch, f'@小明{self.sfx} 你看看这个，@小明{self.sfx} 再看一遍')
        rows = self._notis(target)
        self.assertEqual(len(rows), 1)  # 重复 @ 只一条
        self.assertEqual(rows[0]['doc_id'], did)
        self.assertEqual(rows[0]['actor_id'], commenter)
        extra = json.loads(rows[0]['extra'])
        self.assertEqual(extra.get('kind'), 'comment')
        self.assertEqual(extra.get('comment_id'), cid)
        # 列表 types=mention 能查到（不再回空）
        d = self.client.get('/api/notifications?types=mention', headers=th).get_json()
        self.assertEqual(d['unread'], 1)
        self.assertEqual(len(d['list']), 1)
        # @用户名 同样认
        self._comment(did, ch, f'@{tuname}，用户名也能叫到你')
        self.assertEqual(len(self._notis(target)), 2)

    def test_no_self_no_dup_with_author_and_reply(self):
        author, _, ah = self._user('作者乙' + self.sfx)
        did = self._doc(author)
        # 作者自己评论 @ 自己：不发
        self._comment(did, ah, f'@作者乙{self.sfx} 自言自语')
        self.assertEqual(self._notis(author), [])
        # 别人评论 @ 作者：作者已有 comment 通知，不叠 mention
        _, _, ch = self._user('路人' + self.sfx)
        cid = self._comment(did, ch, f'@作者乙{self.sfx} 写得好')
        self.assertEqual(self._notis(author), [])
        self.assertEqual(len(self._notis(author, 'comment')), 1)
        # 回复 @ 被回复者：已有 reply 通知，不叠 mention
        parent_author, _, ph = self._user('楼主' + self.sfx)
        cid2 = self._comment(did, ph, '一楼')
        self._comment(did, ch, f'@楼主{self.sfx} 回你', parent_id=cid2)
        self.assertEqual(self._notis(parent_author), [])
        self.assertEqual(len(self._notis(parent_author, 'reply')), 1)

    def test_duplicate_nickname_not_notified_and_unknown_ignored(self):
        author, _, _ = self._user('作者丙' + self.sfx)
        dup1, _, _ = self._user('重名' + self.sfx)
        dup2, _, _ = self._user('重名' + self.sfx)
        _, _, ch = self._user('评论者丙' + self.sfx)
        did = self._doc(author)
        self._comment(did, ch, f'@重名{self.sfx} 你们谁是谁 @不存在的人{self.sfx}  hi')
        self.assertEqual(self._notis(dup1), [])
        self.assertEqual(self._notis(dup2), [])

    def test_private_doc_mention_does_not_leak(self):
        author, _, ah = self._user('作者丁' + self.sfx)
        target, _, _ = self._user('外人' + self.sfx)
        did = self._doc(author, visibility='private', title='私密标题')
        self._comment(did, ah, f'@外人{self.sfx} 偷偷看')
        self.assertEqual(self._notis(target), [])

    def test_pref_comment_off_blocks_mention(self):
        author, _, _ = self._user('作者戊' + self.sfx)
        target, _, th = self._user('关通知' + self.sfx)
        _, _, ch = self._user('评论者戊' + self.sfx)
        r = self.client.put('/api/notifications/prefs',
                            json={'comment': False}, headers=th)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = self._doc(author)
        self._comment(did, ch, f'@关通知{self.sfx} 在吗')
        self.assertEqual(self._notis(target), [])

    def test_group_mention_members_only(self):
        owner, _, oh = self._user('群主' + self.sfx)
        member, _, mh = self._user('群员' + self.sfx)
        outsider, _, _ = self._user('群外' + self.sfx)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO chat_groups (name,owner_id) VALUES (%s,%s)",
                            ('提及群' + self.sfx, owner))
                gid = cur.lastrowid
                for uid in (owner, member):
                    cur.execute("INSERT INTO chat_group_members (group_id,user_id) "
                                "VALUES (%s,%s)", (gid, uid))
            conn.commit()
        finally:
            conn.close()
        self.gids.append(gid)
        r = self.client.post(f'/api/groups/{gid}/messages',
                             json={'content': f'@群员{self.sfx} 开会了 @群外{self.sfx} 你也来'},
                             headers=oh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        rows = self._notis(member)
        self.assertEqual(len(rows), 1)
        extra = json.loads(rows[0]['extra'])
        self.assertEqual(extra.get('kind'), 'group')
        self.assertEqual(extra.get('group_id'), gid)
        self.assertTrue(extra.get('message_id'))
        self.assertEqual(self._notis(outsider), [])
        # 群员自己 @ 自己不发
        self.client.post(f'/api/groups/{gid}/messages',
                         json={'content': f'@群员{self.sfx} 我自己'}, headers=mh)
        self.assertEqual(len(self._notis(member)), 1)

    def test_direct_message_mention_third_party_not_notified(self):
        sender, _, sh = self._user('私信者' + self.sfx)
        receiver, runame, _ = self._user('收信者' + self.sfx)
        third, _, _ = self._user('第三方' + self.sfx)
        r = self.client.post('/api/messages',
                             json={'to_user_id': str(receiver),
                                   'content': f'别告诉 @第三方{self.sfx}'},
                             headers=sh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(self._notis(third), [])

    def test_cap_five_per_content_and_hourly_limit(self):
        author, _, _ = self._user('作者己' + self.sfx)
        targets = [self._user(f'目标{i}' + self.sfx) for i in range(7)]
        spammer, _, sh = self._user('刷屏' + self.sfx)
        did = self._doc(author)
        text = ' '.join(f'@目标{i}{self.sfx}' for i in range(7))
        self._comment(did, sh, text)
        got = sum(1 for uid, _, _ in targets if self._notis(uid))
        self.assertEqual(got, 5)
        # 一小时上限：预置 30 条该发送者的 mention 后不再生成
        victim, _, _ = self._user('受害者' + self.sfx)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for _ in range(30):
                    cur.execute("INSERT INTO notifications (user_id,actor_id,type) "
                                "VALUES (%s,%s,'mention')", (victim, spammer))
            conn.commit()
        finally:
            conn.close()
        self._comment(did, sh, f'@受害者{self.sfx} 还在刷')
        self.assertEqual(len(self._notis(victim)), 30)


if __name__ == '__main__':
    unittest.main()
