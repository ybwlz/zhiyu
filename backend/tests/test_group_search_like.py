# -*- coding: utf-8 -*-
"""群内搜聊天记录的 LIKE 转义（messages_routes._like_pattern + ESCAPE '!')。

只测纯函数与源码形状，不连数据库、不起服务：
    cd backend && venv/bin/python -m pytest tests/test_group_search_like.py -v

背景（2026-12-07，yao 真机实报）：群里搜「有」直接报请求失败（500）。
生产 MySQL 5.7 日志实锤 1064 语法错误：旧 SQL 写 ESCAPE '\\'（源码两个
反斜杠），Python 运行时只剩单个反斜杠，MySQL 把 \\' 当转义引号、字符串
没闭合；本地 MariaDB 却能跑，所以开发环境一直没测出来。修法：转义符
改用 !，整条 SQL 不出现反斜杠，MySQL/MariaDB 行为一致。本测试把
「模式构造」与「SQL 里不许再出现反斜杠 ESCAPE」两条都钉死。
"""
import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import routes.messages_routes as mr  # noqa: E402

BS = chr(92)  # 反斜杠，避免在本文件里再写出易混的转义序列


class TestLikePattern(unittest.TestCase):
    def test_plain_keyword(self):
        self.assertEqual(mr._like_pattern('有'), '%有%')

    def test_percent_is_literal(self):
        self.assertEqual(mr._like_pattern('100%'), '%100!%%')

    def test_underscore_is_literal(self):
        self.assertEqual(mr._like_pattern('a_b'), '%a!_b%')

    def test_bang_itself_is_escaped(self):
        self.assertEqual(mr._like_pattern('a!b'), '%a!!b%')

    def test_backslash_passes_through_untouched(self):
        # 反斜杠在 ! 转义方案里就是普通字符，不需要也不许特殊处理。
        self.assertEqual(mr._like_pattern('a' + BS + 'b'), '%a' + BS + 'b%')


class TestSearchSqlShape(unittest.TestCase):
    def test_escape_char_is_bang_not_backslash(self):
        src = inspect.getsource(mr.group_messages_search)
        self.assertIn("ESCAPE '!'", src)
        # 旧写法（源码里 ESCAPE '<反斜杠><反斜杠>'）不许回来。
        self.assertNotIn("ESCAPE '" + BS + BS + "'", src)
        self.assertNotIn("ESCAPE '" + BS + "'", src)


if __name__ == '__main__':
    unittest.main()
