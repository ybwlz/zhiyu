# -*- coding: utf-8 -*-
"""AI 出题补齐（2026-12-29 yao 真机追问）：多选笔记 / 主题描述 / 搜索范围。

同步 POST /api/questions/generate 与任务中心 pipeline 同口径。
AI 一律 mock，不打真接口；本地 MariaDB，自建数据用完清理。
"""
import json
import os
import secrets
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes import ai_routes, ai_task_routes  # noqa: E402

NOTE_A = '光合作用是植物利用光能，在叶绿体中把二氧化碳和水合成有机物并释放氧气的过程。'
NOTE_B = '呼吸作用是细胞在酶的催化下，把有机物氧化分解并释放能量的过程，主要场所是线粒体。'


def _q(stem, answer='A', quote=None, note_id=None, tag='光合作用'):
    d = {'stem': stem, 'qtype': 'single',
         'options': [{'key': 'A', 'text': '叶绿体'}, {'key': 'B', 'text': '线粒体'},
                     {'key': 'C', 'text': '细胞核'}, {'key': 'D', 'text': '核糖体'}],
         'answer': answer, 'explanation': '解析讲知识点本身。', 'difficulty': 2,
         'knowledge_tag': tag}
    if quote is not None:
        d['source_quote'] = quote
    if note_id is not None:
        d['source_note_id'] = note_id
    return d


class GenerateMultiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        suffix = secrets.token_hex(4)
        cls.users = {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for name in ('a', 'b'):
                    cur.execute("INSERT INTO users (username, password_hash, nickname) "
                                "VALUES (%s, 'x', %s)",
                                ('qm-' + name + '-' + suffix, '多选' + name))
                    uid = cur.lastrowid
                    tok = secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
                    cls.users[name] = (uid, tok)
            conn.commit()
        finally:
            conn.close()
        cls.uid_a, cls.tok_a = cls.users['a']
        cls.uid_b, cls.tok_b = cls.users['b']
        cls.doc_ids, cls.folder_ids, cls.series_ids = [], [], []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for sid in cls.series_ids:
                    cur.execute("DELETE FROM note_series_items WHERE series_id=%s", (sid,))
                    cur.execute("DELETE FROM note_series WHERE id=%s", (sid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                for fid in cls.folder_ids:
                    cur.execute("DELETE FROM folders WHERE id=%s", (fid,))
                for uid in (cls.uid_a, cls.uid_b):
                    cur.execute("DELETE FROM ai_tasks WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM questions WHERE owner_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok):
        return {'Authorization': 'Bearer ' + tok}

    def _mk_note(self, tok, title, content, visibility='private', folder_id=None):
        r = self.client.post('/api/docs', json={
            'type': '笔记', 'title': title, 'content': content,
            'visibility': visibility}, headers=self._h(tok))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        did = r.get_json()['id']
        self.__class__.doc_ids.append(did)
        if folder_id:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("UPDATE docs SET folder_id=%s WHERE id=%s",
                                (folder_id, did))
                    cur.execute("UPDATE resources SET folder_id=%s WHERE id=%s",
                                (folder_id, did))
                conn.commit()
            finally:
                conn.close()
        return did

    def _mk_folder(self, uid, name='出题夹'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO folders (user_id, name) VALUES (%s, %s)",
                            (uid, name))
                fid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        self.__class__.folder_ids.append(fid)
        return fid

    def _mk_series(self, uid, title, doc_ids):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO note_series (user_id, title) VALUES (%s, %s)",
                            (uid, title))
                sid = cur.lastrowid
                for i, did in enumerate(doc_ids):
                    cur.execute("INSERT INTO note_series_items "
                                "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                                (sid, did, i))
            conn.commit()
        finally:
            conn.close()
        self.__class__.series_ids.append(sid)
        return sid

    def _gen(self, tok, body):
        return self.client.post('/api/questions/generate', json=body,
                                headers=self._h(tok))

    def _capture(self, payload_items):
        captured = {}

        def fake(system, user_msg, **kw):
            captured['system'] = system
            captured['user'] = user_msg
            captured['kw'] = kw
            return json.dumps(payload_items, ensure_ascii=False), ''
        return captured, mock.patch.object(
            ai_routes, '_call_deepseek_text', fake)

    # ── 1. 多选笔记：依据标注出自哪篇 ─────────────────────
    def test_multi_notes_source_attribution(self):
        na = self._mk_note(self.tok_a, '光合作用篇', NOTE_A)
        nb = self._mk_note(self.tok_a, '呼吸作用篇', NOTE_B)
        items = [_q('光合作用的主要场所是？', quote=NOTE_A, note_id=na),
                 _q('呼吸作用的主要场所是？', answer='B', quote=NOTE_B,
                    note_id=nb, tag='呼吸作用')]
        captured, patcher = self._capture(items)
        with patcher:
            r = self._gen(self.tok_a, {'note_ids': [na, nb], 'count': 2,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['basis'], 'notes')
        self.assertEqual({s['note_id'] for s in data['sources']}, {na, nb})
        got = data['items']
        self.assertEqual(got[0]['source_id'], na)
        self.assertEqual(got[0]['source_note_id'], na)
        self.assertEqual(got[0]['source_note_title'], '光合作用篇')
        self.assertEqual(got[1]['source_id'], nb)
        self.assertEqual(got[1]['source_note_title'], '呼吸作用篇')
        # 两篇正文都进了提示词，且标了笔记 id 供模型回标
        self.assertIn(NOTE_A, captured['user'])
        self.assertIn(NOTE_B, captured['user'])
        self.assertIn(str(na), captured['user'])
        self.assertIn('source_note_id', captured['system'])

    def test_multi_notes_quote_infers_note_when_model_forgets_label(self):
        na = self._mk_note(self.tok_a, '光合作用篇2', NOTE_A)
        nb = self._mk_note(self.tok_a, '呼吸作用篇2', NOTE_B)
        items = [_q('呼吸作用的主要场所是？', answer='B', quote=NOTE_B)]
        _c, patcher = self._capture(items)
        with patcher:
            r = self._gen(self.tok_a, {'note_ids': [na, nb], 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        got = r.get_json()['data']['items']
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]['source_note_id'], nb)

    def test_multi_notes_limits_and_validation(self):
        na = self._mk_note(self.tok_a, '上限篇', NOTE_A)
        big = self._mk_note(self.tok_a, '超长篇', '光' * 37000)
        cases = [
            {'note_ids': [], 'count': 1, 'qtypes': ['single']},
            {'note_ids': 'x', 'count': 1, 'qtypes': ['single']},
            {'note_ids': [na, 'x'], 'count': 1, 'qtypes': ['single']},
            {'note_ids': list(range(1, 12)), 'count': 1, 'qtypes': ['single']},
            {'note_ids': [na, big], 'count': 1, 'qtypes': ['single']},
            {'note_ids': [na], 'topic': '光合作用', 'count': 1,
             'qtypes': ['single']},
        ]
        for body in cases:
            _c, patcher = self._capture([_q('题？')])
            with patcher:
                r = self._gen(self.tok_a, body)
            self.assertEqual(r.status_code, 400, (body, r.get_data(as_text=True)))
            self.assertTrue(r.get_json()['error']['message'])

    def test_multi_notes_other_private_forbidden_public_ok(self):
        mine = self._mk_note(self.tok_a, '我的篇', NOTE_A)
        other_private = self._mk_note(self.tok_b, '别人私密', NOTE_B)
        other_public = self._mk_note(self.tok_b, '别人公开', NOTE_B,
                                     visibility='public')
        _c, patcher = self._capture([_q('题？', note_id=mine)])
        with patcher:
            r = self._gen(self.tok_a, {'note_ids': [mine, other_private],
                                       'count': 1, 'qtypes': ['single']})
        self.assertEqual(r.status_code, 403, r.get_data(as_text=True))
        _c, patcher = self._capture([_q('题？', note_id=other_public)])
        with patcher:
            r = self._gen(self.tok_a, {'note_ids': [mine, other_public],
                                       'count': 1, 'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))

    # ── 2. 主题描述进提示词 ───────────────────────────────
    def test_description_in_prompt_and_limit(self):
        desc = '只考场所和产物，避开光反应细节，多出易错辨析'
        captured, patcher = self._capture([_q('光合作用的主要场所是？')])
        with patcher:
            r = self._gen(self.tok_a, {'topic': '光合作用', 'description': desc,
                                       'count': 1, 'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn(desc, captured['user'])
        self.assertEqual(r.get_json()['data']['basis'], 'model_knowledge')
        self.assertEqual(r.get_json()['data']['scope'], 'unlimited')
        for bad in ('描' * 501, 123):
            _c, patcher = self._capture([_q('题？')])
            with patcher:
                r = self._gen(self.tok_a, {'topic': '光合作用',
                                           'description': bad, 'count': 1,
                                           'qtypes': ['single']})
            self.assertEqual(r.status_code, 400, r.get_data(as_text=True))

    # ── 3. 搜索范围 ───────────────────────────────────────
    def test_scope_my_notes_retrieves_own_with_basis(self):
        na = self._mk_note(self.tok_a, '我的光合作用', NOTE_A)
        self._mk_note(self.tok_b, '别人的光合作用', NOTE_A)  # 私密他人不进
        items = [_q('光合作用的主要场所是？', quote=NOTE_A, note_id=na)]
        captured, patcher = self._capture(items)
        with patcher:
            r = self._gen(self.tok_a, {'topic': '光合作用', 'scope': 'my_notes',
                                       'count': 1, 'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['basis'], 'notes')
        self.assertEqual(data['scope'], 'my_notes')
        self.assertEqual(data['retrieval'], 'keyword')
        self.assertIn(na, [s['note_id'] for s in data['sources']])
        self.assertEqual(data['items'][0]['source_note_id'], na)
        self.assertIn(NOTE_A, captured['user'])

    def test_scope_no_hit_errors_not_model_knowledge(self):
        called = {'n': 0}

        def fake(system, user_msg, **kw):
            called['n'] += 1
            return json.dumps([_q('题？')], ensure_ascii=False), ''
        with mock.patch.object(ai_routes, '_call_deepseek_text', fake):
            r = self._gen(self.tok_a, {'topic': '不存在的主题zzzqqq',
                                       'scope': 'my_notes', 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['error']['code'], 'no_notes_in_scope')
        self.assertEqual(called['n'], 0)  # 不许偷偷用模型知识冒充

    def test_scope_folder_and_series(self):
        fid = self._mk_folder(self.uid_a)
        inside = self._mk_note(self.tok_a, '夹内光合作用', NOTE_A, folder_id=fid)
        self._mk_note(self.tok_a, '夹外光合作用', NOTE_A)
        items = [_q('光合作用的主要场所是？', quote=NOTE_A, note_id=inside)]
        _c, patcher = self._capture(items)
        with patcher:
            r = self._gen(self.tok_a, {'topic': '光合作用', 'scope': 'folder',
                                       'folder_id': fid, 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual([s['note_id'] for s in data['sources']], [inside])

        ch = self._mk_note(self.tok_a, '合集章光合作用', NOTE_A,
                           visibility='public')
        sid = self._mk_series(self.uid_a, '生物合集', [ch])
        items = [_q('光合作用的主要场所是？', quote=NOTE_A, note_id=ch)]
        _c, patcher = self._capture(items)
        with patcher:
            r = self._gen(self.tok_a, {'topic': '光合作用', 'scope': 'series',
                                       'series_id': sid, 'count': 1,
                                       'qtypes': ['single']})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual([s['note_id'] for s in data['sources']], [ch])
        self.assertEqual(data['scope'], 'series')

    def test_scope_validation(self):
        na = self._mk_note(self.tok_a, '范围校验篇', NOTE_A)
        cases = [
            {'topic': '光合作用', 'scope': 'bogus', 'count': 1,
             'qtypes': ['single']},
            {'topic': '光合作用', 'scope': 'folder', 'count': 1,
             'qtypes': ['single']},                      # 缺 folder_id
            {'topic': '光合作用', 'scope': 'series', 'count': 1,
             'qtypes': ['single']},                      # 缺 series_id
            {'note_ids': [na], 'scope': 'my_notes', 'count': 1,
             'qtypes': ['single']},                      # 选了笔记又给范围
            {'topic': '光合作用', 'folder_id': 99999999, 'scope': 'folder',
             'count': 1, 'qtypes': ['single']},          # 文件夹不存在
        ]
        for body in cases:
            _c, patcher = self._capture([_q('题？')])
            with patcher:
                r = self._gen(self.tok_a, body)
            self.assertIn(r.status_code, (400, 404),
                          (body, r.get_data(as_text=True)))
            self.assertTrue(r.get_json()['error']['message'])

    # ── pipeline 同口径 ───────────────────────────────────
    def _pipeline(self, tok, body):
        return self.client.post('/api/ai/tasks',
                                json=dict(body, kind='pipeline'),
                                headers=self._h(tok))

    def test_pipeline_multi_notes_and_scope_validation(self):
        na = self._mk_note(self.tok_a, '流水光合', NOTE_A)
        nb = self._mk_note(self.tok_a, '流水呼吸', NOTE_B)
        r = self._pipeline(self.tok_a, {
            'target': 'questions', 'note_ids': [na, nb], 'count': 2,
            'qtypes': ['single'], 'description': '侧重场所辨析'})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        task_id = int(r.get_json()['data']['task_id'][2:])
        # 直接跑执行器（mock 模型在 ai_task_routes 命名空间）
        items = [_q('光合作用的主要场所是？', quote=NOTE_A, note_id=na),
                 _q('呼吸作用的主要场所是？', answer='B', quote=NOTE_B,
                    note_id=nb)]
        captured = {}

        def fake(system, user_msg, **kw):
            captured['user'] = user_msg
            return json.dumps(items, ensure_ascii=False), ''
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM ai_tasks WHERE id=%s", (task_id,))
                task = cur.fetchone()
        finally:
            conn.close()
        with mock.patch.object(ai_task_routes, '_call_deepseek_text', fake):
            ai_task_routes._run_pipeline(task)
        self.assertIn('侧重场所辨析', captured['user'])
        r = self.client.get('/api/ai/tasks/t_%d' % task_id,
                            headers=self._h(self.tok_a))
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['status'], 'done', data)
        result = data['result']
        self.assertEqual(result['basis'], 'notes')
        self.assertEqual({x['note_id'] for x in result['sources']}, {na, nb})
        self.assertEqual(result['items'][0]['source_note_id'], na)
        self.assertEqual(result['items'][1]['source_note_id'], nb)

    def test_pipeline_scope_no_hit_rejected_at_create(self):
        r = self._pipeline(self.tok_a, {
            'target': 'questions', 'topic': '不存在的主题zzzqqq',
            'scope': 'my_notes', 'count': 1, 'qtypes': ['single']})
        self.assertEqual(r.status_code, 400, r.get_data(as_text=True))
        self.assertEqual(r.get_json()['error']['code'], 'no_notes_in_scope')


if __name__ == '__main__':
    unittest.main()
