# -*- coding: utf-8 -*-
"""AI 回答「依据」引用随会话持久化：重开旧会话复现依据行。

口径：新回答的引用随消息落库（ai_session_messages.citations）；
旧消息无引用如实不挂（不回填）；别人私密永不落、永不回
（保存时校验可见性、读取时再校验，原文转私密/删除即不挂）；
客户端伪造的篇名/摘句不采信，篇名以库里为准、摘句须在原文里。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_cite_persist.py -v
"""
import json
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _seed():
    from db import init_db, get_conn
    init_db()
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', '引用持久')", ('citep-' + suffix,))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                        "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
            cur.execute("INSERT INTO users (username, password_hash, nickname) "
                        "VALUES (%s, 'x', '别人')", ('citep-o-' + suffix,))
            other = cur.lastrowid
            # 本人私密笔记
            cur.execute(
                "INSERT INTO docs (user_id, title, slug, content, type, visibility, public_id) "
                "VALUES (%s, %s, %s, %s, '数学', 'private', %s)",
                (uid, '行列式笔记' + suffix, 'citep-' + suffix,
                 '## 行列式展开\n\n行列式按行展开时，余子式要乘上代数余子式'
                 '的符号，符号由行号与列号之和的奇偶决定。',
                 'citep' + suffix))
            # 别人私密笔记
            cur.execute(
                "INSERT INTO docs (user_id, title, slug, content, type, visibility, public_id) "
                "VALUES (%s, %s, %s, %s, '生活', 'private', %s)",
                (other, '别人私密' + suffix, 'citepo-' + suffix,
                 '这是别人私密内容，绝不能出现在引用里。',
                 'citepo' + suffix))
            # 别人公开笔记（后转私密测读取拦截）
            cur.execute(
                "INSERT INTO docs (user_id, title, slug, content, type, visibility, public_id) "
                "VALUES (%s, %s, %s, %s, '数学', 'public', %s)",
                (other, '公开矩阵' + suffix, 'citepp-' + suffix,
                 '## 矩阵\n\n矩阵乘法不满足交换律，先后顺序不能随便换。',
                 'citepp' + suffix))
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'other': other, 'tok': tok, 'suffix': suffix}


def _cleanup(seed):
    from db import get_conn
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE m FROM ai_session_messages m JOIN ai_sessions s "
                        "ON s.id=m.session_id WHERE s.user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM ai_sessions WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM docs WHERE user_id IN (%s,%s)",
                        (seed['uid'], seed['other']))
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM users WHERE id IN (%s,%s)",
                        (seed['uid'], seed['other']))
        conn.commit()
    finally:
        conn.close()


class TestCitePersist(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from flask import Flask
        from routes import ai_account_routes
        cls.seed = _seed()
        app = Flask(__name__)
        app.register_blueprint(ai_account_routes.bp)
        cls.client = app.test_client()
        cls.h = {'Authorization': 'Bearer ' + cls.seed['tok']}
        cls.sfx = cls.seed['suffix']

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def _create(self, messages):
        r = self.client.post('/api/ai/sessions',
                             json={'messages': messages}, headers=self.h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['id']

    def _get(self, sid):
        r = self.client.get(f'/api/ai/sessions/{sid}', headers=self.h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()['messages']

    def test_citation_roundtrip_reopen_session(self):
        cite = {'doc_key': 'citep' + self.sfx, 'title': '行列式笔记' + self.sfx,
                'quote': '余子式要乘上代数余子式的符号', 'heading': '行列式展开',
                'is_private': True}
        sid = self._create([
            {'role': 'user', 'content': '行列式怎么展开？'},
            {'role': 'assistant', 'content': '余子式要乘符号。',
             'citations': [cite]}])
        msgs = self._get(sid)
        self.assertEqual(len(msgs), 2)
        cites = msgs[1].get('citations') or []
        self.assertEqual(len(cites), 1, msgs)
        self.assertEqual(cites[0]['doc_key'], 'citep' + self.sfx)
        self.assertEqual(cites[0]['title'], '行列式笔记' + self.sfx)
        self.assertIn('余子式', cites[0]['quote'])
        self.assertEqual(cites[0]['heading'], '行列式展开')
        self.assertTrue(cites[0]['is_private'])
        # 用户消息不挂引用
        self.assertEqual(msgs[0].get('citations') or [], [])

    def test_old_message_without_citation_honestly_none(self):
        sid = self._create([
            {'role': 'user', 'content': '旧问题'},
            {'role': 'assistant', 'content': '旧回答，没有引用数据。'}])
        msgs = self._get(sid)
        self.assertEqual(msgs[1].get('citations') or [], [])

    def test_other_private_never_stored_or_returned(self):
        cite = {'doc_key': 'citepo' + self.sfx, 'title': '别人私密' + self.sfx,
                'quote': '这是别人私密内容', 'heading': '', 'is_private': True}
        sid = self._create([
            {'role': 'user', 'content': '问'},
            {'role': 'assistant', 'content': '答', 'citations': [cite]}])
        msgs = self._get(sid)
        self.assertEqual(msgs[1].get('citations') or [], [], msgs)
        self.assertNotIn('别人私密', json.dumps(msgs, ensure_ascii=False))

    def test_forged_title_and_quote_not_trusted(self):
        cite = {'doc_key': 'citep' + self.sfx, 'title': '伪造篇名',
                'quote': '原文里根本没有这句话啊啊啊', 'heading': '伪造小节',
                'is_private': False}
        sid = self._create([
            {'role': 'user', 'content': '问'},
            {'role': 'assistant', 'content': '答', 'citations': [cite]}])
        cites = self._get(sid)[1].get('citations') or []
        # 伪造摘句不在原文 → 整条不挂，或摘句被清空且篇名以库为准
        for c in cites:
            self.assertEqual(c['title'], '行列式笔记' + self.sfx)
            self.assertNotIn('根本没有', c['quote'])

    def test_doc_turned_private_after_save_dropped_on_read(self):
        cite = {'doc_key': 'citepp' + self.sfx, 'title': '公开矩阵' + self.sfx,
                'quote': '矩阵乘法不满足交换律', 'heading': '矩阵',
                'is_private': False}
        sid = self._create([
            {'role': 'user', 'content': '矩阵呢'},
            {'role': 'assistant', 'content': '不满足交换律。',
             'citations': [cite]}])
        self.assertEqual(len(self._get(sid)[1].get('citations') or []), 1)
        from db import get_conn
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE docs SET visibility='private' "
                            "WHERE public_id=%s", ('citepp' + self.sfx,))
            conn.commit()
        finally:
            conn.close()
        msgs = self._get(sid)
        self.assertEqual(msgs[1].get('citations') or [], [], msgs)
        self.assertNotIn('公开矩阵', json.dumps(msgs, ensure_ascii=False))

    def test_update_session_keeps_citations(self):
        cite = {'doc_key': 'citep' + self.sfx, 'title': '行列式笔记' + self.sfx,
                'quote': '余子式要乘上代数余子式的符号', 'heading': '行列式展开',
                'is_private': True}
        sid = self._create([{'role': 'user', 'content': '问'}])
        r = self.client.put(f'/api/ai/sessions/{sid}', json={'messages': [
            {'role': 'user', 'content': '问'},
            {'role': 'assistant', 'content': '答', 'citations': [cite]}]},
            headers=self.h)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        cites = self._get(sid)[1].get('citations') or []
        self.assertEqual(len(cites), 1, cites)

    def test_unauthenticated_401(self):
        r = self.client.get('/api/ai/sessions/1')
        self.assertEqual(r.status_code, 401)


if __name__ == '__main__':
    unittest.main()
