# -*- coding: utf-8 -*-
"""消息 Office 文件在线预览（2026-12-26 遗留件）：
/api/preview/chat/<direct|group>/<msg_id>[/file]
只有会话成员能预览；非成员/不存在/非文件一律 404，不泄露存在性；
未登录 401；转码失败明说 failed（前端回退下载），不假装。
不连 DB：get_conn 与登录态都用替身。
跑法：venv/bin/python -m pytest tests/test_preview_chat_files.py -v
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
import auth  # noqa: E402
from routes import preview_routes as pr  # noqa: E402

ATT = {'url': '/uploads/chat/0123456789abcdef.docx', 'name': '方案.docx',
       'size': 1234, 'mime': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}


class _Cur:
    def __init__(self, db):
        self.db = db
        self.row = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.db.queries.append((sql, params))
        s = ' '.join(sql.split()).lower()
        uid = params[-1] if params else None
        if 'from messages' in s:
            m = self.db.direct.get(params[0])
            # 成员条件写进 SQL 时替身按同样的语义过滤
            if m and ('sender_id' in s and uid not in (m['sender_id'], m['receiver_id'])):
                m = None
            self.row = m
        elif 'from group_messages' in s:
            # 群聊 SQL 参数序：(user_id, msg_id)
            m = self.db.group.get(params[-1])
            if m and 'chat_group_members' in s and params[0] not in self.db.members.get(m['group_id'], set()):
                m = None
            self.row = m
        else:
            self.row = None

    def fetchone(self):
        return self.row


class _Conn:
    def __init__(self, db):
        self.db = db

    def cursor(self, *a, **k):
        return _Cur(self.db)

    def close(self):
        pass


class _Db:
    def __init__(self):
        self.queries = []
        self.direct = {7: {'id': 7, 'sender_id': 1, 'receiver_id': 2,
                           'kind': 'file', 'attachment': json.dumps(ATT)}}
        self.group = {9: {'id': 9, 'group_id': 5, 'sender_id': 1,
                          'kind': 'file', 'attachment': json.dumps(ATT)}}
        self.members = {5: {1, 2}}


class ChatPreviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(self.tmp.name, 'chat'))
        with open(os.path.join(self.tmp.name, 'chat', '0123456789abcdef.docx'), 'wb') as f:
            f.write(b'PK\x03\x04fake-docx')
        self.old_up, self.old_conn = pr.UPLOAD_FOLDER, pr.get_conn
        self.old_sess = auth.get_current_session
        pr.UPLOAD_FOLDER = self.tmp.name
        self.db = _Db()
        pr.get_conn = lambda: _Conn(self.db)
        self.me = {'id': 1}
        auth.get_current_session = lambda: (self.me, None)
        app = Flask(__name__)
        app.register_blueprint(pr.bp)
        self.client = app.test_client()

    def tearDown(self):
        pr.UPLOAD_FOLDER, pr.get_conn = self.old_up, self.old_conn
        auth.get_current_session = self.old_sess
        self.tmp.cleanup()

    def test_direct_member_gets_ready_and_file(self):
        # 转码替身：直接写出缓存 PDF（真 soffice 在集成验证里跑）
        orig = pr._convert_to_pdf
        pr._convert_to_pdf = lambda src, cache: (
            os.makedirs(os.path.dirname(cache), exist_ok=True),
            open(cache, 'wb').write(b'%PDF-1.4 fake'), True)[-1]
        try:
            r = self.client.get('/api/preview/chat/direct/7')
            self.assertEqual(r.status_code, 200, r.data)
            body = r.get_json()
            self.assertEqual(body['status'], 'ready')
            self.assertEqual(body['source_ext'], 'docx')
            self.assertEqual(body['url'], '/api/preview/chat/direct/7/file')
            r2 = self.client.get('/api/preview/chat/direct/7/file')
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.mimetype, 'application/pdf')
        finally:
            pr._convert_to_pdf = orig

    def test_group_member_ok_nonmember_404(self):
        orig = pr._convert_to_pdf
        pr._convert_to_pdf = lambda src, cache: (
            os.makedirs(os.path.dirname(cache), exist_ok=True),
            open(cache, 'wb').write(b'%PDF-1.4 fake'), True)[-1]
        try:
            self.me = {'id': 2}
            self.assertEqual(self.client.get('/api/preview/chat/group/9').status_code, 200)
            self.me = {'id': 99}  # 非群成员：404，不泄露存在性
            r = self.client.get('/api/preview/chat/group/9')
            self.assertEqual(r.status_code, 404)
            self.assertNotIn('方案', r.get_data(as_text=True))
            self.assertEqual(self.client.get('/api/preview/chat/group/9/file').status_code, 404)
        finally:
            pr._convert_to_pdf = orig

    def test_direct_stranger_and_missing_both_404(self):
        self.me = {'id': 99}
        r = self.client.get('/api/preview/chat/direct/7')
        self.assertEqual(r.status_code, 404)
        self.assertNotIn('方案', r.get_data(as_text=True))
        self.me = {'id': 1}
        self.assertEqual(self.client.get('/api/preview/chat/direct/12345').status_code, 404)
        self.assertEqual(self.client.get('/api/preview/chat/bogus/7').status_code, 404)

    def test_unauthenticated_401_no_leak(self):
        auth.get_current_session = lambda: (None, None)
        r = self.client.get('/api/preview/chat/direct/7')
        self.assertEqual(r.status_code, 401)
        self.assertNotIn('方案', r.get_data(as_text=True))

    def test_convert_failure_says_failed_not_ready(self):
        orig = pr._convert_to_pdf
        pr._convert_to_pdf = lambda src, cache: False
        try:
            r = self.client.get('/api/preview/chat/direct/7')
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_json()['status'], 'failed')
            self.assertEqual(self.client.get('/api/preview/chat/direct/7/file').status_code, 500)
        finally:
            pr._convert_to_pdf = orig

    def test_unsupported_ext_and_traversal_rejected(self):
        self.db.direct[8] = {'id': 8, 'sender_id': 1, 'receiver_id': 2, 'kind': 'file',
                             'attachment': json.dumps({'url': '/uploads/chat/0123456789abcdef.zip',
                                                       'name': 'a.zip', 'size': 3})}
        r = self.client.get('/api/preview/chat/direct/8')
        self.assertEqual(r.status_code, 400)
        self.db.direct[10] = {'id': 10, 'sender_id': 1, 'receiver_id': 2, 'kind': 'file',
                              'attachment': json.dumps({'url': '/uploads/chat/../../etc/passwd',
                                                        'name': 'x.docx', 'size': 3})}
        self.assertEqual(self.client.get('/api/preview/chat/direct/10').status_code, 404)
        # 文本消息不给预览
        self.db.direct[11] = {'id': 11, 'sender_id': 1, 'receiver_id': 2,
                              'kind': 'text', 'attachment': None}
        self.assertEqual(self.client.get('/api/preview/chat/direct/11').status_code, 404)


if __name__ == '__main__':
    unittest.main()
