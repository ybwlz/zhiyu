# -*- coding: utf-8 -*-
"""AI 记忆自动方案（2026-12-15 定案）：自动入库生效不待确认、每轮最多
2 条、一句话不拆多条/换说法不重复（去重合并、冲突新替旧）、敏感不存、
旧 pending 一次性去重转正、列表/改/删/总开关保留；AI 聊天依据只在真
检索到且与问题相关时挂，闲聊/身份/模型问题不挂。
本地 MariaDB，清理自建数据。"""
import json
import os
import secrets
import sys
import unittest
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn, init_db  # noqa: E402
import ai_memory  # noqa: E402
from ai_citations import select_citations  # noqa: E402
from routes import ai_routes, ai_account_routes  # noqa: E402


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s,'x','记忆自动')",
                        ('ai-memauto-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                        (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _cleanup(uid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for t in ('ai_memory_items', 'user_ai_memory', 'tokens', 'ai_chat_logs'):
                try:
                    cur.execute(f"DELETE FROM {t} WHERE user_id=%s", (uid,))
                except Exception:
                    pass
            cur.execute("DELETE FROM users WHERE id=%s", (uid,))
        conn.commit()
    finally:
        conn.close()


class _FakeChatResp:
    def __init__(self, text):
        self._body = json.dumps({'status': 'completed', 'output': [
            {'type': 'message', 'content': [{'type': 'output_text', 'text': text}]}]}).encode()
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return self._body


class TestAiMemoryAuto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.uid, cls.tok = _seed()
        app = Flask(__name__)
        app.register_blueprint(ai_routes.bp)
        app.register_blueprint(ai_account_routes.bp)
        cls.client = app.test_client()
        cls.h = {'Authorization': 'Bearer ' + cls.tok}
        cls.systems = []

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.uid)

    def setUp(self):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM ai_memory_items WHERE user_id=%s", (self.uid,))
                cur.execute("DELETE FROM user_ai_memory WHERE user_id=%s", (self.uid,))
            conn.commit()
        finally:
            conn.close()

    def _chat(self, question, extractor):
        def fake_urlopen(req, timeout=0):
            payload = json.loads(req.data.decode())
            self.systems.append(payload.get('instructions') or '')
            return _FakeChatResp('好的。')
        with mock.patch.object(ai_routes, 'DEEPSEEK_API_KEY', 'test-key'), \
             mock.patch.object(urllib.request, 'urlopen', fake_urlopen), \
             mock.patch.object(ai_memory, 'EXTRACTOR', extractor), \
             mock.patch.object(ai_memory, 'RUN_INLINE', True):
            r = self.client.post('/api/ai/chat', json={'question': question}, headers=self.h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def _items(self):
        r = self.client.get('/api/ai/memory/items', headers=self.h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()

    def _insert(self, content, status='pending', key='', source='聊天里说：x'):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO ai_memory_items (user_id,content,category,mem_key,status,source) "
                    "VALUES (%s,%s,'preference',%s,%s,%s)",
                    (self.uid, content, key, status, source))
                iid = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        return iid

    def test_auto_active_no_pending_and_injected_next_chat(self):
        ext = lambda q, a: [{'content': '回答喜欢简洁、少客套', 'category': 'preference', 'key': 'tone'}]
        self._chat('以后回答我简洁一点，少客套', ext)
        data = self._items()
        self.assertEqual(data['pending'], [])
        self.assertEqual([i['content'] for i in data['confirmed']], ['回答喜欢简洁、少客套'])
        self._chat('讲讲三角函数', lambda q, a: [])
        self.assertIn('回答喜欢简洁', self.systems[-1])

    def test_max_two_per_round_and_intra_batch_dedup(self):
        # 模型硬拆三条同一意思 + 两条别的：每轮最多落 2 条，重复只留一条
        ext = lambda q, a: [
            {'content': '用户希望把高等数学笔记整理到一个文件夹', 'category': 'preference'},
            {'content': '用户希望把高等数学的笔记整理进一个文件夹中', 'category': 'preference'},
            {'content': '正在准备高考数学', 'category': 'fact', 'key': 'exam'},
            {'content': '喜欢喝茶', 'category': 'preference'}]
        self._chat('把高数笔记整理到一个文件夹，我在备考高考数学', ext)
        contents = [i['content'] for i in self._items()['confirmed']]
        self.assertLessEqual(len(contents), 2)
        self.assertEqual(sum('高等数学' in c for c in contents), 1)

    def test_paraphrase_merges_into_existing_not_new(self):
        self._insert('回答喜欢简洁、少客套', status='confirmed', key='tone')
        ext = lambda q, a: [{'content': '用户喜欢回答简洁一点、少些客套话',
                             'category': 'preference', 'key': 'tone'}]
        self._chat('回答还是简洁点好', ext)
        self.assertEqual(len(self._items()['confirmed']), 1)

    def test_conflict_same_key_new_replaces_old(self):
        self._insert('回答喜欢简洁、少客套', status='confirmed', key='tone')
        ext = lambda q, a: [{'content': '回答喜欢详细展开、多举例',
                             'category': 'preference', 'key': 'tone'}]
        self._chat('以后回答详细一点，多举例', ext)
        self.assertEqual([i['content'] for i in self._items()['confirmed']],
                         ['回答喜欢详细展开、多举例'])

    def test_model_action_update_and_skip(self):
        iid = self._insert('正在准备高考数学', status='confirmed', key='exam')
        seen = {}

        def ext(q, a, existing=()):
            seen['existing'] = existing
            return [{'action': 'update', 'target_id': iid,
                     'content': '正在准备考研数学', 'category': 'fact', 'key': 'exam'},
                    {'action': 'skip', 'content': '随便聊聊', 'category': 'fact'}]
        self._chat('我改准备考研数学了', ext)
        self.assertTrue(any('高考数学' in str(e) for e in seen['existing']),
                        '抽取时应把已有记忆喂给模型判断')
        self.assertEqual([i['content'] for i in self._items()['confirmed']],
                         ['正在准备考研数学'])

    def test_sensitive_never_stored(self):
        ext = lambda q, a: [
            {'content': '家庭住址在幸福路88号3栋502室', 'category': 'fact'},
            {'content': '手机号是13812345678', 'category': 'fact'}]
        self._chat('随便聊聊', ext)
        self.assertEqual(self._items()['confirmed'], [])
        for bad in ('我的病历上写着诊断结果', '医保卡号是123456', '邮箱是a@b.com'):
            r = self.client.post('/api/ai/memory/items', json={'content': bad}, headers=self.h)
            self.assertEqual(r.status_code, 400, bad)

    def test_old_pending_migrated_dedup_on_list(self):
        # 截图三条同类待确认 + 一条正经的
        self._insert('用户希望把相关内容归入高等数学，或将文件夹直接改名为数学',
                     source='聊天里说：你把这些全部放在高等数学里去呗，或者直接改名文件夹叫数学')
        self._insert('用户希望把高等数学线的笔记整理到一个文件夹中',
                     source='聊天里说：高等数学线能不能搞一个文件夹放进去，然后智能小车里的别管')
        self._insert('正在准备高考数学', key='exam')
        data = self._items()
        self.assertEqual(data['pending'], [])
        contents = [i['content'] for i in data['confirmed']]
        self.assertEqual(sum('高等数学' in c for c in contents), 1, contents)
        self.assertIn('正在准备高考数学', contents)
        # 幂等：再读一次不增不减
        self.assertEqual(len(self._items()['confirmed']), len(contents))

    def test_migrate_function_counts_and_idempotent(self):
        self._insert('喜欢喝茶')
        self._insert('喜欢喝茶')
        self._insert('喜欢用例子学数学')
        conn = get_conn()
        try:
            stats = ai_memory.migrate_pending(conn, self.uid)
            conn.commit()
            stats2 = ai_memory.migrate_pending(conn, self.uid)
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(stats['pending_before'], 3)
        self.assertEqual(stats['activated'], 2)
        self.assertEqual(stats['deduped'], 1)
        self.assertEqual(stats2['pending_before'], 0)
        self.assertEqual(len(self._items()['confirmed']), 2)

    def test_edit_delete_and_switch_still_work(self):
        iid = self._insert('喜欢喝茶', status='confirmed')
        r = self.client.put(f'/api/ai/memory/items/{iid}',
                            json={'content': '喜欢喝绿茶'}, headers=self.h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual([i['content'] for i in self._items()['confirmed']], ['喜欢喝绿茶'])
        r = self.client.put(f'/api/ai/memory/items/{iid}',
                            json={'content': '密码是abc123'}, headers=self.h)
        self.assertEqual(r.status_code, 400)
        # 总开关关了真不抽
        self.client.put('/api/ai/memory/settings', json={'auto_extract': False}, headers=self.h)
        called = []
        self._chat('我喜欢喝咖啡', lambda q, a: called.append(1) or
                   [{'content': '喜欢喝咖啡', 'category': 'preference'}])
        self.assertEqual(called, [])
        self.assertEqual([i['content'] for i in self._items()['confirmed']], ['喜欢喝绿茶'])
        self.client.put('/api/ai/memory/settings', json={'auto_extract': True}, headers=self.h)
        r = self.client.delete(f'/api/ai/memory/items/{iid}', headers=self.h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self._items()['confirmed'], [])

    def test_confirm_reject_compat_endpoints(self):
        iid = self._insert('喜欢喝茶', status='pending')
        r = self.client.post(f'/api/ai/memory/items/{iid}/confirm', headers=self.h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self._items()['confirmed']), 1)


NOTE = {
    'id': 11, 'public_id': 'pub-linear', 'title': '线性代数复习',
    'type': '数学', 'user_id': 7, 'visibility': 'private',
    'content': ('# 线性代数复习\n\n## 行列式\n\n'
                '行列式按行展开时，余子式要乘上代数余子式的符号，'
                '符号由行号与列号之和的奇偶决定。\n'),
}
# 一篇讲模型/身份的笔记：闲聊问题即使检索捞到它也不许挂依据
MODEL_NOTE = {
    'id': 12, 'public_id': 'pub-model', 'title': '模型选型记录',
    'type': '技术', 'user_id': 7, 'visibility': 'private',
    'content': ('# 模型选型记录\n\n知屿 AI 助手背后用的模型要兼顾速度和质量，'
                '身份介绍统一说知屿 AI 助手，不暴露底层模型名。\n'),
}


class TestCitationIntentGate(unittest.TestCase):
    def test_identity_question_no_citation_even_if_note_matches(self):
        cites = select_citations(
            7, '你是什么模型？',
            '我是知屿 AI 助手，身份介绍统一说知屿 AI 助手，'
            '不暴露底层模型名，背后用的模型兼顾速度和质量。',
            [MODEL_NOTE])
        self.assertEqual(cites, [])

    def test_greeting_no_citation(self):
        cites = select_citations(
            7, '你好呀',
            '你好！行列式按行展开时余子式要乘上代数余子式的符号，'
            '符号由行号与列号之和的奇偶决定。',
            [NOTE])
        self.assertEqual(cites, [])

    def test_irrelevant_retrieval_no_citation(self):
        # 问题与笔记毫无关系，回答却复述了笔记内容：不挂
        cites = select_citations(
            7, '帮我写一句生日祝福',
            '祝你生日快乐。行列式按行展开时余子式要乘上代数余子式的符号，'
            '符号由行号与列号之和的奇偶决定。',
            [NOTE])
        self.assertEqual(cites, [])

    def test_real_note_question_still_cites(self):
        cites = select_citations(
            7, '行列式怎么展开？',
            '按行展开时，余子式要乘上代数余子式的符号，'
            '符号由行号与列号之和的奇偶决定。',
            [NOTE])
        self.assertEqual([c['title'] for c in cites], ['线性代数复习'])


if __name__ == '__main__':
    unittest.main()
