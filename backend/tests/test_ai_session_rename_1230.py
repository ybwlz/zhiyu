# -*- coding: utf-8 -*-
"""AI 会话只改名不冲消息（2026-12-30 网页二走）。

PUT /api/ai/sessions/<id> 此前无条件全量替换消息：客户端重命名
一个还没点开过的会话（本地 messages=[]）就把服务端消息清空。
口径：请求没带 messages = 只改标题，消息原样保留；带了才全量替换
（清空对话仍走带空数组）。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_session_rename_1230.py -v
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class SessionRenameTest(unittest.TestCase):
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
                    cur.execute("DELETE m FROM ai_session_messages m JOIN ai_sessions s"
                                " ON m.session_id=s.id WHERE s.user_id=%s", (uid,))
                    cur.execute("DELETE FROM ai_sessions WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _user(self):
        suffix = secrets.token_hex(4)
        username = f'aisess-{suffix}'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname, email,"
                    " email_verified, public_id) VALUES (%s,%s,%s,%s,1,%s)",
                    (username, generate_password_hash('Pass12345'), '会话改名',
                     f'{username}@example.com', secrets.token_hex(8)))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute(
                    "INSERT INTO tokens (token, user_id, expires_at)"
                    " VALUES (%s,%s,DATE_ADD(NOW(), INTERVAL 30 DAY))", (tok, uid))
            conn.commit()
        finally:
            conn.close()
        self.uids.append(uid)
        return {'Authorization': 'Bearer ' + tok}

    def test_title_only_put_keeps_messages(self):
        h = self._user()
        r = self.client.post('/api/ai/sessions', headers=h, json={
            'title': '旧名',
            'messages': [{'role': 'user', 'content': '你会做什么'},
                         {'role': 'assistant', 'content': '我能帮你…'}]})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        sid = r.get_json()['id']
        r = self.client.put(f'/api/ai/sessions/{sid}', headers=h,
                            json={'title': '新名字'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        r = self.client.get(f'/api/ai/sessions/{sid}', headers=h)
        data = r.get_json()
        self.assertEqual(data['title'], '新名字')
        self.assertEqual(len(data['messages']), 2, '只改名不能冲掉消息')
        self.assertEqual(data['messages'][0]['content'], '你会做什么')

    def test_explicit_empty_messages_still_clears(self):
        h = self._user()
        r = self.client.post('/api/ai/sessions', headers=h, json={
            'title': 't', 'messages': [{'role': 'user', 'content': 'hi'}]})
        sid = r.get_json()['id']
        r = self.client.put(f'/api/ai/sessions/{sid}', headers=h,
                            json={'title': 't', 'messages': []})
        self.assertEqual(r.status_code, 200)
        r = self.client.get(f'/api/ai/sessions/{sid}', headers=h)
        self.assertEqual(r.get_json()['messages'], [])


if __name__ == '__main__':
    unittest.main()
