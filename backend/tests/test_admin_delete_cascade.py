# -*- coding: utf-8 -*-
"""管理员删用户级联完整性核真（管理员第十刀遗留）。

口径：网页后台确认文案「其全部笔记/评论/数据将被清除，不可恢复」——
管理员删除是硬删，必须逐表清净，不留孤儿在广场/搜索/他人页泄露或报错；
他人数据不误伤（他人笔记计数同步扣减、群聊转给剩余成员、已上架自定义
宠物/每日一题匿名化保留、兑换码已用标记不复活、admin_logs 审计保留）。
自助注销是软注销（内容保留、作者「已注销用户」），不在本文件改口径，
只核删后令牌失效 + 同邮箱可重新注册（硬删后邮箱释放）。

跑法（backend 目录）：DB_HOST=127.0.0.1 venv/bin/python -m pytest tests/test_admin_delete_cascade.py -v
本地测试库，造的测试用户/数据 tearDown 清净，不碰生产。
"""
import hashlib
import os
import secrets
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from auth import EMAIL_CODES  # noqa: E402
from db import get_conn, init_db  # noqa: E402
from app import app  # noqa: E402
from resource_sync import sync_doc  # noqa: E402

SUF = secrets.token_hex(4)


def _ins(cur, table, **cols):
    keys = list(cols)
    cur.execute("INSERT INTO `%s` (%s) VALUES (%s)" % (
        table, ','.join('`%s`' % k for k in keys),
        ','.join(['%s'] * len(keys))), [cols[k] for k in keys])
    return cur.lastrowid


def _mk_user(cur, tag, role='user'):
    username = 'delc-%s-%s' % (tag, SUF)
    uid = _ins(cur, 'users', username=username, password_hash='x',
               nickname='删测%s%s' % (tag, SUF), role=role,
               email=username + '@example.com', email_verified=1,
               public_id=secrets.token_hex(8), points=500)
    tok = secrets.token_hex(24)
    cur.execute("INSERT INTO tokens (token, user_id, expires_at) "
                "VALUES (%s,%s,NOW()+INTERVAL 7 DAY)", (tok, uid))
    return uid, tok, username


def _mk_doc(cur, uid, title, **kw):
    cols = dict(type='note', title=title, slug='delc-' + secrets.token_hex(6),
                public_id=secrets.token_hex(8), content='# 正文',
                user_id=uid, visibility='public')
    cols.update(kw)
    did = _ins(cur, 'docs', **cols)
    assert sync_doc(cur, did), '双写失败 doc=%s' % did
    return did


class AdminDeleteCascadeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_db()
        cls.client = app.test_client()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cls.admin, cls.admin_tok, _ = _mk_user(cur, 'adm', 'admin')
                cls.v, cls.v_tok, cls.v_name = _mk_user(cur, 'vic')
                cls.o, cls.o_tok, _ = _mk_user(cur, 'oth')
                v, o = cls.v, cls.o
                # 笔记：V 公开笔记（带附件）+ O 笔记（计数含 V 的互动）+ O 克隆 V 的
                cls.v_doc = _mk_doc(cur, v, 'V的笔记' + SUF,
                                    attachment='/uploads/files/delc-%s.pdf' % SUF)
                cls.o_doc = _mk_doc(cur, o, 'O的笔记' + SUF, likes_count=1,
                                    favorites_count=1, comments_count=3)
                cls.clone_doc = _mk_doc(cur, o, 'O克隆' + SUF,
                                        origin_id=cls.v_doc,
                                        origin_author='删测vic' + SUF)
                # 写重定向形态：只在 resources 的 V 笔记
                cls.v_res = _ins(cur, 'resources', user_id=v, kind='note',
                                 title='V仅resources' + SUF, type='note',
                                 slug='delc-res-' + SUF, content='x',
                                 visibility='public')
                vd, od = cls.v_doc, cls.o_doc
                # V 笔记的关联（O 的互动也挂在上面，删 V 时应随笔记清）
                _ins(cur, 'doc_versions', doc_id=vd, title='t', content='c')
                _ins(cur, 'doc_drafts', doc_id=vd, content='c')
                _ins(cur, 'handwriting_pages', doc_id=vd, page_no=1, strokes='[]')
                _ins(cur, 'paper_ocr', doc_id=vd, page=1, text='t', words='[]')
                _ins(cur, 'note_likes', user_id=o, doc_id=vd)
                _ins(cur, 'note_favorites', user_id=o, doc_id=vd)
                _ins(cur, 'note_comments', doc_id=vd, user_id=o, content='O评V')
                _ins(cur, 'note_annotations', doc_id=vd, user_id=o, strokes='[]')
                _ins(cur, 'reading_progress', user_id=o, doc_id=vd, pct=50)
                _ins(cur, 'doc_subscriptions', user_id=o, doc_id=vd)
                _ins(cur, 'ai_artifacts', resource_id=vd, kind='summary',
                     source_version=1, payload='{}')
                _ins(cur, 'ink_strokes', resource_id=vd, kind='block',
                     owner_user_id=v, strokes=b'[]')
                _ins(cur, 'ink_ocr', ink_id=int(SUF,16), resource_id=vd,
                     owner_user_id=v, text='t')
                # V 对 O 笔记的互动（删后 O 计数要扣、评论子树要清）
                _ins(cur, 'note_likes', user_id=v, doc_id=od)
                _ins(cur, 'note_favorites', user_id=v, doc_id=od)
                _ins(cur, 'note_shares', user_id=v, doc_id=od)
                cls.v_comment = _ins(cur, 'note_comments', doc_id=od,
                                     user_id=v, content='V评O')
                _ins(cur, 'note_comments', doc_id=od, user_id=o,
                     content='O回复V', parent_id=cls.v_comment)
                _ins(cur, 'note_comments', doc_id=od, user_id=o, content='O自评')
                _ins(cur, 'comment_likes', user_id=v, comment_id=cls.v_comment)
                _ins(cur, 'comment_likes', user_id=o, comment_id=cls.v_comment)
                _ins(cur, 'note_ratings', doc_id=od, user_id=v, professional=5)
                _ins(cur, 'note_rating_tags', doc_id=od, user_id=v, tag='干货')
                _ins(cur, 'note_annotations', doc_id=od, user_id=v, strokes='[]',
                     img_path='/uploads/images/delc-ann-%s.png' % SUF)
                _ins(cur, 'note_inks', note_id=od, user_id=v, block_id='b1',
                     strokes='[]')
                _ins(cur, 'note_summaries', doc_id=od, user_id=v, summary='s')
                _ins(cur, 'sentence_favorites', user_id=v, doc_id=od,
                     sentence='句', sentence_hash=hashlib.sha256(('x'+SUF).encode()).hexdigest())
                _ins(cur, 'reading_list', user_id=v, doc_id=od)
                _ins(cur, 'reading_progress', user_id=v, doc_id=od, pct=10)
                _ins(cur, 'read_logs', user_id=v, doc_id=od, seconds=60)
                _ins(cur, 'review_schedule', user_id=v, doc_id=od,
                     next_review_at='2030-01-01 00:00:00')
                _ins(cur, 'doc_subscriptions', user_id=v, doc_id=od)
                _ins(cur, 'doc_references', from_doc_id=vd, to_doc_id=od,
                     from_user_id=v)
                # 文件夹/合集/标签/草稿
                cls.v_folder = _ins(cur, 'folders', user_id=v, name='V夹')
                cls.v_series = _ins(cur, 'note_series', user_id=v, title='V合集')
                _ins(cur, 'note_series_items', series_id=cls.v_series, doc_id=vd)
                _ins(cur, 'series_follows', user_id=o, series_id=cls.v_series)
                cls.o_series = _ins(cur, 'note_series', user_id=o, title='O合集')
                _ins(cur, 'note_series_items', series_id=cls.o_series, doc_id=vd)
                _ins(cur, 'note_series_items', series_id=cls.o_series, doc_id=od)
                _ins(cur, 'series_follows', user_id=v, series_id=cls.o_series)
                cls.v_tag = _ins(cur, 'tags', user_id=v, name='V签' + SUF[:4])
                _ins(cur, 'note_tags', note_id=vd, tag_id=cls.v_tag)
                _ins(cur, 'note_drafts', user_id=v, title='草稿', content='c')
                # 社交/消息/群聊
                _ins(cur, 'follows', follower_id=v, followee_id=o)
                _ins(cur, 'follows', follower_id=o, followee_id=v)
                _ins(cur, 'friendships', user_id=v, friend_id=o, status='accepted')
                _ins(cur, 'friendships', user_id=o, friend_id=v, status='accepted')
                cls.msg1 = _ins(cur, 'messages', sender_id=v, receiver_id=o,
                                content='V私信')
                _ins(cur, 'messages', sender_id=o, receiver_id=v, content='O私信')
                _ins(cur, 'message_reads', message_id=cls.msg1, user_id=o)
                cls.group = _ins(cur, 'chat_groups', name='V的群', owner_id=v)
                _ins(cur, 'chat_group_members', group_id=cls.group, user_id=v)
                _ins(cur, 'chat_group_members', group_id=cls.group, user_id=o)
                _ins(cur, 'group_messages', group_id=cls.group, sender_id=v,
                     content='V群消息')
                _ins(cur, 'group_messages', group_id=cls.group, sender_id=o,
                     content='O群消息')
                # 通知双向
                _ins(cur, 'notifications', user_id=v, actor_id=o, type='like',
                     doc_id=vd)
                _ins(cur, 'notifications', user_id=o, actor_id=v, type='like',
                     doc_id=od)
                _ins(cur, 'user_notification_prefs', user_id=v, prefs='{}')
                # 学习：计划/专注/闪卡/题库/错题
                cls.v_plan = _ins(cur, 'plans', user_id=v, title='V计划')
                _ins(cur, 'plan_docs', plan_id=cls.v_plan, doc_id=od)
                _ins(cur, 'focus_categories', user_id=v, name='V类')
                _ins(cur, 'focus_sessions', user_id=v, duration_min=25)
                _ins(cur, 'flashcards', user_id=v, front='f', back='b',
                     source_note_id=od)
                cls.v_q = _ins(cur, 'questions', owner_id=v, stem='V题',
                               qtype='single')
                cls.o_q = _ins(cur, 'questions', owner_id=o, stem='O题',
                               qtype='single')
                _ins(cur, 'question_attempts', user_id=v, question_id=cls.o_q)
                _ins(cur, 'question_attempts', user_id=o, question_id=cls.v_q)
                _ins(cur, 'question_mastery', user_id=v, question_id=cls.o_q)
                _ins(cur, 'question_mastery', user_id=o, question_id=cls.v_q)
                _ins(cur, 'exam_sessions', user_id=v, total_count=5)
                # 每日一题：V 出的题（保留匿名）+ V 的回答/回复/点赞
                cls.daily_q = _ins(cur, 'daily_questions',
                                   qdate='2099-%02d-%02d' % (int(SUF[:2],16)%12+1, int(SUF[2:],16)%28+1), title='V出题',
                                   created_by=v)
                cls.v_answer = _ins(cur, 'question_answers',
                                    question_id=cls.daily_q, user_id=v,
                                    content='V答', likes_count=1)
                _ins(cur, 'question_answer_likes', answer_id=cls.v_answer,
                     user_id=o)
                _ins(cur, 'question_answer_likes', answer_id=cls.v_answer,
                     user_id=v)
                _ins(cur, 'question_replies', answer_id=cls.v_answer,
                     user_id=o, content='O回复V答')
                # 宠物/商城/币/成就
                _ins(cur, 'pet_state', user_id=v)
                _ins(cur, 'pet_feed_log', user_id=v, source='feed',
                     ref_key='delc-' + SUF)
                cls.pet_listed = 'delc-pet-' + SUF
                _ins(cur, 'custom_pets', pet_id=cls.pet_listed, author_id=v,
                     author_display='删测vic' + SUF, manifest='{}',
                     status='listed')
                cls.pet_draft = 'delc-petd-' + SUF
                _ins(cur, 'custom_pets', pet_id=cls.pet_draft, author_id=v,
                     manifest='{}', status='draft')
                _ins(cur, 'point_logs', user_id=v, delta=100, reason='test')
                _ins(cur, 'mall_orders', user_id=v, goods_id=1, cost=10)
                _ins(cur, 'user_items', user_id=v, goods_id=1, sku='delc-sku')
                _ins(cur, 'user_achievements', user_id=v,
                     achievement_key='delc', tier=1)
                _ins(cur, 'achievement_rewards', user_id=v,
                     achievement_key='delc', tier=1, coins=10)
                # AI / MCP / 令牌
                cls.ai_sess = _ins(cur, 'ai_sessions', user_id=v, title='s')
                _ins(cur, 'ai_session_messages', session_id=cls.ai_sess,
                     role='user', content='hi')
                _ins(cur, 'ai_chat_logs', user_id=v, question='q', answer='a')
                _ins(cur, 'ai_memory_items', user_id=v, content='记')
                _ins(cur, 'user_ai_memory', user_id=v, memory='m')
                _ins(cur, 'user_ai_settings', user_id=v)
                _ins(cur, 'ai_tasks', user_id=v, kind='summary')
                _ins(cur, 'ai_tool_confirmations', tool_call_id='delc-' + SUF,
                     user_id=v, tool='t', args_json='{}')
                _ins(cur, 'mcp_tokens', user_id=v,
                     token_hash=hashlib.sha256(('m' + SUF).encode()).hexdigest(),
                     token_prefix='delc')
                _ins(cur, 'mcp_audit_logs', user_id=v, tool_name='t')
                _ins(cur, 'mcp_confirmations', user_id=v, action='a',
                     payload='{}')
                _ins(cur, 'mcp_pairings', user_code='DELC' + SUF[:4].upper(),
                     device_secret_hash=hashlib.sha256(('p'+SUF).encode()).hexdigest(),
                     expires_at='2030-01-01 00:00:00', user_id=v)
                _ins(cur, 'revoked_tokens',
                     token_hash=hashlib.sha256(('r' + SUF).encode()).hexdigest(),
                     user_id=v, reason='x', expires_at='2030-01-01 00:00:00')
                # 个人资料/杂项
                _ins(cur, 'user_avatars', user_id=v, kind='upload',
                     value='/uploads/avatars/delc-%s.png' % SUF)
                _ins(cur, 'user_covers', user_id=v, cover='/uploads/c.png')
                _ins(cur, 'memo_items', user_id=v, content='备忘')
                _ins(cur, 'user_feedback', user_id=v, content='反馈')
                _ins(cur, 'user_quota', user_id=v, used_bytes=100)
                # 文件：V 名下、ref=2（V 附件 + O 也引用同一路径）
                _ins(cur, 'files',
                     sha256=hashlib.sha256(('f' + SUF).encode()).hexdigest(),
                     size_bytes=100, owner_user_id=v, ref_count=2,
                     storage_path='files/delc-%s.pdf' % SUF)
                # 兑换码：V 用过的不能复活、V 建的匿名
                cls.code_used = _ins(cur, 'redeem_codes', code='DELCU' + SUF,
                                     amount=10, created_by=cls.admin,
                                     used_by=v, used_at=datetime.now())
                cls.code_made = _ins(cur, 'redeem_codes', code='DELCM' + SUF,
                                     amount=10, created_by=v)
            conn.commit()
        finally:
            conn.close()

    @classmethod
    def tearDownClass(cls):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                for uid in (cls.admin, cls.o, cls.v):
                    cur.execute("DELETE FROM tokens WHERE user_id=%s", (uid,))
                    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
                cur.execute("DELETE FROM admin_logs WHERE admin_id=%s",
                            (cls.admin,))
                cur.execute("DELETE FROM redeem_codes WHERE code LIKE %s",
                            ('DELC%' + SUF,))
                cur.execute("DELETE FROM custom_pets WHERE pet_id LIKE %s",
                            ('delc-pet%' + SUF,))
                cur.execute("DELETE FROM daily_questions WHERE id=%s",
                            (cls.daily_q,))
                cur.execute("DELETE FROM chat_groups WHERE id=%s", (cls.group,))
                cur.execute("DELETE FROM files WHERE storage_path=%s",
                            ('files/delc-%s.pdf' % SUF,))
                for did in (cls.o_doc, cls.clone_doc, cls.v_doc):
                    cur.execute("DELETE FROM note_comments WHERE doc_id=%s", (did,))
                    cur.execute("DELETE FROM note_series_items WHERE doc_id=%s",
                                (did,))
                    cur.execute("DELETE FROM resources WHERE id=%s", (did,))
                    cur.execute("DELETE FROM docs WHERE id=%s", (did,))
                cur.execute("DELETE FROM note_series WHERE id IN (%s,%s)",
                            (cls.v_series, cls.o_series))
                cur.execute("DELETE FROM questions WHERE id IN (%s,%s)",
                            (cls.v_q, cls.o_q))
                # 重新注册产生的新账号
                cur.execute("DELETE FROM users WHERE email=%s",
                            (cls.v_name + '@example.com',))
            conn.commit()
        finally:
            conn.close()

    def _count(self, sql, args):
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                return cur.fetchone()['c']
        finally:
            conn.close()

    def test_admin_delete_cascade(self):
        v, o = self.v, self.o
        r = self.client.delete('/api/admin/users/%d' % v,
                               headers={'Authorization': 'Bearer ' + self.admin_tok})
        self.assertEqual(r.status_code, 200, r.get_json())
        # 账号与令牌
        self.assertEqual(self._count("SELECT COUNT(*) c FROM users WHERE id=%s", (v,)), 0)
        r = self.client.get('/api/auth/me',
                            headers={'Authorization': 'Bearer ' + self.v_tok})
        self.assertEqual(r.status_code, 401)
        # 逐表：不许再有指向 V 的行
        checks = [
            ('tokens', 'user_id'), ('revoked_tokens', 'user_id'),
            ('notifications', 'user_id'), ('notifications', 'actor_id'),
            ('point_logs', 'user_id'), ('reading_list', 'user_id'),
            ('follows', 'follower_id'), ('follows', 'followee_id'),
            ('friendships', 'user_id'), ('friendships', 'friend_id'),
            ('messages', 'sender_id'), ('messages', 'receiver_id'),
            ('group_messages', 'sender_id'), ('chat_group_members', 'user_id'),
            ('docs', 'user_id'), ('resources', 'user_id'),
            ('folders', 'user_id'), ('note_series', 'user_id'),
            ('tags', 'user_id'), ('note_drafts', 'user_id'),
            ('note_likes', 'user_id'), ('note_favorites', 'user_id'),
            ('note_shares', 'user_id'), ('note_comments', 'user_id'),
            ('comment_likes', 'user_id'), ('note_ratings', 'user_id'),
            ('note_rating_tags', 'user_id'), ('note_annotations', 'user_id'),
            ('note_inks', 'user_id'), ('note_summaries', 'user_id'),
            ('sentence_favorites', 'user_id'), ('reading_progress', 'user_id'),
            ('read_logs', 'user_id'), ('review_schedule', 'user_id'),
            ('doc_subscriptions', 'user_id'), ('doc_references', 'from_user_id'),
            ('series_follows', 'user_id'), ('plans', 'user_id'),
            ('focus_categories', 'user_id'), ('focus_sessions', 'user_id'),
            ('flashcards', 'user_id'), ('questions', 'owner_id'),
            ('question_attempts', 'user_id'), ('question_mastery', 'user_id'),
            ('exam_sessions', 'user_id'), ('question_answers', 'user_id'),
            ('question_answer_likes', 'user_id'),
            ('question_replies', 'user_id'),
            ('pet_state', 'user_id'), ('pet_feed_log', 'user_id'),
            ('mall_orders', 'user_id'), ('user_items', 'user_id'),
            ('user_achievements', 'user_id'), ('achievement_rewards', 'user_id'),
            ('ai_sessions', 'user_id'), ('ai_chat_logs', 'user_id'),
            ('ai_memory_items', 'user_id'), ('user_ai_memory', 'user_id'),
            ('user_ai_settings', 'user_id'), ('ai_tasks', 'user_id'),
            ('ai_tool_confirmations', 'user_id'), ('mcp_tokens', 'user_id'),
            ('mcp_audit_logs', 'user_id'), ('mcp_confirmations', 'user_id'),
            ('mcp_pairings', 'user_id'), ('user_avatars', 'user_id'),
            ('user_covers', 'user_id'), ('memo_items', 'user_id'),
            ('user_feedback', 'user_id'), ('user_quota', 'user_id'),
            ('user_notification_prefs', 'user_id'),
            ('ink_strokes', 'owner_user_id'), ('ink_ocr', 'owner_user_id'),
            ('files', 'owner_user_id'),
        ]
        for table, col in checks:
            self.assertEqual(
                self._count("SELECT COUNT(*) c FROM `%s` WHERE `%s`=%%s"
                            % (table, col), (v,)), 0,
                '%s.%s 残留' % (table, col))
        # V 笔记的关联行（他人挂的也随笔记清）
        for table in ('doc_versions', 'doc_drafts', 'handwriting_pages',
                      'paper_ocr', 'note_likes', 'note_favorites',
                      'note_comments', 'note_annotations', 'reading_progress',
                      'doc_subscriptions', 'note_series_items', 'note_tags'):
            self.assertEqual(
                self._count("SELECT COUNT(*) c FROM `%s` WHERE %s=%%s" % (
                    table, 'note_id' if table == 'note_tags' else 'doc_id'),
                    (self.v_doc,)), 0, '%s 挂 V 笔记残留' % table)
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM ai_artifacts WHERE resource_id=%s",
            (self.v_doc,)), 0)
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM ai_session_messages WHERE session_id=%s",
            (self.ai_sess,)), 0)
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM plan_docs WHERE plan_id=%s",
            (self.v_plan,)), 0)
        self.assertEqual(self._count(
            "SELECT COUNT(*) c FROM message_reads WHERE message_id=%s",
            (self.msg1,)), 0)
        # 他人数据不误伤 + 计数扣减
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT likes_count, favorites_count, comments_count "
                            "FROM docs WHERE id=%s", (self.o_doc,))
                row = cur.fetchone()
                self.assertEqual((row['likes_count'], row['favorites_count'],
                                  row['comments_count']), (0, 0, 1), row)
                cur.execute("SELECT COUNT(*) c FROM note_comments WHERE doc_id=%s",
                            (self.o_doc,))
                self.assertEqual(cur.fetchone()['c'], 1)  # 只剩 O 自评
                cur.execute("SELECT origin_author FROM docs WHERE id=%s",
                            (self.clone_doc,))
                self.assertEqual(cur.fetchone()['origin_author'], '已注销用户')
                cur.execute("SELECT owner_id FROM chat_groups WHERE id=%s",
                            (self.group,))
                self.assertEqual(cur.fetchone()['owner_id'], o)
                cur.execute("SELECT COUNT(*) c FROM group_messages "
                            "WHERE group_id=%s", (self.group,))
                self.assertEqual(cur.fetchone()['c'], 1)
                cur.execute("SELECT author_id, author_display FROM custom_pets "
                            "WHERE pet_id=%s", (self.pet_listed,))
                row = cur.fetchone()
                self.assertEqual((row['author_id'], row['author_display']),
                                 (0, '已注销用户'))
                cur.execute("SELECT COUNT(*) c FROM custom_pets WHERE pet_id=%s",
                            (self.pet_draft,))
                self.assertEqual(cur.fetchone()['c'], 0)
                cur.execute("SELECT created_by FROM daily_questions WHERE id=%s",
                            (self.daily_q,))
                self.assertIn(cur.fetchone()['created_by'], (None, 0))
                cur.execute("SELECT used_by FROM redeem_codes WHERE id=%s",
                            (self.code_used,))
                self.assertIsNotNone(cur.fetchone()['used_by'],
                                     '已用兑换码不能复活')
                cur.execute("SELECT created_by FROM redeem_codes WHERE id=%s",
                            (self.code_made,))
                self.assertEqual(cur.fetchone()['created_by'], 0)
                cur.execute("SELECT ref_count, owner_user_id FROM files "
                            "WHERE storage_path=%s",
                            ('files/delc-%s.pdf' % SUF,))
                row = cur.fetchone()
                self.assertEqual(row['ref_count'], 1, row)  # V 附件引用已释放
                self.assertEqual(row['owner_user_id'], 0, row)
                cur.execute("SELECT COUNT(*) c FROM admin_logs "
                            "WHERE admin_id=%s AND action='delete_user' "
                            "AND target_id=%s", (self.admin, v))
                self.assertEqual(cur.fetchone()['c'], 1)
        finally:
            conn.close()
        # 同邮箱可重新注册（硬删释放邮箱）
        email = self.v_name + '@example.com'
        EMAIL_CODES[email] = {'code': '123456',
                              'expires': datetime.now() + timedelta(minutes=5),
                              'tries': 0}
        try:
            r = self.client.post('/api/auth/code-login',
                                 json={'email': email, 'code': '123456',
                                       'agree': True})
            self.assertEqual(r.status_code, 200, r.get_json())
        finally:
            EMAIL_CODES.pop(email, None)


if __name__ == '__main__':
    unittest.main()
