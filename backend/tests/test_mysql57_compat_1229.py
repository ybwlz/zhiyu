# -*- coding: utf-8 -*-
"""生产 MySQL 5.7 无窗口函数/CTE，本地 MariaDB 10.11 测不出来。
2026-12-29 真机群聊加载失败：group_list 用 ROW_NUMBER() OVER。
全仓扫描后端 SQL，禁止 8.0-only 语法再进生产。"""
import os, re, unittest
ROOT = os.path.join(os.path.dirname(__file__), '..')
BAD = re.compile(r'ROW_NUMBER\s*\(|DENSE_RANK\s*\(|(?<![A-Z_])RANK\s*\(|'
                 r'\bOVER\s*\(|WITH\s+RECURSIVE|JSON_TABLE\s*\(', re.I)
class Mysql57CompatTest(unittest.TestCase):
    def test_no_mysql8_only_sql(self):
        hits = []
        for dp, _, fns in os.walk(ROOT):
            if 'tests' in dp or 'venv' in dp: continue
            for fn in fns:
                if fn.endswith('.py'):
                    p = os.path.join(dp, fn)
                    for i, ln in enumerate(open(p, encoding='utf-8'), 1):
                        if BAD.search(ln) and 'MySQL 5.7' not in ln:
                            hits.append('%s:%d %s' % (p, i, ln.strip()))
        self.assertEqual(hits, [])
if __name__ == '__main__':
    unittest.main()
