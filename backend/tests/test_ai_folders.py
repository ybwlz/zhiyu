# -*- coding: utf-8 -*-
"""AI 文件夹管理工具测试：create_folder + move_notes_to_folder（含确认流程）。
跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_ai_folders.py -v
用本地 MariaDB（backend/.env 里的开发库 document，需先建库建表，见任务记录），
用完清理自己建的测试数据；不要在生产库上跑。
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_routes  # noqa: E402


def _seed_all():
    """建两个测试用户（各带 token）+ 用户1 的 6 篇笔记（3 篇智能小车、2 篇数学、1 篇 408）
    + 用户1 的一个已有文件夹「408」+ 用户2 的 1 篇智能小车笔记。"""
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '文件夹测试')",
                        ('ai-folder-test-' + suffix,))
            uid1 = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '文件夹测试2')",
                        ('ai-folder-test2-' + suffix,))
            uid2 = cur.lastrowid
            tok1 = secrets.token_hex(24)
            tok2 = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok1, uid1))
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok2, uid2))
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, '408', 0)",
                        (uid1,))
            fid_408 = cur.lastrowid
            notes = {}
            seed_notes = [
                ('n1', '智能小车', '智能小车 00-路线图', '# 智能小车路线图\n智能小车导航内容。'),
                ('n2', '智能小车', '智能小车 01-底盘', '# 智能小车底盘\n智能小车硬件内容。'),
                ('n3', '智能小车', '智能小车导航笔记', '# 智能小车导航\n智能小车导航算法内容。'),
                ('n4', '数学', '线性代数', '# 线性代数\n矩阵与向量内容。'),
                ('n5', '数学', '三角函数', '# 三角函数\n正弦余弦公式内容。'),
                ('n6', '408', '数据结构大纲', '# 数据结构大纲\n栈与队列内容。'),
            ]
            for key, typ, title, content in seed_notes:
                cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                            "VALUES (%s, %s, %s, %s, %s, %s, 'private')",
                            (typ, title, 'ai-folder-' + key + '-' + suffix, secrets.token_hex(8), content, uid1))
                notes[key] = cur.lastrowid
            cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                        "VALUES ('智能小车', '别人的小车笔记', %s, %s, '# 别人\n智能小车内容。', %s, 'private')",
                        ('ai-folder-m1-' + suffix, secrets.token_hex(8), uid2))
            notes['m1'] = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid1': uid1, 'uid2': uid2, 'tok1': tok1, 'tok2': tok2,
            'fid_408': fid_408, 'notes': notes}


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            nids = list(seed['notes'].values())
            ph = ','.join(['%s'] * len(nids))
            cur.execute(f"DELETE FROM ai_tool_confirmations WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute(f"DELETE FROM docs WHERE id IN ({ph})", nids)
            cur.execute("DELETE FROM folders WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)", (seed['uid1'], seed['uid2']))
        conn.commit()
    finally:
        conn.close()


def _fetch_one(sql, params=()):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()
    finally:
        conn.close()


def _folder_of_note(nid):
    row = _fetch_one("SELECT folder_id FROM docs WHERE id=%s", (nid,))
    return row['folder_id'] if row else None


def _uncategorized_count(uid):
    row = _fetch_one("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND folder_id IS NULL", (uid,))
    return (row or {}).get('c') or 0


def _db_delete_pending(tool_call_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM ai_tool_confirmations WHERE tool_call_id=%s", (tool_call_id,))
        conn.commit()
    finally:
        conn.close()


class _Base(unittest.TestCase):
    """每测前把种子笔记的 folder_id 复位回 NULL，并清掉上测建的文件夹（保留 408）与挂起记录。"""

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.user1 = {'id': cls.seed['uid1'], 'role': 'user'}
        cls.user2 = {'id': cls.seed['uid2'], 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def setUp(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                nids = list(self.seed['notes'].values())
                ph = ','.join(['%s'] * len(nids))
                cur.execute(f"UPDATE docs SET folder_id=NULL WHERE id IN ({ph})", nids)
                cur.execute("DELETE FROM folders WHERE user_id=%s AND id<>%s", (self.seed['uid1'], self.seed['fid_408']))
                cur.execute("DELETE FROM folders WHERE user_id=%s", (self.seed['uid2'],))
                cur.execute("DELETE FROM ai_tool_confirmations WHERE user_id IN (%s, %s)",
                            (self.seed['uid1'], self.seed['uid2']))
            conn.commit()
        finally:
            conn.close()

    def _folder_id_by_name(self, uid, name):
        row = _fetch_one("SELECT id FROM folders WHERE user_id=%s AND name=%s LIMIT 1", (uid, name))
        return row['id'] if row else None


class TestCreateFolder(_Base):
    """create_folder：新建、重名复用、空名、嵌套、跨用户同名。"""

    def test_create_new_folder(self):
        text, changed = ai_routes.run_ai_tool('create_folder', {'name': '智能小车'}, self.user1)
        self.assertTrue(changed)
        self.assertIn('已新建文件夹「智能小车」', text)
        fid = self._folder_id_by_name(self.seed['uid1'], '智能小车')
        self.assertIsNotNone(fid)
        row = _fetch_one("SELECT user_id, parent_id FROM folders WHERE id=%s", (fid,))
        self.assertEqual(row['user_id'], self.seed['uid1'])
        self.assertIsNone(row['parent_id'])

    def test_create_duplicate_reuses(self):
        ai_routes.run_ai_tool('create_folder', {'name': '智能小车'}, self.user1)
        text, changed = ai_routes.run_ai_tool('create_folder', {'name': '智能小车'}, self.user1)
        self.assertFalse(changed)
        self.assertIn('已存在', text)
        self.assertIn('复用', text)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM folders WHERE user_id=%s AND name='智能小车'",
                            (self.seed['uid1'],))
                self.assertEqual(cur.fetchone()['c'], 1)
        finally:
            conn.close()

    def test_create_empty_name_rejected(self):
        text, changed = ai_routes.run_ai_tool('create_folder', {'name': '   '}, self.user1)
        self.assertFalse(changed)
        self.assertIn('文件夹名', text)

    def test_create_nested_under_parent(self):
        text, changed = ai_routes.run_ai_tool(
            'create_folder', {'name': '子文件夹', 'parent_id': self.seed['fid_408']}, self.user1)
        self.assertTrue(changed)
        fid = self._folder_id_by_name(self.seed['uid1'], '子文件夹')
        row = _fetch_one("SELECT parent_id FROM folders WHERE id=%s", (fid,))
        self.assertEqual(row['parent_id'], self.seed['fid_408'])

    def test_create_same_name_different_user_ok(self):
        ai_routes.run_ai_tool('create_folder', {'name': '智能小车'}, self.user1)
        text, changed = ai_routes.run_ai_tool('create_folder', {'name': '智能小车'}, self.user2)
        self.assertTrue(changed)
        self.assertIsNotNone(self._folder_id_by_name(self.seed['uid2'], '智能小车'))


class TestMoveNotes(_Base):
    """move_notes_to_folder 直接执行（已确认路径）：按 id / 编号 / 关键词 / 分类、自动建文件夹、归属校验。"""

    def _make_folder(self, name='智能小车'):
        ai_routes.run_ai_tool('create_folder', {'name': name}, self.user1)
        return self._folder_id_by_name(self.seed['uid1'], name)

    def test_move_by_note_ids(self):
        fid = self._make_folder()
        n1, n2 = self.seed['notes']['n1'], self.seed['notes']['n2']
        before = _uncategorized_count(self.seed['uid1'])
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid, 'note_ids': [n1, n2]}, self.user1)
        self.assertTrue(changed)
        self.assertIn('已把 2 篇笔记移到文件夹「智能小车」', text)
        self.assertEqual(_folder_of_note(n1), fid)
        self.assertEqual(_folder_of_note(n2), fid)
        self.assertEqual(_uncategorized_count(self.seed['uid1']), before - 2)

    def test_move_by_note_refs(self):
        fid = self._make_folder()
        refs = ai_routes._register_note_refs(self.seed['uid1'], [
            {'id': self.seed['notes']['n1'], 'public_id': 'x'},
            {'id': self.seed['notes']['n2'], 'public_id': 'y'}])
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid, 'note_refs': refs}, self.user1)
        self.assertTrue(changed)
        self.assertIn('已把 2 篇笔记移到文件夹「智能小车」', text)
        self.assertEqual(_folder_of_note(self.seed['notes']['n1']), fid)

    def test_move_by_keyword(self):
        fid = self._make_folder()
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid, 'keyword': '智能小车'}, self.user1)
        self.assertTrue(changed)
        self.assertIn('已把 3 篇笔记移到文件夹「智能小车」', text)
        for k in ('n1', 'n2', 'n3'):
            self.assertEqual(_folder_of_note(self.seed['notes'][k]), fid)
        # 数学/408 的笔记不动
        self.assertIsNone(_folder_of_note(self.seed['notes']['n4']))
        self.assertIsNone(_folder_of_note(self.seed['notes']['n6']))

    def test_move_by_category(self):
        fid = self._make_folder()
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid, 'category': '智能小车'}, self.user1)
        self.assertTrue(changed)
        self.assertIn('已把 3 篇笔记移到文件夹「智能小车」', text)
        for k in ('n1', 'n2', 'n3'):
            self.assertEqual(_folder_of_note(self.seed['notes'][k]), fid)

    def test_move_by_folder_name(self):
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_name': '408', 'note_ids': [self.seed['notes']['n6']]}, self.user1)
        self.assertTrue(changed)
        self.assertEqual(_folder_of_note(self.seed['notes']['n6']), self.seed['fid_408'])

    def test_move_auto_creates_missing_folder(self):
        # 目标文件夹不存在：移动时自动新建，再移动
        self.assertIsNone(self._folder_id_by_name(self.seed['uid1'], '智能小车'))
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder',
            {'folder_name': '智能小车', 'note_ids': [self.seed['notes']['n1']]}, self.user1)
        self.assertTrue(changed)
        fid = self._folder_id_by_name(self.seed['uid1'], '智能小车')
        self.assertIsNotNone(fid)
        self.assertEqual(_folder_of_note(self.seed['notes']['n1']), fid)

    def test_move_to_nonexistent_folder_id_rejected(self):
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder',
            {'folder_id': 999999999, 'note_ids': [self.seed['notes']['n1']]}, self.user1)
        self.assertFalse(changed)
        self.assertIn('找不到目标文件夹', text)
        self.assertIsNone(_folder_of_note(self.seed['notes']['n1']))

    def test_move_other_users_note_not_moved(self):
        fid = self._make_folder()
        m1 = self.seed['notes']['m1']
        n1 = self.seed['notes']['n1']
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid, 'note_ids': [n1, m1]}, self.user1)
        self.assertTrue(changed)
        self.assertIn('已把 1 篇笔记移到文件夹「智能小车」', text)
        self.assertEqual(_folder_of_note(n1), fid)
        self.assertIsNone(_folder_of_note(m1))  # 别人的笔记不动

    def test_move_already_in_folder(self):
        fid = self._make_folder()
        n1 = self.seed['notes']['n1']
        ai_routes.run_ai_tool('move_notes_to_folder', {'folder_id': fid, 'note_ids': [n1]}, self.user1)
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid, 'note_ids': [n1]}, self.user1)
        self.assertFalse(changed)
        self.assertIn('已经在文件夹「智能小车」里了', text)

    def test_move_no_selector_rejected(self):
        fid = self._make_folder()
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid}, self.user1)
        self.assertFalse(changed)
        self.assertIn('请提供要移动的笔记', text)

    def test_move_no_match(self):
        fid = self._make_folder()
        text, changed = ai_routes.run_ai_tool(
            'move_notes_to_folder', {'folder_id': fid, 'category': '不存在的分类'}, self.user1)
        self.assertFalse(changed)
        self.assertIn('没有找到要移动的笔记', text)


class TestMoveConfirmFlow(_Base):
    """批量移动走确认流程：挂起归一化、未确认不执行、确认后执行、取消/403/410/404/重复确认。"""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        app = Flask(__name__)
        app.register_blueprint(ai_routes.bp)
        cls.client = app.test_client()

    def _auth(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _suspend_move(self, args, session_id=None):
        return ai_routes._suspend_tool_call(self.user1, session_id, 'move_notes_to_folder', args, False, False)

    def test_suspend_normalizes_refs_and_folder(self):
        refs = ai_routes._register_note_refs(self.seed['uid1'], [
            {'id': self.seed['notes']['n1'], 'public_id': 'x'},
            {'id': self.seed['notes']['n2'], 'public_id': 'y'}])
        payload = self._suspend_move({'folder_name': '408', 'note_refs': refs})
        try:
            self.assertEqual(payload['tool'], 'move_notes_to_folder')
            self.assertEqual(payload['summary'], '把 2 篇笔记移到文件夹「408」')
            row = _fetch_one("SELECT args_json FROM ai_tool_confirmations WHERE tool_call_id=%s",
                             (payload['tool_call_id'],))
            self.assertIsNotNone(row)
            args = json.loads(row['args_json'])
            self.assertNotIn('note_refs', args)
            self.assertEqual(sorted(args['note_ids']),
                             sorted([self.seed['notes']['n1'], self.seed['notes']['n2']]))
            self.assertEqual(args['folder_id'], self.seed['fid_408'])
            self.assertEqual(args['folder_name'], '408')
            # 挂起时还没移动
            self.assertIsNone(_folder_of_note(self.seed['notes']['n1']))
        finally:
            _db_delete_pending(payload['tool_call_id'])

    def test_suspend_by_category_freezes_list(self):
        payload = self._suspend_move({'folder_name': '408', 'category': '智能小车'})
        try:
            self.assertEqual(payload['summary'], '把 3 篇笔记移到文件夹「408」')
            row = _fetch_one("SELECT args_json FROM ai_tool_confirmations WHERE tool_call_id=%s",
                             (payload['tool_call_id'],))
            args = json.loads(row['args_json'])
            self.assertNotIn('category', args)
            self.assertEqual(len(args['note_ids']), 3)
        finally:
            _db_delete_pending(payload['tool_call_id'])

    def test_pending_tool_summary_move(self):
        title, summary = ai_routes._pending_tool_summary(
            'move_notes_to_folder',
            {'folder_id': self.seed['fid_408'], 'folder_name': '408',
             'note_ids': [1, 2, 3]}, self.user1)
        self.assertIsNone(title)
        self.assertEqual(summary, '把 3 篇笔记移到文件夹「408」')

    def test_confirm_true_moves_notes(self):
        payload = self._suspend_move(
            {'folder_name': '408', 'note_ids': [self.seed['notes']['n1'], self.seed['notes']['n2']]})
        n1 = self.seed['notes']['n1']
        self.assertIsNone(_folder_of_note(n1))  # 挂起时还没移
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertTrue(body['executed'])
        self.assertIn('已把 2 篇笔记移到文件夹「408」', body['message'])
        self.assertEqual(_folder_of_note(n1), self.seed['fid_408'])
        self.assertEqual(_folder_of_note(self.seed['notes']['n2']), self.seed['fid_408'])

    def test_confirm_false_discards(self):
        payload = self._suspend_move(
            {'folder_name': '408', 'note_ids': [self.seed['notes']['n1']]})
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': False},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 200)
        body = r.get_json()
        self.assertTrue(body['ok'])
        self.assertFalse(body['executed'])
        self.assertIsNone(_folder_of_note(self.seed['notes']['n1']))
        self.assertIsNone(_fetch_one("SELECT id FROM ai_tool_confirmations WHERE tool_call_id=%s",
                                     (payload['tool_call_id'],)))

    def test_confirm_wrong_user_403(self):
        payload = self._suspend_move(
            {'folder_name': '408', 'note_ids': [self.seed['notes']['n1']]})
        try:
            r = self.client.post('/api/ai/tool-confirm', json={
                'tool_call_id': payload['tool_call_id'], 'confirm': True},
                headers=self._auth(self.seed['tok2']))
            self.assertEqual(r.status_code, 403)
            self.assertIsNone(_folder_of_note(self.seed['notes']['n1']))
        finally:
            _db_delete_pending(payload['tool_call_id'])

    def test_confirm_expired_410(self):
        payload = self._suspend_move(
            {'folder_name': '408', 'note_ids': [self.seed['notes']['n1']]})
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE ai_tool_confirmations SET created_at = NOW() - INTERVAL 11 MINUTE "
                            "WHERE tool_call_id=%s", (payload['tool_call_id'],))
            conn.commit()
        finally:
            conn.close()
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 410)
        self.assertIsNone(_folder_of_note(self.seed['notes']['n1']))

    def test_confirm_twice_second_404(self):
        payload = self._suspend_move(
            {'folder_name': '408', 'note_ids': [self.seed['notes']['n1']]})
        r1 = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': payload['tool_call_id'], 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r2.status_code, 404)

    def test_confirm_nonexistent_404(self):
        r = self.client.post('/api/ai/tool-confirm', json={
            'tool_call_id': 'no-such-id', 'confirm': True},
            headers=self._auth(self.seed['tok1']))
        self.assertEqual(r.status_code, 404)


class TestToolDefinitions(unittest.TestCase):
    """工具注册：AI_TOOLS 里有新工具，move 在破坏性集合里，create 不在。"""

    def test_tools_registered(self):
        names = [t['function']['name'] for t in ai_routes.AI_TOOLS]
        self.assertIn('create_folder', names)
        self.assertIn('move_notes_to_folder', names)
        resp_names = [t['name'] for t in ai_routes.AI_TOOLS_RESPONSES
                      if t.get('type') == 'function']
        self.assertIn('create_folder', resp_names)
        self.assertIn('move_notes_to_folder', resp_names)

    def test_move_is_destructive_create_is_not(self):
        self.assertIn('move_notes_to_folder', ai_routes._DESTRUCTIVE_AI_TOOLS)
        self.assertNotIn('create_folder', ai_routes._DESTRUCTIVE_AI_TOOLS)
