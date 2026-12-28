# -*- coding: utf-8 -*-
"""网页管理员与官网走查第三轮（2026-12-29，mock 截图实证）。

① 管理员各模块加载失败：过期请求失败不许挂横幅（此前分号写法
   failLoad 无条件执行，慢的旧搜索失败会盖到当前页）；「知屿币流水/
   历史通知」不在 LABEL_MOD 里，失败横幅归属靠当前模块猜，切页后
   挂错模块且成功也清不掉；服务器 500 被说成「网络不通」。
② 管理员手机端空表提示被 flex space-between 顶到右边；桌面侧栏
   「返回应用」sticky 盖住导航项。
③ 更新日志：服务器版比静态日志新时两个「最新」徽标（静态 latest
   只在 setup 按 package.json 算一次）；#v旧版 锚点不展开不定位
   （RSS 链接全是这种形态）；RSS 停在 v1.16、package.json 与日志
   最新版不一致导致生成脚本报错、没人再生成，条款页日期也跟着旧。
④ 官网开屏写死浅色，玄黑用户每次刷新先闪一屏米白。
⑤ gen_seo robots 只挡 admin-panel，/zhiyu/admin、登录、设置等
   私有页照样被爬；sitemap 同一 canonical 可重复。
⑥ 下载页复制 SHA 失败也报「已复制」；绿色 zip 链接加载中没禁用态。
跑法：python3 -m pytest tests/test_web_adminwalk3_1229.py -v（无需 DB）
"""
import importlib.util
import json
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


class AdminLoadFailureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = read('doctmanage', 'src', 'views', 'AdminPanel.vue')

    def test_stale_failure_does_not_banner(self):
        # 分号写法：if 只管回滚页码，failLoad 无条件跑
        bad = re.findall(
            r"if \(!isStaleLoad\('[^']+', seq\)\) \w+\.value = prevPage; failLoad",
            self.src)
        self.assertEqual(bad, [], '过期请求失败仍会挂横幅: %s' % bad)

    def test_every_fail_label_maps_to_module(self):
        labels = set(re.findall(r"failLoad\('([^']+)'", self.src))
        m = re.search(r'const LABEL_MOD = \{([^}]*)\}', self.src)
        self.assertIsNotNone(m)
        mapped = set(re.findall(r"'([^']+)':", m.group(1)))
        self.assertEqual(labels - mapped, set(),
                         '这些失败标签没映射到模块，横幅会挂错页')

    def test_server_error_not_called_network_down(self):
        # failLoad 的兜底文案不许写死「网络不通」：有响应时 errText
        # 应能说出服务器返回码
        self.assertNotIn("errText(e, '网络不通')", self.src)


class AdminLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = read('doctmanage', 'src', 'views', 'AdminPanel.vue')

    def test_mobile_empty_tip_not_pushed_right(self):
        mobile = self.src.split('@media (max-width: 900px)')[1]
        self.assertRegex(
            mobile, r'\.ap-table td\.empty-tip[^{]*\{[^}]*justify-content:\s*center',
            '手机端空表提示仍被 space-between 顶到右边')

    def test_sidebar_foot_does_not_cover_nav(self):
        foot = re.search(r'\.ap-foot \{([^}]*)\}', self.src)
        self.assertIsNotNone(foot)
        self.assertNotIn('position: sticky', foot.group(1),
                         '返回应用 sticky 会盖住侧栏导航项')


class ChangelogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = read('doctmanage', 'src', 'views', 'Changelog.vue')

    def test_latest_badge_follows_server_version(self):
        # latest 必须在 displayVersions 里按 canonicalVersion 现算，
        # 不能只在 setup 里按 package.json 算一次
        self.assertNotIn(
            'versions.forEach((v) => { v.latest = v.version === canonicalVersion.value })',
            self.src)
        dv = self.src.split('const displayVersions')[1].split('showAllVersions')[0]
        self.assertIn('latest:', dv)

    def test_old_version_anchor_expands_and_scrolls(self):
        self.assertIn('location.hash', self.src)
        self.assertIn('showAllVersions.value = true', self.src)

    def test_rss_matches_changelog_and_package(self):
        pkg = json.loads(read('doctmanage', 'package.json'))
        first = re.search(r"version:\s*'([^']+)'", self.src)
        self.assertEqual(first.group(1), pkg['version'],
                         '日志最新版与 package.json 不一致，RSS 生成会报错')
        rss = read('doctmanage', 'public', 'changelog.xml')
        self.assertIn('知屿 v%s' % pkg['version'], rss.split('<item>')[1],
                      'RSS 第一项不是最新版（停在旧版）')

    def test_rss_regenerated_on_build(self):
        pkg = json.loads(read('doctmanage', 'package.json'))
        self.assertIn('gen-changelog-rss', pkg['scripts'].get('prebuild', ''),
                      '构建不生成 RSS，改日志忘跑脚本就长期停旧版')


class OfficialSiteTest(unittest.TestCase):
    def test_splash_follows_saved_dark_theme(self):
        html = read('doctmanage', 'index.html')
        self.assertIn('kb-theme', html, '开屏不读已存主题，玄黑必闪浅色')
        self.assertRegex(html, r'data-theme=.black.|splash-dark|prefers-color-scheme')

    def test_download_copy_sha_only_on_success(self):
        src = read('doctmanage', 'src', 'views', 'Download.vue')
        copy = src.split('const copySha')[1].split('const loading')[0]
        self.assertIn('execCommand', copy)
        # 兜底复制的结果要被检查，失败不许报已复制
        self.assertRegex(copy, r'(const ok|if \(.*execCommand|ok =|copied =)')

    def test_gen_seo_robots_and_sitemap_dedupe(self):
        mod = load_gen_seo()
        with tempfile.TemporaryDirectory() as dist:
            with open(os.path.join(dist, 'index.html'), 'w', encoding='utf-8') as f:
                f.write('<html><head><title>知屿</title></head>'
                        '<body><div id="app"></div></body></html>')
            doc = {'title': '一篇', 'public_id': 'abc123', 'slug': 'abc123',
                   'visibility': 'public', 'content': '正文', 'author_nickname': '作者'}
            mod.generate(dist, [doc, dict(doc)], [])
            with open(os.path.join(dist, 'robots.txt'), encoding='utf-8') as f:
                robots = f.read()
            for path in ('/zhiyu/admin', '/login', '/zhiyu/settings'):
                self.assertIn('Disallow: %s' % path, robots)
            with open(os.path.join(dist, 'sitemap.xml'), encoding='utf-8') as f:
                sitemap = f.read()
            self.assertEqual(sitemap.count('/zhiyu/notes/abc123</loc>'), 1,
                             'sitemap 里同一篇重复')


if __name__ == '__main__':
    unittest.main()
