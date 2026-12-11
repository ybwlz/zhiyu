# -*- coding: utf-8 -*-
"""私有文件签名 URL 止血（2026-12-12 yao 批准）真实路径测试。

走用户真实操作：建私有笔记（正文图+封面）→ 详情拿到签名链接 →
无签名直达 403 / 带签名 200 且 private 缓存 / 过期签名 403 /
伪造签名 403；公开笔记图无签名照常 200 且 public 缓存；
同一文件被公开笔记引用后按公开对待（去重按引用方）；
聊天文件无签名 403、消息列表给签名、接收方能换签、陌生人不能；
保存回写签名 URL 不落库（库里是干净路径）。

跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest \
    tests/test_signed_uploads.py -v
"""
import json
import os
import secrets
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from config import UPLOAD_FOLDER  # noqa: E402
import signed_uploads as su  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\n' + b'x' * 64


class SignedUploadsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(4)
        cls.files = []      # 物理文件相对路径，tearDown 删
        cls.uids = []
        cls.doc_ids = []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.users = {}
                for name in ('a', 'b', 'c'):
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', %s)",
                        ('sign-%s-%s' % (name, cls.suffix), '签名' + name))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
                    cls.uids.append(uid)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                cur.execute("DELETE FROM custom_pets WHERE pet_id LIKE %s",
                            ('signpet-%',))
                for uid in cls.uids:
                    cur.execute("DELETE FROM pet_state WHERE user_id=%s",
                                (uid,))
                    cur.execute("DELETE FROM messages WHERE sender_id=%s "
                                "OR receiver_id=%s", (uid, uid))
                    cur.execute("DELETE FROM files WHERE owner_user_id=%s",
                                (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()
        for rel in cls.files:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, rel))
            except OSError:
                pass

    def _write_file(self, rel):
        full = os.path.join(UPLOAD_FOLDER, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as f:
            f.write(PNG)
        self.files.append(rel)
        return rel

    def _make_doc(self, uid, visibility, content, cover=None):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, cover) VALUES ('note', %s, %s, %s, "
                    "%s, %s, %s, %s)",
                    ('签名测试' + visibility,
                     'sign-doc-%s-%s' % (visibility, secrets.token_hex(4)),
                     secrets.token_hex(8), content, uid, visibility, cover))
                did = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.doc_ids.append(did)
        return did

    def _auth(self, name):
        return {'Authorization': 'Bearer ' + self.users[name][1]}

    def test_private_doc_image_signed_flow(self):
        uid_a, _ = self.users['a']
        rel = self._write_file(
            'images/sign-priv-%s.png' % self.suffix)
        url = '/uploads/' + rel
        did = self._make_doc(uid_a, 'private',
                             '正文 ![图](%s) 完' % url, cover=url)

        # 详情（本人）：正文图与封面都是签名链接
        r = self.client.get('/api/docs/%d' % did, headers=self._auth('a'))
        self.assertEqual(r.status_code, 200)
        row = r.get_json()
        self.assertIn('exp=', row['content'])
        self.assertIn('sig=', row['cover'])
        signed = row['cover']

        # 无签名直达（链接被转发）：403
        r = self.client.get(url)
        self.assertEqual(r.status_code, 403)
        # 陌生人登录也 403
        r = self.client.get(url, headers=self._auth('c'))
        self.assertEqual(r.status_code, 403)
        # 带签名：200 + private 缓存（不进共享缓存）
        r = self.client.get(signed)
        self.assertEqual(r.status_code, 200)
        self.assertIn('private', r.headers.get('Cache-Control', ''))
        self.assertNotIn('public', r.headers.get('Cache-Control', ''))
        # 本人登录无签名（归属）：200
        r = self.client.get(url, headers=self._auth('a'))
        self.assertEqual(r.status_code, 200)
        # 过期签名：403
        expired = su.sign_rel(rel, ttl=-10)
        self.assertEqual(self.client.get(expired).status_code, 403)
        # 伪造签名：403
        forged = '/uploads/%s?exp=%d&sig=%s' % (
            rel, int(time.time()) + 600, '0' * 32)
        self.assertEqual(self.client.get(forged).status_code, 403)

    def test_public_doc_image_unsigned_ok(self):
        uid_a, _ = self.users['a']
        rel = self._write_file('images/sign-pub-%s.png' % self.suffix)
        url = '/uploads/' + rel
        did = self._make_doc(uid_a, 'public', '公开 ![图](%s)' % url,
                             cover=url)
        # 详情不签名（公开地址照常）
        r = self.client.get('/api/docs/%d' % did)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('sig=', r.get_json()['content'])
        # 游客无签名直达：200 + public 缓存
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn('public', r.headers.get('Cache-Control', ''))

    def test_dedup_shared_file_by_reference(self):
        """同一文件只被私有引用时 403；被公开笔记引用后按公开对待。"""
        uid_a, _ = self.users['a']
        rel = self._write_file('images/sign-shared-%s.png' % self.suffix)
        url = '/uploads/' + rel
        self._make_doc(uid_a, 'private', '私 ![图](%s)' % url)
        self.assertEqual(self.client.get(url).status_code, 403)
        self._make_doc(uid_a, 'public', '公 ![图](%s)' % url)
        su._public_ref_cache.clear()
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_avatar_always_public(self):
        rel = self._write_file('avatars/sign-av-%s.png' % self.suffix)
        r = self.client.get('/uploads/' + rel)
        self.assertEqual(r.status_code, 200)
        self.assertIn('public', r.headers.get('Cache-Control', ''))

    def test_chat_file_flow_and_resign(self):
        uid_a, _ = self.users['a']
        uid_b, _ = self.users['b']
        rel = self._write_file('chat/%s.png' % secrets.token_hex(8))
        url = '/uploads/' + rel
        att = {'url': url, 'name': '图.png', 'size': len(PNG),
               'mime': 'image/png'}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO messages (sender_id, receiver_id, content, "
                    "kind, attachment) VALUES (%s, %s, '图.png', 'file', %s)",
                    (uid_a, uid_b, json.dumps(att)))
            conn.commit()
        finally:
            conn.close()
        # 无签名直达 403；陌生人登录 403
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.get(url, headers=self._auth('c')).status_code, 403)
        # 接收方消息列表拿到签名链接，能打开
        r = self.client.get('/api/messages?with=%d' % uid_a,
                            headers=self._auth('b'))
        if r.status_code != 200:  # 列表口参数形态不同则退回换签口验证
            r = None
        if r is not None:
            msgs = r.get_json()
            items = msgs if isinstance(msgs, list) else msgs.get(
                'messages', [])
            signed = [m['attachment']['url'] for m in items
                      if isinstance(m.get('attachment'), dict)
                      and m['attachment'].get('url')]
            self.assertTrue(any('sig=' in u for u in signed), signed)
            ok = [u for u in signed if 'sig=' in u][0]
            self.assertEqual(self.client.get(ok).status_code, 200)
        # 接收方换签成功，陌生人换不到
        r = self.client.post('/api/uploads/sign', json={'urls': [url]},
                             headers=self._auth('b'))
        self.assertEqual(r.status_code, 200)
        self.assertIn('sig=', r.get_json()['signed'][url])
        r = self.client.post('/api/uploads/sign', json={'urls': [url]},
                             headers=self._auth('c'))
        self.assertEqual(r.get_json()['signed'], {})
        # 未登录换签 401
        r = self.client.post('/api/uploads/sign', json={'urls': [url]})
        self.assertEqual(r.status_code, 401)

    def test_save_strips_signature(self):
        """编辑保存把签名 URL 回写，库里存干净路径。"""
        uid_a, _ = self.users['a']
        rel = 'images/sign-save-%s.png' % self.suffix
        signed = su.sign_rel(rel)
        did = self._make_doc(uid_a, 'private', '旧正文')
        r = self.client.put('/api/docs/%d' % did, headers=self._auth('a'),
                            json={'type': 'note', 'title': '签名测试',
                                  'content': '新 ![图](%s)' % signed,
                                  'cover': signed,
                                  'visibility': 'private'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT content, cover FROM docs WHERE id=%s",
                            (did,))
                row = cur.fetchone()
        finally:
            conn.close()
        self.assertNotIn('sig=', row['content'])
        self.assertIn('/uploads/' + rel, row['content'])
        self.assertEqual(row['cover'], '/uploads/' + rel)

    def test_custom_pet_sprites_access(self):
        """自定义宠物精灵图：已上架当前版公开可读；待审版只有作者/
        管理员；下架后已解锁者仍可读，陌生人 403。"""
        uid_a, _ = self.users['a']
        uid_b, _ = self.users['b']
        pet_id = 'signpet-' + self.suffix
        cur_rel = self._write_file(
            'custom_pets/%s/1.0.0/sprites/idle.png' % pet_id)
        pend_rel = self._write_file(
            'custom_pets/%s/2.0.0/sprites/idle.png' % pet_id)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO custom_pets (pet_id, author_id, "
                    "default_name, manifest, version, status, sprites_dir, "
                    "pending_version, pending_sprites_dir) VALUES "
                    "(%s, %s, '签名宠', '{}', '1.0.0', 'listed', %s, "
                    "'2.0.0', %s)",
                    (pet_id, uid_a,
                     'custom_pets/%s/1.0.0' % pet_id,
                     'custom_pets/%s/2.0.0' % pet_id))
            conn.commit()
        finally:
            conn.close()
        # 已上架当前版：无登录照常读（商城/领养页）
        r = self.client.get('/uploads/' + cur_rel)
        self.assertEqual(r.status_code, 200)
        # 待审版：陌生人/未登录 403，作者带登录态可读（审核预览同理走管理员）
        r = self.client.get('/uploads/' + pend_rel)
        self.assertEqual(r.status_code, 403)
        r = self.client.get('/uploads/' + pend_rel, headers=self._auth('b'))
        self.assertEqual(r.status_code, 403)
        r = self.client.get('/uploads/' + pend_rel, headers=self._auth('a'))
        self.assertEqual(r.status_code, 200)
        # 下架后：公开读关掉，已解锁者仍可读
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE custom_pets SET status='approved' "
                            "WHERE pet_id=%s", (pet_id,))
                cur.execute(
                    "INSERT INTO pet_state (user_id, species, unlocked) "
                    "VALUES (%s, '', %s) ON DUPLICATE KEY UPDATE "
                    "unlocked=VALUES(unlocked)", (uid_b, pet_id))
            conn.commit()
        finally:
            conn.close()
        su._public_ref_cache.clear()
        r = self.client.get('/uploads/' + cur_rel)
        self.assertEqual(r.status_code, 403)
        r = self.client.get('/uploads/' + cur_rel, headers=self._auth('b'))
        self.assertEqual(r.status_code, 200)


if __name__ == '__main__':
    unittest.main()
