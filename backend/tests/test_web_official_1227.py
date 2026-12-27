# -*- coding: utf-8 -*-
"""官网下载/更新日志核真（2026-12-27）。

① 首页安卓下载曾写死 zhiyu-android-debug.apk（线上 404），Windows
   大小写死约56MB/约32MB（真实安装器约20MB）：三处（首页/下载页/
   更新日志）统一走 utils/downloads.js 读同源 /downloads/version.json
   与 checksums.json，失败明说可重试，不摆假按钮/假数字。
② 下载页 iOS「先用网页版」曾跳 /login（游客登录墙），改直达网页版；
   智能应用控制配图用根路径，嵌套路由直达不碎图。
③ index.html 补 description/OG（分享卡片不再只有「知屿」二字）；
   gen_seo 注入笔记卡片时先剥掉通用 meta 防重复，sitemap 补官网页，
   robots 挡 /api/ 与管理后台。
④ ElMessage 直调只许 toast.js 一处出口（ElMessageBox 确认框除外）；
   官网键盘焦点可见。
跑法：python3 -m pytest tests/test_web_official_1227.py -v（无需 DB）
"""
import importlib.util
import os
import re
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as f:
        return f.read()


def load_gen_seo():
    spec = importlib.util.spec_from_file_location(
        'gen_seo', os.path.join(ROOT, 'scripts', 'gen_seo.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DownloadsSourceTest(unittest.TestCase):
    def test_shared_util_same_origin_first(self):
        src = read('doctmanage', 'src', 'utils', 'downloads.js')
        self.assertIn("'/downloads/' + name", src)
        self.assertIn("fetchJson('version.json')", src)
        self.assertIn("fetchJson('checksums.json')", src)
        # 同源失败才退回官网绝对地址（桌面壳/本地预览）
        self.assertIn('https://www.zhiyur.cn/downloads/', src)

    def test_home_no_dead_apk_no_fake_size(self):
        src = read('doctmanage', 'src', 'views', 'Home.vue')
        code = '\n'.join(ln for ln in src.split('\n')
                         if not ln.strip().startswith('//'))
        self.assertNotIn('zhiyu-android-debug.apk', code)
        self.assertNotIn('约 56MB', src)
        self.assertIn('downloads.js', src)

    def test_download_page_honest_states(self):
        src = read('doctmanage', 'src', 'views', 'Download.vue')
        self.assertIn('downloads.js', src)
        self.assertNotIn('约 32MB', src)          # 大小读 checksums
        self.assertNotIn('to="/login">先用网页版', src)  # 游客不撞登录墙
        self.assertIn("'/sacl-guide/sacl-1.webp'", src)  # 根路径配图
        self.assertIn('重新加载', src)              # 失败明说可重试

    def test_changelog_notes_and_retry(self):
        src = read('doctmanage', 'src', 'views', 'Changelog.vue')
        self.assertIn('downloads.js', src)
        self.assertIn('重新加载', src)
        self.assertIn('serverNotes', src)          # 几条短句，不只首句


class SeoTest(unittest.TestCase):
    def test_index_has_description_and_og(self):
        src = read('doctmanage', 'index.html')
        self.assertIn('name="description"', src)
        self.assertIn('property="og:title"', src)
        self.assertIn('property="og:description"', src)
        self.assertIn('property="og:image"', src)

    def test_gen_seo_sitemap_robots_and_no_dup_meta(self):
        mod = load_gen_seo()
        with tempfile.TemporaryDirectory() as dist:
            with open(os.path.join(dist, 'index.html'), 'w', encoding='utf-8') as f:
                f.write(read('doctmanage', 'index.html'))
            mod.generate(dist, [{
                'title': '公开笔记', 'public_id': 'abc123',
                'content': '正文', 'visibility': 'public',
            }], [])
            sitemap = read_abs(os.path.join(dist, 'sitemap.xml'))
            for path in ('https://www.zhiyur.cn/</loc>',
                         'https://www.zhiyur.cn/download',
                         'https://www.zhiyur.cn/features',
                         'https://www.zhiyur.cn/guide',
                         'https://www.zhiyur.cn/changelog',
                         'https://www.zhiyur.cn/contact'):
                self.assertIn(path, sitemap)
            robots = read_abs(os.path.join(dist, 'robots.txt'))
            self.assertIn('Disallow: /api/', robots)
            self.assertIn('Disallow: /zhiyu/admin-panel', robots)
            page = read_abs(os.path.join(dist, 'notes', 'abc123.html'))
            self.assertEqual(page.count('property="og:title"'), 1)
            self.assertEqual(page.count('name="description"'), 1)
            self.assertIn('公开笔记', page)


def read_abs(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


class LegacySweepTest(unittest.TestCase):
    def test_elmessage_only_in_toast(self):
        bad = []
        base = os.path.join(ROOT, 'doctmanage', 'src')
        for dirpath, _dirs, files in os.walk(base):
            for name in files:
                if not name.endswith(('.vue', '.js')):
                    continue
                path = os.path.join(dirpath, name)
                if path.endswith(os.path.join('utils', 'toast.js')):
                    continue
                src = read_abs(path)
                # 去掉注释行与 ElMessageBox 后不许再有 ElMessage 直调
                src = re.sub(r'/\*.*?\*/', '', src, flags=re.S)
                code = '\n'.join(
                    ln for ln in src.split('\n')
                    if not ln.strip().startswith('//'))
                code = code.replace('ElMessageBox', '')
                if re.search(r'\bElMessage\b', code):
                    bad.append(os.path.relpath(path, ROOT))
        self.assertEqual(bad, [])

    def test_site_focus_visible(self):
        src = read('doctmanage', 'src', 'design', 'site.css')
        self.assertIn(':focus-visible', src)

    def test_no_stray_console_log(self):
        src = read('doctmanage', 'src', 'components', 'DocumentUpload.vue')
        self.assertNotIn('console.log', src)


if __name__ == '__main__':
    unittest.main()
