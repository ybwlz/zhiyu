# -*- coding: utf-8 -*-
"""preview 转码负缓存：坏文件失败后 TTL 内不重试、不占全局转码锁；
成功不误缓存；并发同文件只转一次；源文件更新后重试；TTL 过期后重试。
跑法：venv/bin/python -m pytest tests/test_preview_negative_cache.py -v（不连 DB）"""
import os, sys, tempfile, threading, time, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from routes import preview_routes as pr

class NegativeCacheTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_up, self.old_conv = pr.UPLOAD_FOLDER, pr._convert_to_pdf
        pr.UPLOAD_FOLDER = self.tmp.name
        os.makedirs(os.path.join(self.tmp.name, 'imports'))
        self.src = os.path.join(self.tmp.name, 'imports', '0123456789abcdef.docx')
        with open(self.src, 'wb') as f: f.write(b'not-a-docx')
        self.calls = 0
    def tearDown(self):
        pr.UPLOAD_FOLDER, pr._convert_to_pdf = self.old_up, self.old_conv
        self.tmp.cleanup()
    def _fail(self, src, cache):
        self.calls += 1; return False
    def _ok(self, src, cache):
        self.calls += 1
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache, 'wb') as f: f.write(b'%PDF-1.4 fake')
        return True

    def test_failure_negative_cached_within_ttl(self):
        pr._convert_to_pdf = self._fail
        for _ in range(3):
            path, err = pr._ensure_pdf(1, 'docx', self.src)
            self.assertIsNone(path); self.assertTrue(err)
        self.assertEqual(self.calls, 1, 'TTL 内坏文件不应反复转码占锁')

    def test_failure_error_is_human(self):
        pr._convert_to_pdf = self._fail
        _, err = pr._ensure_pdf(1, 'docx', self.src)
        self.assertIn('下载', err)  # 给出路，不只说稍后重试

    def test_concurrent_same_bad_file_converts_once(self):
        def slow_fail(src, cache):
            self.calls += 1; time.sleep(0.3); return False
        pr._convert_to_pdf = slow_fail
        results = []
        ts = [threading.Thread(target=lambda: results.append(pr._ensure_pdf(1, 'docx', self.src)))
              for _ in range(5)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(self.calls, 1)
        self.assertTrue(all(r[0] is None and r[1] for r in results))

    def test_success_not_negative_cached(self):
        pr._convert_to_pdf = self._ok
        p1, e1 = pr._ensure_pdf(1, 'docx', self.src)
        p2, e2 = pr._ensure_pdf(1, 'docx', self.src)
        self.assertIsNone(e1); self.assertIsNone(e2)
        self.assertTrue(os.path.isfile(p1)); self.assertEqual(p1, p2)
        self.assertEqual(self.calls, 1)  # 第二次走成功缓存

    def test_source_replaced_retries_despite_negative_cache(self):
        pr._convert_to_pdf = self._fail
        pr._ensure_pdf(1, 'docx', self.src)
        self.assertEqual(self.calls, 1)
        # 源文件被换新（mtime 更新）→ 负缓存失效，重新转且成功
        future = time.time() + 5
        os.utime(self.src, (future, future))
        pr._convert_to_pdf = self._ok
        path, err = pr._ensure_pdf(1, 'docx', self.src)
        self.assertIsNone(err); self.assertTrue(os.path.isfile(path))
        self.assertEqual(self.calls, 2)

    def test_ttl_expiry_retries(self):
        pr._convert_to_pdf = self._fail
        pr._ensure_pdf(1, 'docx', self.src)
        self.assertEqual(self.calls, 1)
        # 把负缓存标记拨到 TTL 之前（模拟过期）
        marker = None
        for root, _, files in os.walk(self.tmp.name):
            for fn in files:
                if fn.endswith('.fail'): marker = os.path.join(root, fn)
        self.assertIsNotNone(marker, '应有落盘负缓存标记（多 worker 共享）')
        old = time.time() - pr.NEGATIVE_CACHE_TTL - 10
        os.utime(marker, (old, old))
        # 源文件 mtime 须早于标记才不被「源更新」逻辑干扰：拨源文件更早
        os.utime(self.src, (old - 100, old - 100))
        pr._convert_to_pdf = self._ok
        path, err = pr._ensure_pdf(1, 'docx', self.src)
        self.assertIsNone(err); self.assertEqual(self.calls, 2)

if __name__ == '__main__':
    unittest.main()

class DownloadAllowedAdminTest(unittest.TestCase):
    """下载开关口径统一：preview 豁免作者+管理员，/download 与 /export
    共用的 _check_download_allowed 此前只豁免作者，管理员两头不一致。"""
    def test_admin_exempt_like_preview(self):
        from flask import Flask
        from routes.notes_routes import _check_download_allowed
        app = Flask(__name__)
        with app.app_context():
            row = {'downloadable': 0, 'user_id': 7}
            self.assertIsNone(_check_download_allowed(row, {'id': 1, 'role': 'admin'}))
            self.assertIsNone(_check_download_allowed(row, {'id': 7}))
            self.assertIsNotNone(_check_download_allowed(row, {'id': 9}))
            self.assertIsNotNone(_check_download_allowed(row, None))
            self.assertIsNone(_check_download_allowed({'downloadable': 1, 'user_id': 7}, {'id': 9}))
