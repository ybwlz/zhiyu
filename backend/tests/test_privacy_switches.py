# -*- coding: utf-8 -*-
"""隐私开关真生效（2026-12-11）：四项设置逐个走查拦截真发生。

- 消息权限：none 谁都发不进来；following 只有「我关注的人」能发；
  all 恢复放行。被拦时 messages 表里不落行。
- 主页可见范围：only_me 时他人只拿到名字/头像（profile_private），
  笔记/收藏/点赞列表为空；followers 时关注者能看、没关注的不能；
  本人永远能看。
- 关注列表：关掉后他人 403，本人照常。
- 批注默认公开：关掉后公开笔记批注对他人为空，作者本人照常；
  打开恢复。
- 隐私接口：GET 回显、PUT 只改一项、非法值 400 不落库、未登录 401。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest
tests/test_privacy_switches.py -v（本地 MariaDB，数据自建自清）。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    ids = {}
    try:
        with conn.cursor() as cur:
            for name in ('a', 'b', 'c'):
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, bio) "
                    "VALUES (%s, 'x', %s, '简介')",
                    (f'privsw-{name}-{suffix}', f'隐私{name}'))
                ids[name] = cur.lastrowid
                tok = secrets.token_hex(24)
                ids['tok_' + name] = tok
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, ids[name]))
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content,"
                " user_id, visibility) VALUES ('note', '隐私开关公开笔记',"
                " %s, %s, '# 题\\n正文。', %s, 'public')",
                ('privsw-doc-' + suffix, secrets.token_hex(8), ids['a']))
            ids['doc'] = cur.lastrowid
            cur.execute(
                "INSERT INTO note_annotations (doc_id, user_id, strokes,"
                " canvas_w, canvas_h, kind, para_idx, sel_text, note_text,"
                " audit_status) VALUES (%s, %s, '', 0, 0, 'note', 0, '正文',"
                " '干净批注', 'approved')", (ids['doc'], ids['a']))
        conn.commit()
    finally:
        conn.close()
    ids['suffix'] = suffix
    return ids


def _cleanup(s):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_annotations WHERE doc_id=%s",
                        (s['doc'],))
            cur.execute("DELETE FROM docs WHERE id=%s", (s['doc'],))
            for name in ('a', 'b', 'c'):
                cur.execute("DELETE FROM messages WHERE sender_id=%s"
                            " OR receiver_id=%s", (s[name], s[name]))
                cur.execute("DELETE FROM follows WHERE follower_id=%s"
                            " OR followee_id=%s", (s[name], s[name]))
                cur.execute("DELETE FROM notifications WHERE user_id=%s"
                            " OR actor_id=%s", (s[name], s[name]))
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (s[name],))
                cur.execute("DELETE FROM users WHERE id=%s", (s[name],))
        conn.commit()
    finally:
        conn.close()


class PrivacySwitchesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.s = _seed()
        cls.client = app.test_client()
        cls.h = {n: {'Authorization': 'Bearer ' + cls.s['tok_' + n]}
                 for n in ('a', 'b', 'c')}

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.s)

    def set_privacy(self, who, **kw):
        r = self.client.put('/api/user/privacy', json=kw,
                            headers=self.h[who])
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()

    def send_msg(self, who, to):
        return self.client.post(
            '/api/messages',
            json={'to_user_id': str(self.s[to]), 'content': '你好'},
            headers=self.h[who])

    def msg_count(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM messages"
                            " WHERE receiver_id=%s", (self.s['a'],))
                return cur.fetchone()['c']
        finally:
            conn.close()

    def test_privacy_api(self):
        r = self.client.get('/api/user/privacy', headers=self.h['a'])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['msg_permission'], 'all')
        r = self.client.get('/api/user/privacy')
        self.assertEqual(r.status_code, 401)
        r = self.client.put('/api/user/privacy',
                            json={'msg_permission': 'bogus'},
                            headers=self.h['a'])
        self.assertEqual(r.status_code, 400)
        r = self.client.get('/api/user/privacy', headers=self.h['a'])
        self.assertEqual(r.get_json()['msg_permission'], 'all')

    def test_message_permission(self):
        a, b = self.s['a'], self.s['b']
        # none：谁都发不进来，且不落行
        self.set_privacy('a', msg_permission='none')
        before = self.msg_count()
        r = self.send_msg('b', 'a')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.msg_count(), before)
        # following：a 没关注 b → 拦；a 关注 b 后放行
        self.set_privacy('a', msg_permission='following')
        self.assertEqual(self.send_msg('b', 'a').status_code, 403)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO follows (follower_id, followee_id)"
                            " VALUES (%s, %s)", (a, b))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self.send_msg('b', 'a').status_code, 200)
        # c 没被 a 关注，仍被拦
        self.assertEqual(self.send_msg('c', 'a').status_code, 403)
        # all：恢复放行
        self.set_privacy('a', msg_permission='all')
        self.assertEqual(self.send_msg('c', 'a').status_code, 200)

    def test_profile_visibility(self):
        a = self.s['a']
        self.set_privacy('a', profile_visibility='only_me')
        r = self.client.get(f'/api/users/{a}', headers=self.h['b'])
        body = r.get_json()
        self.assertTrue(body.get('profile_private'))
        self.assertFalse(body.get('bio'))
        self.assertEqual(body.get('public_notes'), 0)
        for path in ('notes', 'favorites', 'likes'):
            r = self.client.get(f'/api/users/{a}/{path}',
                                headers=self.h['b'])
            self.assertEqual(r.get_json(), [], path)
        # 本人照常
        r = self.client.get(f'/api/users/{a}', headers=self.h['a'])
        self.assertFalse(r.get_json().get('profile_private'))
        self.assertTrue(r.get_json().get('bio'))
        # followers：b 关注 a 后能看，c 不能
        self.set_privacy('a', profile_visibility='followers')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT IGNORE INTO follows"
                            " (follower_id, followee_id) VALUES (%s, %s)",
                            (self.s['b'], a))
            conn.commit()
        finally:
            conn.close()
        r = self.client.get(f'/api/users/{a}', headers=self.h['b'])
        self.assertFalse(r.get_json().get('profile_private'))
        r = self.client.get(f'/api/users/{a}', headers=self.h['c'])
        self.assertTrue(r.get_json().get('profile_private'))
        self.set_privacy('a', profile_visibility='all')
        r = self.client.get(f'/api/users/{a}', headers=self.h['c'])
        self.assertFalse(r.get_json().get('profile_private'))

    def test_follow_list_public(self):
        a = self.s['a']
        self.set_privacy('a', follow_list_public=False)
        for path in ('followers', 'following'):
            r = self.client.get(f'/api/users/{a}/{path}',
                                headers=self.h['b'])
            self.assertEqual(r.status_code, 403, path)
            r = self.client.get(f'/api/users/{a}/{path}',
                                headers=self.h['a'])
            self.assertEqual(r.status_code, 200, path)
        self.set_privacy('a', follow_list_public=True)
        r = self.client.get(f'/api/users/{a}/followers',
                            headers=self.h['b'])
        self.assertEqual(r.status_code, 200)

    def test_annotation_default_public(self):
        doc = self.s['doc']
        r = self.client.get(f'/api/notes/{doc}/annotations',
                            headers=self.h['b'])
        self.assertEqual(len(r.get_json()), 1)
        self.set_privacy('a', annotation_default_public=False)
        r = self.client.get(f'/api/notes/{doc}/annotations',
                            headers=self.h['b'])
        self.assertEqual(r.get_json(), [])
        r = self.client.get(f'/api/notes/{doc}/annotations')
        self.assertEqual(r.get_json(), [])
        # 作者本人照常
        r = self.client.get(f'/api/notes/{doc}/annotations',
                            headers=self.h['a'])
        self.assertEqual(len(r.get_json()), 1)
        self.set_privacy('a', annotation_default_public=True)
        r = self.client.get(f'/api/notes/{doc}/annotations',
                            headers=self.h['b'])
        self.assertEqual(len(r.get_json()), 1)


if __name__ == '__main__':
    unittest.main()
