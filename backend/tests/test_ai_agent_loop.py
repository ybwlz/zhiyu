# -*- coding: utf-8 -*-
"""真 agent 循环（2026-12-29）：意图判断交给模型，不许规则/正则/长度分类。

- 草稿卡只由模型调用 propose_note_draft 工具产生（事件 note_draft）；
- 后端不再有 user_wants_new_note / user_wants_delete_note 意图正则门；
- 删除等破坏性工具仍挂起确认（安全底线在 harness，不在意图猜测）；
- 同一工具同参数重复调用被拦截并回喂，防死循环；
- 系统提示只给原则：提问直接回答、明确要存才存、拿不准先答再问。
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from routes import ai_routes  # noqa: E402


class AgentLoopTest(unittest.TestCase):
    def test_no_intent_regex_gates(self):
        self.assertFalse(hasattr(ai_routes, 'user_wants_new_note'))
        self.assertFalse(hasattr(ai_routes, 'user_wants_delete_note'))

    def test_propose_note_draft_tool_offered(self):
        names = [t['function']['name'] for t in ai_routes.AI_TOOLS]
        self.assertIn('propose_note_draft', names)
        # 新建笔记只留一个出口，不与草稿卡工具重叠让模型选错
        self.assertNotIn('new_note', names)

    def test_propose_stashes_draft_for_event(self):
        user = {'id': 424242, 'role': 'user'}
        result, changed = ai_routes.run_ai_tool(
            'propose_note_draft',
            {'title': '雅可比换元要点', 'content': '# 雅可比换元要点\n正文。',
             'tags': ['高数'], 'folder': '数学'},
            user)
        self.assertFalse(changed)  # 只是出卡，未落库
        payload = ai_routes._pop_note_draft(user['id'])
        self.assertIsNotNone(payload)
        self.assertEqual(payload['title'], '雅可比换元要点')
        self.assertIn('正文', payload['content'])
        self.assertEqual(payload['tags'], ['高数'])
        self.assertEqual(payload['folder'], '数学')
        self.assertIn('不要', result)  # 回喂模型：别把正文再重复一遍

    def test_propose_empty_content_is_tool_error_not_crash(self):
        user = {'id': 424243, 'role': 'user'}
        result, changed = ai_routes.run_ai_tool(
            'propose_note_draft', {'title': 'x', 'content': '  '}, user)
        self.assertFalse(changed)
        self.assertIsNone(ai_routes._pop_note_draft(user['id']))
        self.assertIn('content', result)

    def test_destructive_tools_still_suspend(self):
        for name in ('delete_note', 'write_note', 'save_draft',
                     'move_notes_to_folder'):
            self.assertIn(name, ai_routes._DESTRUCTIVE_AI_TOOLS)

    def test_duplicate_tool_call_guard(self):
        seen = set()
        self.assertFalse(ai_routes._is_duplicate_tool_call(
            seen, 'search_note', {'keyword': '雅可比'}))
        self.assertTrue(ai_routes._is_duplicate_tool_call(
            seen, 'search_note', {'keyword': '雅可比'}))
        self.assertFalse(ai_routes._is_duplicate_tool_call(
            seen, 'search_note', {'keyword': '行列式'}))

    def test_system_principle(self):
        p = ai_routes.AGENT_PRINCIPLE
        self.assertIn('propose_note_draft', p)
        self.assertIn('直接回答', p)
        self.assertIn('拿不准', p)


if __name__ == '__main__':
    unittest.main()


def test_streaming_reasoning_items_passed_back():
    # thinking 模式：reasoning item 不回传，工具下一轮直接 400
    # （2026-12-29 真模型审核实测）。锁住回传代码。
    import inspect
    from routes import ai_routes
    src = inspect.getsource(ai_routes)
    assert 'reasoning_items.append(item)' in src
    assert 'input_items.extend(reasoning_items)' in src
