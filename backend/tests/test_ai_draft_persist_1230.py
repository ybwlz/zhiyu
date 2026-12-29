# -*- coding: utf-8 -*-
"""AI 草稿卡随会话持久化（2026-12-30 网页复走）：重开旧会话文件卡还在。

此前只存 content（气泡收尾句），draft 不落库，刷新后草稿卡与
「存为笔记」一起消失。口径：draft 只挂 assistant、空正文丢弃、
标题/正文截断；用户消息带 draft 不收。
跑法：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_ai_draft_persist_1230.py -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class CleanDraftTest(unittest.TestCase):
    def test_assistant_draft_kept_user_draft_dropped(self):
        from routes.ai_account_routes import _clean_messages
        out = _clean_messages([
            {'role': 'user', 'content': '写一篇',
             'draft': {'title': 'x', 'content': '不应收'}},
            {'role': 'assistant', 'content': '写好了',
             'draft': {'title': '行列式', 'content': '# 行列式\n正文'}},
            {'role': 'assistant', 'content': '空卡',
             'draft': {'title': '空', 'content': '  '}},
            {'role': 'assistant', 'content': '普通回答'},
        ])
        self.assertIsNone(out[0]['draft'])
        self.assertEqual(out[1]['draft']['title'], '行列式')
        self.assertIn('正文', out[1]['draft']['content'])
        self.assertIsNone(out[2]['draft'])
        self.assertIsNone(out[3]['draft'])


if __name__ == '__main__':
    unittest.main()
