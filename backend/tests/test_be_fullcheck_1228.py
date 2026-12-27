# -*- coding: utf-8 -*-
"""后端全量核真（2026-12-28）：封面图与他人已传文件字节相同被去重
复用他人路径后，set_note_cover 校验 owner 不符把真上传者拒之门外，
上传成功→设封面失败→重传还是同一张，死循环（全量跑 test_mcp_
skill_standard 封面链红的真根因，非 flaky）。

口径：谁真传过这份字节谁就能用它设封面（字节本就在他手里，不泄密）；
没传过的人拿别人路径设封面仍拒绝。

跑法（backend 目录）：
DB_HOST=127.0.0.1 <venv>/python -m pytest tests/test_be_fullcheck_1228.py -v
连本地 MariaDB 开发库，用完清理自己建的数据；不要在生产库上跑。
"""
import hashlib
import json
import os
import secrets
import unittest

from db import get_conn, init_db

PNG_1PX = bytes.fromhex(
    '89504e470d0a1a0a0000000d4948445200000001000000010806000000'
    '1f15c4890000000a49444154789c6360000000020001e221bc33000000'
    '0049454e44ae426082')


def _mk_user(cur, name):
    cur.execute(
        "INSERT INTO users (username, email, password_hash, nickname, role, points) "
        "VALUES (%s, %s, 'x', %s, 'user', 0)",
        (name, f'{name}@t.local', name))
    uid = cur.lastrowid
    token = secrets.token_hex(24)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    cur.execute(
        "INSERT INTO docs (type, title, slug, public_id, content, "
        "user_id, visibility, version) VALUES ('笔记', %s, %s, %s, "
        "'正文', %s, 'private', 1)",
        (name + '笔记', name + '-slug', name + 'pid', uid))
    return uid, token, cur.lastrowid


class CoverDedupOwnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'befc' + secrets.token_hex(4)
        # 每轮唯一字节：PNG 魔数 + 随机尾巴，避免撞上库里已有文件
        self.img = PNG_1PX + secrets.token_bytes(16)
        self.sha = hashlib.sha256(self.img).hexdigest()
        self.users = []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for suffix in 'abc':
                    self.users.append(_mk_user(cur, self.tag + suffix))
            conn.commit()
        finally:
            conn.close()
        self.mcp = []
        for _uid, tok, _doc in self.users:
            r = self.client.post('/api/mcp/clients',
                                 headers={'Authorization': 'Bearer ' + tok},
                                 json={'name': self.tag + '助手'})
            self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
            self.mcp.append(r.get_json()['token'])

    def tearDown(self):
        from config import UPLOAD_FOLDER
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT storage_path FROM files WHERE sha256=%s",
                            (self.sha,))
                row = cur.fetchone()
                if row:
                    try:
                        os.remove(os.path.join(UPLOAD_FOLDER,
                                               row['storage_path']))
                    except OSError:
                        pass
                for sql in (
                    "DELETE fu FROM file_uploaders fu JOIN files f "
                    "ON f.id=fu.file_id WHERE f.sha256=%s",
                ):
                    try:
                        cur.execute(sql, (self.sha,))
                    except Exception:
                        pass
                cur.execute("DELETE FROM files WHERE sha256=%s", (self.sha,))
                for uid, _tok, doc_id in self.users:
                    for sql in (
                        "DELETE FROM mcp_confirmations WHERE user_id=%s",
                        "DELETE FROM mcp_audit_logs WHERE user_id=%s",
                        "DELETE FROM mcp_tokens WHERE user_id=%s",
                        "DELETE FROM user_quota WHERE user_id=%s",
                        "DELETE FROM tokens WHERE user_id=%s",
                    ):
                        cur.execute(sql, (uid,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (doc_id,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (doc_id,))
                uids = tuple(u for u, _t, _d in self.users)
                cur.execute(
                    "DELETE FROM users WHERE id IN (%s,%s,%s)", uids)
            conn.commit()
        finally:
            conn.close()

    def tool(self, idx, name, args):
        r = self.client.post(
            '/api/mcp',
            headers={'Authorization': 'Bearer ' + self.mcp[idx]},
            json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                  'params': {'name': name, 'arguments': args}})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return json.loads(r.get_json()['result']['content'][0]['text'])

    def upload_cover(self, idx):
        p = self.tool(idx, 'request_cover_upload',
                      {'filename': 'cover.png',
                       'content_type': 'image/png'})
        self.assertNotIn('error', p, p)
        url = p['upload_url']
        path = url[url.index('/api/mcp/cover-upload'):]
        r = self.client.put(path, data=self.img,
                            content_type='image/png')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['cover_path']

    def test_dedup_cover_chain_second_uploader(self):
        # A 先传，设自己封面正常
        cover_a = self.upload_cover(0)
        p = self.tool(0, 'set_note_cover',
                      {'doc_id': self.users[0][2], 'cover': cover_a})
        self.assertNotIn('error', p, p)
        # B 传同一份字节：去重复用同一路径，但 B 是真上传者，
        # 设自己封面必须成功（修前在这里被拒，死循环）
        cover_b = self.upload_cover(1)
        self.assertEqual(cover_b, cover_a)
        p = self.tool(1, 'set_note_cover',
                      {'doc_id': self.users[1][2], 'cover': cover_b})
        self.assertNotIn('error', p, p)
        # C 从没传过这张图，拿路径设封面仍拒绝
        p = self.tool(2, 'set_note_cover',
                      {'doc_id': self.users[2][2], 'cover': cover_a})
        self.assertIn('error', p, p)
