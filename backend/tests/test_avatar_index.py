# -*- coding: utf-8 -*-
"""跨用户头像一致性：各返回别人信息的接口都带 author_avatar_index。

跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_avatar_index.py -v
也可用 unittest：
    venv/bin/python -m unittest discover -s tests -v
连本地 MariaDB（backend/.env 里的开发库 document），用完清理自己建的测试数据；
不要在生产库上跑。

约定：
- 列表/作者类字段：author_avatar_index（NULL 照常返 null，不 COALESCE 成 0）
- 消息发送者：sender_avatar_index（群消息 / 私聊消息行）
- 单个用户对象（会话对方 peer / AI 信息）：裸 avatar_index 字段
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn  # noqa: E402
from app import app  # noqa: E402


def _seed_all():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, avatar_index) "
                "VALUES (%s, 'x', '头像甲', 3)", ('av-a-' + suffix,))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, avatar_index) "
                "VALUES (%s, 'x', '无头像乙', NULL)", ('av-b-' + suffix,))
            uid_b = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, avatar_index) "
                "VALUES (%s, 'x', '头像丙', 5)", ('av-c-' + suffix,))
            uid_c = cur.lastrowid
            tok_a = secrets.token_hex(24)
            tok_b = secrets.token_hex(24)
            for tok, uid in ((tok_a, uid_a), (tok_b, uid_b)):
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, likes_count) "
                "VALUES ('note', '头像测试笔记', %s, %s, '# 头像测试\\n正文。', %s, 'public', 1)",
                ('av-doc-a-' + suffix, secrets.token_hex(8), uid_a))
            doc_a = cur.lastrowid
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '头像丙的笔记', %s, %s, '# 丙\\n正文。', %s, 'public')",
                ('av-doc-c-' + suffix, secrets.token_hex(8), uid_c))
            doc_c = cur.lastrowid
            # 评论：乙评甲的笔记（作者 avatar_index 应为 null）；甲作父评论、乙回复
            cur.execute(
                "INSERT INTO note_comments (doc_id, user_id, content) VALUES (%s, %s, '乙的评论')",
                (doc_a, uid_b))
            cmt_b = cur.lastrowid
            cur.execute(
                "INSERT INTO note_comments (doc_id, user_id, content) VALUES (%s, %s, '甲的父评论')",
                (doc_a, uid_a))
            cmt_a = cur.lastrowid
            cur.execute(
                "INSERT INTO note_comments (doc_id, user_id, content, parent_id) VALUES (%s, %s, '乙回复甲', %s)",
                (doc_a, uid_b, cmt_a))
            cmt_reply = cur.lastrowid
            cur.execute("INSERT INTO note_likes (user_id, doc_id) VALUES (%s, %s)", (uid_b, doc_a))
            cur.execute("INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)", (uid_b, uid_a))
            cur.execute(
                "INSERT INTO friendships (user_id, friend_id, status) VALUES (%s, %s, 'accepted')",
                (uid_b, uid_a))
            cur.execute(
                "INSERT INTO notifications (user_id, actor_id, type, doc_id) VALUES (%s, %s, 'like', %s)",
                (uid_b, uid_a, doc_a))
            cur.execute(
                "INSERT INTO topic_posts (user_id, title, content, tag) VALUES (%s, '头像测试话题', '内容', 'test')",
                (uid_a,))
            topic_id = cur.lastrowid
            cur.execute(
                "INSERT INTO topic_comments (post_id, user_id, content) VALUES (%s, %s, '乙的话题评论')",
                (topic_id, uid_b))
            cur.execute(
                "INSERT INTO daily_questions (qdate, title, body, created_by) VALUES ('2031-06-15', '头像测试问题', '', %s)",
                (uid_a,))
            qid = cur.lastrowid
            cur.execute(
                "INSERT INTO question_answers (question_id, user_id, content) VALUES (%s, %s, '甲的回答')",
                (qid, uid_a))
            ans_id = cur.lastrowid
            cur.execute(
                "INSERT INTO question_replies (answer_id, user_id, content) VALUES (%s, %s, '乙的回复')",
                (ans_id, uid_b))
            cur.execute(
                "INSERT INTO chat_groups (name, owner_id) VALUES ('头像测试群', %s)", (uid_a,))
            gid = cur.lastrowid
            for uid in (uid_a, uid_b):
                cur.execute(
                    "INSERT INTO chat_group_members (group_id, user_id) VALUES (%s, %s)", (gid, uid))
            cur.execute(
                "INSERT INTO group_messages (group_id, sender_id, content) VALUES (%s, %s, '甲的群消息')",
                (gid, uid_a))
            cur.execute(
                "INSERT INTO messages (sender_id, receiver_id, content) VALUES (%s, %s, '甲给乙的私信')",
                (uid_a, uid_b))
        conn.commit()
    finally:
        conn.close()
    return {
        'suffix': suffix, 'uid_a': uid_a, 'uid_b': uid_b, 'uid_c': uid_c,
        'tok_a': tok_a, 'tok_b': tok_b, 'doc_a': doc_a, 'doc_c': doc_c,
        'cmt_b': cmt_b, 'cmt_reply': cmt_reply, 'topic_id': topic_id,
        'qid': qid, 'ans_id': ans_id, 'gid': gid,
    }


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for tbl, col, val in (
                ('tokens', 'user_id', seed['uid_a']), ('tokens', 'user_id', seed['uid_b']),
                ('tokens', 'user_id', seed['uid_c']),
                ('note_comments', 'doc_id', seed['doc_a']),
                ('note_likes', 'doc_id', seed['doc_a']),
                ('notifications', 'user_id', seed['uid_b']),
                ('follows', 'follower_id', seed['uid_b']),
                ('friendships', 'user_id', seed['uid_b']),
                ('topic_comments', 'post_id', seed['topic_id']),
                ('topic_posts', 'id', seed['topic_id']),
                ('question_replies', 'answer_id', seed['ans_id']),
                ('question_answers', 'question_id', seed['qid']),
                ('daily_questions', 'id', seed['qid']),
                ('group_messages', 'group_id', seed['gid']),
                ('chat_group_members', 'group_id', seed['gid']),
                ('chat_groups', 'id', seed['gid']),
                ('messages', 'sender_id', seed['uid_a']),
                ('docs', 'id', seed['doc_a']), ('docs', 'id', seed['doc_c']),
            ):
                cur.execute(f"DELETE FROM {tbl} WHERE {col}=%s", (val,))
            for uid in (seed['uid_a'], seed['uid_b'], seed['uid_c']):
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class AvatarIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.client = app.test_client()
        cls.h_a = {'Authorization': 'Bearer ' + cls.seed['tok_a']}
        cls.h_b = {'Authorization': 'Bearer ' + cls.seed['tok_b']}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def _get(self, path, headers=None):
        r = self.client.get(path, headers=headers or {})
        self.assertEqual(r.status_code, 200, f'{path} -> {r.status_code}: {r.data[:300]}')
        return r.get_json()

    def test_docs_list_public(self):
        """文档列表（DOC_SELECT）：作者 author_avatar_index=3"""
        rows = self._get('/api/docs?scope=public&limit=100')
        row = next(r for r in rows if r['id'] == self.seed['doc_a'])
        self.assertIn('author_avatar_index', row)
        self.assertEqual(row['author_avatar_index'], 3)

    def test_user_docs(self):
        """别人主页笔记列表：author_avatar_index=3"""
        rows = self._get(f"/api/users/{self.seed['uid_a']}/notes?scope=public")
        row = next(r for r in rows if r['id'] == self.seed['doc_a'])
        self.assertEqual(row['author_avatar_index'], 3)

    def test_note_comments(self):
        """笔记评论：乙的评论 author_avatar_index 为 null；回复的父评论 parent_avatar_index=3"""
        rows = self._get(f"/api/notes/{self.seed['doc_a']}/comments")
        by_id = {r['id']: r for r in rows}
        self.assertIn('author_avatar_index', by_id[self.seed['cmt_b']])
        self.assertIsNone(by_id[self.seed['cmt_b']]['author_avatar_index'])
        self.assertEqual(by_id[self.seed['cmt_reply']]['parent_avatar_index'], 3)

    def test_following_followers_friends(self):
        """关注/粉丝/好友列表"""
        rows = self._get(f"/api/users/{self.seed['uid_b']}/following", self.h_b)
        row = next(r for r in rows if r['id'] == self.seed['uid_a'])
        self.assertEqual(row['author_avatar_index'], 3)
        rows = self._get(f"/api/users/{self.seed['uid_a']}/followers", self.h_b)
        row = next(r for r in rows if r['id'] == self.seed['uid_b'])
        self.assertIsNone(row['author_avatar_index'])
        data = self._get('/api/friends', self.h_b)
        row = next(r for r in data['list'] if r['other_id'] == self.seed['uid_a'])
        self.assertEqual(row['author_avatar_index'], 3)

    def test_user_search(self):
        """用户搜索：有头像的=3，无头像的=null"""
        sfx = self.seed['suffix']
        rows = self._get(f'/api/users/search?q=av-a-{sfx}', self.h_b)
        self.assertEqual(rows[0]['author_avatar_index'], 3)
        rows = self._get(f'/api/users/search?q=av-b-{sfx}', self.h_b)
        self.assertIsNone(rows[0]['author_avatar_index'])

    def test_recommended(self):
        """为你推荐：丙（未关注、有公开笔记）author_avatar_index=5"""
        rows = self._get('/api/users/recommended', self.h_b)
        row = next(r for r in rows if r['id'] == self.seed['uid_c'])
        self.assertEqual(row['author_avatar_index'], 5)

    def test_notifications(self):
        """通知：actor 甲 author_avatar_index=3"""
        data = self._get('/api/notifications', self.h_b)
        row = next(r for r in data['list'] if r.get('doc_id') == self.seed['doc_a'])
        self.assertEqual(row['author_avatar_index'], 3)

    def test_topics(self):
        """话题列表/详情/评论"""
        data = self._get('/api/topics')
        row = next(r for r in data['items'] if r['id'] == self.seed['topic_id'])
        self.assertEqual(row['author_avatar_index'], 3)
        post = self._get(f"/api/topics/{self.seed['topic_id']}")['post']
        self.assertEqual(post['author_avatar_index'], 3)
        self.assertIsNone(post['comments'][0]['author_avatar_index'])

    def test_daily(self):
        """每日一问回答/回复"""
        q = self._get('/api/daily/today')['question']
        ans = next(a for a in q['answers'] if a['id'] == self.seed['ans_id'])
        self.assertEqual(ans['author_avatar_index'], 3)
        reps = self._get(f"/api/daily/answers/{self.seed['ans_id']}/replies")
        self.assertIsNone(reps['items'][0]['author_avatar_index'])
        # quiz_history 的同一份回答查询（/api/daily/<qid>）
        q2 = self._get(f"/api/daily/{self.seed['qid']}")['question']
        ans2 = next(a for a in q2['answers'] if a['id'] == self.seed['ans_id'])
        self.assertEqual(ans2['author_avatar_index'], 3)

    def test_group_members_and_messages(self):
        """群成员列表 + 群消息（发送者字段 sender_avatar_index）"""
        data = self._get(f"/api/groups/{self.seed['gid']}", self.h_b)
        by_id = {m['id']: m for m in data['members']}
        self.assertEqual(by_id[self.seed['uid_a']]['author_avatar_index'], 3)
        self.assertIsNone(by_id[self.seed['uid_b']]['author_avatar_index'])
        msgs = self._get(f"/api/groups/{self.seed['gid']}/messages", self.h_b)['messages']
        self.assertEqual(msgs[0]['sender_avatar_index'], 3)

    def test_private_messages(self):
        """私聊：peer 对象裸 avatar_index；消息行 sender_avatar_index"""
        # 乙看与甲的对话：peer 是甲（avatar_index=3），消息是甲发的
        data = self._get(f"/api/messages?with={self.seed['uid_a']}", self.h_b)
        self.assertEqual(data['peer']['avatar_index'], 3)
        self.assertEqual(data['messages'][0]['sender_avatar_index'], 3)
        # 会话列表：对方信息带 avatar_index
        convs = self._get('/api/messages/conversations', self.h_b)['list']
        row = next(c for c in convs if c['peer']['id'] == self.seed['uid_a'])
        self.assertEqual(row['peer']['avatar_index'], 3)

    def test_rankings(self):
        """排行榜：author_avatar_index=3"""
        data = self._get('/api/rankings?type=likes')
        row = next(r for r in data['rankings'] if r['doc_id'] == self.seed['doc_a'])
        self.assertEqual(row['author_avatar_index'], 3)

    def test_feed_and_changelog(self):
        """首页动态流 + 更新日志聚合：每条都有 author_avatar_index"""
        items = self._get('/api/feed')
        self.assertTrue(all('author_avatar_index' in it for it in items))
        self.assertTrue(any(it.get('author_avatar_index') == 3 for it in items))
        data = self._get('/api/changelog')
        ups = [d for d in data['doc_updates'] if d['id'] == self.seed['doc_a']]
        self.assertTrue(ups and ups[0]['author_avatar_index'] == 3)


if __name__ == '__main__':
    unittest.main()
