# -*- coding: utf-8 -*-
"""标签原子改名/合并：POST /api/tags/<id>/rename（2026-12-26）。
旧路逐篇搬：回收站笔记不进 listDocs、删旧标签时连带摘掉，恢复后
标签没了；中途失败还会一半新一半旧。新接口事务内一次完成。
跑法：backend 目录 venv/bin/python -m pytest tests/test_tag_rename.py -v
"""
import os, secrets, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

class TagRenameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.sfx = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.uid, cls.tok, cls.docs = {}, {}, {}
                for who in ('a', 'b'):
                    cur.execute("INSERT INTO users (username,password_hash,nickname) VALUES (%s,'x',%s)",
                                (f'tgr-{who}-'+cls.sfx, '改名'+who))
                    cls.uid[who] = cur.lastrowid
                    cls.tok[who] = secrets.token_hex(24)
                    cur.execute("INSERT INTO tokens (token,user_id,expires_at) VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                                (cls.tok[who], cls.uid[who]))
                for key, who, trashed in (('a1','a',0),('a2','a',0),('a3','a',1),('b1','b',0)):
                    cur.execute("INSERT INTO docs (type,title,slug,public_id,content,user_id,visibility,trashed_at) "
                                "VALUES ('note',%s,%s,%s,'正文',%s,'private',%s)",
                                ('改名笔记'+key, f'tgr-{key}-'+cls.sfx, secrets.token_hex(8),
                                 cls.uid[who], '2026-12-26 00:00:00' if trashed else None))
                    cls.docs[key] = cur.lastrowid
            conn.commit()
        finally:
            conn.close()
        cls.client = app.test_client()
        cls.ha = {'Authorization': 'Bearer ' + cls.tok['a']}
        cls.hb = {'Authorization': 'Bearer ' + cls.tok['b']}

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uid.values():
                    cur.execute("DELETE FROM note_tags WHERE note_id IN (SELECT id FROM docs WHERE user_id=%s)", (uid,))
                    cur.execute("DELETE FROM tags WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM docs WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def _tag(self, name, h=None):
        r = self.client.post('/api/tags', json={'name': name}, headers=h or self.ha)
        self.assertEqual(r.status_code, 200, r.data[:200])
        return r.get_json()['tag']['id']

    def _set(self, doc, names, h=None):
        r = self.client.post(f'/api/notes/{doc}/tags', json={'tags': names}, headers=h or self.ha)
        self.assertEqual(r.status_code, 200, r.data[:200])

    def _names(self, doc, h=None):
        r = self.client.get(f'/api/notes/{doc}/tags', headers=h or self.ha)
        return [t['name'] for t in r.get_json()['tags']]

    def test_rename_atomic_incl_trashed(self):
        tid = self._tag('旧名甲')
        self._set(self.docs['a1'], ['旧名甲', '保留甲'])
        self._set(self.docs['a3'], ['旧名甲'])  # 回收站里的笔记
        r = self.client.post(f'/api/tags/{tid}/rename', json={'name': ' 新名甲 '}, headers=self.ha)
        self.assertEqual(r.status_code, 200, r.data[:300])
        d = r.get_json()
        self.assertEqual(d['tag'], {'id': tid, 'name': '新名甲'})
        self.assertFalse(d['merged']); self.assertEqual(d['moved_count'], 2)
        self.assertEqual(self._names(self.docs['a1']), ['保留甲', '新名甲'])
        self.assertEqual(self._names(self.docs['a3']), ['新名甲'])

    def test_rename_to_existing_merges_dedup(self):
        old = self._tag('旧名乙'); self._tag('目标乙')
        self._set(self.docs['a1'], ['旧名乙', '目标乙'])
        self._set(self.docs['a2'], ['旧名乙'])
        self._set(self.docs['b1'], ['目标乙'], h=self.hb)  # 别人同名不动
        r = self.client.post(f'/api/tags/{old}/rename', json={'name': '目标乙'}, headers=self.ha)
        self.assertEqual(r.status_code, 200, r.data[:300])
        d = r.get_json(); self.assertTrue(d['merged']); self.assertEqual(d['moved_count'], 2)
        self.assertNotEqual(d['tag']['id'], old)
        self.assertEqual(self._names(self.docs['a1']), ['目标乙'])
        self.assertEqual(self._names(self.docs['a2']), ['目标乙'])
        self.assertEqual(self._names(self.docs['b1'], h=self.hb), ['目标乙'])
        tags = self.client.get('/api/tags', headers=self.ha).get_json()['tags']
        self.assertFalse(any(t['id'] == old for t in tags))

    def test_rename_validation_and_auth(self):
        tid = self._tag('校验甲')
        self.assertEqual(self.client.post(f'/api/tags/{tid}/rename', json={'name': 'x'}).status_code, 401)
        for bad in ('', '   ', 'x'*21, None, 123):
            r = self.client.post(f'/api/tags/{tid}/rename', json={'name': bad}, headers=self.ha)
            self.assertEqual(r.status_code, 400, (bad, r.data[:200]))
            self.assertTrue(r.get_json().get('error'))
        r = self.client.post(f'/api/tags/{tid}/rename', json={'name': '校验甲'}, headers=self.ha)
        self.assertEqual(r.status_code, 400)
        # 失败后旧名原样
        tags = self.client.get('/api/tags', headers=self.ha).get_json()['tags']
        self.assertTrue(any(t['id'] == tid and t['name'] == '校验甲' for t in tags))

    def test_rename_other_user_404(self):
        tid = self._tag('乙独有', h=self.hb)
        r = self.client.post(f'/api/tags/{tid}/rename', json={'name': '偷改'}, headers=self.ha)
        self.assertEqual(r.status_code, 404)
        r = self.client.post('/api/tags/999999999/rename', json={'name': '偷改'}, headers=self.ha)
        self.assertEqual(r.status_code, 404)
        tags = self.client.get('/api/tags', headers=self.hb).get_json()['tags']
        self.assertTrue(any(t['id'] == tid and t['name'] == '乙独有' for t in tags))

if __name__ == '__main__':
    unittest.main()
