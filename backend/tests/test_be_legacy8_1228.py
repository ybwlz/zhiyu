# -*- coding: utf-8 -*-
"""遗留组八：@入口后端配套核真 + 通知跳转一致性（2026-12-28）。

核真发现（改前）：
- mention 在分类 tab（comment,reply,mention）/未读/偏好隐藏口径一致，
  系统 tab 不误含；但「全部已读」（不带 types）会把偏好关掉、列表里
  看不见的 mention 一并标已读——重新打开偏好，未读已没了，人没看过。
- 笔记转私密/进回收站后，mention 通知仍带 doc_title+public_id 给
  非作者的被 @ 者，标题泄露且点开只吃 403。
- 群聊 mention 的 extra 没有 group_name，网页/App 说不出哪个群，
  群解散后更无从知道；群消息接口对「群已解散」与「被移出群」
  都回 403「你不是群成员」，前端只能误报「没加载出来」。
- @解析边界：昵称带 -/·/表情、@后紧跟标点、长文本多 @ 应成立且不爆。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_legacy8_1228.py -v
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Legacy8Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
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
                    cur.execute("DELETE FROM user_notification_prefs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, nickname):
        uname = f"l8-{secrets.token_hex(4)}"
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
                    (title + s, 'l8-' + s, 'l8p' + s, author, visibility))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _group(self, owner, members, name='测试群'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO chat_groups (name, owner_id) VALUES (%s,%s)",
                            (name, owner))
                gid = cur.lastrowid
                for uid in members:
                    cur.execute("INSERT INTO chat_group_members (group_id,user_id) "
                                "VALUES (%s,%s)", (gid, uid))
            conn.commit()
        finally:
            conn.close()
        self.gids.append(gid)
        return gid

    def _exec(self, sql, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
            conn.commit()
        finally:
            conn.close()

    def _list(self, h, q=''):
        r = self.client.get('/api/notifications' + q, headers=h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def test_mention_category_unread_and_system_tab(self):
        author, _, _ = self._user('作者甲' + secrets.token_hex(2))
        actor, _, ah = self._user('评论者' + secrets.token_hex(2))
        target, tuname, th = self._user('被艾特' + secrets.token_hex(2))
        did = self._doc(author)
        r = self.client.post(f'/api/notes/{did}/comments',
                             json={'content': f'@{tuname} 来看'}, headers=ah)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        # 评论回复分类含 mention，未读只数本类
        d = self._list(th, '?types=comment,reply,mention')
        self.assertEqual([n['type'] for n in d['list']], ['mention'])
        self.assertEqual(d['unread'], 1)
        # 系统分类不误含，未读 0
        d = self._list(th, '?types=admin_notice,admin_coins,redeem')
        self.assertEqual(d['list'], [])
        self.assertEqual(d['unread'], 0)
        # 全部列表未读含 mention
        d = self._list(th)
        self.assertEqual(d['unread'], 1)
        # 本类全部已读只清本类
        r = self.client.post('/api/notifications/read',
                             json={'types': ['comment', 'reply', 'mention']}, headers=th)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._list(th)['unread'], 0)

    def test_pref_off_hides_and_read_all_does_not_burn_unseen(self):
        author, _, _ = self._user('作者乙' + secrets.token_hex(2))
        actor, _, ah = self._user('评论者乙' + secrets.token_hex(2))
        target, tuname, th = self._user('被艾特乙' + secrets.token_hex(2))
        did = self._doc(author)
        self.client.post(f'/api/notes/{did}/comments',
                         json={'content': f'@{tuname} 来看'}, headers=ah)
        # 关掉评论类：列表不显、未读不算
        r = self.client.put('/api/notifications/prefs',
                            json={'comment': False}, headers=th)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = self._list(th)
        self.assertEqual(d['list'], [])
        self.assertEqual(d['unread'], 0)
        # 全部已读不许把看不见的 mention 偷偷标掉
        r = self.client.post('/api/notifications/read', json={}, headers=th)
        self.assertEqual(r.status_code, 200)
        # 重新打开：还在、仍未读
        self.client.put('/api/notifications/prefs', json={'comment': True}, headers=th)
        d = self._list(th)
        self.assertEqual([n['type'] for n in d['list']], ['mention'])
        self.assertEqual(d['unread'], 1)

    def test_doc_turned_private_hides_title_from_mentioned(self):
        author, _, author_h = self._user('作者丙' + secrets.token_hex(2))
        actor, _, ah = self._user('评论者丙' + secrets.token_hex(2))
        target, tuname, th = self._user('被艾特丙' + secrets.token_hex(2))
        did = self._doc(author, title='秘密标题')
        self.client.post(f'/api/notes/{did}/comments',
                         json={'content': f'@{tuname} 来看'}, headers=ah)
        d = self._list(th)
        self.assertIn('秘密标题', d['list'][0]['doc_title'] or '')
        # 转私密：非作者不再看到标题与 public_id
        self._exec("UPDATE docs SET visibility='private' WHERE id=%s", (did,))
        d = self._list(th)
        self.assertFalse(d['list'][0]['doc_title'], d['list'][0])
        self.assertFalse(d['list'][0]['public_id'], d['list'][0])
        # 作者自己的 comment 通知仍带标题（自己的笔记）
        d = self._list(author_h)
        titles = [n['doc_title'] for n in d['list'] if n['type'] == 'comment']
        self.assertTrue(titles and '秘密标题' in titles[0], d['list'])

    def test_group_mention_extra_group_name_and_gone_group_errors(self):
        owner, _, oh = self._user('群主' + secrets.token_hex(2))
        member, muname, mh = self._user('群员' + secrets.token_hex(2))
        gid = self._group(owner, [owner, member], name='高数讨论群')
        r = self.client.post(f'/api/groups/{gid}/messages',
                             json={'content': f'@{muname} 看一下'}, headers=oh)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = self._list(mh, '?types=mention')
        self.assertEqual(len(d['list']), 1)
        extra = json.loads(d['list'][0]['extra'])
        self.assertEqual(extra.get('group_name'), '高数讨论群', extra)
        self.assertEqual(extra.get('group_id'), gid)
        self.assertTrue(extra.get('message_id'))
        # 被移出群后点开：403 明说已不在群里（不是含糊的不是成员/没拉到）
        self._exec("DELETE FROM chat_group_members WHERE group_id=%s AND user_id=%s",
                   (gid, member))
        r = self.client.get(f'/api/groups/{gid}/messages', headers=mh)
        self.assertEqual(r.status_code, 403)
        self.assertIn('不在', r.get_json()['error'])
        # 群已解散（不存在）：404 明说
        r = self.client.get('/api/groups/999999999/messages', headers=mh)
        self.assertEqual(r.status_code, 404, r.get_data(as_text=True))
        self.assertIn('解散', r.get_json()['error'])

    def test_parse_boundaries_special_nickname_punct_long_text(self):
        author, _, _ = self._user('作者丁' + secrets.token_hex(2))
        actor, _, ah = self._user('评论者丁' + secrets.token_hex(2))
        sfx = secrets.token_hex(2)
        # 昵称带连字符/间隔号/表情，全站唯一
        t1, _, t1h = self._user(f'小明-{sfx}·同学😀')
        t2, _, t2h = self._user(f'阿珍{sfx}')
        did = self._doc(author)
        # @后紧跟中文标点；昵称后直接跟汉字正文
        r = self.client.post(
            f'/api/notes/{did}/comments',
            json={'content': f'@小明-{sfx}·同学😀，还有@阿珍{sfx}你也看看！'},
            headers=ah)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(len(self._list(t1h, '?types=mention')['list']), 1)
        self.assertEqual(len(self._list(t2h, '?types=mention')['list']), 1)
        # 长文本多 @：一堆不存在的 + 真人，成立且单条上限 5 不爆
        targets = [self._user(f'路人{sfx}{i}') for i in range(6)]
        fake = ' '.join(f'@不存在的人{i}' for i in range(60))
        real = ' '.join(f'@{u[1]}' for u in targets)
        r = self.client.post(f'/api/notes/{did}/comments',
                             json={'content': fake + ' ' + real}, headers=ah)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        got = sum(len(self._list(u[2], '?types=mention')['list']) for u in targets)
        self.assertEqual(got, 5)

    def test_deleted_comment_mention_still_listed_with_locator(self):
        author, _, _ = self._user('作者戊' + secrets.token_hex(2))
        actor, _, ah = self._user('评论者戊' + secrets.token_hex(2))
        target, tuname, th = self._user('被艾特戊' + secrets.token_hex(2))
        did = self._doc(author)
        r = self.client.post(f'/api/notes/{did}/comments',
                             json={'content': f'@{tuname} 来看'}, headers=ah)
        cid = r.get_json()['id']
        r = self.client.delete(f'/api/notes/{did}/comments/{cid}', headers=ah)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        # 通知还在、定位字段还在，前端据此明说评论已不在（不白屏不装没事）
        d = self._list(th, '?types=mention')
        self.assertEqual(len(d['list']), 1)
        extra = json.loads(d['list'][0]['extra'])
        self.assertEqual(extra.get('comment_id'), cid)
        self.assertTrue(d['list'][0]['public_id'])

    def test_comments_around_jumps_to_page_and_deleted_404(self):
        author, _, _ = self._user('作者己' + secrets.token_hex(2))
        actor, _, ah = self._user('评论者己' + secrets.token_hex(2))
        did = self._doc(author)
        cids = []
        for i in range(35):
            r = self.client.post(f'/api/notes/{did}/comments',
                                 json={'content': f'第{i}条'}, headers=ah)
            cids.append(r.get_json()['id'])
        # 第 33 条不在首屏 30 条里：around 直接回它所在页
        r = self.client.get(f'/api/notes/{did}/comments?limit=30&around={cids[32]}',
                            headers=ah)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertIn(cids[32], [c['id'] for c in d['items']])
        self.assertEqual(d['offset'], 30)
        # 已删评论 around：404 明说，不回空页装没事
        self.client.delete(f'/api/notes/{did}/comments/{cids[32]}', headers=ah)
        r = self.client.get(f'/api/notes/{did}/comments?limit=30&around={cids[32]}',
                            headers=ah)
        self.assertEqual(r.status_code, 404)
        self.assertIn('不在', r.get_json()['error'])


if __name__ == '__main__':
    unittest.main()
