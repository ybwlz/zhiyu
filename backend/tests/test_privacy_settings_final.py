# -*- coding: utf-8 -*-
"""设置定案隐私全面化（2026-12-11）：新字段真拦截。

search_visible / profile_visible / following_public / dm_permission /
annotations_public / online_visible / read_receipts 七项，
关掉后对他人真生效，本人不受影响。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_privacy_settings_final.py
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
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname, bio) "
                "VALUES (%s, 'x', %s, '甲的简介')",
                ('pf-a-' + suffix, '隐私定案甲' + suffix))
            uid_a = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '隐私定案乙')", ('pf-b-' + suffix,))
            uid_b = cur.lastrowid
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', '隐私定案丙')", ('pf-c-' + suffix,))
            uid_c = cur.lastrowid
            toks = {}
            for name, uid in (('a', uid_a), ('b', uid_b), ('c', uid_c)):
                tok = secrets.token_hex(24)
                toks[name] = tok
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at) "
                    "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            # 甲关注丙（关注列表测试）
            cur.execute(
                "INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                (uid_a, uid_c))
            # 甲的公开笔记 + 批注
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                "VALUES ('note', '隐私定案笔记', %s, %s, '正文', %s, 'public')",
                ('pf-doc-' + suffix, secrets.token_hex(8), uid_a))
            doc = cur.lastrowid
            cur.execute(
                "INSERT INTO note_annotations (doc_id, user_id, kind, note_text, audit_status, strokes) "
                "VALUES (%s, %s, 'note', '甲的批注', 'approved', '[]')", (doc, uid_a))
        conn.commit()
    finally:
        conn.close()
    return {'suffix': suffix, 'a': uid_a, 'b': uid_b, 'c': uid_c,
            'toks': toks, 'doc': doc}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_annotations WHERE doc_id=%s", (seed['doc'],))
            cur.execute("DELETE FROM docs WHERE id=%s", (seed['doc'],))
            cur.execute("DELETE FROM messages WHERE sender_id IN (%s,%s) OR receiver_id IN (%s,%s)",
                        (seed['a'], seed['b'], seed['a'], seed['b']))
            cur.execute("DELETE FROM follows WHERE follower_id=%s", (seed['a'],))
            for uid in (seed['a'], seed['b'], seed['c']):
                cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class PrivacySettingsFinalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.seed = _seed()
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _h(self, who):
        return {'Authorization': 'Bearer ' + self.seed['toks'][who]}

    def _set_privacy(self, **kw):
        r = self.client.put('/api/user/profile', json=kw, headers=self._h('a'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    def test_01_fields_roundtrip(self):
        self._set_privacy(search_visible=False, dm_permission='none')
        r = self.client.get(f"/api/users/{self.seed['a']}", headers=self._h('a'))
        data = r.get_json()
        self.assertEqual(data['search_visible'], 0)
        self.assertEqual(data['dm_permission'], 'none')
        self._set_privacy(search_visible=True, dm_permission='all')

    def test_02_search_hidden(self):
        self._set_privacy(search_visible=False)
        r = self.client.get('/api/users/search?q=' + self.seed['suffix'],
                            headers=self._h('b'))
        ids = [u['id'] for u in r.get_json()]
        self.assertNotIn(self.seed['a'], ids)
        # 本人搜自己仍可见
        r = self.client.get('/api/users/search?q=' + self.seed['suffix'],
                            headers=self._h('a'))
        self.assertIn(self.seed['a'], [u['id'] for u in r.get_json()])
        self._set_privacy(search_visible=True)

    def test_03_profile_hidden(self):
        self._set_privacy(profile_visible=False)
        r = self.client.get(f"/api/users/{self.seed['a']}", headers=self._h('b'))
        data = r.get_json()
        self.assertFalse(data.get('bio'))
        r = self.client.get(f"/api/users/{self.seed['a']}", headers=self._h('a'))
        self.assertEqual(r.get_json().get('bio'), '甲的简介')
        self._set_privacy(profile_visible=True)

    def test_04_following_hidden(self):
        self._set_privacy(following_public=False)
        r = self.client.get(f"/api/users/{self.seed['a']}/following",
                            headers=self._h('b'))
        self.assertEqual(r.get_json(), [])
        r = self.client.get(f"/api/users/{self.seed['a']}/following",
                            headers=self._h('a'))
        self.assertEqual(len(r.get_json()), 1)
        self._set_privacy(following_public=True)

    def test_05_dm_permission(self):
        self._set_privacy(dm_permission='none')
        r = self.client.post('/api/messages',
                             json={'to_user_id': str(self.seed['a']),
                                   'content': '你好'},
                             headers=self._h('b'))
        self.assertEqual(r.status_code, 403)
        # followers：甲没关注乙 → 拒；甲关注乙后 → 通
        self._set_privacy(dm_permission='followers')
        r = self.client.post('/api/messages',
                             json={'to_user_id': str(self.seed['a']),
                                   'content': '你好'},
                             headers=self._h('b'))
        self.assertEqual(r.status_code, 403)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO follows (follower_id, followee_id) VALUES (%s, %s)",
                    (self.seed['a'], self.seed['b']))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/messages',
                             json={'to_user_id': str(self.seed['a']),
                                   'content': '你好'},
                             headers=self._h('b'))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM follows WHERE follower_id=%s AND followee_id=%s",
                    (self.seed['a'], self.seed['b']))
            conn.commit()
        finally:
            conn.close()
        self._set_privacy(dm_permission='all')

    def test_06_annotations_hidden(self):
        self._set_privacy(annotations_public=False)
        r = self.client.get(f"/api/notes/{self.seed['doc']}/annotations",
                            headers=self._h('b'))
        self.assertEqual(r.get_json(), [])
        r = self.client.get(f"/api/notes/{self.seed['doc']}/annotations",
                            headers=self._h('a'))
        self.assertEqual(len(r.get_json()), 1)
        self._set_privacy(annotations_public=True)

    def test_07_online_and_read_receipts(self):
        # 乙给甲发消息，甲关已读回执后读，乙看不到 read_at
        r = self.client.post('/api/messages',
                             json={'to_user_id': str(self.seed['a']),
                                   'content': '回执测试'},
                             headers=self._h('b'))
        self.assertEqual(r.status_code, 200)
        self._set_privacy(read_receipts=False, online_visible=False)
        # 甲读消息（标记已读）
        self.client.get(f"/api/messages?with={self.seed['b']}",
                        headers=self._h('a'))
        # 乙看对话：自己发的消息 read_at 被遮蔽，甲不在线
        r = self.client.get(f"/api/messages?with={self.seed['a']}",
                            headers=self._h('b'))
        data = r.get_json()
        mine = [m for m in data['messages'] if m['sender_id'] == self.seed['b']]
        self.assertTrue(mine)
        self.assertTrue(all(m['read_at'] is None for m in mine))
        self.assertFalse(data['peer_online'])
        self._set_privacy(read_receipts=True, online_visible=True)


if __name__ == '__main__':
    unittest.main()
