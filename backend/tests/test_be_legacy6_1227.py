# -*- coding: utf-8 -*-
"""后端/网页遗留组六核真（2026-12-27）：
③ 历史通知同日同文案两次发送被 GROUP BY extra+DATE 合并成一条、
   人数相加、时间取后一次——管理员分不清发过几次。
④ SEO：官网页/广场列表页是 SPA 空壳（同标题、无正文），
   sitemap 里的 /zhiyu/notes、/zhiyu/series 直达 301→403
   （gen_seo 建了同名目录却没 index）；转私密后静态页要等下次
   部署才清，期间标题正文继续泄露。
跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_be_legacy6_1227.py -v
"""
import importlib.util
import os
import secrets
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402


def load_gen_seo():
    spec = importlib.util.spec_from_file_location(
        'gen_seo', os.path.join(ROOT, 'scripts', 'gen_seo.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_abs(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


class NoticeHistoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.sfx = secrets.token_hex(4)
        cls.uids = []
        cls.admin_id, cls.admin_tok = cls._mkuser('admin')
        cls.user_id, _ = cls._mkuser('user')

    @classmethod
    def _mkuser(cls, role):
        username = 'l6-%s-%s' % (role, secrets.token_hex(4))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username, password_hash, nickname,"
                    " role) VALUES (%s,'x',%s,%s)",
                    (username, username, role))
                uid = cur.lastrowid
                tok = secrets.token_hex(24)
                cur.execute("INSERT INTO tokens (token, user_id, expires_at)"
                            " VALUES (%s,%s,NOW()+INTERVAL 7 DAY)",
                            (tok, uid))
            conn.commit()
        finally:
            conn.close()
        cls.uids.append(uid)
        return uid, tok

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in cls.uids:
                    cur.execute("DELETE FROM notifications WHERE user_id=%s"
                                " OR actor_id=%s", (uid, uid))
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
            conn.commit()
        finally:
            conn.close()

    def test_same_text_twice_same_day_not_merged(self):
        h = {'Authorization': 'Bearer ' + self.admin_tok}
        title = '遗留六通知' + self.sfx
        for _ in range(2):
            r = self.client.post('/api/admin/notices', headers=h, json={
                'target': [self.user_id], 'title': title,
                'content': '同文案发两次'})
            self.assertEqual(r.status_code, 200, r.get_json())
        r = self.client.get('/api/admin/notices/history?q=' + title,
                            headers=h)
        self.assertEqual(r.status_code, 200)
        items = r.get_json()['items']
        self.assertEqual(len(items), 2, items)
        self.assertEqual([i['sent_count'] for i in items], [1, 1])


class SeoPrerenderTest(unittest.TestCase):
    def _dist(self):
        tmp = tempfile.TemporaryDirectory()
        with open(os.path.join(tmp.name, 'index.html'), 'w',
                  encoding='utf-8') as f:
            f.write(read_abs(os.path.join(ROOT, 'doctmanage', 'index.html')))
        return tmp

    def test_official_and_list_pages_prerendered(self):
        mod = load_gen_seo()
        with self._dist() as dist:
            mod.generate(dist, [
                {'title': '公开甲篇', 'public_id': 'pubA1', 'slug': 'pub-a',
                 'content': '甲篇正文摘要', 'visibility': 'public',
                 'author_nickname': '作者甲'},
                {'title': '私密乙篇别泄露', 'public_id': 'privB2',
                 'content': '乙篇私密正文', 'visibility': 'private'},
            ], [{'id': 7, 'title': '公开合集丙', 'description': '丙合集简介',
                 'chapter_count': 3}])
            # 官网页各有自己的标题/meta/静态正文，不再共用空壳
            for name, needle in (('features', '功能'), ('download', '下载'),
                                 ('guide', '指南'), ('changelog', '更新'),
                                 ('contact', '联系'), ('terms', '条款'),
                                 ('privacy', '隐私')):
                page = read_abs(os.path.join(dist, name + '.html'))
                self.assertIn(needle, page, name)
                self.assertEqual(page.count('property="og:title"'), 1, name)
                self.assertIn('<article', page, name)
            # 首页 index 本身带静态摘要（爬虫不执行 JS 也能读）
            home = read_abs(os.path.join(dist, 'index.html'))
            self.assertIn('<article', home)
            self.assertIn('知屿', home)
            # 广场/合集列表页：目录下有 index，不再 301→403
            notes = read_abs(os.path.join(dist, 'notes', 'index.html'))
            self.assertIn('公开甲篇', notes)
            self.assertIn('/zhiyu/notes/pubA1', notes)
            series = read_abs(os.path.join(dist, 'series', 'index.html'))
            self.assertIn('公开合集丙', series)
            # 私密不泄露：任何静态页与 sitemap 都没有私密标题/正文/id
            for dirpath, _dirs, files in os.walk(dist):
                for fn in files:
                    body = read_abs(os.path.join(dirpath, fn))
                    self.assertNotIn('私密乙篇别泄露', body, fn)
                    self.assertNotIn('乙篇私密正文', body, fn)
                    self.assertNotIn('privB2', body, fn)
            sitemap = read_abs(os.path.join(dist, 'sitemap.xml'))
            self.assertIn('https://www.zhiyur.cn/zhiyu/notes</loc>', sitemap)
            self.assertIn('https://www.zhiyur.cn/zhiyu/notes/pubA1</loc>',
                          sitemap)

    def test_turned_private_clears_old_pages_on_regen(self):
        mod = load_gen_seo()
        with self._dist() as dist:
            doc = {'title': '先公开后私密', 'public_id': 'goneC3',
                   'slug': 'gone-c', 'content': '曾经公开的正文',
                   'visibility': 'public'}
            mod.generate(dist, [doc], [])
            self.assertTrue(os.path.exists(
                os.path.join(dist, 'notes', 'goneC3.html')))
            mod.generate(dist, [dict(doc, visibility='private')], [])
            self.assertFalse(os.path.exists(
                os.path.join(dist, 'notes', 'goneC3.html')))
            self.assertFalse(os.path.exists(
                os.path.join(dist, 'notes', 'gone-c.html')))
            notes = read_abs(os.path.join(dist, 'notes', 'index.html'))
            self.assertNotIn('先公开后私密', notes)
            sitemap = read_abs(os.path.join(dist, 'sitemap.xml'))
            self.assertNotIn('goneC3', sitemap)


class SeoPurgeTest(unittest.TestCase):
    def test_purge_helper_removes_and_blocks_traversal(self):
        import seo_static
        with tempfile.TemporaryDirectory() as dist:
            os.makedirs(os.path.join(dist, 'notes'))
            os.makedirs(os.path.join(dist, 'series'))
            for p in ('notes/abc123.html', 'notes/my-slug.html',
                      'series/7.html', 'index.html'):
                with open(os.path.join(dist, p), 'w') as f:
                    f.write('x')
            seo_static.purge_note_static('abc123', 'my-slug', dist=dist)
            seo_static.purge_series_static(7, dist=dist)
            self.assertFalse(os.path.exists(
                os.path.join(dist, 'notes', 'abc123.html')))
            self.assertFalse(os.path.exists(
                os.path.join(dist, 'notes', 'my-slug.html')))
            self.assertFalse(os.path.exists(
                os.path.join(dist, 'series', '7.html')))
            # 路径穿越 key 不许删到 dist 外/根文件
            seo_static.purge_note_static('../index', '..%2findex', dist=dist)
            self.assertTrue(os.path.exists(os.path.join(dist, 'index.html')))


if __name__ == '__main__':
    unittest.main()
