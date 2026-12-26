# -*- coding: utf-8 -*-
"""2026-12-27 网页宠物走查后端相邻：互动 kind 白名单（防编造 kind
刷亲密度）、喂养记录按 kind 出人话标签（专注/睡眠不再都叫摸摸）。

纯函数测试，不连库：backend 目录 python -m pytest tests/test_web_pet_1227.py
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routes.pet_routes import interact_kind_ok, feed_log_label  # noqa: E402


class InteractKindTest(unittest.TestCase):
    def test_known_kinds_ok(self):
        for k in ('tap', 'focus', 'focus_companion', 'sleep', 'chat'):
            self.assertTrue(interact_kind_ok(k), k)

    def test_invented_kinds_rejected(self):
        # 每编一个新 kind 就能多刷一份亲密度，必须挡住
        for k in ('k1', 'farm', '', 'TAP', 'tap2'):
            self.assertFalse(interact_kind_ok(k), k)


class FeedLogLabelTest(unittest.TestCase):
    def test_interact_label_by_kind(self):
        self.assertEqual(feed_log_label('interact', '2026-12-27T03:tap'),
                         '摸摸互动')
        self.assertEqual(feed_log_label('interact', '2026-12-27T03:focus'),
                         '专注陪伴')
        self.assertEqual(feed_log_label('interact', '2026-12-27T03:sleep'),
                         '哄它睡觉')

    def test_other_sources_unchanged(self):
        self.assertEqual(feed_log_label('checkin', '2026-12-27'), '每日签到')
        self.assertEqual(feed_log_label('focus', '12'), '完成专注')
        self.assertEqual(feed_log_label('mystery', 'x'), 'mystery')


if __name__ == '__main__':
    unittest.main()
