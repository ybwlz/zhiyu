# -*- coding: utf-8 -*-
"""downloads 仓内副本防漂移守卫（2026-12-28）。

核真：线上 nginx `location /downloads/` alias 到服务器
/www/wwwroot/zhiyu/downloads/（发版时人工上传更新）；部署 hook 只把
仓库 checkout 到 /www/wwwroot/zhiyu/app/，deploy.sh 从不同步
downloads——仓内 downloads/ 副本不会盖回线上，但它是服务器丢文件时
的恢复底本，漂移了就会把旧版当最新版恢复回去（build85 已上传时仓内
仍停在 1.16.0/84、checksums 还含已删的 v82 无 v85）。

守卫口径（发版同步副本时必须一起满足，任一不一致即红）：
① apk_url 文件名必须是 zhiyu-flutter-v{build.android}.apk；
② 该包必须在 checksums.json 里，sha256/size 形状真实；
③ checksums 里的安卓包恰好是最新 3 个连续构建、以当前 build 收尾
   （服务器只留最新 3 个老包，副本不许留已删包/缺最新包）；
④ win_url 文件必须在 checksums 里；
⑤ notes 第一条必须写明当前 build 号与 version（防只改 version 不改说明、
   或只传包不同步副本这类半截同步；build86 同步时仓内曾整整落后一版）；
⑥ 当前发版钉子：version/build/apk_url 与当前包 sha256/size 精确钉死
   （2026-12-29 线上已 89/1.17.4、仓内仍 88 的漂移就是靠人眼发现的；
   build92 同步时仓内停在 91/1.17.6、build93 同步时停在 92/1.17.7、build94 同步时停在 93/1.17.8，同类漂移靠这组钉子拦；
   下次发版同步副本时连这组钉子一起改，改漏任一处即红）。
跑法：python3 -m pytest tests/test_downloads_copy_1228.py -v（无需 DB）
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load_json(name):
    with open(os.path.join(ROOT, 'downloads', name), encoding='utf-8') as f:
        return json.load(f)


class DownloadsCopyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.version = load_json('version.json')
        cls.checksums = load_json('checksums.json')

    def test_version_shape(self):
        v = self.version
        self.assertRegex(v['version'], r'^\d+\.\d+\.\d+$')
        self.assertIsInstance(v['build']['android'], int)
        self.assertIsInstance(v['build']['windows'], int)
        self.assertTrue(v['notes'], 'notes 不许为空')

    def test_apk_url_matches_android_build(self):
        android = self.version['build']['android']
        apk_file = self.version['apk_url'].rsplit('/', 1)[-1]
        self.assertEqual(apk_file, f'zhiyu-flutter-v{android}.apk',
                         'apk_url 与 build.android 对不上：发版同步漏了一处')

    def test_current_apk_in_checksums(self):
        apk_file = self.version['apk_url'].rsplit('/', 1)[-1]
        self.assertIn(apk_file, self.checksums,
                      '当前安卓包不在 checksums 里：下载页读不到大小/校验和')
        entry = self.checksums[apk_file]
        self.assertRegex(entry['sha256'], r'^[0-9a-f]{64}$')
        self.assertGreater(entry['size'], 1024 * 1024)

    def test_android_checksums_latest_three_consecutive(self):
        android = self.version['build']['android']
        builds = sorted(
            int(m.group(1)) for name in self.checksums
            if (m := re.fullmatch(r'zhiyu-flutter-v(\d+)\.apk', name)))
        self.assertEqual(builds, [android - 2, android - 1, android],
                         'checksums 安卓包应恰为最新 3 个连续构建：'
                         '留已删老包或缺最新包都是副本漂移')

    def test_win_url_in_checksums(self):
        win_file = self.version['win_url'].rsplit('/', 1)[-1]
        self.assertIn(win_file, self.checksums)
        self.assertRegex(self.checksums[win_file]['sha256'], r'^[0-9a-f]{64}$')

    def test_all_checksum_entries_well_formed(self):
        for name, entry in self.checksums.items():
            self.assertRegex(entry['sha256'], r'^[0-9a-f]{64}$', name)
            self.assertGreater(entry['size'], 0, name)

    def test_latest_note_names_current_build(self):
        android = self.version['build']['android']
        self.assertIn(f'build {android}', self.version['notes'][0],
                      'notes 第一条没写当前 build 号：说明与版本半截同步')
        self.assertIn(self.version['version'], self.version['notes'][0],
                      'notes 第一条没写当前 version：说明与版本半截同步')

class CurrentReleasePinTest(unittest.TestCase):
    """当前发版精确钉子（线上实测 2027-01-02）：发新版时同步改这里。"""

    @classmethod
    def setUpClass(cls):
        cls.version = load_json('version.json')
        cls.checksums = load_json('checksums.json')

    def test_pinned_release(self):
        v = self.version
        self.assertEqual(v['version'], '1.17.16')
        self.assertEqual(v['build'], {'android': 101, 'windows': 12})
        self.assertEqual(v['apk_url'],
                         'https://www.zhiyur.cn/downloads/zhiyu-flutter-v101.apk')
        self.assertEqual(v['win_url'],
                         'https://www.zhiyur.cn/downloads/zhiyu-win32-x64.zip')
        self.assertEqual(self.checksums['zhiyu-flutter-v101.apk'], {
            'sha256': 'd3ad6d27c1154c388938f33b8cb12ced56fcc63cc77fc9f1dee8de83ff64ac97',
            'size': 42002597})
        # version.json 顶层 sha256/size（App 更新校验读）必须与 checksums 同口径
        self.assertEqual(v.get('sha256'), self.checksums['zhiyu-flutter-v101.apk']['sha256'])
        self.assertEqual(v.get('size'), self.checksums['zhiyu-flutter-v101.apk']['size'])


if __name__ == '__main__':
    unittest.main()
