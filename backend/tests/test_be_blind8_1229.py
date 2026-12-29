# -*- coding: utf-8 -*-
"""后端盲区第八组（2026-12-29）：余量盘点清尾 + 过期 MCP 复活口径。

盘点（脚本扫全部路由 vs 测试文本）：441 条路由，路径从未出现在
测试的 10 条、路径在但方法未见的 11 条。本组真走其中最高风险
一批（能改数据/泄露私密/烧 AI 的写与权限路由），发现：
- 过期 MCP 接入仍可 PATCH 延长复活同一把钥匙（App/网页对
  已过期/已撤销只给删记录、文案是钥匙失效——过期应同撤销，
  不能再改，要继续用重新新建）；
- 公开纸笔记的 OCR 校对 PUT 只查可见性，任何登录用户能改
  共享 OCR 文本（涂改他人公开笔记的识别结果）；
- POST /api/ai/memory 传列表/字符串 body 直接 500；
- POST 笔记总结 summary 传字典被 str() 存成垃圾、列表 body 500。

跑法（backend 目录）：DB_HOST=127.0.0.1 <venv>/python -m pytest
tests/test_be_blind8_1229.py -v（本地 MariaDB，自建自清）。
"""
import os
import secrets
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from werkzeug.security import generate_password_hash  # noqa: E402

from config import UPLOAD_FOLDER  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


class Blind8Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.suffix = secrets.token_hex(3)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for tag, role in [('owner', 'user'), ('other', 'user'),
                                  ('admin', 'admin')]:
                    cur.execute(
                        "INSERT INTO users (username, password_hash, nickname,"
                        " email, email_verified, public_id, role, points)"
                        " VALUES (%s,%s,%s,%s,1,%s,%s,100)",
                        (f'b8-{tag}-{cls.suffix}',
                         generate_password_hash('x'), f'盲八{tag}',
                         f'b8-{tag}-{cls.suffix}@example.com',
                         secrets.token_hex(8), role))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute(
                        "INSERT INTO tokens (token, user_id, expires_at)"
                        " VALUES (%s,%s,NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[tag] = {
                        'id': uid,
                        'headers': {'Authorization': 'Bearer ' + tok}}
                oid = cls.users['owner']['id']
                # 公开纸笔记（带 PDF 附件）+ 私密笔记
                cls.hexname = secrets.token_hex(8)
                imp_dir = os.path.join(UPLOAD_FOLDER, 'imports')
                os.makedirs(imp_dir, exist_ok=True)
                cls.pdf_path = os.path.join(imp_dir, cls.hexname + '.pdf')
                import pymupdf
                d = pymupdf.open()
                d.new_page(width=595, height=842)
                d.save(cls.pdf_path)
                d.close()
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,"
                    "user_id,visibility,attachment,downloadable) VALUES"
                    " ('笔记','b8公开纸',%s,%s,'正文',%s,'public',%s,1)",
                    ('b8-pub-' + cls.suffix, secrets.token_hex(8), oid,
                     'imports/' + cls.hexname + '.pdf'))
                cls.pub_doc = cur.lastrowid
                cur.execute(
                    "INSERT INTO docs (type,title,slug,public_id,content,"
                    "user_id,visibility) VALUES"
                    " ('笔记','b8私密',%s,%s,'秘密正文',%s,'private')",
                    ('b8-priv-' + cls.suffix, secrets.token_hex(8), oid))
                cls.priv_doc = cur.lastrowid
                cur.execute(
                    "INSERT INTO paper_ocr (doc_id,page,text,words,engine)"
                    " VALUES (%s,1,'原文识别','[]','tesseract')",
                    (cls.pub_doc,))
                # 试卷/场次/评分标准/AI 会话/记忆条目
                cur.execute("INSERT INTO exam_papers (owner_id,title)"
                            " VALUES (%s,'b8卷')", (oid,))
                cls.paper_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO exam_sessions (user_id,total_count,paper_id,"
                    "score,total_score) VALUES (%s,0,%s,0,0)",
                    (oid, cls.paper_id))
                cls.session_id = cur.lastrowid
                cur.execute(
                    "INSERT INTO grading_rubrics (owner_id,paper_id,points)"
                    " VALUES (%s,%s,'[]')", (oid, cls.paper_id))
                cls.rubric_id = cur.lastrowid
                cur.execute("INSERT INTO ai_sessions (user_id,title)"
                            " VALUES (%s,'b8会话')", (oid,))
                cls.ai_session = cur.lastrowid
                cur.execute(
                    "INSERT INTO ai_memory_items (user_id,content,status)"
                    " VALUES (%s,'b8待确认','pending')", (oid,))
                cls.mem_pending = cur.lastrowid
                cur.execute(
                    "INSERT INTO ai_memory_items (user_id,content,status)"
                    " VALUES (%s,'b8已生效','confirmed')", (oid,))
                cls.mem_confirmed = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        # MCP 接入：active / expired / revoked 各一（走真接口建）
        h = cls.users['owner']['headers']
        cls.mcp = {}
        for tag in ('active', 'expired', 'revoked'):
            r = cls.client.post('/api/mcp/clients', headers=h,
                                json={'name': 'b8-' + tag})
            assert r.status_code == 201, r.get_json()
            cls.mcp[tag] = r.get_json()['id']
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE mcp_tokens SET expires_at="
                            "NOW() - INTERVAL 1 DAY WHERE id=%s",
                            (cls.mcp['expired'],))
            conn.commit()
        finally:
            conn.close()
        r = cls.client.post(
            f"/api/mcp/clients/{cls.mcp['revoked']}/revoke", headers=h)
        assert r.status_code == 200, r.get_json()
        # 备份快照文件（owner 名下）
        cls.snap_name = '20261229-120000-' + secrets.token_hex(4) + '.zip'
        snap_dir = os.path.join(UPLOAD_FOLDER, 'backups',
                                str(cls.users['owner']['id']))
        os.makedirs(snap_dir, exist_ok=True)
        cls.snap_path = os.path.join(snap_dir, cls.snap_name)
        with open(cls.snap_path, 'wb') as f:
            f.write(b'PK\x03\x04b8snapshot')

    @classmethod
    def tearDownClass(cls):
        uids = [u['id'] for u in cls.users.values()]
        ph = ','.join(['%s'] * len(uids))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for sql in [
                        "DELETE FROM mcp_tokens WHERE user_id IN (%s)" % ph,
                        "DELETE FROM paper_ocr WHERE doc_id IN"
                        " (SELECT id FROM docs WHERE user_id IN (%s))" % ph,
                        "DELETE FROM note_summaries WHERE user_id IN (%s)" % ph,
                        "DELETE FROM docs WHERE user_id IN (%s)" % ph,
                        "DELETE FROM grading_rubrics WHERE owner_id IN (%s)" % ph,
                        "DELETE FROM exam_sessions WHERE user_id IN (%s)" % ph,
                        "DELETE FROM exam_papers WHERE owner_id IN (%s)" % ph,
                        "DELETE FROM ai_session_messages WHERE session_id IN"
                        " (SELECT id FROM ai_sessions WHERE user_id IN (%s))" % ph,
                        "DELETE FROM ai_sessions WHERE user_id IN (%s)" % ph,
                        "DELETE FROM ai_memory_items WHERE user_id IN (%s)" % ph,
                        "DELETE FROM user_ai_memory WHERE user_id IN (%s)" % ph,
                        "DELETE FROM reading_progress WHERE user_id IN (%s)" % ph,
                        "DELETE FROM tokens WHERE user_id IN (%s)" % ph,
                        "DELETE FROM users WHERE id IN (%s)" % ph]:
                    cur.execute(sql, uids)
            conn.commit()
        finally:
            conn.close()
        for p in (cls.pdf_path, cls.snap_path):
            try:
                os.remove(p)
            except OSError:
                pass
        shutil.rmtree(os.path.join(UPLOAD_FOLDER, 'previews', 'paper',
                                   cls.hexname), ignore_errors=True)

    def h(self, tag):
        return self.users[tag]['headers']

    # ── 过期 MCP 不能复活 ──
    def test_mcp_expired_patch_cannot_revive(self):
        cid = self.mcp['expired']
        for payload in ({'expires_days': 30}, {'expires_days': None},
                        {'name': '复活'}, {'permissions': {'read': True}}):
            r = self.client.patch(f'/api/mcp/clients/{cid}',
                                  headers=self.h('owner'), json=payload)
            self.assertEqual(r.status_code, 400, payload)
            self.assertIn('已过期', r.get_json().get('error', ''))
            self.assertIn('重新新建', r.get_json().get('error', ''))
        r = self.client.get('/api/mcp/clients', headers=self.h('owner'))
        row = [c for c in r.get_json()['clients'] if c['id'] == cid][0]
        self.assertEqual(row['status'], 'expired')
        # 已过期仍可删记录（归档口径不变）
        r = self.client.delete(f'/api/mcp/clients/{cid}',
                               headers=self.h('owner'))
        self.assertEqual(r.status_code, 200)

    def test_mcp_revoked_patch_still_blocked_active_extend_ok(self):
        r = self.client.patch(f"/api/mcp/clients/{self.mcp['revoked']}",
                              headers=self.h('owner'),
                              json={'expires_days': 30})
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(f"/api/mcp/clients/{self.mcp['active']}",
                              headers=self.h('owner'),
                              json={'expires_days': 30})
        self.assertEqual(r.status_code, 200, r.get_json())
        self.assertEqual(r.get_json()['client']['status'], 'active')

    def test_mcp_tokens_get_alias_own_only(self):
        r = self.client.get('/api/mcp/tokens', headers=self.h('other'))
        self.assertEqual(r.status_code, 200)
        ids = [c['id'] for c in r.get_json()['clients']]
        self.assertNotIn(self.mcp['active'], ids)

    # ── paper OCR 校对只许作者 ──
    def test_paper_ocr_put_non_owner_forbidden(self):
        url = f'/api/paper/{self.pub_doc}/page/1/ocr'
        r = self.client.put(url, headers=self.h('other'),
                            json={'text': '涂改后的文字'})
        self.assertEqual(r.status_code, 403, r.get_json())
        r = self.client.get(url, headers=self.h('owner'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()['data']['text'], '原文识别')
        r = self.client.put(url, headers=self.h('owner'),
                            json={'text': '作者校对'})
        self.assertEqual(r.status_code, 200, r.get_json())
        # 还原，免得用例顺序互相影响
        self.client.put(url, headers=self.h('owner'),
                        json={'text': '原文识别'})

    # ── AI 记忆整份读写 ──
    def test_ai_memory_whole_bad_body_and_isolation(self):
        for bad in (['x'], 'text', 123):
            r = self.client.post('/api/ai/memory', headers=self.h('owner'),
                                 json=bad)
            self.assertEqual(r.status_code, 400, bad)
        r = self.client.post('/api/ai/memory', headers=self.h('owner'),
                             json={'style': '简洁', 'facts': ['b8事实']})
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.get('/api/ai/memory', headers=self.h('owner'))
        self.assertEqual(r.get_json()['style'], '简洁')
        r = self.client.get('/api/ai/memory', headers=self.h('other'))
        self.assertNotIn('b8事实', str(r.get_json()))
        r = self.client.get('/api/ai/memory')
        self.assertEqual(r.status_code, 401)

    def test_ai_memory_reject_only_pending_own(self):
        r = self.client.post(
            f"/api/ai/memory/items/{self.mem_pending}/reject",
            headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.post(
            f"/api/ai/memory/items/{self.mem_confirmed}/reject",
            headers=self.h('owner'))
        self.assertEqual(r.status_code, 404)  # 已生效不能假装拒绝成功
        r = self.client.post(
            f"/api/ai/memory/items/{self.mem_pending}/reject",
            headers=self.h('owner'))
        self.assertEqual(r.status_code, 200)

    # ── 笔记总结 ──
    def test_note_summary_type_and_isolation(self):
        url = f'/api/notes/{self.pub_doc}/summary'
        for bad in ({'summary': {'x': 1}}, {'summary': ['x']}, ['x']):
            r = self.client.post(url, headers=self.h('owner'), json=bad)
            self.assertEqual(r.status_code, 400, bad)
        r = self.client.post(url, headers=self.h('owner'),
                             json={'summary': 'b8总结'})
        self.assertEqual(r.status_code, 200)
        r = self.client.get(url, headers=self.h('owner'))
        self.assertEqual(r.get_json()['summary'], 'b8总结')
        r = self.client.get(url, headers=self.h('other'))
        self.assertEqual(r.status_code, 404)  # 总结不随笔记公开
        r = self.client.post(f'/api/notes/{self.priv_doc}/summary',
                             headers=self.h('other'),
                             json={'summary': '偷存'})
        self.assertIn(r.status_code, (403, 404))

    # ── 备份快照下载 ──
    def test_backup_snapshot_download_isolation(self):
        url = '/api/backup/snapshots/' + self.snap_name
        r = self.client.get(url, headers=self.h('owner'))
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'b8snapshot', r.data)
        r = self.client.get(url, headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/backup/snapshots/..%2F..%2F.env',
                            headers=self.h('owner'))
        self.assertEqual(r.status_code, 404)
        r = self.client.get(url)
        self.assertEqual(r.status_code, 401)

    # ── 试卷评分标准/补打分 ──
    def test_paper_rubrics_owner_only(self):
        base = f'/api/exam-papers/{self.paper_id}'
        r = self.client.post(base + '/rubrics/generate',
                             headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.get(base + '/rubrics', headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.post(
            f'{base}/attempts/{self.session_id}/regrade',
            headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.post(base + '/rubrics/generate',
                             headers=self.h('owner'))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.get(base + '/rubrics', headers=self.h('owner'))
        self.assertEqual(r.status_code, 200)
        r = self.client.post(
            f'{base}/attempts/{self.session_id}/regrade',
            headers=self.h('owner'))
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.delete(f'/api/rubrics/{self.rubric_id}',
                               headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.delete(f'/api/rubrics/{self.rubric_id}',
                               headers=self.h('owner'))
        self.assertEqual(r.status_code, 200)

    # ── AI 会话删除/互动状态/站点配置/阅读进度/by-slug ──
    def test_ai_session_delete_owner_only(self):
        r = self.client.delete(f'/api/ai/sessions/{self.ai_session}',
                               headers=self.h('other'))
        self.assertEqual(r.status_code, 404)
        r = self.client.delete(f'/api/ai/sessions/{self.ai_session}',
                               headers=self.h('owner'))
        self.assertEqual(r.status_code, 200)

    def test_interact_and_by_slug_visibility(self):
        r = self.client.get(f'/api/notes/{self.priv_doc}/interact',
                            headers=self.h('other'))
        self.assertIn(r.status_code, (403, 404))
        r = self.client.get(f'/api/notes/{self.pub_doc}/interact')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()['liked'])
        r = self.client.get('/api/docs/by-slug/b8-priv-' + self.suffix,
                            headers=self.h('other'))
        self.assertIn(r.status_code, (403, 404))
        r = self.client.get('/api/docs/by-slug/b8-pub-' + self.suffix)
        self.assertEqual(r.status_code, 200)

    def test_admin_site_config_get_role_and_reading_progress(self):
        r = self.client.get('/api/admin/site-config',
                            headers=self.h('owner'))
        self.assertEqual(r.status_code, 403)
        r = self.client.get('/api/admin/site-config',
                            headers=self.h('admin'))
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/reading-progress',
                             headers=self.h('owner'),
                             json={'doc_id': self.pub_doc, 'pct': 50})
        self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.get('/api/reading-progress',
                            headers=self.h('other'))
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(self.pub_doc,
                         [x['doc_id'] for x in r.get_json()])


if __name__ == '__main__':
    unittest.main()
