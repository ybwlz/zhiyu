# -*- coding: utf-8 -*-
"""官网下载/桌面端契约核真（2026-12-29）。

核真结论（线上实测）：version.json 1.17.3 / 安卓 build 88 / Windows
build 12，checksums 与线上文件大小一致，RSS/日志/package 同为
1.17.3，下载页 Windows 旧版明说到位。真问题在桌面更新契约与失败态：
① buildInfo.windows=11 与 version.json 的 12 对不上，且桌面 isNewer
   按手机 version 判新——手机每发一版，桌面就弹「新版本」让用户下
   12 月 1 日的旧 zip，装完还弹，永远循环；
② Electron 主进程 checkForUpdate 只比 version（手机版号），同病；
③ UpdateNotice 把 notes 数组整串渲染（66 条 JSON 墙）；
④ version.json/checksums 返回畸形（200 但缺字段）时页面静默空白，
   不明说；下载页/首页拉取失败时 Windows 卡不标旧、装作现行版；
⑤ 绿色 zip 没有大小/校验和展示，下了没法核对；
⑥ 设置页桌面检查更新：网络失败也报「已是最新版本」。
跑法：python3 -m pytest tests/test_web_downloadwalk_1229.py -v（无需 DB）
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding='utf-8') as f:
        return f.read()


def load_json(*parts):
    return json.loads(read(*parts))


class ConsistencyTest(unittest.TestCase):
    """下载页/日志/RSS/checksums 口径一致（锁现状，防漂移）。"""

    @classmethod
    def setUpClass(cls):
        cls.version = load_json('downloads', 'version.json')
        cls.checksums = load_json('downloads', 'checksums.json')
        cls.pkg = load_json('doctmanage', 'package.json')

    def test_version_everywhere_same(self):
        v = self.version['version']
        self.assertEqual(self.pkg['version'], v, 'package.json 与 version.json 不一致')
        changelog = read('doctmanage', 'src', 'views', 'Changelog.vue')
        m = re.search(r"version:\s*'([\d.]+)',\s*date:[^}]*latest:\s*true", changelog)
        self.assertIsNotNone(m, '日志页找不到 latest 条目')
        self.assertEqual(m.group(1), v, '日志最新版与 version.json 不一致')
        rss = read('doctmanage', 'public', 'changelog.xml')
        self.assertIn('知屿 v%s' % v, rss.split('<item>')[1],
                      'RSS 第一项不是当前版本')

    def test_android88_windows_old_and_labelled(self):
        android = self.version['build']['android']
        windows = self.version['build']['windows']
        self.assertLess(windows, android - 19,
                        'Windows 不再明显落后时本测试口径要重核（旧版明说会自动消失）')
        dl = read('doctmanage', 'src', 'views', 'Download.vue')
        self.assertIn('旧版', dl)
        self.assertIn('手机版已到 build', dl, '下载页没明说手机版已到几号')
        home = read('doctmanage', 'src', 'views', 'Home.vue')
        self.assertIn('旧版安装包', home, '首页下载区没明说 Windows 是旧版')

    def test_checksums_cover_all_download_buttons(self):
        for name in ('知屿安装器.exe', 'zhiyu-win32-x64.zip',
                     self.version['apk_url'].rsplit('/', 1)[-1],
                     self.version['win_url'].rsplit('/', 1)[-1]):
            self.assertIn(name, self.checksums, '%s 不在 checksums 里' % name)

    def test_guest_download_route_public(self):
        router = read('doctmanage', 'src', 'router', 'index.js')
        need = re.search(r'const need = \[(.*?)\]', router, re.S).group(1)
        self.assertNotIn('/download', need, '游客下载页被登录守卫拦了')
        self.assertIn("path: '/download'", router)

    def test_no_desktop_qr_login_promise(self):
        # 桌面扫码登录不存在（只有 MCP 扫码配对）：页面不许许诺没有的功能
        for f in ('Download.vue', 'Login.vue', 'Home.vue'):
            src = read('doctmanage', 'src', 'views', f)
            self.assertNotIn('扫码登录', src, '%s 许诺了不存在的扫码登录' % f)


class DesktopContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = load_json('downloads', 'version.json')
        cls.build_info = read('doctmanage', 'src', 'buildInfo.js')

    def test_build_info_windows_matches_version_json(self):
        m = re.search(r'windows:\s*(\d+)', self.build_info)
        self.assertIsNotNone(m)
        self.assertEqual(int(m.group(1)), self.version['build']['windows'],
                         'buildInfo.windows 与 version.json 对不上：桌面会误报更新')

    def test_desktop_isnewer_ignores_phone_version(self):
        body = re.search(r'export function isNewer\(d\) \{(.*?)\n\}', self.build_info, re.S)
        self.assertIsNotNone(body)
        self.assertIn('isDesktopApp()', body.group(1),
                      '桌面 isNewer 没单独走 build.windows：手机发版会误触发桌面更新')

    def test_electron_check_compares_windows_build(self):
        main = read('doctmanage', 'electron', 'main.cjs')
        self.assertIn('build?.windows', main.replace(' ', ''),
                      'Electron 更新检查只比手机 version，旧 zip 会被当新版反复推')
        m = re.search(r'LOCAL_WIN_BUILD\s*=\s*(\d+)', main)
        self.assertIsNotNone(m, 'Electron 主进程没有本机 Windows build 号')
        self.assertEqual(int(m.group(1)), self.version['build']['windows'],
                         'Electron 本机 build 号与 version.json 对不上')

    def test_update_notice_notes_not_raw_array(self):
        src = read('doctmanage', 'src', 'components', 'UpdateNotice.vue')
        self.assertIn('Array.isArray', src,
                      'UpdateNotice 直接渲染 notes 数组（66 条说明整墙）')

    def test_settings_desktop_check_failure_says_so(self):
        src = read('doctmanage', 'src', 'views', 'Settings.vue')
        self.assertIn('d.error', src,
                      '桌面检查更新失败与已是最新分不开，失败会假报最新')
        main = read('doctmanage', 'electron', 'main.cjs')
        self.assertIn("error:", main.split('checkForUpdate')[1][:900],
                      'Electron 检查失败不回 error，设置页无从明说')


class FailureStateTest(unittest.TestCase):
    def test_malformed_version_json_throws(self):
        src = read('doctmanage', 'src', 'utils', 'downloads.js')
        self.assertIn('版本信息不完整', src,
                      'version.json 畸形（缺字段）时静默空白、不明说')

    def test_malformed_checksums_throws(self):
        src = read('doctmanage', 'src', 'utils', 'downloads.js')
        self.assertIn('校验和信息不完整', src,
                      'checksums 畸形/为空时静默无校验和、不明说')

    def test_download_page_unknown_windows_says_maybe_old(self):
        src = read('doctmanage', 'src', 'views', 'Download.vue')
        self.assertIn('没确认到', src,
                      '拉取失败时 Windows 卡装作现行版（不标旧、不明说未确认）')

    def test_home_download_failure_says_so(self):
        src = read('doctmanage', 'src', 'views', 'Home.vue')
        self.assertIn('dlInfoFailed', src,
                      '首页下载信息拉取失败静默，Windows 卡装作现行版')

    def test_zip_size_and_sha_shown(self):
        src = read('doctmanage', 'src', 'views', 'Download.vue')
        self.assertIn("checksums['zhiyu-win32-x64.zip']", src,
                      '绿色 zip 没有大小/校验和展示，下了没法核对')


if __name__ == '__main__':
    unittest.main()
