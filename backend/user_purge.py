# -*- coding: utf-8 -*-
"""管理员删用户硬删级联（2026-12-27 核真补齐）。

口径与网页后台确认文案一致：「其全部笔记/评论/数据将被清除，不可恢复」。
旧实现只删 7 张表且 `WHERE user_id=%s OR actor_id=%s` 对没有 actor_id
列的表整条报错被吞，连 tokens 都没删掉；笔记只删本体，评论/点赞/合集/
题库/宠物/商城/AI/MCP 等几十张表全留孤儿，会在广场/搜索/他人页泄露
或报错。本模块逐表清净，调用方同事务提交。

处置分类：
- 删净：本人全部个人数据（笔记含他人挂在上面的互动、评论子树、合集、
  文件夹、标签、草稿、计划/专注/闪卡/题库/错题、宠物/商城/币/成就、
  AI 会话记忆、MCP 令牌、通知、私信、关注好友、反馈、配额等）。
- 他人数据不误伤：他人笔记的点赞/收藏/评论计数同步扣减；本人建的
  群聊转给最早加入的剩余成员（没人了才删群）；他人克隆本人笔记的
  来源作者名匿名化；他人闪卡/计划引用本人笔记只断引用不断数据。
- 匿名化保留（平台内容/防复活）：已上架自定义宠物、每日一题（作者
  置空）、兑换码（已用标记置 0 不复活）、admin_logs 审计记录保留。
- 文件：附件/批注贴图/聊天附件走 quota.release_file 释放引用（同事务）；
  仍被他人引用的共享文件 owner 置 0（平台持有，ref 归零后 GC 回收）。

自助注销是软注销（cancelled_at 打标、内容保留），不走这里。
"""
import json

from quota import release_file
from recycle_bin import purge_doc

# 本人 user_id 一列删净的表（无他人数据牵连）
_USER_TABLES = (
    'tokens', 'revoked_tokens', 'point_logs', 'reading_list',
    'reading_progress', 'read_logs', 'review_schedule', 'review_log',
    'doc_subscriptions', 'series_follows', 'note_likes', 'note_favorites',
    'note_shares', 'note_ratings', 'note_rating_tags', 'note_summaries',
    'sentence_favorites', 'note_inks', 'note_drafts', 'folders', 'tags',
    'plans', 'focus_categories', 'focus_sessions', 'flashcards',
    'question_attempts', 'question_mastery', 'exam_sessions',
    'pet_state', 'pet_feed_log', 'mall_orders', 'user_items',
    'user_achievements', 'achievement_rewards', 'ai_chat_logs',
    'ai_sessions', 'ai_memory_items', 'user_ai_memory', 'user_ai_settings', 'ai_tasks',
    'ai_tool_confirmations', 'mcp_tokens', 'mcp_audit_logs',
    'mcp_confirmations', 'mcp_pairings', 'user_avatars', 'user_covers',
    'memo_items', 'user_feedback', 'user_notification_prefs', 'crash_reports',
    'message_reads',
)

# 本人笔记的关联表（doc_id 一列；他人挂的互动随笔记一起清）
_DOC_TABLES = (
    'note_ratings', 'note_rating_tags', 'note_summaries',
    'reading_progress', 'read_logs', 'review_schedule', 'review_log',
    'sentence_favorites', 'doc_subscriptions', 'paper_ocr',
    'notifications', 'plan_docs',
)


def _ids(cur, sql, args):
    cur.execute(sql, args)
    return [r['id'] for r in cur.fetchall()]


def _in(ids):
    return ','.join(['%s'] * len(ids))


def _bump(cur, doc_id, col, delta):
    # 与 utils.bump_doc_count 同口径：两表同写、钳制 ≥0、不刷新 updated_at
    for tbl in ('docs', 'resources'):
        cur.execute(
            f"UPDATE {tbl} SET {col}=GREATEST({col}+%s,0), "
            f"updated_at=updated_at WHERE id=%s", (delta, doc_id))


def _comment_subtree(cur, uid):
    """本人评论 + 全部后代回复（回复挂在本人评论下，删了父级不能留孤儿）。"""
    ids = _ids(cur, "SELECT id FROM note_comments WHERE user_id=%s", (uid,))
    frontier = list(ids)
    while frontier:
        cur.execute("SELECT id FROM note_comments WHERE parent_id IN (%s)"
                    % _in(frontier), frontier)
        frontier = [r['id'] for r in cur.fetchall()
                    if r['id'] not in ids]
        ids += frontier
    return ids


def purge_user(cur, uid):
    """同事务内硬删用户全部数据 + users 行。调用方负责 commit。

    返回释放过的文件引用数（仅供日志/汇报）。"""
    released = []
    _released_paths = set()

    def release(path):
        # 同一路径只释放一次：头像当前值与历史行指向同一文件时上传只
        # 登记了一次引用，重复释放会把 ref 扣穿（宁可少释放，泄漏行
        # 由 quota_gc 标记宽限后回收；多释放误删活文件更糟）。
        if not path or path in _released_paths:
            return
        _released_paths.add(path)
        if release_file(cur, path):
            released.append(path)

    def release_attachment(att):
        # 聊天附件存 JSON {url,...}，原样传给 release_file 永远对不上
        # files 行（2026-12-27 GC 核真）；纯路径旧格式兼容。
        if not att:
            return
        try:
            obj = json.loads(att) if isinstance(att, str) else att
        except Exception:
            obj = None
        if isinstance(obj, dict) and obj.get('url'):
            release(obj['url'])
        elif isinstance(att, str):
            release(att)

    doc_ids = set(_ids(cur, "SELECT id FROM docs WHERE user_id=%s", (uid,)))
    doc_ids |= set(_ids(cur, "SELECT id FROM resources WHERE user_id=%s",
                        (uid,)))
    doc_ids = sorted(doc_ids)

    # ── 头像/封面/历史背景（2026-12-27 GC 核真：原删用户不释放，
    # ref 永远 >0、物理文件留盘、配额不退）──
    cur.execute("SELECT avatar, cover FROM users WHERE id=%s", (uid,))
    me = cur.fetchone() or {}
    release(me.get('avatar'))
    release(me.get('cover'))
    cur.execute("SELECT value FROM user_avatars WHERE user_id=%s AND kind='url'",
                (uid,))
    for r in cur.fetchall():
        release(r['value'])
    cur.execute("SELECT cover FROM user_covers WHERE user_id=%s", (uid,))
    for r in cur.fetchall():
        release(r['cover'])
    cur.execute("SELECT cover FROM note_drafts WHERE user_id=%s "
                "AND cover IS NOT NULL AND cover<>''", (uid,))
    for r in cur.fetchall():
        release(r['cover'])

    # ── 他人笔记计数扣减（本人互动在他人笔记上）──
    for tbl, col in (('note_likes', 'likes_count'),
                     ('note_favorites', 'favorites_count')):
        cur.execute(f"SELECT doc_id, COUNT(*) c FROM {tbl} WHERE user_id=%s "
                    f"GROUP BY doc_id", (uid,))
        for r in cur.fetchall():
            if r['doc_id'] not in doc_ids:
                _bump(cur, r['doc_id'], col, -r['c'])
    subtree = _comment_subtree(cur, uid)
    if subtree:
        cur.execute("SELECT doc_id, COUNT(*) c FROM note_comments "
                    "WHERE id IN (%s) GROUP BY doc_id" % _in(subtree),
                    subtree)
        for r in cur.fetchall():
            if r['doc_id'] not in doc_ids:
                _bump(cur, r['doc_id'], 'comments_count', -r['c'])
        cur.execute("DELETE FROM comment_likes WHERE comment_id IN (%s)"
                    % _in(subtree), subtree)
        cur.execute("DELETE FROM note_comments WHERE id IN (%s)"
                    % _in(subtree), subtree)
    cur.execute("DELETE FROM comment_likes WHERE user_id=%s", (uid,))

    # ── 本人批注贴图（他人笔记上的）先释放引用 ──
    cur.execute("SELECT img_path FROM note_annotations WHERE user_id=%s "
                "AND img_path IS NOT NULL AND img_path<>''", (uid,))
    for r in cur.fetchall():
        release(r['img_path'])
    cur.execute("DELETE FROM note_annotations WHERE user_id=%s", (uid,))

    # ── 本人笔记逐篇彻底删（purge_doc 基础级联 + 补齐表）──
    for did in doc_ids:
        cur.execute("DELETE cl FROM comment_likes cl "
                    "JOIN note_comments nc ON nc.id=cl.comment_id "
                    "WHERE nc.doc_id=%s", (did,))
        for tbl in _DOC_TABLES:
            cur.execute(f"DELETE FROM {tbl} WHERE doc_id=%s", (did,))
        cur.execute("DELETE FROM note_inks WHERE note_id=%s", (did,))
        cur.execute("DELETE FROM note_tags WHERE note_id=%s", (did,))
        cur.execute("DELETE FROM ai_artifacts WHERE resource_id=%s", (did,))
        cur.execute("DELETE FROM ink_strokes WHERE resource_id=%s", (did,))
        cur.execute("DELETE FROM ink_ocr WHERE resource_id=%s", (did,))
        cur.execute("DELETE FROM doc_references "
                    "WHERE from_doc_id=%s OR to_doc_id=%s", (did, did))
        # 他人数据只断引用
        cur.execute("UPDATE flashcards SET source_note_id=NULL "
                    "WHERE source_note_id=%s", (did,))
        cur.execute("UPDATE focus_sessions SET doc_id=NULL WHERE doc_id=%s",
                    (did,))
        cur.execute("UPDATE plans SET doc_id=NULL WHERE doc_id=%s", (did,))
        # 他人克隆的来源作者名匿名化
        cur.execute("UPDATE docs SET origin_author='已注销用户' "
                    "WHERE origin_id=%s", (did,))
        cur.execute("UPDATE resources SET origin_author='已注销用户' "
                    "WHERE origin_resource_id=%s", (did,))
        for path in purge_doc(cur, did):
            release(path)
    cur.execute("DELETE FROM doc_references WHERE from_user_id=%s", (uid,))
    cur.execute("DELETE FROM ink_strokes WHERE owner_user_id=%s", (uid,))
    cur.execute("DELETE FROM ink_ocr WHERE owner_user_id=%s", (uid,))

    # ── 合集 ──
    series_ids = _ids(cur, "SELECT id FROM note_series WHERE user_id=%s",
                      (uid,))
    cur.execute("SELECT cover FROM note_series WHERE user_id=%s "
                "AND cover IS NOT NULL AND cover<>''", (uid,))
    for r in cur.fetchall():
        release(r['cover'])
    if series_ids:
        cur.execute("DELETE FROM note_series_items WHERE series_id IN (%s)"
                    % _in(series_ids), series_ids)
        cur.execute("DELETE FROM series_follows WHERE series_id IN (%s)"
                    % _in(series_ids), series_ids)
        cur.execute("DELETE FROM note_series WHERE id IN (%s)"
                    % _in(series_ids), series_ids)

    # ── 题库（本人题目连他人的作答/掌握度一起清）──
    q_ids = _ids(cur, "SELECT id FROM questions WHERE owner_id=%s", (uid,))
    if q_ids:
        cur.execute("DELETE FROM question_attempts WHERE question_id IN (%s)"
                    % _in(q_ids), q_ids)
        cur.execute("DELETE FROM question_mastery WHERE question_id IN (%s)"
                    % _in(q_ids), q_ids)
        cur.execute("DELETE FROM questions WHERE id IN (%s)" % _in(q_ids),
                    q_ids)

    # ── 每日一题：本人回答/回复/点赞删净，本人出的题匿名保留 ──
    ans_ids = _ids(cur, "SELECT id FROM question_answers WHERE user_id=%s",
                   (uid,))
    if ans_ids:
        cur.execute("DELETE FROM question_answer_likes "
                    "WHERE answer_id IN (%s)" % _in(ans_ids), ans_ids)
        cur.execute("DELETE FROM question_replies WHERE answer_id IN (%s)"
                    % _in(ans_ids), ans_ids)
        cur.execute("DELETE FROM question_answers WHERE id IN (%s)"
                    % _in(ans_ids), ans_ids)
    cur.execute("SELECT answer_id FROM question_answer_likes WHERE user_id=%s",
                (uid,))
    for r in cur.fetchall():
        cur.execute("UPDATE question_answers "
                    "SET likes_count=GREATEST(likes_count-1,0) WHERE id=%s",
                    (r['answer_id'],))
    cur.execute("DELETE FROM question_answer_likes WHERE user_id=%s", (uid,))
    cur.execute("DELETE FROM question_replies WHERE user_id=%s", (uid,))
    cur.execute("UPDATE daily_questions SET created_by=NULL "
                "WHERE created_by=%s", (uid,))

    # ── 群聊：本人建的转给最早剩余成员，没人了删群 ──
    for gid in _ids(cur, "SELECT id FROM chat_groups WHERE owner_id=%s",
                    (uid,)):
        cur.execute("SELECT user_id FROM chat_group_members "
                    "WHERE group_id=%s AND user_id<>%s "
                    "ORDER BY created_at, id LIMIT 1", (gid, uid))
        heir = cur.fetchone()
        if heir:
            cur.execute("UPDATE chat_groups SET owner_id=%s WHERE id=%s",
                        (heir['user_id'], gid))
        else:
            cur.execute("SELECT avatar FROM chat_groups WHERE id=%s", (gid,))
            grow = cur.fetchone() or {}
            release(grow.get('avatar'))
            cur.execute("DELETE FROM group_messages WHERE group_id=%s",
                        (gid,))
            cur.execute("DELETE FROM chat_group_members WHERE group_id=%s",
                        (gid,))
            cur.execute("DELETE FROM chat_groups WHERE id=%s", (gid,))
    cur.execute("SELECT attachment FROM group_messages WHERE sender_id=%s "
                "AND attachment IS NOT NULL AND attachment<>''", (uid,))
    for r in cur.fetchall():
        release_attachment(r['attachment'])
    cur.execute("DELETE FROM group_messages WHERE sender_id=%s", (uid,))
    cur.execute("DELETE FROM chat_group_members WHERE user_id=%s", (uid,))

    # ── 私信（双向，与确认文案「全部数据清除」一致）──
    cur.execute("SELECT attachment FROM messages WHERE sender_id=%s "
                "AND attachment IS NOT NULL AND attachment<>''", (uid,))
    for r in cur.fetchall():
        release_attachment(r['attachment'])
    msg_ids = _ids(cur, "SELECT id FROM messages "
                        "WHERE sender_id=%s OR receiver_id=%s", (uid, uid))
    if msg_ids:
        cur.execute("DELETE FROM message_reads WHERE message_id IN (%s)"
                    % _in(msg_ids), msg_ids)
    cur.execute("DELETE FROM messages WHERE sender_id=%s OR receiver_id=%s",
                (uid, uid))

    # ── 社交/通知 ──
    cur.execute("DELETE FROM follows WHERE follower_id=%s OR followee_id=%s",
                (uid, uid))
    cur.execute("DELETE FROM friendships WHERE user_id=%s OR friend_id=%s",
                (uid, uid))
    cur.execute("DELETE FROM notifications WHERE user_id=%s OR actor_id=%s",
                (uid, uid))

    # ── AI 会话（消息随会话）/ 计划目录 ──
    sess_ids = _ids(cur, "SELECT id FROM ai_sessions WHERE user_id=%s",
                    (uid,))
    if sess_ids:
        cur.execute("DELETE FROM ai_session_messages "
                    "WHERE session_id IN (%s)" % _in(sess_ids), sess_ids)
    plan_ids = _ids(cur, "SELECT id FROM plans WHERE user_id=%s", (uid,))
    if plan_ids:
        cur.execute("DELETE FROM plan_docs WHERE plan_id IN (%s)"
                    % _in(plan_ids), plan_ids)

    # ── 匿名化保留 ──
    cur.execute("UPDATE custom_pets SET author_id=0, "
                "author_display='已注销用户' WHERE author_id=%s "
                "AND status IN ('approved','listed')", (uid,))
    cur.execute("DELETE FROM custom_pets WHERE author_id=%s", (uid,))
    cur.execute("UPDATE custom_pets SET reviewed_by=NULL "
                "WHERE reviewed_by=%s", (uid,))
    cur.execute("UPDATE redeem_codes SET created_by=0 WHERE created_by=%s",
                (uid,))
    cur.execute("UPDATE redeem_codes SET used_by=0 WHERE used_by=%s", (uid,))
    cur.execute("UPDATE user_feedback SET handled_by=NULL "
                "WHERE handled_by=%s", (uid,))

    # ── 本人一列删净 ──
    for tbl in _USER_TABLES:
        cur.execute(f"DELETE FROM {tbl} WHERE user_id=%s", (uid,))

    # ── 文件/配额：共享文件转平台持有，配额行删净 ──
    cur.execute("UPDATE files SET owner_user_id=0 WHERE owner_user_id=%s",
                (uid,))
    try:
        cur.execute("DELETE FROM file_uploaders WHERE user_id=%s", (uid,))
    except Exception:
        pass
    cur.execute("DELETE FROM user_quota WHERE user_id=%s", (uid,))

    cur.execute("DELETE FROM users WHERE id=%s", (uid,))
    return released
