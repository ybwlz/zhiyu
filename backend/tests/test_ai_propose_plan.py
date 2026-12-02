# -*- coding: utf-8 -*-
"""AI 制定计划测试：propose_study_plan 工具 + POST /api/ai/propose-study-plan。
跑法（在 backend 目录下）：
    venv/bin/python -m pytest tests/test_ai_propose_plan.py -v
用本地 MariaDB（backend/.env 里的开发库 document，需先建库建表），
用完清理自己建的测试数据；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_routes  # noqa: E402


def _seed_all():
    """用户1：文件夹「英语」(2 篇)、「编程」(1 篇) + 未分类 4 篇（数学 2、智能小车 1、随笔 1）；
    用户2：1 篇英语六级笔记（归属隔离用）。"""
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '提议测试')",
                        ('ai-propose-test-' + suffix,))
            uid1 = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '提议测试2')",
                        ('ai-propose-test2-' + suffix,))
            uid2 = cur.lastrowid
            tok1 = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok1, uid1))
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, '英语', 0)",
                        (uid1,))
            fid_en = cur.lastrowid
            cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) VALUES (%s, NULL, '编程', 1)",
                        (uid1,))
            fid_code = cur.lastrowid
            notes = {}
            # (key, type, title, content, folder_id)
            seed_notes = [
                ('n1', '英语', '英语六级词汇', '# 词汇\n## 词根\n内容', fid_en),
                ('n2', '英语', '六级听力技巧', '# 听力\n内容', fid_en),
                ('n3', 'Python', 'Python 入门', '# 入门\n## 安装\n内容\n## 语法\n内容', fid_code),
                ('n4', '数学', '线性代数', '# 线性代数\n矩阵内容', None),
                ('n5', '数学', '三角函数', '# 三角函数\n正弦内容', None),
                ('n6', '智能小车', '智能小车路线图', '# 路线图\n智能小车内容', None),
                ('n7', '随笔', '我的周记', '今天看了机器人的视频，很有意思。', None),
            ]
            for key, typ, title, content, fid in seed_notes:
                cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, folder_id, visibility) "
                            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'private')",
                            (typ, title, 'ai-propose-' + key + '-' + suffix, secrets.token_hex(8),
                             content, uid1, fid))
                notes[key] = cur.lastrowid
            cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                        "VALUES ('英语', '英语六级真题', %s, %s, '# 真题\n内容', %s, 'private')",
                        ('ai-propose-m1-' + suffix, secrets.token_hex(8), uid2))
            notes['m1'] = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {'uid1': uid1, 'uid2': uid2, 'tok1': tok1,
            'fid_en': fid_en, 'fid_code': fid_code, 'notes': notes}


def _cleanup_all(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            nids = list(seed['notes'].values())
            ph = ','.join(['%s'] * len(nids))
            cur.execute(f"DELETE FROM docs WHERE id IN ({ph})", nids)
            cur.execute("DELETE FROM folders WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)", (seed['uid1'], seed['uid2']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)", (seed['uid1'], seed['uid2']))
        conn.commit()
    finally:
        conn.close()


class TestProposePlan(unittest.TestCase):
    """propose_study_plan 核心：按目标找相关笔记、算小节/每天量、只读不建计划。"""

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.user1 = {'id': cls.seed['uid1'], 'role': 'user'}
        cls.user2 = {'id': cls.seed['uid2'], 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def test_goal_english_matches_folder_and_titles(self):
        p = ai_routes._propose_study_plan(self.user1, '英语六级')
        self.assertTrue(p['found'])
        titles = [n['title'] for n in p['notes']]
        self.assertIn('英语六级词汇', titles)
        self.assertIn('六级听力技巧', titles)
        # 用户2 的同名笔记不能混进来
        self.assertNotIn('英语六级真题', titles)
        # 小节：词汇 2 节 + 听力 1 节 = 3 节；目标默认读完
        self.assertEqual(p['total_sections'], 3)
        self.assertEqual(p['total_notes'], 2)
        self.assertEqual(p['target_type'], 'read')
        self.assertEqual(p['target_value'], 3)
        self.assertEqual(p['title'], '英语六级')

    def test_goal_python_matches_type_and_title(self):
        p = ai_routes._propose_study_plan(self.user1, '学 Python')
        self.assertTrue(p['found'])
        self.assertEqual([n['title'] for n in p['notes']], ['Python 入门'])
        self.assertEqual(p['total_sections'], 3)

    def test_goal_408_folder_still_works_via_generic_path(self):
        # 通用路径下目标“408 考研”不靠任何写死逻辑：文件夹名/分类/标题命中即算
        p = ai_routes._propose_study_plan(self.user1, '408 考研')
        # 种子库里没有 408 相关笔记：如实返回没找到，不硬凑
        self.assertFalse(p['found'])
        self.assertEqual(p['notes'], [])
        self.assertIn('没有找到', p['message'])

    def test_deadline_from_goal_text_and_daily_quota(self):
        p = ai_routes._propose_study_plan(self.user1, '英语六级，2027-06-20 考试')
        self.assertEqual(p['deadline'], '2027-06-20')
        days = (date(2027, 6, 20) - date.today()).days
        self.assertEqual(p['days_left'], days)
        # 3 节 ÷ 天数向上取整
        self.assertEqual(p['daily_target'], (3 + days - 1) // days if days > 0 else 3)

    def test_explicit_deadline_hint_wins(self):
        p = ai_routes._propose_study_plan(self.user1, '英语六级', '2027-01-15')
        self.assertEqual(p['deadline'], '2027-01-15')

    def test_no_match_returns_empty_honestly(self):
        p = ai_routes._propose_study_plan(self.user1, '量子物理')
        self.assertFalse(p['found'])
        self.assertEqual(p['notes'], [])
        self.assertEqual(p['total_sections'], 0)
        self.assertEqual(p['target_value'], 0)
        self.assertIn('没有找到', p['message'])

    def test_content_only_match_goes_to_uncertain(self):
        # “机器人”只在周记正文里出现：不进方案，进“可能相关”
        p = ai_routes._propose_study_plan(self.user1, '机器人')
        self.assertFalse(p['found'])
        uncertain_titles = [n['title'] for n in p['uncertain']]
        self.assertIn('我的周记', uncertain_titles)
        self.assertNotIn('智能小车路线图', [n['title'] for n in p['notes']])

    def test_empty_goal(self):
        p = ai_routes._propose_study_plan(self.user1, '   ')
        self.assertFalse(p['found'])
        self.assertIn('目标', p['message'])

    def test_other_user_notes_never_leak(self):
        p = ai_routes._propose_study_plan(self.user2, '英语六级')
        titles = [n['title'] for n in p['notes']]
        self.assertEqual(titles, ['英语六级真题'])
        self.assertNotIn('英语六级词汇', titles)


class TestProposeTool(unittest.TestCase):
    """run_ai_tool('propose_study_plan')：只读、直接执行、不走确认挂起。"""

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        cls.user1 = {'id': cls.seed['uid1'], 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def test_tool_returns_readable_proposal(self):
        text, changed = ai_routes.run_ai_tool(
            'propose_study_plan', {'goal': '英语六级'}, self.user1)
        self.assertFalse(changed)
        self.assertIn('英语六级词汇', text)
        self.assertIn('3 节', text)

    def test_tool_no_match_is_honest(self):
        text, changed = ai_routes.run_ai_tool(
            'propose_study_plan', {'goal': '量子物理'}, self.user1)
        self.assertFalse(changed)
        self.assertIn('没有找到', text)

    def test_tool_empty_goal(self):
        text, changed = ai_routes.run_ai_tool('propose_study_plan', {'goal': ''}, self.user1)
        self.assertFalse(changed)
        self.assertIn('目标', text)

    def test_tool_not_in_destructive_list(self):
        # 只读工具：模型调它不挂起确认
        self.assertNotIn('propose_study_plan', ai_routes._DESTRUCTIVE_AI_TOOLS)


class TestSectionCount(unittest.TestCase):
    """小节计数与 Flutter 端 splitDocSections 同款。"""

    def test_cases(self):
        c = ai_routes._count_doc_sections
        self.assertEqual(c(''), 0)
        self.assertEqual(c('# 只有标题'), 1)
        self.assertEqual(c('# 标题\n正文'), 1)
        self.assertEqual(c('开头\n## A\n内容\n## B\n内容'), 3)
        self.assertEqual(c('```\n# 不是标题\n```\n## 真标题\n内容'), 2)
        self.assertEqual(c('#### 四级标题不算\n正文'), 1)
        self.assertEqual(c('   \n\n'), 0)


class TestDeadlineParse(unittest.TestCase):
    """目标文本里抠截止日期。"""

    def test_cases(self):
        p = ai_routes._parse_goal_deadline
        self.assertEqual(p('408 考研，2026-12-20 考试'), '2026-12-20')
        self.assertEqual(p('2027/6/20 考'), '2027-06-20')
        self.assertEqual(p('2027年6月20日'), '2027-06-20')
        self.assertEqual(p('12月20日考试', now=date(2026, 12, 3)), '2026-12-20')
        # 当年已过的日期算明年
        self.assertEqual(p('1月5日', now=date(2026, 12, 3)), '2027-01-05')
        self.assertIsNone(p('英语六级'))
        self.assertIsNone(p('2026-13-40'))


class TestProposeEndpoint(unittest.TestCase):
    """POST /api/ai/propose-study-plan：走真实 token + 真实库。"""

    @classmethod
    def setUpClass(cls):
        cls.seed = _seed_all()
        app = Flask(__name__)
        app.register_blueprint(ai_routes.bp)
        cls.client = app.test_client()

    @classmethod
    def tearDownClass(cls):
        _cleanup_all(cls.seed)

    def test_endpoint_returns_proposal(self):
        r = self.client.post('/api/ai/propose-study-plan',
                             json={'goal': '英语六级'},
                             headers={'Authorization': 'Bearer ' + self.seed['tok1']})
        self.assertEqual(r.status_code, 200)
        data = r.get_json()
        self.assertIn('proposal', data)
        p = data['proposal']
        self.assertTrue(p['found'])
        self.assertEqual(p['total_sections'], 3)
        self.assertEqual([n['title'] for n in p['notes']],
                         ['英语六级词汇', '六级听力技巧'])

    def test_endpoint_requires_goal(self):
        r = self.client.post('/api/ai/propose-study-plan',
                             json={'goal': '  '},
                             headers={'Authorization': 'Bearer ' + self.seed['tok1']})
        self.assertEqual(r.status_code, 400)

    def test_endpoint_requires_login(self):
        r = self.client.post('/api/ai/propose-study-plan', json={'goal': '英语六级'})
        self.assertEqual(r.status_code, 401)


if __name__ == '__main__':
    unittest.main()
