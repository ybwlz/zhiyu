# -*- coding: utf-8 -*-
"""AI 学习计划吃掌握度（规划对账-20261212 00 簇半成品）。

真实路径：用户做过题（低掌握度 + 最近答错 + 到期闪卡）→ 提方案时
薄弱处必须进方案（弱笔记排前面先重读、复习安排明说重做错题/复习
闪卡）；没做题记录时明说按新学安排、不编造薄弱项；确认建计划时
复习安排随计划落库（plans.review_note），计划列表能看回来。
用本地 MariaDB 开发库，用完清理；不要在生产库上跑。
"""
import os
import secrets
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask  # noqa: E402
from db import get_conn  # noqa: E402
from routes import ai_routes, plans_routes  # noqa: E402


def _seed():
    suffix = secrets.token_hex(4)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '掌握度计划')",
                        ('ai-plan-mastery-' + suffix,))
            uid = cur.lastrowid
            cur.execute("INSERT INTO users (username, password_hash, nickname) VALUES (%s, 'x', '没做过题')",
                        ('ai-plan-nodata-' + suffix,))
            uid2 = cur.lastrowid
            tok = secrets.token_hex(24)
            cur.execute("INSERT INTO tokens (token, user_id, expires_at) VALUES (%s, %s, NOW() + INTERVAL 7 DAY)",
                        (tok, uid))
            notes = {}
            for key, typ, title, content in [
                ('vocab', '英语', '英语六级词汇', '# 词汇\n## 词根\n内容'),
                ('listen', '英语', '六级听力技巧', '# 听力\n内容'),
                ('math', '数学', '线性代数', '# 线性代数\n矩阵内容'),
            ]:
                cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                            "VALUES (%s, %s, %s, %s, %s, %s, 'private')",
                            (typ, title, 'apm-' + key + '-' + suffix,
                             secrets.token_hex(8), content, uid))
                notes[key] = cur.lastrowid
            # uid2 也有一篇英语笔记（无掌握度数据口径用）
            cur.execute("INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility) "
                        "VALUES ('英语', '英语六级词汇', %s, %s, '# 词汇\n内容', %s, 'private')",
                        ('apm-nodata-' + suffix, secrets.token_hex(8), uid2))
            notes['nodata'] = cur.lastrowid

            def question(stem, source_id):
                cur.execute("INSERT INTO questions (owner_id, stem, qtype, options, answer, "
                            "explanation, difficulty, source_type, source_id) "
                            "VALUES (%s, %s, 'single', '[\"A\",\"B\"]', '\"A\"', '解析', 3, 'note', %s)",
                            (uid, stem, source_id))
                return cur.lastrowid

            q_weak = question('abandon 是什么意思？', notes['vocab'])
            q_ok = question('ability 是什么意思？', notes['vocab'])
            q_math = question('矩阵的秩怎么求？', notes['math'])
            # 薄弱题：掌握度 0.2、最近答错、已到期
            cur.execute("INSERT INTO question_mastery (user_id, question_id, mastery, due_at, updated_at) "
                        "VALUES (%s, %s, 0.2, NOW() - INTERVAL 1 HOUR, NOW())", (uid, q_weak))
            cur.execute("INSERT INTO question_attempts (user_id, question_id, given_answer, correct, created_at) "
                        "VALUES (%s, %s, '\"B\"', 0, NOW())", (uid, q_weak))
            # 已掌握题：不该算薄弱
            cur.execute("INSERT INTO question_mastery (user_id, question_id, mastery, due_at, updated_at) "
                        "VALUES (%s, %s, 1.0, NOW() + INTERVAL 30 DAY, NOW())", (uid, q_ok))
            cur.execute("INSERT INTO question_attempts (user_id, question_id, given_answer, correct, created_at) "
                        "VALUES (%s, %s, '\"A\"', 1, NOW())", (uid, q_ok))
            # 无关目标的薄弱题（数学）：给英语目标提方案时不该混进来
            cur.execute("INSERT INTO question_mastery (user_id, question_id, mastery, due_at, updated_at) "
                        "VALUES (%s, %s, 0.1, NOW() - INTERVAL 1 HOUR, NOW())", (uid, q_math))
            cur.execute("INSERT INTO question_attempts (user_id, question_id, given_answer, correct, created_at) "
                        "VALUES (%s, %s, '\"B\"', 0, NOW())", (uid, q_math))
            # 到期闪卡挂在词汇笔记上
            cur.execute("INSERT INTO flashcards (user_id, front, back, source, source_note_id, "
                        "next_review_at, interval_days, ease, reps, lapses) "
                        "VALUES (%s, 'abandon', '放弃', 'ai', %s, NOW() - INTERVAL 1 HOUR, 1, 2.5, 2, 1)",
                        (uid, notes['vocab']))
        conn.commit()
    finally:
        conn.close()
    return {'uid': uid, 'uid2': uid2, 'tok': tok, 'notes': notes,
            'q_weak': q_weak, 'q_ok': q_ok, 'q_math': q_math}


def _cleanup(seed):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM flashcards WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM question_attempts WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM question_mastery WHERE user_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM questions WHERE owner_id=%s", (seed['uid'],))
            cur.execute("DELETE FROM plans WHERE user_id IN (%s, %s)", (seed['uid'], seed['uid2']))
            nids = list(seed['notes'].values())
            ph = ','.join(['%s'] * len(nids))
            cur.execute(f"DELETE FROM plan_docs WHERE doc_id IN ({ph})", nids)
            cur.execute(f"DELETE FROM docs WHERE id IN ({ph})", nids)
            cur.execute("DELETE FROM tokens WHERE user_id IN (%s, %s)", (seed['uid'], seed['uid2']))
            cur.execute("DELETE FROM users WHERE id IN (%s, %s)", (seed['uid'], seed['uid2']))
        conn.commit()
    finally:
        conn.close()


class TestAiPlanMastery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = _seed()
        cls.user = {'id': cls.seed['uid'], 'role': 'user'}
        cls.user2 = {'id': cls.seed['uid2'], 'role': 'user'}

    @classmethod
    def tearDownClass(cls):
        _cleanup(cls.seed)

    def test_weak_mastery_enters_proposal(self):
        p = ai_routes._propose_study_plan(self.user, '英语六级')
        self.assertTrue(p['found'])
        m = p['mastery']
        self.assertTrue(m['has_data'])
        # 只算与目标相关的薄弱题：词汇那道算、已掌握的不算、数学的不混
        self.assertEqual(m['weak_count'], 1)
        self.assertEqual(m['wrong_count'], 1)
        self.assertEqual(m['due_count'], 1)
        self.assertEqual(m['flashcard_due'], 1)
        self.assertEqual([q['id'] for q in m['weak_questions']], [self.seed['q_weak']])
        # 弱笔记排在最前面先重读，笔记行带薄弱计数
        self.assertEqual(p['notes'][0]['id'], self.seed['notes']['vocab'])
        self.assertEqual(p['notes'][0]['weak_count'], 1)
        self.assertEqual(m['weak_notes'][0]['id'], self.seed['notes']['vocab'])
        # 复习安排明说：重读弱笔记、重做错题、复习到期闪卡
        joined = '；'.join(m['review_tasks'])
        self.assertIn('重读', joined)
        self.assertIn('英语六级词汇', joined)
        self.assertIn('重做', joined)
        self.assertIn('闪卡', joined)
        self.assertIn('重读', m['review_note'])

    def test_no_mastery_data_says_new_learning(self):
        p = ai_routes._propose_study_plan(self.user2, '英语六级')
        self.assertTrue(p['found'])
        m = p['mastery']
        self.assertFalse(m['has_data'])
        self.assertEqual(m['weak_count'], 0)
        self.assertEqual(m['weak_questions'], [])
        self.assertIn('还没有做题记录', m['message'])
        self.assertIn('新学', m['message'])

    def test_review_note_persists_with_plan(self):
        app = Flask(__name__)
        app.register_blueprint(plans_routes.bp)
        client = app.test_client()
        headers = {'Authorization': 'Bearer ' + self.seed['tok']}
        p = ai_routes._propose_study_plan(self.user, '英语六级')
        resp = client.post('/api/plans', json={
            'title': '英语六级', 'target_type': 'read', 'target_value': 3,
            'doc_ids': [n['id'] for n in p['notes']],
            'review_note': p['mastery']['review_note'],
        }, headers=headers)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True))
        plan = resp.get_json()['plan']
        self.assertIn('重读', plan['review_note'])
        self.assertIn('英语六级词汇', plan['review_note'])
        resp = client.get('/api/plans', headers=headers)
        self.assertEqual(resp.status_code, 200)
        plans = resp.get_json()['plans']
        mine = [x for x in plans if x['id'] == plan['id']]
        self.assertEqual(len(mine), 1)
        self.assertEqual(mine[0]['review_note'], plan['review_note'])


if __name__ == '__main__':
    unittest.main()
