# -*- coding: utf-8 -*-
"""网页分享深链落地（2026-12-26）：服务器验证文件 + 分享页 OG。

① /.well-known/assetlinks.json 与 apple-app-site-association：
   免登录 200、application/json；assetlinks 包名/新密钥指纹对；
   AASA 路径只覆盖分享类路由、不吞全站（Apple Team ID 仓内查不到，
   appIDs 先空着明说遗留，不许编）。
② 静态文件（doctmanage/public/.well-known/，nginx 直出）与后端路由
   同一份内容，防两处漂移。
③ gen_seo（入仓 scripts/gen_seo.py）：公开笔记按 public_id 形态
   （分享链接形态）生成静态页，OG/Twitter 标题/简介/封面齐全；
   合集同样；私密不生成、已删/转私密的旧静态页清掉不泄露。
④ /api/docs?scope=public&include_series=1：合集章节公开笔记也回
   （gen_seo 用；默认口径不变，广场仍只占合集一个入口），私密永不回。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_deeplink_share_1226.py -v
"""
import importlib.util
import json
import os
import secrets
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import get_conn, init_db
from app import app

FINGERPRINT = ("CF:BD:B1:7F:36:4C:0A:EE:EF:4D:92:91:2C:FB:09:AF:"
               "C3:07:AF:D8:A5:4B:F4:FA:37:17:F7:4C:73:56:99:78")
SHARE_PATHS = {"/zhiyu/notes/*", "/zhiyu/user/*", "/zhiyu/series/*",
               "/zhiyu/mcp-pair"}


def _load_gen_seo():
    path = os.path.join(ROOT, "scripts", "gen_seo.py")
    spec = importlib.util.spec_from_file_location("gen_seo", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class WellKnownTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()

    def test_assetlinks(self):
        r = self.client.get("/.well-known/assetlinks.json")
        self.assertEqual(r.status_code, 200)
        self.assertIn("application/json", r.content_type)
        data = r.get_json()
        self.assertIsInstance(data, list)
        targets = [d["target"] for d in data
                   if "delegate_permission/common.handle_all_urls"
                   in d.get("relation", [])]
        self.assertTrue(targets, "缺 handle_all_urls 关系")
        t = targets[0]
        self.assertEqual(t["namespace"], "android_app")
        self.assertEqual(t["package_name"], "cn.zhiyur.zhiyu")
        self.assertIn(FINGERPRINT, t["sha256_cert_fingerprints"])

    def test_aasa(self):
        r = self.client.get("/.well-known/apple-app-site-association")
        self.assertEqual(r.status_code, 200)
        self.assertIn("application/json", r.content_type)
        data = r.get_json()
        details = data["applinks"]["details"]
        self.assertTrue(details)
        paths = set()
        for d in details:
            for c in d.get("components", []):
                paths.add(c.get("/"))
            paths.update(d.get("paths", []))
        self.assertEqual(paths, SHARE_PATHS,
                         "AASA 只覆盖分享类路由，不吞全站")

    def test_static_files_match_backend(self):
        for name, url in (("assetlinks.json",
                           "/.well-known/assetlinks.json"),
                          ("apple-app-site-association",
                           "/.well-known/apple-app-site-association")):
            p = os.path.join(ROOT, "doctmanage", "public",
                             ".well-known", name)
            self.assertTrue(os.path.isfile(p), f"静态文件缺失 {p}")
            with open(p, encoding="utf-8") as f:
                static = json.load(f)
            self.assertEqual(static, self.client.get(url).get_json(),
                             f"{name} 静态与后端不一致")


class GenSeoTest(unittest.TestCase):
    TEMPLATE = ("<!DOCTYPE html><html><head><title>知屿</title></head>"
                "<body><div id=\"app\"></div></body></html>")

    def _gen(self, docs, series):
        mod = _load_gen_seo()
        dist = tempfile.mkdtemp()
        with open(os.path.join(dist, "index.html"), "w",
                  encoding="utf-8") as f:
            f.write(self.TEMPLATE)
        # 预置一篇已删/转私密笔记的旧静态页：重生成必须清掉
        os.makedirs(os.path.join(dist, "notes"))
        with open(os.path.join(dist, "notes", "stale-old.html"), "w",
                  encoding="utf-8") as f:
            f.write("旧私密标题")
        mod.generate(dist, docs, series)
        return dist

    def test_note_public_id_page_og_complete(self):
        doc = {"title": "分享标题", "slug": "fen-xiang", "public_id": "AbC123",
               "content": "这是正文简介部分，足够长。", "visibility": "public",
               "cover": "/uploads/cover1.jpg",
               "author_nickname": "作者甲", "created_at": "2026-12-26"}
        dist = self._gen([doc], [])
        page_path = os.path.join(dist, "notes", "AbC123.html")
        self.assertTrue(os.path.isfile(page_path),
                        "分享链接形态 public_id 静态页缺失")
        page = open(page_path, encoding="utf-8").read()
        for needle in ('og:title" content="分享标题"',
                       'og:description" content="这是正文简介部分',
                       'og:image" content="https://www.zhiyur.cn/uploads/cover1.jpg"',
                       'og:url" content="https://www.zhiyur.cn/zhiyu/notes/AbC123"',
                       'twitter:card" content="summary_large_image"',
                       'twitter:title" content="分享标题"',
                       'twitter:image" content="https://www.zhiyur.cn/uploads/cover1.jpg"',
                       'rel="canonical" href="https://www.zhiyur.cn/zhiyu/notes/AbC123"'):
            self.assertIn(needle, page)
        # slug 旧形态仍可达（搜索引擎已收录）
        self.assertTrue(os.path.isfile(
            os.path.join(dist, "notes", "fen-xiang.html")))

    def test_private_and_stale_not_leaked(self):
        priv = {"title": "私密标题别泄露", "slug": "si-mi",
                "public_id": "Priv99", "content": "私密正文",
                "visibility": "private", "cover": None,
                "author_nickname": "作者甲", "created_at": "2026-12-26"}
        dist = self._gen([priv], [])
        self.assertFalse(os.path.exists(
            os.path.join(dist, "notes", "Priv99.html")))
        self.assertFalse(os.path.exists(
            os.path.join(dist, "notes", "stale-old.html")),
            "已删/转私密的旧静态页没清掉")
        sitemap = open(os.path.join(dist, "sitemap.xml"),
                       encoding="utf-8").read()
        self.assertNotIn("Priv99", sitemap)
        self.assertNotIn("私密标题别泄露", sitemap)

    def test_series_page_og(self):
        s = {"id": 42, "title": "智能合集", "description": "一整套教程",
             "cover": "/uploads/series-cover.jpg", "chapter_count": 3}
        dist = self._gen([], [s])
        page_path = os.path.join(dist, "series", "42.html")
        self.assertTrue(os.path.isfile(page_path), "合集静态页缺失")
        page = open(page_path, encoding="utf-8").read()
        for needle in ('og:title" content="智能合集"',
                       'og:description" content="一整套教程"',
                       'og:image" content="https://www.zhiyur.cn/uploads/series-cover.jpg"',
                       'og:url" content="https://www.zhiyur.cn/zhiyu/series/42"',
                       'twitter:card" content="summary_large_image"'):
            self.assertIn(needle, page)


    def test_series_response_unwrap(self):
        # 线上 /api/series 回 {data:{items,has_more}}，别拆错层生成 0 页
        mod = _load_gen_seo()
        items, has_more = mod.parse_series_response(
            {"data": {"items": [{"id": 2, "title": "合集"}], "has_more": True}})
        self.assertEqual([i["id"] for i in items], [2])
        self.assertTrue(has_more)
        items, has_more = mod.parse_series_response({"items": [], "has_more": False})
        self.assertEqual(items, [])
        self.assertFalse(has_more)


class IncludeSeriesDocsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        cls.sfx = secrets.token_hex(4)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO users (username,password_hash,nickname,role)"
                    " VALUES (%s,'x',%s,'user')",
                    ("dl-" + cls.sfx, "深链" + cls.sfx))
                cls.uid = cur.lastrowid
                cur.execute(
                    "INSERT INTO note_series (user_id,title) VALUES (%s,%s)",
                    (cls.uid, "dl-series-" + cls.sfx))
                cls.sid = cur.lastrowid
                cls.docs = {}
                for key, vis, in_series in (("chap", "public", True),
                                            ("privchap", "private", True),
                                            ("solo", "public", False)):
                    cur.execute(
                        "INSERT INTO docs (user_id,title,slug,content,"
                        "visibility,type,public_id) VALUES"
                        " (%s,%s,%s,'正文',%s,'note',%s)",
                        (cls.uid, "dl-" + key + "-" + cls.sfx,
                         "dl-" + key + "-" + cls.sfx, vis,
                         ("dl" + key[:4] + cls.sfx)[:16]))
                    did = cur.lastrowid
                    cls.docs[key] = did
                    if in_series:
                        cur.execute(
                            "INSERT INTO note_series_items"
                            " (series_id,doc_id,sort_order) VALUES (%s,%s,0)",
                            (cls.sid, did))
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM note_series_items"
                            " WHERE series_id=%s", (cls.sid,))
                cur.execute("DELETE FROM note_series WHERE id=%s",
                            (cls.sid,))
                cur.execute("DELETE FROM docs WHERE title LIKE %s",
                            ("dl-%-" + cls.sfx,))
                cur.execute("DELETE FROM users WHERE id=%s", (cls.uid,))
            conn.commit()
        finally:
            conn.close()

    def _titles(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        return {d["title"] for d in r.get_json()}

    def test_default_public_excludes_chapters(self):
        titles = self._titles("/api/docs?scope=public")
        self.assertIn("dl-solo-" + self.sfx, titles)
        self.assertNotIn("dl-chap-" + self.sfx, titles)

    def test_include_series_adds_public_chapters_only(self):
        titles = self._titles("/api/docs?scope=public&include_series=1")
        self.assertIn("dl-chap-" + self.sfx, titles)
        self.assertIn("dl-solo-" + self.sfx, titles)
        self.assertNotIn("dl-privchap-" + self.sfx, titles)


if __name__ == "__main__":
    unittest.main()
