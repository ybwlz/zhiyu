# -*- coding: utf-8 -*-
"""文件夹与合集打通（2026-12-11，yao：文件夹不就可以作为合集上传吗）：
文件夹一键发布为合集（自然序/勾选/未公开一并公开/重复发布 409）、
存量合集认领同名文件夹、文件夹新篇同步、来源只回作者本人。

跑法（在 backend 目录下）：
    DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_series_folder.py -v
连本地 MariaDB，用完清理自己建的测试数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from routes.series_routes import natural_title_key  # noqa: E402


def _seed_user():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (username, password_hash, nickname) "
                "VALUES (%s, 'x', %s)", ('sf-' + suffix, '文件夹作者'))
            uid = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute(
                "INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s, %s, NOW() + INTERVAL 7 DAY)", (tok, uid))
        conn.commit()
    finally:
        conn.close()
    return uid, tok


def _seed_folder(uid, name):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO folders (user_id, name) VALUES (%s, %s)",
                        (uid, name))
            fid = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return fid


def _seed_doc(uid, fid, title, visibility='public', cover=None):
    suffix = secrets.token_hex(6)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO docs (type, title, slug, public_id, content, "
                "user_id, visibility, folder_id, cover) "
                "VALUES ('笔记', %s, %s, %s, '正文', %s, %s, %s, %s)",
                (title, 'sf-doc-' + suffix, 'sf' + suffix, uid, visibility,
                 fid, cover))
            doc_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return doc_id


class NaturalKeyTest(unittest.TestCase):
    def test_natural_order(self):
        titles = ['第10篇 循迹', '第2篇 电机', '第二章 传感器',
                  '第十章 总结', '01-路线图', '00-说明', '智能小车说明']
        ordered = sorted(titles, key=natural_title_key)
        # 同号时按后缀字面排（章<篇），关键是 2 在 10 前、中文数字同口径
        self.assertEqual(ordered, ['00-说明', '01-路线图', '第二章 传感器',
                                   '第2篇 电机', '第十章 总结',
                                   '第10篇 循迹', '智能小车说明'])


class SeriesFolderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.uid, cls.tok = _seed_user()
        cls.uid2, cls.tok2 = _seed_user()
        cls.doc_ids = []

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (cls.uid, cls.uid2):
                    cur.execute(
                        "DELETE FROM note_series_items WHERE series_id IN "
                        "(SELECT id FROM note_series WHERE user_id=%s)", (uid,))
                    cur.execute("DELETE FROM note_series WHERE user_id=%s",
                                (uid,))
                    cur.execute("DELETE FROM folders WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
                for did in cls.doc_ids:
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
            conn.commit()
        finally:
            conn.close()

    def _h(self, tok=None):
        return {'Authorization': 'Bearer ' + (tok or self.tok)}

    def _doc(self, fid, title, visibility='public', cover=None):
        did = _seed_doc(self.uid, fid, title, visibility, cover)
        self.doc_ids.append(did)
        return did

    def test_publish_folder_natural_order_and_repeat_409(self):
        fid = _seed_folder(self.uid, '智能小车')
        d10 = self._doc(fid, '第10篇 循迹算法')
        d2 = self._doc(fid, '第2篇 电机驱动', cover='/uploads/car.jpg')
        d1 = self._doc(fid, '第1篇 说明')
        self._doc(fid, '没写完的', visibility='private')
        r = self.client.post('/api/series/from-folder',
                             json={'folder_id': fid}, headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['title'], '智能小车')
        self.assertEqual(data['source_folder_id'], fid)
        self.assertEqual(data['source_folder_name'], '智能小车')
        # 未公开的不编入；公开的按自然序；封面取首篇带封面的
        self.assertEqual([c['doc_id'] for c in data['chapters']],
                         [d1, d2, d10])
        self.assertEqual(data['cover'], '/uploads/car.jpg')
        # 重复发布 409，不重复建
        r = self.client.post('/api/series/from-folder',
                             json={'folder_id': fid}, headers=self._h())
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()['error']['code'], 'already_linked')
        # 游客详情不泄露来源文件夹
        r = self.client.get('/api/series/%d' % data['id'])
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.get_json()['data']['source_folder_id'])
        self.assertIsNone(r.get_json()['data']['source_folder_name'])
        # 文件夹树带关联信息
        r = self.client.get('/api/folders', headers=self._h())
        node = [f for f in r.get_json() if f['id'] == fid][0]
        self.assertEqual(node['series_id'], data['id'])
        self.assertEqual(node['pending_sync_count'], 0)

    def test_publish_with_private_requires_confirm(self):
        fid = _seed_folder(self.uid, '高等数学')
        pub = self._doc(fid, '第一章 函数')
        priv = self._doc(fid, '第二章 极限', visibility='private')
        body = {'folder_id': fid, 'doc_ids': [pub, priv]}
        r = self.client.post('/api/series/from-folder', json=body,
                             headers=self._h())
        self.assertEqual(r.status_code, 400)
        body['publish_private'] = True
        r = self.client.post('/api/series/from-folder', json=body,
                             headers=self._h())
        self.assertEqual(r.status_code, 201, r.get_data(as_text=True))
        chapters = r.get_json()['data']['chapters']
        self.assertEqual([c['doc_id'] for c in chapters], [pub, priv])
        self.assertTrue(all(c['visibility'] == 'public' for c in chapters))

    def test_publish_rejects_foreign_and_outside_docs(self):
        fid = _seed_folder(self.uid, '408')
        mine = self._doc(fid, '数据结构')
        other_fid = _seed_folder(self.uid, '别的夹')
        outside = self._doc(other_fid, '不在这个夹')
        r = self.client.post('/api/series/from-folder',
                             json={'folder_id': fid,
                                   'doc_ids': [mine, outside]},
                             headers=self._h())
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/series/from-folder',
                             json={'folder_id': fid}, headers=self._h(self.tok2))
        self.assertEqual(r.status_code, 404)
        r = self.client.post('/api/series/from-folder',
                             json={'folder_id': fid})
        self.assertEqual(r.status_code, 401)

    def test_link_existing_series_and_sync_new_docs(self):
        fid = _seed_folder(self.uid, '智能小车二期')
        d1 = self._doc(fid, '第1篇 新底盘')
        d2 = self._doc(fid, '第2篇 新电机')
        # 存量合集：手动建的，只编了第一篇
        r = self.client.post('/api/series', json={'title': '智能小车二期'},
                             headers=self._h())
        sid = r.get_json()['data']['id']
        self.client.put('/api/series/%d/items' % sid,
                        json={'doc_ids': [d1]}, headers=self._h())
        # 认领文件夹（不换目录）
        r = self.client.post('/api/series/%d/link-folder' % sid,
                             json={'folder_id': fid}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['source_folder_id'], fid)
        self.assertEqual(data['pending_sync_count'], 1)
        # 我的合集也带待同步数
        r = self.client.get('/api/series/mine', headers=self._h())
        mine = [x for x in r.get_json()['data']['items'] if x['id'] == sid][0]
        self.assertEqual(mine['pending_sync_count'], 1)
        # 同步：只追加新篇
        r = self.client.post('/api/series/%d/sync-from-folder' % sid,
                             json={}, headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual(data['added'], 1)
        self.assertEqual([c['doc_id'] for c in data['chapters']], [d1, d2])
        self.assertEqual(data['pending_sync_count'], 0)
        # 别人不能同步/认领
        r = self.client.post('/api/series/%d/sync-from-folder' % sid,
                             json={}, headers=self._h(self.tok2))
        self.assertEqual(r.status_code, 404)

    def test_link_sync_items_replaces_catalog(self):
        fid = _seed_folder(self.uid, '英语单词')
        d2 = self._doc(fid, '第2天 单词')
        d1 = self._doc(fid, '第1天 单词', cover='/uploads/word.jpg')
        r = self.client.post('/api/series', json={'title': '背单词'},
                             headers=self._h())
        sid = r.get_json()['data']['id']
        r = self.client.post('/api/series/%d/link-folder' % sid,
                             json={'folder_id': fid, 'sync_items': True},
                             headers=self._h())
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        data = r.get_json()['data']
        self.assertEqual([c['doc_id'] for c in data['chapters']], [d1, d2])
        self.assertEqual(data['cover'], '/uploads/word.jpg')


if __name__ == '__main__':
    unittest.main()
