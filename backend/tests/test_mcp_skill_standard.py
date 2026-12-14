# -*- coding: utf-8 -*-
"""MCP skill 标准化（2026-12-14 yao：「换成 skill 这种感觉」）定向测试。

覆盖真实路径：
- 公开固定地址 GET /skill/zhiyu-skill.md（标准 SKILL.md frontmatter）
  与 GET /skill/zhiyu-skill.zip（含 zhiyu/SKILL.md 同内容），无密钥；
  旧 /api/mcp/skill 同内容兼容。
- 文件夹建/改名/删（删只许空夹，与站内一致；非空明说笔记去向处理法）。
- 封面链路：request_cover_upload 拿签名 PUT 地址 → PUT 图片字节 →
  set_note_cover / set_series_cover 生效；外链/别人的图拒绝。
- 标签 list_tags / set_note_tags（整表替换、自动建、空数组摘光）。
- tools/list 含新工具、每个工具说明带例子、参数带说明；
  initialize 协议版本协商、instructions 带 skill 地址；
  未授权 401 带 WWW-Authenticate；not_found 错误带人话下一步。
"""
import io
import json
import os
import secrets
import unittest
import zipfile

from db import get_conn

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
    token = 'tok_' + secrets.token_hex(16)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (token, uid))
    return uid, token


class TestMcpSkillStandard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes.mcp_routes import bp as mcp_bp
        app = Flask(__name__)
        app.register_blueprint(mcp_bp)
        cls.client = app.test_client()

    def setUp(self):
        self.tag = 'mcps' + secrets.token_hex(4)
        self.uploaded_paths = []
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                self.u1, self.t1 = _mk_user(cur, self.tag + 'a')
                self.u2, self.t2 = _mk_user(cur, self.tag + 'b')
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content, "
                    "user_id, visibility, version) VALUES ('笔记', %s, %s, %s, "
                    "'正文', %s, 'private', 1)",
                    (self.tag + '笔记', self.tag + '-slug', self.tag + 'pid',
                     self.u1))
                self.doc_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO note_series (user_id, title) VALUES (%s, %s)",
                    (self.u1, self.tag + '合集'))
                self.series_id = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/mcp/clients',
                             headers={'Authorization': 'Bearer ' + self.t1},
                             json={'name': self.tag + '助手'})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        self.mcp_token = r.get_json()['token']

    def tearDown(self):
        from config import UPLOAD_FOLDER
        for rel in self.uploaded_paths:
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, rel))
            except OSError:
                pass
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (self.u1, self.u2):
                    for sql in (
                        "DELETE nt FROM note_tags nt JOIN tags t "
                        "ON t.id=nt.tag_id WHERE t.user_id=%s",
                        "DELETE FROM tags WHERE user_id=%s",
                        "DELETE FROM mcp_confirmations WHERE user_id=%s",
                        "DELETE FROM mcp_audit_logs WHERE user_id=%s",
                        "DELETE FROM mcp_tokens WHERE user_id=%s",
                        "DELETE FROM note_series WHERE user_id=%s",
                        "DELETE FROM folders WHERE user_id=%s",
                        "DELETE FROM files WHERE owner_user_id=%s",
                        "DELETE FROM user_quota WHERE user_id=%s",
                        "DELETE FROM tokens WHERE user_id=%s",
                    ):
                        cur.execute(sql, (uid,))
                cur.execute("DELETE FROM docs WHERE id=%s", (self.doc_id,))
                cur.execute("DELETE FROM resources WHERE id=%s",
                            (self.doc_id,))
                cur.execute("DELETE FROM users WHERE id IN (%s,%s)",
                            (self.u1, self.u2))
            conn.commit()
        finally:
            conn.close()

    # ── 辅助 ──
    def rpc(self, method, params=None, token=None, rid=1):
        headers = {}
        if token is not False:
            headers['Authorization'] = 'Bearer ' + (token or self.mcp_token)
        return self.client.post('/api/mcp', headers=headers, json={
            'jsonrpc': '2.0', 'id': rid, 'method': method,
            'params': params or {}})

    def tool(self, name, args, token=None):
        r = self.rpc('tools/call', {'name': name, 'arguments': args}, token)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        result = r.get_json()['result']
        return result, json.loads(result['content'][0]['text'])

    def scalar(self, sql, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                row = cur.fetchone()
                return list(row.values())[0] if row else None
        finally:
            conn.close()

    # ── skill 可安装 ──
    def test_skill_md_public_standard(self):
        r = self.client.get('/skill/zhiyu-skill.md')
        self.assertEqual(r.status_code, 200)
        text = r.get_data(as_text=True)
        self.assertTrue(text.startswith('---\n'), text[:80])
        self.assertIn('name: zhiyu', text)
        self.assertIn('description:', text)
        self.assertIn('https://www.zhiyur.cn/api/mcp', text)
        self.assertIn('https://www.zhiyur.cn/skill/zhiyu-skill.md', text)
        self.assertIn('/pairing/start', text)
        for name in ('create_folder', 'request_cover_upload',
                     'set_note_cover', 'set_series_cover', 'list_tags',
                     'set_note_tags', 'search_notes'):
            self.assertIn(name, text)
        # 无密钥：不出现真实令牌前缀的完整钥匙形态
        self.assertNotIn(self.mcp_token, text)

    def test_skill_zip_contains_same_skill_md(self):
        md = self.client.get('/skill/zhiyu-skill.md').get_data(as_text=True)
        r = self.client.get('/skill/zhiyu-skill.zip')
        self.assertEqual(r.status_code, 200)
        self.assertIn('zip', r.content_type)
        with zipfile.ZipFile(io.BytesIO(r.data)) as zf:
            self.assertEqual(zf.namelist(), ['zhiyu/SKILL.md'])
            self.assertEqual(zf.read('zhiyu/SKILL.md').decode('utf-8'), md)

    def test_legacy_skill_endpoint_same_content(self):
        new = self.client.get('/skill/zhiyu-skill.md').get_data(as_text=True)
        old = self.client.get('/api/mcp/skill')
        self.assertEqual(old.status_code, 200)
        self.assertEqual(old.get_data(as_text=True), new)

    # ── 协议核真 ──
    def test_initialize_version_negotiation_and_instructions(self):
        r = self.rpc('initialize', {'protocolVersion': '2099-01-01'})
        result = r.get_json()['result']
        self.assertEqual(result['protocolVersion'], '2025-03-26')
        self.assertIn('/skill/zhiyu-skill.md', result['instructions'])
        self.assertIn('create_folder', result['instructions'])
        r = self.rpc('initialize', {'protocolVersion': '2024-11-05'})
        self.assertEqual(r.get_json()['result']['protocolVersion'],
                         '2024-11-05')

    def test_unauthorized_401_with_www_authenticate(self):
        r = self.rpc('tools/list', token=False)
        self.assertEqual(r.status_code, 401)
        self.assertIn('Bearer', r.headers.get('WWW-Authenticate', ''))
        r = self.client.get('/api/mcp')
        self.assertEqual(r.status_code, 401)
        self.assertIn('Bearer', r.headers.get('WWW-Authenticate', ''))

    def test_notification_202_and_batch(self):
        r = self.client.post(
            '/api/mcp',
            headers={'Authorization': 'Bearer ' + self.mcp_token},
            json={'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        self.assertEqual(r.status_code, 202)
        r = self.client.post(
            '/api/mcp',
            headers={'Authorization': 'Bearer ' + self.mcp_token},
            json=[{'jsonrpc': '2.0', 'id': 1, 'method': 'ping'},
                  {'jsonrpc': '2.0', 'method': 'notifications/initialized'}])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()), 1)

    def test_tools_list_new_tools_with_examples(self):
        r = self.rpc('tools/list')
        tools = {t['name']: t for t in r.get_json()['result']['tools']}
        for name in ('create_folder', 'rename_folder', 'delete_folder',
                     'request_cover_upload', 'set_note_cover',
                     'set_series_cover', 'list_tags', 'set_note_tags'):
            self.assertIn(name, tools)
        for name, t in tools.items():
            self.assertIn('例', t['description'], name)
            for prop, schema in (t['inputSchema'].get('properties')
                                 or {}).items():
                self.assertTrue(schema.get('description'),
                                f'{name}.{prop} 缺参数说明')

    def test_not_found_error_is_human(self):
        result, payload = self.tool('get_note', {'key': '999999999'})
        self.assertTrue(result['isError'])
        self.assertEqual(payload['error'], 'not_found')
        hint = payload.get('message') or payload.get('hint') or ''
        self.assertIn('search_notes', hint)

    # ── 文件夹 ──
    def test_folder_create_rename_delete(self):
        _r, p = self.tool('create_folder', {'name': self.tag + '新夹'})
        self.assertNotIn('error', p, p)
        fid = p['folder_id']
        _r, p = self.tool('create_folder',
                          {'name': self.tag + '子夹', 'parent_id': fid})
        self.assertNotIn('error', p, p)
        child = p['folder_id']
        # 同级重名拒绝且说人话
        _r, p = self.tool('create_folder', {'name': self.tag + '新夹'})
        self.assertIn('同名', p['error'])
        # 改名
        _r, p = self.tool('rename_folder',
                          {'folder_id': fid, 'name': self.tag + '改名夹'})
        self.assertNotIn('error', p, p)
        self.assertEqual(self.scalar("SELECT name FROM folders WHERE id=%s",
                                     (fid,)), self.tag + '改名夹')
        # 有子文件夹不能删（站内语义），错误明说先处理子夹
        _r, p = self.tool('delete_folder', {'folder_id': fid})
        self.assertIn('子文件夹', p['error'])
        # 删空子夹 → 成功；再删父夹 → 成功
        _r, p = self.tool('delete_folder', {'folder_id': child})
        self.assertNotIn('error', p, p)
        _r, p = self.tool('delete_folder', {'folder_id': fid})
        self.assertNotIn('error', p, p)
        self.assertIsNone(self.scalar("SELECT id FROM folders WHERE id=%s",
                                      (fid,)))

    def test_delete_folder_with_notes_refused(self):
        _r, p = self.tool('create_folder', {'name': self.tag + '有笔记夹'})
        fid = p['folder_id']
        _r, p = self.tool('move_note',
                          {'doc_id': self.doc_id, 'folder_id': fid})
        self.assertNotIn('error', p, p)
        _r, p = self.tool('delete_folder', {'folder_id': fid})
        self.assertIn('笔记', p['error'])
        self.assertIn('move_note', p['error'])
        # 笔记没被动过、文件夹还在
        self.assertEqual(self.scalar(
            "SELECT folder_id FROM docs WHERE id=%s", (self.doc_id,)), fid)

    def test_folder_of_other_user_not_found(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s,%s)",
                            (self.u2, self.tag + '别人的夹'))
                other = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        _r, p = self.tool('rename_folder',
                          {'folder_id': other, 'name': '改掉'})
        self.assertEqual(p['error'], 'not_found')

    # ── 标签 ──
    def test_tags_list_and_set(self):
        _r, p = self.tool('set_note_tags',
                          {'doc_id': self.doc_id,
                           'tags': [self.tag + '甲', self.tag + '乙',
                                    self.tag + '甲']})
        self.assertNotIn('error', p, p)
        names = [t['name'] for t in p['tags']]
        self.assertEqual(sorted(names),
                         sorted([self.tag + '甲', self.tag + '乙']))
        _r, p = self.tool('list_tags', {})
        mine = {t['name']: t['count'] for t in p['tags']}
        self.assertEqual(mine.get(self.tag + '甲'), 1)
        # 整表替换 + 空数组摘光
        _r, p = self.tool('set_note_tags',
                          {'doc_id': self.doc_id, 'tags': []})
        self.assertEqual(p['tags'], [])
        # 别人的笔记不能贴
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO docs (type, title, slug, public_id, content,"
                    " user_id, visibility, version) VALUES ('笔记', %s, %s,"
                    " %s, 'x', %s, 'private', 1)",
                    (self.tag + '别人的', self.tag + '-s2', self.tag + 'p2',
                     self.u2))
                other_doc = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        _r, p = self.tool('set_note_tags',
                          {'doc_id': other_doc, 'tags': ['偷贴']})
        self.assertEqual(p['error'], 'not_found')
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM docs WHERE id=%s", (other_doc,))
                cur.execute("DELETE FROM resources WHERE id=%s", (other_doc,))
            conn.commit()
        finally:
            conn.close()

    # ── 封面 ──
    def test_cover_upload_chain_note_and_series(self):
        _r, p = self.tool('request_cover_upload',
                          {'filename': 'cover.png',
                           'content_type': 'image/png'})
        self.assertNotIn('error', p, p)
        self.assertEqual(p['method'], 'PUT')
        self.assertTrue(p['upload_id'])
        self.assertTrue(p['cover_path'].startswith('/uploads/images/'))
        # 按返回地址 PUT 图片字节（相对化到测试 client）
        url = p['upload_url']
        path = url[url.index('/api/mcp/cover-upload'):]
        r = self.client.put(path, data=PNG_1PX,
                            content_type='image/png')
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        cover = r.get_json()['cover_path']
        self.uploaded_paths.append(cover[len('/uploads/'):])
        # 设笔记封面 + 合集封面
        _r, p = self.tool('set_note_cover',
                          {'doc_id': self.doc_id, 'cover': cover})
        self.assertNotIn('error', p, p)
        self.assertEqual(self.scalar(
            "SELECT cover FROM docs WHERE id=%s", (self.doc_id,)), cover)
        _r, p = self.tool('set_series_cover',
                          {'series_id': self.series_id, 'cover': cover})
        self.assertNotIn('error', p, p)
        self.assertEqual(self.scalar(
            "SELECT cover FROM note_series WHERE id=%s",
            (self.series_id,)), cover)
        # 清掉封面
        _r, p = self.tool('set_note_cover',
                          {'doc_id': self.doc_id, 'cover': None})
        self.assertNotIn('error', p, p)
        self.assertIsNone(self.scalar(
            "SELECT cover FROM docs WHERE id=%s", (self.doc_id,)))

    def test_cover_rejects_external_and_foreign(self):
        _r, p = self.tool('set_note_cover',
                          {'doc_id': self.doc_id,
                           'cover': 'https://example.com/x.png'})
        self.assertIn('error', p)
        _r, p = self.tool('set_note_cover',
                          {'doc_id': self.doc_id,
                           'cover': '/uploads/images/n999999_nope.png'})
        self.assertIn('error', p)
        _r, p = self.tool('request_cover_upload',
                          {'filename': 'evil.exe',
                           'content_type': 'application/octet-stream'})
        self.assertIn('error', p)

    def test_cover_put_bad_signature_rejected(self):
        _r, p = self.tool('request_cover_upload',
                          {'filename': 'cover.png',
                           'content_type': 'image/png'})
        url = p['upload_url']
        path = url[url.index('/api/mcp/cover-upload'):]
        bad = path[:-4] + '0000'
        r = self.client.put(bad, data=PNG_1PX, content_type='image/png')
        self.assertIn(r.status_code, (401, 403))
        # 非图片字节也拒绝
        r = self.client.put(path, data=b'not an image at all',
                            content_type='image/png')
        self.assertEqual(r.status_code, 400)

    def test_read_only_token_cannot_write(self):
        r = self.client.post(
            '/api/mcp/clients',
            headers={'Authorization': 'Bearer ' + self.t1},
            json={'name': self.tag + '只读',
                  'permissions': {'read': True, 'draft': False,
                                  'publish': False}})
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        ro = r.get_json()['token']
        _r, p = self.tool('create_folder', {'name': self.tag + '不该建'},
                          token=ro)
        self.assertIn('error', p)
        _r, p = self.tool('list_tags', {}, token=ro)
        self.assertNotIn('error', p, p)


if __name__ == '__main__':
    unittest.main()
