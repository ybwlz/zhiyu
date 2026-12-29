# -*- coding: utf-8 -*-
"""单聊搜聊天记录 + around 定位（2026-12-29）。

与群搜索同口径：GET /api/messages/search?with=<peer>&q=关键词&limit=50
- 只搜自己参与的这段会话（我<->对方），别人的会话/群消息不进；
  非好友但有过往来照样能搜自己的记录；与陌生人无往来回空不泄露。
- 撤回排除、原文不泄露；正文+附件名匹配；最新在前；total 全量计数，
  limit 默认 50、钳 1-100（超限前端明说只显示最新 N 条）。
- 关键词 1-100 字；with 缺失 400、对方不存在 404（与历史接口同口径）、
  未登录 401；超长数字串等怪参数不 500。
- 只读：不标记已读。
GET /api/messages/around?with=<peer>&message_id=<id>&before=25&after=25
- 点搜索结果定位：窗口升序含目标，has_more_before/next_before、
  has_more_after/next_after 与群 around 同口径；消息不在这段会话 404
  不泄露；撤回只回占位；不标记已读。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_dm_search_around_1229.py -v
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class DmSearchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s", (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self, nickname):
        uname = f"dm-{secrets.token_hex(4)}"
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

    def _msg(self, sender, receiver, content, kind='text', attachment=None,
             recalled=False):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO messages (sender_id,receiver_id,content,kind,"
                    "attachment,recalled_at) VALUES (%s,%s,%s,%s,%s,"
                    + ("NOW()" if recalled else "NULL") + ")",
                    (sender, receiver, content, kind,
                     json.dumps(attachment, ensure_ascii=False)
                     if attachment else None))
                mid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return mid

    def _search(self, peer, q, hdr, extra=''):
        from urllib.parse import quote
        return self.client.get(
            f'/api/messages/search?with={peer}&q={quote(q)}{extra}',
            headers=hdr)

    def test_search_own_conversation_latest_first_total(self):
        a, _, ha = self._user('甲')
        b, _, hb = self._user('乙')
        c, _, _hc = self._user('丙')
        kw = '作业' + secrets.token_hex(3)
        m1 = self._msg(a, b, f'明天交{kw}')
        m2 = self._msg(b, a, f'{kw}写完了')
        self._msg(b, a, '无关消息')
        # 别人会话里的同词不进（b<->c，a 没参与）
        self._msg(b, c, f'{kw}秘密')
        self._msg(c, b, f'{kw}秘密2')
        r = self._search(b, kw, ha)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual([m['id'] for m in d['messages']], [m2, m1])
        self.assertEqual(d['total'], 2)
        self.assertTrue(d['messages'][0]['mine'] is False)
        self.assertTrue(d['messages'][1]['mine'] is True)
        self.assertEqual(d['messages'][0]['nickname'], '乙')
        # 对方视角同样只看这段
        r = self._search(a, kw, hb)
        self.assertEqual(r.get_json()['total'], 2)

    def test_search_recalled_excluded_and_attachment_name(self):
        a, _, ha = self._user('甲')
        b, _, _hb = self._user('乙')
        kw = '讲义' + secrets.token_hex(3)
        self._msg(a, b, f'{kw}撤回的', recalled=True)
        f = self._msg(b, a, f'{kw}.pdf', kind='file',
                      attachment={'name': f'{kw}.pdf', 'url': '/uploads/x.pdf',
                                  'size': 10})
        v = self._msg(b, a, '[语音] 7秒', kind='voice',
                      attachment={'url': '/uploads/v.webm', 'duration': 7})
        r = self._search(b, kw, ha)
        d = r.get_json()
        self.assertEqual([m['id'] for m in d['messages']], [f])
        self.assertEqual(d['total'], 1)
        self.assertNotIn('撤回的', r.get_data(as_text=True))
        r = self._search(b, '语音', ha)
        self.assertEqual([m['id'] for m in r.get_json()['messages']], [v])

    def test_search_limit_clamped_total_full(self):
        a, _, ha = self._user('甲')
        b, _, _hb = self._user('乙')
        kw = '限' + secrets.token_hex(3)
        ids = [self._msg(a, b, f'{kw}{i}') for i in range(5)]
        r = self._search(b, kw, ha, '&limit=2')
        d = r.get_json()
        self.assertEqual(d['total'], 5)
        self.assertEqual([m['id'] for m in d['messages']],
                         [ids[4], ids[3]])
        r = self._search(b, kw, ha, '&limit=99999')
        self.assertEqual(len(r.get_json()['messages']), 5)
        r = self._search(b, kw, ha, '&limit=abc')
        self.assertEqual(r.status_code, 200)
        r = self._search(b, kw, ha, '&limit=' + '9' * 5000)
        self.assertEqual(r.status_code, 200)

    def test_search_keyword_and_peer_validation(self):
        a, _, ha = self._user('甲')
        b, _, _hb = self._user('乙')
        self.assertEqual(self._search(b, '', ha).status_code, 400)
        self.assertEqual(self._search(b, '   ', ha).status_code, 400)
        self.assertEqual(self._search(b, 'x' * 101, ha).status_code, 400)
        self.assertEqual(self._search(b, 'x' * 100, ha).status_code, 200)
        r = self.client.get('/api/messages/search?q=hi', headers=ha)
        self.assertEqual(r.status_code, 400)
        r = self._search(999999999, 'hi', ha)
        self.assertEqual(r.status_code, 404)
        r = self._search('9' * 5000, 'hi', ha)
        self.assertIn(r.status_code, (400, 404))
        r = self.client.get(f'/api/messages/search?with={b}&q=hi')
        self.assertEqual(r.status_code, 401)

    def test_search_stranger_no_history_empty_not_leak(self):
        a, _, ha = self._user('甲')
        b, _, _hb = self._user('乙')
        c, _, _hc = self._user('丙')
        kw = '密' + secrets.token_hex(3)
        self._msg(b, c, kw)
        r = self._search(b, kw, ha)  # a 与 b 无往来、非好友
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['total'], 0)
        self.assertEqual(r.get_json()['messages'], [])

    def test_search_does_not_mark_read(self):
        a, _, ha = self._user('甲')
        b, _, _hb = self._user('乙')
        kw = '读' + secrets.token_hex(3)
        self._msg(b, a, kw)
        self._search(b, kw, ha)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM messages WHERE "
                            "sender_id=%s AND receiver_id=%s AND read_at IS NOT NULL",
                            (b, a))
                self.assertEqual(cur.fetchone()['c'], 0)
        finally:
            conn.close()

    def test_around_window_and_privacy(self):
        a, _, ha = self._user('甲')
        b, _, _hb = self._user('乙')
        c, _, _hc = self._user('丙')
        ids = [self._msg(a if i % 2 else b, b if i % 2 else a, f'第{i}条')
               for i in range(30)]
        other = self._msg(b, c, '别人的')
        r = self.client.get(
            f'/api/messages/around?with={b}&message_id={ids[15]}'
            '&before=5&after=5', headers=ha)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        d = r.get_json()
        self.assertEqual([m['id'] for m in d['messages']], ids[10:21])
        self.assertEqual(d['target_id'], ids[15])
        self.assertTrue(d['has_more_before'])
        self.assertEqual(d['next_before'], ids[10])
        self.assertTrue(d['has_more_after'])
        self.assertEqual(d['next_after'], ids[20])
        self.assertIn('mine', d['messages'][0])
        # 不在这段会话的消息 404 不泄露
        r = self.client.get(
            f'/api/messages/around?with={b}&message_id={other}', headers=ha)
        self.assertEqual(r.status_code, 404)
        self.assertNotIn('别人的', r.get_data(as_text=True))
        # 参数怪样不 500
        for qs in ('', f'with={b}', f'with={b}&message_id=abc',
                   f'with={b}&message_id=' + '9' * 5000,
                   f'with={b}&message_id={ids[1]}&before=-1',
                   f'with={b}&message_id={ids[1]}&after=xyz'):
            r = self.client.get('/api/messages/around?' + qs, headers=ha)
            self.assertIn(r.status_code, (400, 404), qs[:60])
        r = self.client.get(
            f'/api/messages/around?with={b}&message_id={ids[1]}')
        self.assertEqual(r.status_code, 401)

    def test_around_recalled_placeholder_no_read_mark(self):
        a, _, ha = self._user('甲')
        b, _, _hb = self._user('乙')
        secret = '撤回原文' + secrets.token_hex(3)
        m1 = self._msg(b, a, '前一条')
        m2 = self._msg(b, a, secret, recalled=True)
        r = self.client.get(
            f'/api/messages/around?with={b}&message_id={m2}&before=5&after=0',
            headers=ha)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(secret, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT read_at FROM messages WHERE id=%s", (m1,))
                self.assertIsNone(cur.fetchone()['read_at'])
        finally:
            conn.close()


if __name__ == '__main__':
    unittest.main()
