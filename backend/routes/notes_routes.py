# -*- coding: utf-8 -*-
"""笔记互动：互动状态 / 点赞 / 评分 / 收藏 / 转发 / 评论 / 下载 / 阅读时长"""
from flask import Blueprint, request, jsonify, send_file
import io
import os
import re
import shutil
import subprocess
import tempfile
import threading
import pymysql
from pymysql.cursors import DictCursor

from db import get_conn
from auth import get_current_user, require_login
from shared import fetch_doc_visible
from utils import bump_doc_count, grant_points, daily_points, notify, text_field
from mentions import notify_mentions

bp = Blueprint('notes', __name__)

# 导出 docx/pdf/pptx（对账第 25 步切片 3）：docx/pptx 走 pandoc 直转
#（pptx 按 pandoc 默认标题分 slide，无标题也能出文件），pdf 走
# pandoc→docx→soffice；只做「仅文章」一档，手写块/打印分栏不在本片。
_EXPORT_FORMATS = {
    'docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', '.docx'),
    'pdf': ('application/pdf', '.pdf'),
    'pptx': ('application/vnd.openxmlformats-officedocument.presentationml.presentation', '.pptx'),
}
_EXPORT_CONVERT_TIMEOUT = 120
# 全局转码锁：soffice 单次峰值约 220MB，串行防 1.9GB 生产机并发 OOM
#（preview_routes 同款做法）。
_export_lock = threading.Lock()
# 文件名非法字符：与 Flutter export_note.dart 同款口径（含全角版）。
_EXPORT_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f：？＂＊／＼＜＞｜]')

# ═══════════════ 笔记互动（点赞/收藏/转发/评论/下载/阅读） ═══════════════

def _interact_state(doc_id, user):
    """当前用户对文档的互动状态"""
    if not user:
        return {'liked': False, 'favorited': False, 'shared': False}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM note_likes WHERE user_id=%s AND doc_id=%s", (user['id'], doc_id))
            liked = cur.fetchone() is not None
            cur.execute("SELECT 1 FROM note_favorites WHERE user_id=%s AND doc_id=%s", (user['id'], doc_id))
            favorited = cur.fetchone() is not None
            cur.execute("SELECT 1 FROM note_shares WHERE user_id=%s AND doc_id=%s", (user['id'], doc_id))
            shared = cur.fetchone() is not None
    finally:
        conn.close()
    return {'liked': liked, 'favorited': favorited, 'shared': shared}

@bp.route('/api/notes/<int:doc_id>/interact', methods=['GET'])
def note_interact(doc_id):
    """互动状态（供页面初始化）"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    return jsonify(_interact_state(doc_id, get_current_user()))

@bp.route('/api/notes/<int:doc_id>/like', methods=['POST'])
@require_login
def note_like(doc_id, user=None):
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO note_likes (user_id, doc_id) VALUES (%s, %s)", (user['id'], doc_id))
        bump_doc_count(conn, doc_id, 'likes_count', 1)
        # 笔记作者获得 1 知屿币（排除自己给自己点赞；每日上限防刷币）
        if row.get('user_id') and row['user_id'] != user['id']:
            if daily_points(conn, row['user_id'], 'note_liked', 30) < 30:
                grant_points(conn, row['user_id'], 1, 'note_liked')
            notify(conn, row['user_id'], user['id'], 'like', doc_id)
        conn.commit()
        return jsonify({'success': True, 'likes_count': row.get('likes_count', 0) + 1})
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({'error': 'already_liked'}), 409
    finally:
        conn.close()

RATING_TAGS = ['简洁明了', '内容充实', '值得一读', '干货满满', '有所收获']

@bp.route('/api/notes/<int:doc_id>/rating', methods=['GET'])
def note_rating_stat(doc_id):
    """评分统计：综合得分(10分制) / 四维均分 / 标签占比 / 我的评分 / 今日剩余次数"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    user = get_current_user()
    conn = get_conn()
    mine = None
    my_tags = []
    remaining = 3
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT COUNT(*) AS n, ROUND(AVG(professional),2) AS p, ROUND(AVG(practical),2) AS pr, "
                "ROUND(AVG(readable),2) AS r, ROUND(AVG(insight),2) AS i FROM note_ratings WHERE doc_id=%s",
                (doc_id,)
            )
            agg = cur.fetchone() or {}
            cur.execute("SELECT tag, COUNT(*) AS n FROM note_rating_tags WHERE doc_id=%s GROUP BY tag", (doc_id,))
            tag_rows = cur.fetchall()
            if user:
                cur.execute("SELECT professional, practical, readable, insight FROM note_ratings WHERE doc_id=%s AND user_id=%s", (doc_id, user['id']))
                r = cur.fetchone()
                if r:
                    mine = {k: (r[k] or 0) for k in ('professional', 'practical', 'readable', 'insight')}
                    cur.execute("SELECT tag FROM note_rating_tags WHERE doc_id=%s AND user_id=%s", (doc_id, user['id']))
                    my_tags = [x['tag'] for x in cur.fetchall()]
                cur.execute("SELECT COUNT(*) AS n FROM note_ratings WHERE user_id=%s AND DATE(created_at)=CURDATE()", (user['id'],))
                remaining = max(0, 3 - (cur.fetchone() or {}).get('n', 0))
    finally:
        conn.close()
    count = agg.get('n') or 0
    total = 0.0
    dims = {}
    if count:
        dims = {'professional': float(agg['p'] or 0), 'practical': float(agg['pr'] or 0),
                'readable': float(agg['r'] or 0), 'insight': float(agg['i'] or 0)}
        total = round((dims['professional'] + dims['practical'] + dims['readable'] + dims['insight']) / 4 * 2, 1)
    tags = {t: 0 for t in RATING_TAGS}
    for x in tag_rows:
        if x['tag'] in tags:
            tags[x['tag']] = x['n']
    return jsonify({'count': count, 'total': total, 'dims': dims, 'tags': tags,
                    'mine': mine, 'my_tags': my_tags, 'remaining_today': remaining})

@bp.route('/api/notes/<int:doc_id>/rating', methods=['POST'])
@require_login
def note_rate(doc_id, user=None):
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    # 自己给自己评分既涨分又得币（六走）：评分是读者评价，作者不参与
    if row.get('user_id') and row['user_id'] == user['id']:
        return jsonify({'error': '不能给自己的笔记评分'}), 400
    data = request.get_json(silent=True) or {}
    dims = {}
    for k in ('professional', 'practical', 'readable', 'insight'):
        v = data.get(k)
        # 只认整数星：非数字此前 int() 抛错 500，小数被截断、
        # 布尔被当 1 星，都不是用户打的分，明说 400。
        if isinstance(v, bool) or not isinstance(v, int) or v < 1 or v > 5:
            return jsonify({'error': '评分须为 1-5 星'}), 400
        dims[k] = v
    raw_tags = data.get('tags') or []
    if not isinstance(raw_tags, list):
        return jsonify({'error': '评分标签不对'}), 400
    tags = list(dict.fromkeys(t for t in raw_tags if t in RATING_TAGS))
    conn = get_conn()
    new_rating = False
    try:
        with conn.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT id FROM note_ratings WHERE doc_id=%s AND user_id=%s", (doc_id, user['id']))
            existing = cur.fetchone()
            if not existing:
                cur.execute("SELECT COUNT(*) AS n FROM note_ratings WHERE user_id=%s AND DATE(created_at)=CURDATE()", (user['id'],))
                if (cur.fetchone() or {}).get('n', 0) >= 3:
                    return jsonify({'error': '今日评分次数已用完（每天 3 次）'}), 429
            if existing:
                cur.execute(
                    "UPDATE note_ratings SET professional=%s, practical=%s, readable=%s, insight=%s WHERE doc_id=%s AND user_id=%s",
                    (dims['professional'], dims['practical'], dims['readable'], dims['insight'], doc_id, user['id'])
                )
            else:
                cur.execute(
                    "INSERT INTO note_ratings (doc_id, user_id, professional, practical, readable, insight) VALUES (%s,%s,%s,%s,%s,%s)",
                    (doc_id, user['id'], dims['professional'], dims['practical'], dims['readable'], dims['insight'])
                )
                new_rating = True
            cur.execute("DELETE FROM note_rating_tags WHERE doc_id=%s AND user_id=%s", (doc_id, user['id']))
            for t in tags:
                cur.execute("INSERT INTO note_rating_tags (doc_id, user_id, tag) VALUES (%s,%s,%s)", (doc_id, user['id'], t))
        if new_rating:
            # 参与评分 +2 知屿币
            grant_points(conn, user['id'], 2, 'note_rating')
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'earned': 2 if new_rating else 0})

@bp.route('/api/notes/<int:doc_id>/like', methods=['DELETE'])
@require_login
def note_unlike(doc_id, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_likes WHERE user_id=%s AND doc_id=%s", (user['id'], doc_id))
            affected = cur.rowcount
        if affected:
            bump_doc_count(conn, doc_id, 'likes_count', -1)
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/favorite', methods=['POST'])
@require_login
def note_favorite(doc_id, user=None):
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO note_favorites (user_id, doc_id) VALUES (%s, %s)", (user['id'], doc_id))
        bump_doc_count(conn, doc_id, 'favorites_count', 1)
        if row.get('user_id') and row['user_id'] != user['id']:
            from routes.mall_routes import EARN_FAVORITED, EARN_FAVORITED_DAILY_CAP
            if daily_points(conn, row['user_id'], 'note_favorited', EARN_FAVORITED_DAILY_CAP) + EARN_FAVORITED <= EARN_FAVORITED_DAILY_CAP:
                grant_points(conn, row['user_id'], EARN_FAVORITED, 'note_favorited')
            notify(conn, row['user_id'], user['id'], 'favorite', doc_id)
        conn.commit()
        return jsonify({'success': True, 'favorites_count': row.get('favorites_count', 0) + 1})
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({'error': 'already_favorited'}), 409
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/favorite', methods=['DELETE'])
@require_login
def note_unfavorite(doc_id, user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM note_favorites WHERE user_id=%s AND doc_id=%s", (user['id'], doc_id))
            affected = cur.rowcount
        if affected:
            bump_doc_count(conn, doc_id, 'favorites_count', -1)
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/share', methods=['POST'])
@require_login
def note_share(doc_id, user=None):
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO note_shares (user_id, doc_id) VALUES (%s, %s)", (user['id'], doc_id))
        if row.get('user_id') and row['user_id'] != user['id']:
            # 锁作者行串行化发币：并发分享不双读旧日额超发；
            # +2 不超上限（原 <20 时 19+2=21 超发）
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM users WHERE id=%s FOR UPDATE",
                            (row['user_id'],))
                cur.fetchone()
            if daily_points(conn, row['user_id'], 'note_shared', 20) + 2 <= 20:
                grant_points(conn, row['user_id'], 2, 'note_shared')
        conn.commit()
        return jsonify({'success': True})
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({'error': 'already_shared'}), 409
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/comments', methods=['GET'])
def note_comments(doc_id):
    """评论列表。分页（2026-12-27 遗留组四）：带 limit/offset 时回
    {items,total,offset,limit,has_more}（与搜人接口同口径），limit
    默认 30、最多 100，翻过头回空页；不带分页参数保持旧口径直接回
    全量列表（App 在用，App 接入分页留后续）。排序 created_at+id，
    同一秒的评论翻页也不重不漏。可见性走 fetch_doc_visible，
    私密/回收站口径不变。"""
    paged = ('offset' in request.args or 'limit' in request.args
             or 'around' in request.args)
    try:
        limit = int(request.args.get('limit', 30))
    except (TypeError, ValueError):
        return jsonify({'error': '一页条数不对，应该是 1 到 100 的整数'}), 400
    if limit < 1:
        return jsonify({'error': '一页条数不对，应该是 1 到 100 的整数'}), 400
    limit = min(100, limit)
    try:
        offset = int(request.args.get('offset', 0))
    except (TypeError, ValueError):
        return jsonify({'error': '分页位置不对，应该是 0 或更大的整数'}), 400
    if offset < 0:
        return jsonify({'error': '分页位置不对，应该是 0 或更大的整数'}), 400
    around = None
    if 'around' in request.args:
        try:
            around = int(request.args.get('around'))
        except (TypeError, ValueError):
            return jsonify({'error': '要定位的评论不对'}), 400
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    user = get_current_user()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if around is not None:
                # 通知点开定位评论：算出它排第几，直接回它所在页；
                # 评论已删明说 404，不回空页让前端静默滚到评论框装没事。
                cur.execute("SELECT created_at FROM note_comments "
                            "WHERE id=%s AND doc_id=%s", (around, doc_id))
                t = cur.fetchone()
                if not t:
                    return jsonify({'error': '那条评论已经不在了'}), 404
                cur.execute("SELECT COUNT(*) AS n FROM note_comments "
                            "WHERE doc_id=%s AND (created_at<%s OR "
                            "(created_at=%s AND id<%s))",
                            (doc_id, t['created_at'], t['created_at'], around))
                rank = cur.fetchone()['n']
                offset = (rank // limit) * limit
            if user:
                liked_sql = ", EXISTS(SELECT 1 FROM comment_likes cl WHERE cl.comment_id=c.id AND cl.user_id=%s) AS liked_by_me"
                params = [user['id'], doc_id]
            else:
                liked_sql = ", 0 AS liked_by_me"
                params = [doc_id]
            total = None
            if paged:
                cur.execute("SELECT COUNT(*) AS n FROM note_comments WHERE doc_id=%s",
                            (doc_id,))
                total = cur.fetchone()['n']
            sql = """SELECT c.id, c.content, c.parent_id, c.anchor, CAST(c.created_at AS CHAR) AS created_at,
                c.user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar END AS avatar, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.public_id END AS user_public_id,
                CASE WHEN pu.cancelled_at IS NOT NULL THEN '已注销用户' ELSE pu.nickname END AS parent_nickname, CASE WHEN pu.cancelled_at IS NOT NULL THEN '' ELSE pu.username END AS parent_username, CASE WHEN pu.cancelled_at IS NOT NULL THEN NULL ELSE pu.avatar_index END AS parent_avatar_index,
                (SELECT COUNT(*) FROM comment_likes cl WHERE cl.comment_id=c.id) AS likes_count""" + liked_sql + """
                FROM note_comments c
                LEFT JOIN users u ON c.user_id=u.id
                LEFT JOIN note_comments pc ON pc.id = c.parent_id
                LEFT JOIN users pu ON pu.id = pc.user_id
                WHERE c.doc_id=%s ORDER BY c.created_at ASC, c.id ASC"""
            if paged:
                sql += " LIMIT %s OFFSET %s"
                params = params + [limit, offset]
            cur.execute(sql, params)
            rows = cur.fetchall()
    finally:
        conn.close()
    for r in rows:
        r['likes_count'] = int(r.get('likes_count') or 0)
        r['liked_by_me'] = bool(r.get('liked_by_me'))
    if not paged:
        return jsonify(rows)
    return jsonify({'items': rows, 'total': total, 'offset': offset,
                    'limit': limit, 'has_more': offset + len(rows) < total})

@bp.route('/api/notes/<int:doc_id>/comments/mention-candidates', methods=['GET'])
@require_login
def note_comment_mention_candidates(doc_id, user=None):
    """评论 @ 选人候选（2026-12-28 遗留组九）：评论参与者 + 笔记作者。

    此前 App/网页只能从已加载评论里凑参与者，作者没评论时 @ 不到
    作者。口径：作者置顶（is_author=true，哪怕没评论过；作者被 @
    走 comment 通知不叠 mention，见 note_comment），参与者按最近
    评论倒序去重；排除自己/已注销/被封；上限 50。
    游客 401；私密笔记非作者 403 不泄露参与者，作者本人回空
    （私密笔记 @ 不生成提醒，给候选只会误导以为提醒到了）。
    回 {items: [{id, username, nickname, avatar, is_author}]}，
    前端选中插入 @username（后端精确命中口径）。"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    if row.get('visibility') != 'public':
        return jsonify({'items': []})
    author_id = row.get('user_id')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT u.id, u.username, u.nickname, u.avatar, "
                "MAX(c.id) AS last_cid FROM note_comments c "
                "JOIN users u ON u.id = c.user_id "
                "WHERE c.doc_id=%s AND u.cancelled_at IS NULL AND u.banned=0 "
                "GROUP BY u.id, u.username, u.nickname, u.avatar "
                "ORDER BY last_cid DESC LIMIT 50", (doc_id,))
            participants = cur.fetchall()
            author = None
            if author_id:
                cur.execute(
                    "SELECT id, username, nickname, avatar FROM users "
                    "WHERE id=%s AND cancelled_at IS NULL AND banned=0",
                    (author_id,))
                author = cur.fetchone()
    finally:
        conn.close()
    items, seen = [], set()
    if author and author['id'] != user['id']:
        items.append({**author, 'is_author': True})
        seen.add(author['id'])
    for p in participants:
        if p['id'] == user['id'] or p['id'] in seen:
            continue
        seen.add(p['id'])
        items.append({'id': p['id'], 'username': p['username'],
                      'nickname': p['nickname'], 'avatar': p['avatar'],
                      'is_author': p['id'] == author_id})
    return jsonify({'items': items[:50]})

@bp.route('/api/notes/<int:doc_id>/comments/<int:comment_id>/like', methods=['POST'])
@require_login
def note_comment_like(doc_id, comment_id, user=None):
    """评论点赞：评论须属于该 doc；重复点赞 409 already_liked（同文章点赞）；
    不加点赞得币、不发通知。"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM note_comments WHERE id=%s AND doc_id=%s", (comment_id, doc_id))
            if not cur.fetchone():
                return jsonify({'error': 'not_found'}), 404
            cur.execute("INSERT INTO comment_likes (user_id, comment_id) VALUES (%s, %s)", (user['id'], comment_id))
            cur.execute("SELECT COUNT(*) AS n FROM comment_likes WHERE comment_id=%s", (comment_id,))
            n = (cur.fetchone() or {}).get('n', 0)
        conn.commit()
        return jsonify({'success': True, 'likes_count': int(n)})
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({'error': 'already_liked'}), 409
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/comments/<int:comment_id>/like', methods=['DELETE'])
@require_login
def note_comment_unlike(doc_id, comment_id, user=None):
    """取消评论点赞：没点过也返回成功（幂等）。"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM note_comments WHERE id=%s AND doc_id=%s", (comment_id, doc_id))
            if not cur.fetchone():
                return jsonify({'error': 'not_found'}), 404
            cur.execute("DELETE FROM comment_likes WHERE user_id=%s AND comment_id=%s", (user['id'], comment_id))
            cur.execute("SELECT COUNT(*) AS n FROM comment_likes WHERE comment_id=%s", (comment_id,))
            n = (cur.fetchone() or {}).get('n', 0)
        conn.commit()
        return jsonify({'success': True, 'likes_count': int(n)})
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/comments', methods=['POST'])
@require_login
def note_comment(doc_id, user=None):
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    content = text_field(data, 'content').strip()
    if not content or len(content) > 1000:
        return jsonify({'error': '评论内容需在 1-1000 字内'}), 400
    anchor = text_field(data, 'anchor').strip()[:128]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            parent_id = data.get('parent_id')
            # parent_id 只认正整数：列表/字典/布尔/小数此前进 SQL
            # 会 500 或被截断成别的评论，明说 400
            if parent_id is not None and (isinstance(parent_id, bool)
                                          or not isinstance(parent_id, int)
                                          or parent_id <= 0):
                return jsonify({'error': '回复的评论不对'}), 400
            if parent_id:
                cur.execute("SELECT id FROM note_comments WHERE id=%s AND doc_id=%s", (parent_id, doc_id))
                if not cur.fetchone():
                    return jsonify({'error': '回复的评论不存在'}), 400
            cur.execute("INSERT INTO note_comments (doc_id, user_id, content, parent_id, anchor) VALUES (%s, %s, %s, %s, %s)",
                        (doc_id, user['id'], content, parent_id, anchor or None))
            cid = cur.lastrowid
            parent_uid = None
            if data.get('parent_id'):
                cur.execute("SELECT user_id FROM note_comments WHERE id = %s", (data.get('parent_id'),))
                pc = cur.fetchone()
                if pc:
                    parent_uid = pc['user_id']
        bump_doc_count(conn, doc_id, 'comments_count', 1)
        # 评论者 +1，每日上限 20 分
        if daily_points(conn, user['id'], 'note_commented', 20) < 20:
            grant_points(conn, user['id'], 1, 'note_commented')
        # 作者收到评论 +1（排除自评），每日上限 20 分
        if row.get('user_id') and row['user_id'] != user['id']:
            notify(conn, row['user_id'], user['id'], 'comment', doc_id)
            if daily_points(conn, row['user_id'], 'note_received_comment', 20) < 20:
                grant_points(conn, row['user_id'], 1, 'note_received_comment')
        # 被回复者收到回复通知（非自己、非笔记作者）
        if parent_uid and parent_uid != user['id'] and parent_uid != row.get('user_id'):
            notify(conn, parent_uid, user['id'], 'reply', doc_id)
        # @提醒：只在公开笔记发（私密笔记通知会带出标题给看不见的人）；
        # 作者/被回复者已有 comment/reply 通知，不叠 mention。
        if row.get('visibility') == 'public':
            notify_mentions(conn, user['id'], content, doc_id=doc_id,
                            extra={'kind': 'comment', 'comment_id': cid},
                            exclude_ids={row.get('user_id'), parent_uid})
        conn.commit()
        return jsonify({'success': True, 'id': cid})
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/comments/<int:comment_id>', methods=['DELETE'])
@require_login
def delete_note_comment(doc_id, comment_id, user=None):
    # 仅评论作者本人可删除（删除后评论数 -1）
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id FROM note_comments WHERE id=%s AND doc_id=%s", (comment_id, doc_id))
            c = cur.fetchone()
            if not c:
                return jsonify({'error': 'not_found'}), 404
            if c['user_id'] != user['id']:
                return jsonify({'error': 'forbidden'}), 403
            cur.execute("DELETE FROM note_comments WHERE id=%s", (comment_id,))
        bump_doc_count(conn, doc_id, 'comments_count', -1)
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()

@bp.route('/api/notes/<int:doc_id>/download', methods=['POST'])
@require_login
def note_download(doc_id, user=None):
    """下载：作者未开放下载 / 收费仅预览需先购买"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    user = get_current_user()
    denied = _check_download_allowed(row, user)
    if denied:
        return denied
    # 空正文前端明说没什么可下载、不落文件：计数不能先涨（六走）
    if (row.get('content') or '').strip():
        conn = get_conn()
        try:
            bump_doc_count(conn, doc_id, 'downloads_count', 1)
            conn.commit()
        finally:
            conn.close()
    return jsonify({'success': True, 'title': row['title'], 'content': row.get('content', '')})


def _check_download_allowed(row, user):
    """下载权限/购买校验（/download 与 /export 共用）：通过返回 None，
    不通过返回错误响应（原话，不自己编文案）。"""
    is_author = user and row.get('user_id') and row['user_id'] == user['id']
    # 与 preview 同一口径：作者与管理员不受下载开关限制
    if row.get('downloadable') == 0 and not is_author \
            and not (user and user.get('role') == 'admin'):
        return jsonify({'error': '作者未开放下载'}), 403
    return None


def _export_filename(title, ext):
    """标题 → 安全的下载文件名：去非法字符、过长截断、空标题兜底
    「未命名笔记」（与 Flutter export_note.dart 同款口径）。"""
    clean = _EXPORT_BAD_CHARS.sub('', title or '').strip()
    if len(clean) > 50:
        clean = clean[:50].strip()
    clean = re.sub(r'[. ]+$', '', clean)
    if not clean:
        clean = '未命名笔记'
    return clean + ext



# 正文里的站内图片存的是 /uploads/<rel>（可能带签名参数），pandoc 在
# 临时目录里按这个绝对路径找不到文件，整篇导出直接失败。转换前把
# 站内图片换成本地真实路径嵌进文件；文件已不在的留占位说明，
# 不让一张失效图拖死整篇。外链/data: 图不动。
_SITE_IMG_MD_RE = re.compile(r'!\[([^\]]*)\]\((?:/uploads/|uploads/)([^)\s]+)\)')
_SITE_IMG_HTML_RE = re.compile(
    r'<img\b[^>]*?\bsrc=["\'](?:/uploads/|uploads/)([^"\']+)["\'][^>]*?>', re.I)

def _site_img_local(rel):
    from config import UPLOAD_FOLDER
    rel = rel.split('?')[0].split('#')[0]
    path = os.path.normpath(os.path.join(UPLOAD_FOLDER, rel))
    root = os.path.normpath(UPLOAD_FOLDER)
    if path.startswith(root + os.sep) and os.path.isfile(path):
        return path
    return None

def _prepare_export_markdown(content):
    def _md(m):
        local = _site_img_local(m.group(2))
        if local:
            return '![%s](%s)' % (m.group(1), local)
        return '> ［图片「%s」已失效，未能带进导出文件］' % (m.group(1) or '未命名')
    def _html(m):
        local = _site_img_local(m.group(1))
        if local:
            return '<img src="%s">' % local
        return '<p>［图片已失效，未能带进导出文件］</p>'
    text = _SITE_IMG_MD_RE.sub(_md, content or '')
    return _SITE_IMG_HTML_RE.sub(_html, text)

def _convert_markdown(content, fmt):
    """Markdown → docx/pdf/pptx 字节。返回 (bytes, None) 或 (None, 错误信息)。
    docx/pptx：pandoc 直转（pptx 标题分片走 pandoc 默认）；pdf：
    pandoc→docx→soffice→pdf（soffice 不能直接吃 md，需中间格式）。
    临时文件用完即清，不落永久文件。"""
    pandoc = os.environ.get('PANDOC_BIN') or shutil.which('pandoc')
    if not pandoc:
        return None, '服务器未安装 pandoc，暂不支持导出'
    tmpdir = tempfile.mkdtemp(prefix='zhiyu-export-')
    try:
        md_path = os.path.join(tmpdir, 'note.md')
        with open(md_path, 'w', encoding='utf-8') as f:
            f.write(_prepare_export_markdown(content))
        pandoc_fmt = 'pptx' if fmt == 'pptx' else 'docx'
        docx_path = os.path.join(tmpdir, 'note.' + pandoc_fmt)
        try:
            p = subprocess.run(
                [pandoc, '-f', 'markdown', '-t', pandoc_fmt, '-o', docx_path, md_path],
                capture_output=True, text=True, timeout=_EXPORT_CONVERT_TIMEOUT)
        except subprocess.TimeoutExpired:
            return None, '转换超时，请稍后重试'
        if p.returncode != 0 or not os.path.isfile(docx_path):
            detail = (p.stderr or p.stdout or '').strip()
            print('[export] pandoc 失败：', detail[-300:]); return None, '转换失败，请稍后重试'
        if fmt in ('docx', 'pptx'):
            with open(docx_path, 'rb') as f:
                return f.read(), None
        soffice = os.environ.get('SOFFICE_BIN') or shutil.which('soffice')
        if not soffice:
            return None, '服务器未安装 LibreOffice，暂不支持导出 PDF'
        with _export_lock:
            try:
                p = subprocess.run(
                    [soffice, '--headless', '--norestore',
                     '-env:UserInstallation=file://' + os.path.join(tmpdir, 'profile'),
                     '--convert-to', 'pdf', '--outdir', tmpdir, docx_path],
                    capture_output=True, text=True, timeout=_EXPORT_CONVERT_TIMEOUT)
            except subprocess.TimeoutExpired:
                return None, '转换超时，请稍后重试'
        pdf_path = os.path.join(tmpdir, 'note.pdf')
        if p.returncode != 0 or not os.path.isfile(pdf_path):
            detail = (p.stderr or p.stdout or '').strip()
            print('[export] soffice 失败：', detail[-300:]); return None, '转换失败，请稍后重试'
        with open(pdf_path, 'rb') as f:
            return f.read(), None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)



def _pandoc_bin():
    return os.environ.get('PANDOC_BIN') or shutil.which('pandoc')


def _markdown_to_html(content, pandoc, tmpdir):
    """文章 Markdown → HTML 片段（分栏左栏用）。返回 (html, 错误)。"""
    md_path = os.path.join(tmpdir, 'article.md')
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write(_prepare_export_markdown(content))
    try:
        p = subprocess.run(
            [pandoc, '-f', 'markdown', '-t', 'html5', md_path],
            capture_output=True, text=True, timeout=_EXPORT_CONVERT_TIMEOUT)
    except subprocess.TimeoutExpired:
        return None, '转换超时，请稍后重试'
    if p.returncode != 0:
        detail = (p.stderr or p.stdout or '').strip()
        print('[export] pandoc 失败：', detail[-300:]); return None, '转换失败，请稍后重试'
    return p.stdout, None


def _landscape_reference_doc(pandoc, tmpdir):
    """pandoc 默认 reference.docx 改成 A4 横向（分栏打印版式）。
    改不动就返回 None，导出退回竖版不硬失败。"""
    import zipfile
    ref_path = os.path.join(tmpdir, 'reference.docx')
    try:
        p = subprocess.run(
            [pandoc, '--print-default-data-file', 'reference.docx'],
            capture_output=True, timeout=_EXPORT_CONVERT_TIMEOUT)
        if p.returncode != 0 or not p.stdout:
            return None
        zin = zipfile.ZipFile(io.BytesIO(p.stdout))
        with zipfile.ZipFile(ref_path, 'w', zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == 'word/document.xml':
                    xml = data.decode('utf-8')
                    # A4 横向：宽 16838 高 11906（twips），窄边距给两栏留地方
                    pg = ('<w:pgSz w:w="16838" w:h="11906"'
                          ' w:orient="landscape"/>'
                          '<w:pgMar w:top="720" w:right="720"'
                          ' w:bottom="720" w:left="720" w:header="360"'
                          ' w:footer="360" w:gutter="0"/>')
                    xml, n = re.subn(r'<w:pgSz[^>]*/>(<w:pgMar[^>]*/>)?',
                                     pg, xml, count=1)
                    if not n:
                        # 默认 reference 的 sectPr 里没有 pgSz，插进去
                        # pandoc 3.x 是自闭合 <w:sectPr />，也要认
                        xml, n2 = re.subn(r'<w:sectPr\s*/>',
                                          '<w:sectPr>' + pg + '</w:sectPr>',
                                          xml, count=1)
                        if n2:
                            pass
                        elif '<w:sectPr>' in xml:
                            xml = xml.replace('<w:sectPr>',
                                              '<w:sectPr>' + pg, 1)
                        else:
                            xml = xml.replace(
                                '</w:body>',
                                '<w:sectPr>' + pg + '</w:sectPr></w:body>',
                                1)
                    data = xml.encode('utf-8')
                zout.writestr(item, data)
        return ref_path
    except Exception:
        return None


def _convert_html(html_text, assets, fmt, landscape=False):
    """组装好的 HTML（+手写 SVG 资产）→ docx/pdf 字节。
    返回 (bytes, None) 或 (None, 错误信息)，口径同 _convert_markdown。"""
    pandoc = _pandoc_bin()
    if not pandoc:
        return None, '服务器未安装 pandoc，暂不支持导出'
    tmpdir = tempfile.mkdtemp(prefix='zhiyu-export-')
    try:
        for name, data in assets.items():
            with open(os.path.join(tmpdir, name), 'wb') as f:
                f.write(data)
        html_path = os.path.join(tmpdir, 'note.html')
        with open(html_path, 'w', encoding='utf-8') as f:
            f.write(html_text)
        docx_path = os.path.join(tmpdir, 'note.docx')
        cmd = [pandoc, '-f', 'html', '-t', 'docx',
               '--resource-path', tmpdir, '-o', docx_path]
        if landscape:
            ref = _landscape_reference_doc(pandoc, tmpdir)
            if ref:
                cmd += ['--reference-doc', ref]
        cmd.append(html_path)
        try:
            p = subprocess.run(cmd, capture_output=True, text=True,
                               timeout=_EXPORT_CONVERT_TIMEOUT)
        except subprocess.TimeoutExpired:
            return None, '转换超时，请稍后重试'
        if p.returncode != 0 or not os.path.isfile(docx_path):
            detail = (p.stderr or p.stdout or '').strip()
            print('[export] pandoc 失败：', detail[-300:]); return None, '转换失败，请稍后重试'
        if fmt == 'docx':
            with open(docx_path, 'rb') as f:
                return f.read(), None
        soffice = os.environ.get('SOFFICE_BIN') or shutil.which('soffice')
        if not soffice:
            return None, '服务器未安装 LibreOffice，暂不支持导出 PDF'
        with _export_lock:
            try:
                p = subprocess.run(
                    [soffice, '--headless', '--norestore',
                     '-env:UserInstallation=file://' + os.path.join(tmpdir, 'profile'),
                     '--convert-to', 'pdf', '--outdir', tmpdir, docx_path],
                    capture_output=True, text=True, timeout=_EXPORT_CONVERT_TIMEOUT)
            except subprocess.TimeoutExpired:
                return None, '转换超时，请稍后重试'
        pdf_path = os.path.join(tmpdir, 'note.pdf')
        if p.returncode != 0 or not os.path.isfile(pdf_path):
            detail = (p.stderr or p.stdout or '').strip()
            print('[export] soffice 失败：', detail[-300:]); return None, '转换失败，请稍后重试'
        with open(pdf_path, 'rb') as f:
            return f.read(), None
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _export_with_mode(row, user, fmt, mode):
    """split/ink 两档：取手写侧组装 HTML 再转换。
    返回 (bytes, None) / (None, (错误信息, 状态码))。"""
    from export_ink import (fetch_export_ink, ink_only_html, ink_side_html,
                            split_html, strip_ink_anchors)
    ink_rows, bookmarks = fetch_export_ink(row['id'], row.get('user_id'), user)
    display_width = 460 if mode == 'split' else 640
    ink_html, assets = ink_side_html(ink_rows, bookmarks, display_width)
    if not ink_html:
        return None, ('这篇笔记还没有手写或书签，导不出这一档', 400)
    if mode == 'ink':
        html_text = ink_only_html(row.get('title') or '', ink_html)
        data, conv_err = _convert_html(html_text, assets, fmt)
    else:
        pandoc = _pandoc_bin()
        if not pandoc:
            return None, ('服务器未安装 pandoc，暂不支持导出', 503)
        tmpdir = tempfile.mkdtemp(prefix='zhiyu-export-')
        try:
            article_html, conv_err = _markdown_to_html(
                strip_ink_anchors(row.get('content') or ''), pandoc, tmpdir)
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)
        if conv_err:
            status = 503 if '未安装' in conv_err else 502
            return None, (conv_err, status)
        html_text = split_html(row.get('title') or '', article_html, ink_html)
        data, conv_err = _convert_html(html_text, assets, fmt, landscape=True)
    if conv_err:
        status = 503 if '未安装' in conv_err else 502
        return None, (conv_err, status)
    return data, None


@bp.route('/api/notes/<int:doc_id>/export', methods=['POST'])
@require_login
def note_export(doc_id, user=None):
    """导出 docx/pdf/pptx：权限校验复用 /download；转换失败原样透传；
    下载计数只在转换成功后 +1。
    mode 三档（00 §5.7 打印分栏）：不传/article=仅文章（旧行为不变），
    split=文章+手写分栏（A4 横向，左文章右手写+书签），ink=仅手写
    （错题本，正文不进文件）。split/ink 只支持 docx/pdf。"""
    fmt = (request.args.get('format') or '').strip().lower()
    if fmt not in _EXPORT_FORMATS:
        return jsonify({'error': 'format 参数须为 docx、pdf 或 pptx'}), 400
    mode = (request.args.get('mode') or 'article').strip().lower()
    if mode not in ('article', 'split', 'ink'):
        return jsonify({'error': 'mode 参数须为 article、split 或 ink'}), 400
    if mode != 'article' and fmt == 'pptx':
        return jsonify({'error': 'PPT 只能导文章，文章+手写分栏和仅手写请选 Word 或 PDF'}), 400
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    user = get_current_user()
    denied = _check_download_allowed(row, user)
    if denied:
        return denied
    content = row.get('content') or ''
    if mode != 'ink' and not content.strip():
        return jsonify({'error': '笔记正文为空，无法导出'}), 400
    if mode == 'article':
        data, conv_err = _convert_markdown(content, fmt)
        if conv_err:
            status = 503 if '未安装' in conv_err else 502
            return jsonify({'error': conv_err}), status
    else:
        data, mode_err = _export_with_mode(row, user, fmt, mode)
        if mode_err:
            return jsonify({'error': mode_err[0]}), mode_err[1]
    mime, ext = _EXPORT_FORMATS[fmt]
    conn = get_conn()
    try:
        bump_doc_count(conn, doc_id, 'downloads_count', 1)
        conn.commit()
    finally:
        conn.close()
    return send_file(
        io.BytesIO(data), mimetype=mime, as_attachment=True,
        download_name=_export_filename(
            (row.get('title') or '')
            + {'split': '（文章+手写）', 'ink': '（仅手写）'}.get(mode, ''),
            ext))

@bp.route('/api/notes/<int:doc_id>/read', methods=['POST'])
@require_login
def note_read(doc_id, user=None):
    """阅读时长上报：累计阅读时长；每满 60 秒得 1 知屿币（每日上限 60 币）"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    try:
        seconds = max(0, min(int(data.get('seconds', 0) or 0), 3600))
    except (TypeError, ValueError):
        seconds = 0
    if seconds <= 0:
        return jsonify({'success': True})
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO read_logs (user_id, doc_id, seconds) VALUES (%s, %s, %s)", (user['id'], doc_id, seconds))
            cur.execute("UPDATE users SET read_seconds = read_seconds + %s WHERE id=%s", (seconds, user['id']))
            # 当日已获阅读知屿币
            cur.execute("""SELECT COALESCE(SUM(delta),0) AS got FROM point_logs
                WHERE user_id=%s AND reason='read' AND DATE(created_at)=CURDATE()""", (user['id'],))
            got = cur.fetchone()['got']
            to_grant = min(seconds // 60, max(0, 60 - got))
            if to_grant > 0:
                grant_points(conn, user['id'], to_grant, 'read')
        conn.commit()
        return jsonify({'success': True, 'points_granted': to_grant})
    finally:
        conn.close()


# ── 整库备份（2026-12-27）：自己的笔记打包 zip 下载，manifest v2
# 含文件夹/标签/合集/封面；一键恢复见 routes/backup_routes.py。
# 只导本人未删除笔记（含私密），图片跟随。游客 401。
@bp.route('/api/export/backup', methods=['POST'])
@require_login
def export_backup(user=None):
    from datetime import datetime as _dt
    from backup_restore import build_backup_zip
    try:
        raw, _count = build_backup_zip(user['id'])
        stamp = _dt.now().strftime('%Y-%m-%d')
        return send_file(io.BytesIO(raw), mimetype='application/zip',
                         as_attachment=True,
                         download_name='知屿备份-%s.zip' % stamp)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '备份导出失败，请稍后再试'}), 500
