# -*- coding: utf-8 -*-
"""AI 记忆自动抽取闭环：聊天说偏好→待确认→确认后下次聊天用上/拒绝不用/
关开关不抽/删了不用/敏感不抽/重复去重/矛盾标冲突。
假 AI：抽取器注入 + 聊天模型 urlopen 假响应。本地 MariaDB，清理自建数据。"""
import io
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
from routes import ai_routes, ai_account_routes  # noqa: E402


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s,'x','记忆测试')",
                        ('ai-mem-' + suffix,))
            uid = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s,'x','记忆测试2')",
                        ('ai-mem2-' + suffix,))
            uid2 = cur.lastrowid
            tok = secrets.token_hex(24)
            tok2 = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
            cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok2, uid2))
        conn.commit()
    finally:
        conn.close()
    return uid, uid2, tok, tok2


def _cleanup(uids):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for t in ('ai_memory_items', 'user_ai_memory', 'tokens'):
                try:
                    cur.execute(f"DELETE FROM {t} WHERE user_id IN (%s,%s)", uids)
                except Exception:
                    pass
            cur.execute("DELETE FROM users WHERE id IN (%s,%s)", uids)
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


class TestAiMemoryExtract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.uid, cls.uid2, cls.tok, cls.tok2 = _seed()
        app = Flask(__name__)
        app.register_blueprint(ai_routes.bp)
        app.register_blueprint(ai_account_routes.bp)
        cls.client = app.test_client()
        cls.h = {'Authorization': 'Bearer ' + cls.tok}
        cls.h2 = {'Authorization': 'Bearer ' + cls.tok2}
        cls.systems = []

    @classmethod
    def tearDownClass(cls):
        _cleanup((cls.uid, cls.uid2))

    def _chat(self, question, extractor):
        """真实聊天路径：假模型回一句话，抽取器注入且同步执行。"""
        def fake_urlopen(req, timeout=0):
            payload = json.loads(req.data.decode())
            self.systems.append(payload.get('instructions') or '')
            return _FakeChatResp('好的，记下了。')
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

    def test_full_loop(self):
        # 1 聊天说偏好 → 生成待确认（不直接生效：下次聊天 system 里没有）
        ext = lambda q, a: [{'content': '回答喜欢简洁、少客套', 'category': 'preference', 'key': 'tone'}]
        self._chat('以后回答我简洁一点，少客套', ext)
        data = self._items()
        self.assertTrue(data['auto_extract'])
        self.assertEqual(len(data['pending']), 1)
        item = data['pending'][0]
        self.assertIn('简洁', item['content'])
        self.assertIn('以后回答我简洁一点', item['source'])  # 来源可见
        self.assertEqual(data['confirmed'], [])
        self._chat('你好', lambda q, a: [])
        self.assertNotIn('回答喜欢简洁', self.systems[-1])  # 待确认不注入

        # 2 重复抽取去重：再说一遍不堆第二条
        self._chat('以后回答我简洁一点，少客套', ext)
        self.assertEqual(len(self._items()['pending']), 1)

        # 3 确认后下次聊天真用上
        r = self.client.post(f"/api/ai/memory/items/{item['id']}/confirm", headers=self.h)
        self.assertEqual(r.status_code, 200)
        self._chat('讲讲三角函数', lambda q, a: [])
        self.assertIn('回答喜欢简洁', self.systems[-1])

        # 4 矛盾记忆标冲突，不悄悄覆盖；确认新条后旧条被替代
        ext2 = lambda q, a: [{'content': '回答喜欢详细展开、多举例', 'category': 'preference', 'key': 'tone'}]
        self._chat('以后回答详细一点，多举例', ext2)
        data = self._items()
        self.assertEqual(len(data['pending']), 1)
        conflict = data['pending'][0]
        self.assertEqual(conflict['conflict_with'], item['id'])
        self._chat('你好', lambda q, a: [])
        self.assertIn('回答喜欢简洁', self.systems[-1])  # 冲突待确认期间旧的仍生效
        self.assertNotIn('详细展开', self.systems[-1])
        self.client.post(f"/api/ai/memory/items/{conflict['id']}/confirm", headers=self.h)
        data = self._items()
        self.assertEqual([i['content'] for i in data['confirmed']], ['回答喜欢详细展开、多举例'])

        # 5 拒绝后不用
        ext3 = lambda q, a: [{'content': '正在准备高考数学', 'category': 'fact', 'key': 'exam'}]
        self._chat('我在准备高考数学', ext3)
        pend = self._items()['pending']
        self.assertEqual(len(pend), 1)
        self.client.post(f"/api/ai/memory/items/{pend[0]['id']}/reject", headers=self.h)
        self._chat('你好', lambda q, a: [])
        self.assertNotIn('高考数学', self.systems[-1])
        self.assertEqual(self._items()['pending'], [])

        # 6 敏感类不抽不存（密码/证件/长数字）
        ext_bad = lambda q, a: [
            {'content': '密码是 hunter2xyz', 'category': 'fact'},
            {'content': '身份证号 110101199001011234', 'category': 'fact'},
            {'content': '银行卡 6222021234567890123', 'category': 'fact'},
            {'content': '喜欢用例子学数学', 'category': 'preference', 'key': 'learn'}]
        self._chat('随便聊聊', ext_bad)
        pend = self._items()['pending']
        self.assertEqual([i['content'] for i in pend], ['喜欢用例子学数学'])
        self.client.post(f"/api/ai/memory/items/{pend[0]['id']}/reject", headers=self.h)

        # 7 关总开关真不抽
        r = self.client.put('/api/ai/memory/settings', json={'auto_extract': False}, headers=self.h)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(self._items()['auto_extract'])
        self._chat('我喜欢喝茶', lambda q, a: [{'content': '喜欢喝茶', 'category': 'preference'}])
        self.assertEqual(self._items()['pending'], [])
        self.client.put('/api/ai/memory/settings', json={'auto_extract': True}, headers=self.h)

        # 8 删了不用 + 他人删不了/看不到
        confirmed = self._items()['confirmed']
        cid = confirmed[0]['id']
        r = self.client.delete(f'/api/ai/memory/items/{cid}', headers=self.h2)
        self.assertEqual(r.status_code, 404)
        r = self.client.get('/api/ai/memory/items', headers=self.h2)
        self.assertEqual(r.get_json()['confirmed'], [])
        r = self.client.delete(f'/api/ai/memory/items/{cid}', headers=self.h)
        self.assertEqual(r.status_code, 200)
        self._chat('你好', lambda q, a: [])
        self.assertNotIn('详细展开', self.systems[-1])

    def test_manual_add_and_auth(self):
        r = self.client.get('/api/ai/memory/items')
        self.assertEqual(r.status_code, 401)
        r = self.client.post('/api/ai/memory/items',
                             json={'content': '在学线性代数', 'category': 'progress'}, headers=self.h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertIn('在学线性代数', [i['content'] for i in self._items()['confirmed']])
        r = self.client.post('/api/ai/memory/items',
                             json={'content': '我的密码是 abc123456'}, headers=self.h)
        self.assertEqual(r.status_code, 400)


if __name__ == '__main__':
    unittest.main()
