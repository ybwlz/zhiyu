# -*- coding: utf-8 -*-
"""用户主页 / 资料 / 头像封面 / 今日概览 / 知屿币 / 热力图"""
from flask import Blueprint, request, jsonify
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from werkzeug.security import check_password_hash

from config import FREE_AI_QUOTA, UPLOAD_FOLDER
from db import get_conn
from resource_read import use_resources
from quota import (check_quota, find_file_by_sha256, mime_for_ext,
                   normalize_storage_path, quota_exceeded_response,
                   register_file, release_file, sha256_bytes,
                   storage_path_to_url)
from auth import (CODE_RESEND, CODE_TTL, EMAIL_CODES, get_current_user,
                  get_current_viewer,
                  require_login, send_email_code)
from signed_uploads import sign_doc_row
from privacy import can_view_profile
from utils import (CANCELLED_USER_NAME, DOC_SELECT, RES_DOC_SELECT, mask_email,
                   author_levels, level_for_score, text_field,
                   viewer_sees_banned_author)

bp = Blueprint('users', __name__)


def _is_real_image(data):
    magic = data[:12]
    return (magic.startswith(b'\x89PNG\r\n\x1a\n')
            or magic.startswith(b'\xff\xd8\xff')
            or magic.startswith(b'GIF87a') or magic.startswith(b'GIF89a')
            or (magic[:4] == b'RIFF' and magic[8:12] == b'WEBP'))

# ── 头像历史 ─────────────────────────────────────────────
# user_avatars 表：kind='url'（自定义上传图，value=/uploads/... 路径）/
# kind='preset'（预置插画，value=下标字符串）。与 user_covers 同款思路：
# 用过的头像留一行，弹层里点一下就能换回。
AVATAR_HISTORY_LIMIT = 12


def _avatar_history_rows(cur, user_id, avatar=None, avatar_index=None):
    """本人头像历史（最近使用在前），带 current 标记。

    current 口径与客户端 ZyAvatar 一致：有自定义图时图生效，
    没图时才看预置下标。
    """
    cur.execute(
        "SELECT kind, value FROM user_avatars WHERE user_id=%s ORDER BY id DESC",
        (user_id,))
    rows = cur.fetchall()
    for r in rows:
        if r['kind'] == 'url':
            r['current'] = bool(avatar) and r['value'] == avatar
        else:
            r['current'] = (not avatar and avatar_index is not None
                            and r['value'] == str(avatar_index))
    return rows


def _record_avatar_history(cur, user_id, kind, value):
    """记一条头像历史：去重（删旧行重插 → 挪到最前），超上限删最旧的。

    被挤掉的 url 条目若不是当前头像，释放它的文件引用；还在历史里
    的不释放——换回去要能显示（口径同 user_covers 不释放旧封面）。
    """
    if not value:
        return
    cur.execute(
        "DELETE FROM user_avatars WHERE user_id=%s AND kind=%s AND value=%s",
        (user_id, kind, value))
    cur.execute(
        "INSERT INTO user_avatars (user_id, kind, value) VALUES (%s, %s, %s)",
        (user_id, kind, value))
    cur.execute(
        "SELECT id, kind, value FROM user_avatars WHERE user_id=%s ORDER BY id DESC",
        (user_id,))
    rows = cur.fetchall()
    if len(rows) <= AVATAR_HISTORY_LIMIT:
        return
    cur.execute("SELECT avatar FROM users WHERE id=%s", (user_id,))
    current = (cur.fetchone() or {}).get('avatar')
    for r in rows[AVATAR_HISTORY_LIMIT:]:
        cur.execute("DELETE FROM user_avatars WHERE id=%s", (r['id'],))
        if r['kind'] == 'url' and r['value'] != current:
            try:
                release_file(cur, r['value'])
            except Exception:
                pass


def _seed_current_avatar(cur, user_id):
    """把当前生效头像补进历史（历史功能上线前设的头像不在表里，
    换头像前先补记，免得换掉就找不回来）。"""
    cur.execute("SELECT avatar, avatar_index FROM users WHERE id=%s", (user_id,))
    row = cur.fetchone() or {}
    if row.get('avatar'):
        _record_avatar_history(cur, user_id, 'url', row['avatar'])
    elif row.get('avatar_index') is not None:
        _record_avatar_history(cur, user_id, 'preset', str(row['avatar_index']))

@bp.route('/api/users/by-key/<key>', methods=['GET'])
def user_by_key(key: str):
    """按对外 key（public_id）取用户；兼容旧链接（数字 id / 用户名）。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # id 只认纯数字 key：'123abc' 会被 MySQL 隐式转成 123
                # 误配到 id=123 的用户；public_id 优先于同名 username，
                # 免得撞名时 LIMIT 1 无序乱取。
                uid_key = int(key) if key.isdigit() and len(key) <= 18 else -1
                cur.execute(
                    "SELECT id FROM users WHERE public_id=%s OR username=%s"
                    " OR id=%s ORDER BY (public_id=%s) DESC,"
                    " (username=%s) DESC LIMIT 1",
                    (key, key, uid_key, key, key))
                r = cur.fetchone()
        finally:
            conn.close()
        if not r:
            return jsonify({'error': 'not_found'}), 404
        return user_profile(r['id'])
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

@bp.route('/api/users/<int:uid>', methods=['GET'])
def user_profile(uid):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, username, nickname, avatar, avatar_index, cover, bio, home_signature, interests, points, read_seconds, badge, avatar_frame, public_id, role,
                likes_public, favorites_public, search_visible, online_visible, read_receipts, annotations_public, profile_visible, following_public, dm_permission, gender, region, email, COALESCE(banned,0) AS banned,
                CAST(birthday AS CHAR) AS birthday,
                CAST(created_at AS CHAR) AS created_at,
                CAST(cancelled_at AS CHAR) AS cancelled_at FROM users WHERE id=%s""", (uid,))
            u = cur.fetchone()
            if not u:
                return jsonify({'error': 'not_found'}), 404
            if u.get('cancelled_at'):
                # 已注销账号的主页：只回注销状态，邮箱/简介/计数等个人信息一律不露
                return jsonify({
                    'id': u['id'], 'public_id': u['public_id'],
                    'nickname': CANCELLED_USER_NAME, 'cancelled': True,
                    'cancelled_at': u['cancelled_at'],
                    'username': '', 'avatar': None, 'avatar_index': None,
                    'cover': None, 'bio': None, 'home_signature': None, 'interests': None,
                    'points': 0, 'read_seconds': 0, 'badge': None, 'avatar_frame': None,
                    'role': u['role'], 'public_notes': 0, 'received_likes': 0,
                    'level': level_for_score(0),
                    'friends_count': 0, 'following_count': 0, 'followers_count': 0,
                    'is_following': False, 'is_followed_by': False,
                    'friend_state': '', 'friend_relation': 'none',
                })
            # 主页公开数（resources 切读：计数类）
            if use_resources():
                cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL AND visibility='public'", (uid,))
            else:
                cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND visibility='public' AND trashed_at IS NULL", (uid,))
            u['public_notes'] = cur.fetchone()['c']
            # 主页总数（resources 切读：计数类）
            if use_resources():
                cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL", (uid,))
            else:
                cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND trashed_at IS NULL", (uid,))
            u['total_notes'] = cur.fetchone()['c']
            # 隐私：他人访问时不暴露私有笔记数和邮箱
            viewer = get_current_viewer(uid)
            if not (viewer and viewer['id'] == uid):
                u.pop('total_notes', None)
                u.pop('email', None)
                u.pop('home_signature', None)
                # 性别/生日/地区编辑页明说「仅自己可见」：他人/游客
                # 一律遮蔽，不能只靠前端不展示、接口原样外露。
                for _k in ('gender', 'birthday', 'region'):
                    u[_k] = None
                # 主页不公开（2026-12-11）：他人只看得到名字与头像，
                # 简介/喜好/性别/地区/生日/封面/币/阅读时长一律不露
                u['profile_private'] = not u.get('profile_visible', 1)
                if not u.get('profile_visible', 1):
                    for _k in ('bio', 'interests', 'gender', 'region',
                               'birthday', 'cover', 'badge'):
                        u[_k] = None
                    u['points'] = 0
                    u['read_seconds'] = 0
            else:
                # 本人邮箱也只脱敏显示
                u['email'] = mask_email(u.get('email'))
                u['email_masked'] = u['email']
            # 主页被赞数（resources 切读：join resources 定归属）
            if use_resources():
                cur.execute("""SELECT COUNT(*) AS c FROM note_likes l
                JOIN resources r ON l.doc_id=r.id WHERE r.user_id=%s AND r.deleted_at IS NULL""", (uid,))
            else:
                cur.execute("""SELECT COUNT(*) AS c FROM note_likes l
                JOIN docs d ON l.doc_id=d.id WHERE d.user_id=%s AND d.trashed_at IS NULL""", (uid,))
            u['received_likes'] = cur.fetchone()['c']
            # 用户等级（QQ 式）：写笔记、被点赞、被收藏都涨经验
            u['level'] = author_levels(cur, [uid]).get(uid) or level_for_score(0)
            cur.execute("""SELECT COUNT(*) AS c FROM friendships WHERE (user_id=%s OR friend_id=%s) AND status='accepted'""", (uid, uid))
            u['friends_count'] = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) AS c FROM follows WHERE follower_id=%s", (uid,))
            u['following_count'] = cur.fetchone()['c']
            cur.execute("SELECT COUNT(*) AS c FROM follows WHERE followee_id=%s", (uid,))
            u['followers_count'] = cur.fetchone()['c']
            u['is_following'] = False
            u['is_followed_by'] = False
            # 与我的好友关系（他人主页加好友入口与发现页同口径）；游客/本人为空
            u['friend_state'] = ''
            # friend_relation 是规范值（none/pending_out/pending_in/friends），
            # App 重进主页显「已申请」认这个；friend_state 旧值保留给网页。
            u['friend_relation'] = 'self' if viewer and viewer['id'] == uid else 'none'
            if viewer and viewer['id'] != uid:
                cur.execute("SELECT user_id, status FROM friendships WHERE (user_id=%s AND friend_id=%s) OR (user_id=%s AND friend_id=%s)",
                            (viewer['id'], uid, uid, viewer['id']))
                fr = cur.fetchone()
                if fr:
                    u['friend_state'] = 'accepted' if fr['status'] == 'accepted' else ('outgoing' if fr['user_id'] == viewer['id'] else 'incoming')
                    u['friend_relation'] = 'friends' if fr['status'] == 'accepted' else ('pending_out' if fr['user_id'] == viewer['id'] else 'pending_in')
            if viewer:
                cur.execute("SELECT id FROM follows WHERE follower_id=%s AND followee_id=%s", (viewer['id'], uid))
                u['is_following'] = bool(cur.fetchone())
                cur.execute("SELECT id FROM follows WHERE follower_id=%s AND followee_id=%s", (uid, viewer['id']))
                u['is_followed_by'] = bool(cur.fetchone())
            if not viewer_sees_banned_author(viewer, uid):
                # 被封禁作者：公开内容对外隐藏，统计同口径归零（本人/站长仍可看）
                if u.get('banned'):
                    # 资料同口径遮蔽：简介/喜好/封面/徽章/币/阅读时长不外露
                    for _k in ('bio', 'interests', 'gender', 'region',
                               'birthday', 'cover', 'badge', 'avatar_frame'):
                        u[_k] = None
                    # 前端认 restricted 不摆必失败的关注/好友/消息按钮，
                    # 不直接下发 banned 状态（六走）
                    u['restricted'] = True
                    u['points'] = 0
                    u['read_seconds'] = 0
                    u['public_notes'] = 0
                    u['received_likes'] = 0
                    u['friends_count'] = 0
                    u['following_count'] = 0
                    u['followers_count'] = 0
                    u['level'] = level_for_score(0)
            if not (viewer and viewer['id'] == uid):
                # 主页公开关：计数与头像框也不露（列表/简介遮蔽了，数字不许漏底）；
                # 关注列表公开关：关注/粉丝计数同样遮蔽（列表本就隐藏）
                if not u.get('profile_visible', 1):
                    u['public_notes'] = 0
                    u['received_likes'] = 0
                    u['friends_count'] = 0
                    u['following_count'] = 0
                    u['followers_count'] = 0
                    u['avatar_frame'] = None
                    u['level'] = level_for_score(0)
                elif not u.get('following_public', 1):
                    u['following_count'] = 0
                    u['followers_count'] = 0
            # 头像历史只给本人（编辑资料页换头像用，他人看不到）
            if viewer and viewer['id'] == uid:
                u['avatar_history'] = _avatar_history_rows(
                    cur, uid, u.get('avatar'), u.get('avatar_index'))
            u['cancelled'] = False
            u.pop('cancelled_at', None)
            if not viewer_sees_banned_author(viewer, uid):
                u.pop('banned', None)
    finally:
        conn.close()
    return jsonify(u)

@bp.route('/api/users/<int:uid>/notes', methods=['GET'])
def user_notes(uid):
    """主页笔记：?scope=public（默认，公开）/ mine（自己的全部，仅本人）"""
    viewer = get_current_viewer(uid)
    scope = request.args.get('scope', 'public')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 主页笔记（resources 切读：resources JOIN docs 过渡形态）
            if scope == 'mine' and not (viewer and viewer['id'] == uid):
                return jsonify({'error': 'forbidden'}), 403
            if scope != 'mine' and not can_view_profile(cur, viewer['id'] if viewer else None, uid):
                return jsonify([])
            if scope != 'mine' and not viewer_sees_banned_author(viewer, uid):
                cur.execute("SELECT COALESCE(banned,0) AS banned FROM users WHERE id=%s", (uid,))
                _b = cur.fetchone()
                if _b and _b['banned']:
                    return jsonify([])
            if use_resources():
                if scope == 'mine':
                    cur.execute(RES_DOC_SELECT + ", LEFT(d.content, 200) AS excerpt FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON r.user_id=u.id WHERE r.user_id=%s AND r.deleted_at IS NULL ORDER BY r.updated_at DESC", (uid,))
                else:
                    cur.execute(RES_DOC_SELECT + ", LEFT(d.content, 200) AS excerpt FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON r.user_id=u.id WHERE r.user_id=%s AND r.visibility='public' AND r.deleted_at IS NULL ORDER BY r.updated_at DESC", (uid,))
            elif scope == 'mine':
                cur.execute(DOC_SELECT + ", LEFT(d.content, 200) AS excerpt FROM docs d LEFT JOIN users u ON d.user_id=u.id WHERE d.user_id=%s AND d.trashed_at IS NULL ORDER BY d.updated_at DESC", (uid,))
            else:
                cur.execute(DOC_SELECT + ", LEFT(d.content, 200) AS excerpt FROM docs d LEFT JOIN users u ON d.user_id=u.id WHERE d.user_id=%s AND d.visibility='public' AND d.trashed_at IS NULL ORDER BY d.updated_at DESC", (uid,))
            rows = cur.fetchall()
    finally:
        conn.close()
    for r in rows:
        sign_doc_row(r)
    return jsonify(rows)

def _fav_like_list(uid, table, public_col):
    """收藏/点赞列表（2026-12-26 遗留组：分页 + 失效明说）。

    - 不带 page/limit/size：旧形态原样返回数组（只含公开有效条目），
      App 现调用（listFavorites/listLiked 期望 List）不破。
    - 带分页参数：回 {items,total,page,limit,has_more}。本人看自己时
      失效条目（笔记已删/进回收站/转私密且非本人所作）也列出来并带
      unavailable=True + unavailable_reason=deleted|private，不给标题/
      摘要冒充正常条目，id 保留可取消收藏/点赞；别人看只含公开有效，
      total 也不含失效条目，不泄露。
    """
    # 看自己的列表时封禁账号仍算本人（同 get_current_viewer 口径）
    viewer = get_current_viewer(uid)
    is_self = bool(viewer and viewer['id'] == uid)
    paged = any(k in request.args for k in ('page', 'limit', 'size'))
    try:
        page = max(1, int(request.args.get('page') or 1))
    except (TypeError, ValueError):
        page = 1
    try:
        limit = min(50, max(1, int(request.args.get('limit')
                                   or request.args.get('size') or 20)))
    except (TypeError, ValueError):
        limit = 20
    include_unavailable = paged and is_self
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT {public_col} AS pub FROM users WHERE id=%s",
                        (uid,))
            row = cur.fetchone()
            if row and not row['pub'] and not is_self:
                return jsonify({'items': [], 'total': 0, 'page': page,
                                'limit': limit, 'has_more': False}
                               if paged else [])
            if not can_view_profile(cur, viewer['id'] if viewer else None, uid):
                return jsonify({'items': [], 'total': 0, 'page': page,
                                'limit': limit, 'has_more': False}
                               if paged else [])
            # 被封禁用户的收藏/点赞对外隐藏（本人/站长仍可看，同笔记口径）
            if not viewer_sees_banned_author(viewer, uid):
                cur.execute("SELECT COALESCE(banned,0) AS banned "
                            "FROM users WHERE id=%s", (uid,))
                _b = cur.fetchone()
                if _b and _b['banned']:
                    return jsonify({'items': [], 'total': 0, 'page': page,
                                    'limit': limit, 'has_more': False}
                                   if paged else [])
            # 已注销用户的收藏/点赞对外隐藏（主页只回注销状态，
            # 活动列表不能直查绕过，六走）
            if not is_self:
                cur.execute("SELECT cancelled_at FROM users WHERE id=%s",
                            (uid,))
                _c = cur.fetchone()
                if _c and _c['cancelled_at']:
                    return jsonify({'items': [], 'total': 0, 'page': page,
                                    'limit': limit, 'has_more': False}
                                   if paged else [])
            if use_resources():
                select = RES_DOC_SELECT
                from_sql = (f"FROM {table} a "
                            "LEFT JOIN resources r ON r.id=a.doc_id "
                            "LEFT JOIN docs d ON d.id=a.doc_id "
                            "LEFT JOIN users u ON u.id=r.user_id")
                alive = "r.id IS NOT NULL AND r.deleted_at IS NULL"
                vis, author_col = "r.visibility", "r.user_id"
                extra = (", a.doc_id AS _doc_id, r.deleted_at AS _deleted_at,"
                         " r.visibility AS _vis, r.user_id AS _author_id")
            else:
                select = DOC_SELECT
                from_sql = (f"FROM {table} a "
                            "LEFT JOIN docs d ON d.id=a.doc_id "
                            "LEFT JOIN users u ON u.id=d.user_id")
                alive = "d.id IS NOT NULL AND d.trashed_at IS NULL"
                vis, author_col = "d.visibility", "d.user_id"
                extra = (", a.doc_id AS _doc_id, d.trashed_at AS _deleted_at,"
                         " d.visibility AS _vis, d.user_id AS _author_id")
            if include_unavailable:
                where = "a.user_id=%s"
            elif is_self and paged:
                where = f"a.user_id=%s AND {alive} AND ({vis}='public' OR {author_col}=%s)"
            else:
                where = f"a.user_id=%s AND {alive} AND {vis}='public'"
            args = [uid] + ([uid] if (is_self and paged
                                      and not include_unavailable) else [])
            cur.execute(f"SELECT COUNT(*) AS c {from_sql} WHERE {where}", args)
            total = cur.fetchone()['c']
            sql = (select + ", LEFT(d.content, 200) AS excerpt" + extra +
                   f" {from_sql} WHERE {where} "
                   "ORDER BY a.created_at DESC, a.id DESC")
            if paged:
                sql += " LIMIT %s OFFSET %s"
                args = args + [limit, (page - 1) * limit]
            cur.execute(sql, args)
            rows = cur.fetchall()
    finally:
        conn.close()
    items = []
    for r in rows:
        doc_id = r.pop('_doc_id')
        deleted_at = r.pop('_deleted_at')
        vis = r.pop('_vis')
        author_id = r.pop('_author_id')
        gone = r.get('id') is None or deleted_at is not None
        private = (not gone and vis != 'public' and author_id != uid)
        if gone or private:
            items.append({
                'id': doc_id, 'title': '', 'excerpt': '',
                'unavailable': True,
                'unavailable_reason': 'deleted' if gone else 'private',
            })
            continue
        r['unavailable'] = False
        sign_doc_row(r)
        items.append(r)
    if not paged:
        return jsonify(items)
    return jsonify({'items': items, 'total': total, 'page': page,
                    'limit': limit,
                    'has_more': page * limit < total})


@bp.route('/api/users/<int:uid>/favorites', methods=['GET'])
def user_favorites(uid):
    """TA 收藏的笔记（用户关闭收藏公开则他人不可见；分页见 _fav_like_list）"""
    return _fav_like_list(uid, 'note_favorites', 'favorites_public')


@bp.route('/api/users/<int:uid>/likes', methods=['GET'])
def user_likes(uid):
    """TA 点赞的笔记（用户关闭点赞公开则他人不可见；分页见 _fav_like_list）"""
    return _fav_like_list(uid, 'note_likes', 'likes_public')


@bp.route('/api/user/profile', methods=['PUT'])
@require_login
def update_profile(user=None):
    data = request.get_json(silent=True) or {}
    # 文字字段传了非字符串（数字/列表/字典）明说 400，不 500、
    # 也不当空串把原资料悄悄清掉。
    for _f in ('nickname', 'bio', 'home_signature', 'interests', 'avatar',
               'gender', 'birthday', 'region'):
        if data.get(_f) is not None and not isinstance(data.get(_f), str):
            return jsonify({'error': '资料要是文字，核对一下再保存'}), 400
    # 隐私开关只认布尔/0/1：字符串 "false" 以前会被当真值打开还报成功
    for _f in ('likes_public', 'favorites_public', 'search_visible',
               'online_visible', 'read_receipts', 'annotations_public',
               'profile_visible', 'following_public'):
        _v = data.get(_f)
        if _v is not None and not (isinstance(_v, bool)
                                   or (isinstance(_v, int) and _v in (0, 1))):
            return jsonify({'error': '隐私开关只能是开或关，刷新后再试'}), 400
    if data.get('dm_permission') is not None and \
            data.get('dm_permission') not in ('all', 'followers', 'none'):
        return jsonify({'error': '私信权限不对，刷新后再选一次'}), 400
    if data.get('nickname') is not None:
        _nick = data['nickname'].strip()
        if _nick and not (2 <= len(_nick) <= 32):
            return jsonify({'error': '昵称要 2–32 个字符'}), 400
    # 超长/非法值明说 400，不静默截断或保留旧值还报成功（六走）
    for _f, _max, _label in (('bio', 200, '简介'), ('home_signature', 40, '签名'),
                             ('interests', 200, '兴趣'), ('region', 64, '地区')):
        if data.get(_f) is not None and len(data[_f].strip()) > _max:
            return jsonify({'error': '%s最多 %d 个字，删掉一些再保存' % (_label, _max)}), 400
    if data.get('gender') is not None and data['gender'].strip() not in ('', '男', '女', '保密'):
        return jsonify({'error': '性别不对，刷新后再选一次'}), 400
    if data.get('avatar_index') is not None:
        _ai = data['avatar_index']
        if isinstance(_ai, bool) or not isinstance(_ai, int) or not (0 <= _ai <= 5):
            return jsonify({'error': '头像不对，刷新后再选一次'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 未传的字段保持原值（避免只改隐私时清空资料）
            cur.execute("SELECT nickname, bio, home_signature, interests, avatar, avatar_index, likes_public, favorites_public, search_visible, online_visible, read_receipts, annotations_public, profile_visible, following_public, dm_permission, gender, birthday, region FROM users WHERE id=%s", (user['id'],))
            row = cur.fetchone()
            if data.get('nickname') is not None and not (data.get('nickname') or '').strip():
                return jsonify({'error': '昵称不能为空'}), 400
            nickname = row['nickname'] if data.get('nickname') is None else (data.get('nickname') or '').strip()[:32]
            bio = row['bio'] if data.get('bio') is None else ((data.get('bio') or '').strip()[:200] or None)
            # 主页签名：未传保持原值，传空串清空（回默认鼓励句轮换），上限 40 字
            home_signature = row['home_signature'] if data.get('home_signature') is None else ((data.get('home_signature') or '').strip()[:40] or None)
            interests = row['interests'] if data.get('interests') is None else ((data.get('interests') or '').strip()[:200] or None)
            avatar = row['avatar'] if data.get('avatar') is None else ((data.get('avatar') or '').strip()[:255] or None)
            # 头像只能是本人上传/历史里的（同 apply 口径）：任意填他人
            # 路径或外链会冒用头像、让访客加载外链图，还能删历史释放
            # 他人文件引用（六走）。清空与保持原值放行。
            if avatar and avatar != row['avatar']:
                cur.execute("SELECT id FROM user_avatars WHERE user_id=%s"
                            " AND kind='url' AND value=%s",
                            (user['id'], avatar))
                if not cur.fetchone():
                    return jsonify({'error': '该头像不属于你'}), 403
            # 选中的默认头像插画下标：只接受 0-5 的整数，非法值直接丢弃、保持原值
            avatar_index = row['avatar_index']
            if data.get('avatar_index') is not None:
                avatar_index = data['avatar_index']
            likes_public = row['likes_public'] if data.get('likes_public') is None else (1 if data.get('likes_public') else 0)
            favorites_public = row['favorites_public'] if data.get('favorites_public') is None else (1 if data.get('favorites_public') else 0)
            # 隐私全面化字段：未传保持原值（老客户端不传也不清）
            def _flag(name):
                return row[name] if data.get(name) is None else (1 if data.get(name) else 0)
            search_visible = _flag('search_visible')
            online_visible = _flag('online_visible')
            read_receipts = _flag('read_receipts')
            annotations_public = _flag('annotations_public')
            profile_visible = _flag('profile_visible')
            following_public = _flag('following_public')
            dm_permission = row['dm_permission'] or 'all'
            if data.get('dm_permission') in ('all', 'followers', 'none'):
                dm_permission = data['dm_permission']
            # 个人信息（编辑资料页新增；非法值直接丢弃、保持原值）
            gender = row['gender'] if data.get('gender') is None else ((data.get('gender') or '').strip() or None)
            birthday = row['birthday'] if data.get('birthday') is None else ((data.get('birthday') or '').strip() or None)
            if birthday is not None:
                # 非法/未来生日明说 400，不假装保存成功却悄悄保留旧值
                try:
                    birthday = str(birthday)[:10]
                    y, m, d = (int(x) for x in birthday.split('-'))
                    born = datetime(y, m, d)
                    if y < 1900 or born.date() > datetime.now().date():
                        raise ValueError
                except Exception:
                    return jsonify({'error': '生日不对：不能晚于今天，核对一下再保存'}), 400
            region = row['region'] if data.get('region') is None else ((data.get('region') or '').strip()[:64] or None)
            cur.execute("UPDATE users SET nickname=%s, bio=%s, home_signature=%s, interests=%s, avatar=%s, avatar_index=%s, likes_public=%s, favorites_public=%s, search_visible=%s, online_visible=%s, read_receipts=%s, annotations_public=%s, profile_visible=%s, following_public=%s, dm_permission=%s, gender=%s, birthday=%s, region=%s WHERE id=%s",
                        (nickname, bio, home_signature, interests, avatar, avatar_index, likes_public, favorites_public, search_visible, online_visible, read_receipts, annotations_public, profile_visible, following_public, dm_permission, gender, birthday, region, user['id']))
            # 头像历史：头像/预置有变时，先把旧的有效头像补进历史，
            # 再记下这次新用的（没变的重复提交不记，靠 _record 去重兜底）
            changed_avatar = avatar != row['avatar']
            changed_index = (data.get('avatar_index') is not None
                             and avatar_index != row['avatar_index'])
            if changed_avatar or changed_index:
                if row['avatar']:
                    _record_avatar_history(cur, user['id'], 'url', row['avatar'])
                elif row['avatar_index'] is not None:
                    _record_avatar_history(cur, user['id'], 'preset', str(row['avatar_index']))
                if changed_avatar and avatar:
                    _record_avatar_history(cur, user['id'], 'url', avatar)
                if changed_index:
                    _record_avatar_history(cur, user['id'], 'preset', str(avatar_index))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'home_signature': home_signature,
                    'likes_public': likes_public,
                    'favorites_public': favorites_public,
                    'search_visible': search_visible,
                    'online_visible': online_visible,
                    'read_receipts': read_receipts,
                    'annotations_public': annotations_public,
                    'profile_visible': profile_visible,
                    'following_public': following_public,
                    'dm_permission': dm_permission})

@bp.route('/api/user/avatar', methods=['POST'])
@require_login
def upload_avatar(user=None):
    """头像上传（multipart file=avatar），存 uploads/avatars/，返回访问路径"""
    file = request.files.get('avatar')
    if not file or not file.filename:
        return jsonify({'error': 'bad_request'}), 400
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
        return jsonify({'error': '仅支持图片格式'}), 400
    # 头像大小限制 2MB（先读流校验再落盘，防超大文件）
    data = file.read()
    if len(data) > 2 * 1024 * 1024:
        return jsonify({'error': '头像图片不能超过 2MB'}), 400
    if not data or not _is_real_image(data):
        return jsonify({'error': '仅支持图片格式'}), 400
    # 配额接线：内容哈希去重；新内容先查配额再落盘；替换后释放旧头像引用
    digest = sha256_bytes(data)
    mime = mime_for_ext(ext)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT avatar FROM users WHERE id=%s", (user['id'],))
            old_avatar = (cur.fetchone() or {}).get('avatar')
            dup = find_file_by_sha256(cur, digest)
            if dup and normalize_storage_path(old_avatar) == dup['storage_path']:
                # 与当前头像同一文件：空操作，不加引用、不释放
                path = old_avatar
            elif dup:
                register_file(cur, user['id'], digest, len(data), mime,
                              dup['storage_path'])
                path = storage_path_to_url(dup['storage_path'])
            else:
                over = check_quota(cur, user['id'], len(data))
                if over:
                    return quota_exceeded_response(*over)
                avatar_dir = os.path.join(UPLOAD_FOLDER, 'avatars')
                os.makedirs(avatar_dir, exist_ok=True)
                fname = f"u{user['id']}_{secrets.token_hex(6)}{ext}"
                rel = f"avatars/{fname}"
                with open(os.path.join(avatar_dir, fname), 'wb') as f:
                    f.write(data)
                register_file(cur, user['id'], digest, len(data), mime, rel)
                path = f"/uploads/avatars/{fname}"
            if path != old_avatar:
                # 换图前把旧的有效头像补进历史；旧图只要还在历史里
                # 就不释放文件（换回去要能显示），被挤出历史时由
                # _record_avatar_history 释放。
                _seed_current_avatar(cur, user['id'])
                cur.execute("UPDATE users SET avatar=%s WHERE id=%s", (path, user['id']))
            _record_avatar_history(cur, user['id'], 'url', path)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'avatar': path})

@bp.route('/api/user/avatars', methods=['GET'])
@require_login
def user_avatar_history(user=None):
    # 本人头像历史（最近使用在前），current 标记当前生效项
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT avatar, avatar_index FROM users WHERE id=%s", (user['id'],))
            me = cur.fetchone() or {}
            rows = _avatar_history_rows(
                cur, user['id'], me.get('avatar'), me.get('avatar_index'))
    finally:
        conn.close()
    return jsonify({'avatars': rows})

@bp.route('/api/user/avatar/apply', methods=['POST'])
@require_login
def apply_avatar(user=None):
    # 应用一个历史头像或预置插画：preset 要清掉自定义图（不然预置
    # 永远压不过自定义图，选了跟没选一样）；url 必须是本人历史里
    # 的（防拿别人的图路径乱填），口径同 /api/user/cover/apply。
    data = request.get_json(silent=True) or {}
    kind = text_field(data, 'kind').strip()
    value = str(data.get('value') or '').strip()[:255]
    if kind == 'preset':
        try:
            idx = int(value)
        except (TypeError, ValueError):
            return jsonify({'error': 'bad_request'}), 400
        if not (0 <= idx <= 5):
            return jsonify({'error': 'bad_request'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                _seed_current_avatar(cur, user['id'])
                cur.execute("UPDATE users SET avatar=NULL, avatar_index=%s WHERE id=%s",
                            (idx, user['id']))
                _record_avatar_history(cur, user['id'], 'preset', str(idx))
            conn.commit()
        finally:
            conn.close()
        return jsonify({'success': True, 'avatar': None, 'avatar_index': idx})
    if kind == 'url':
        if not value:
            return jsonify({'error': 'bad_request'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM user_avatars WHERE user_id=%s AND kind='url' AND value=%s",
                            (user['id'], value))
                if not cur.fetchone():
                    return jsonify({'error': '该头像不属于你'}), 403
                _seed_current_avatar(cur, user['id'])
                cur.execute("UPDATE users SET avatar=%s WHERE id=%s",
                            (value, user['id']))
                _record_avatar_history(cur, user['id'], 'url', value)
            conn.commit()
        finally:
            conn.close()
        return jsonify({'success': True, 'avatar': value})
    return jsonify({'error': 'bad_request'}), 400

@bp.route('/api/user/avatar/history', methods=['DELETE'])
@require_login
def delete_avatar_history(user=None):
    # 删一条头像历史：只删 user_avatars 的行，不动 users 当前头像——
    # 删的正好是当前头像时，当前头像照常生效，只是历史里不再有它。
    # url 条目不是当前头像时释放一次文件引用（口径同 _record_avatar_
    # history 超限挤出条目时的释放）；是当前头像时文件还被
    # users.avatar 引用着，不释放。
    data = request.get_json(silent=True) or {}
    kind = text_field(data, 'kind').strip()
    value = str(data.get('value') or '').strip()[:255]
    if kind not in ('url', 'preset') or not value:
        return jsonify({'error': 'bad_request'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM user_avatars WHERE user_id=%s AND kind=%s AND value=%s",
                (user['id'], kind, value))
            if cur.rowcount == 0:
                conn.rollback()
                return jsonify({'error': 'not_found'}), 404
            if kind == 'url':
                cur.execute("SELECT avatar FROM users WHERE id=%s",
                            (user['id'],))
                current = (cur.fetchone() or {}).get('avatar')
                if value != current:
                    try:
                        release_file(cur, value)
                    except Exception:
                        pass
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

@bp.route('/api/user/cover', methods=['POST'])
@require_login
def upload_cover(user=None):
    # 主页背景上传（multipart file=cover），存 uploads/covers/，返回访问路径
    file = request.files.get('cover')
    if not file or not file.filename:
        return jsonify({'error': 'bad_request'}), 400
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ('.jpg', '.jpeg', '.png', '.gif', '.webp'):
        return jsonify({'error': '仅支持图片格式'}), 400
    # 封面大小限制 5MB（先读流校验再落盘，防超大文件）
    data = file.read()
    if len(data) > 5 * 1024 * 1024:
        return jsonify({'error': '封面图片不能超过 5MB'}), 400
    if not data or not _is_real_image(data):
        return jsonify({'error': '仅支持图片格式'}), 400
    # 配额接线：内容哈希去重；新内容先查配额再落盘。
    # 注意：旧封面不释放——user_covers 历史仍引用它（换回历史背景要能读到）。
    digest = sha256_bytes(data)
    mime = mime_for_ext(ext)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            dup = find_file_by_sha256(cur, digest)
            if dup:
                # 内容已存过：只加引用（user_covers 将新增一行指向同一文件）
                register_file(cur, user['id'], digest, len(data), mime,
                              dup['storage_path'])
                path = storage_path_to_url(dup['storage_path'])
            else:
                over = check_quota(cur, user['id'], len(data))
                if over:
                    return quota_exceeded_response(*over)
                cover_dir = os.path.join(UPLOAD_FOLDER, 'covers')
                os.makedirs(cover_dir, exist_ok=True)
                fname = "u" + str(user['id']) + "_" + secrets.token_hex(6) + ext
                rel = "covers/" + fname
                with open(os.path.join(cover_dir, fname), 'wb') as f:
                    f.write(data)
                register_file(cur, user['id'], digest, len(data), mime, rel)
                path = "/uploads/covers/" + fname
            cur.execute('UPDATE users SET cover=%s WHERE id=%s', (path, user['id']))
            cur.execute('SELECT id FROM user_covers WHERE user_id=%s AND cover=%s', (user['id'], path))
            if not cur.fetchone():
                cur.execute('INSERT INTO user_covers (user_id, cover) VALUES (%s, %s)', (user['id'], path))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'cover': path})

@bp.route('/api/user/covers', methods=['GET'])
@require_login
def user_cover_history(user=None):
    # QQ 风格：返回该用户全部历史背景，current 标记当前生效项
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT cover, CAST(created_at AS CHAR) AS created_at FROM user_covers WHERE user_id=%s ORDER BY id DESC', (user['id'],))
            rows = cur.fetchall()
            cur.execute('SELECT cover FROM users WHERE id=%s', (user['id'],))
            current = (cur.fetchone() or {}).get('cover')
    finally:
        conn.close()
    for r in rows:
        r['current'] = (r['cover'] == current)
    return jsonify({'covers': rows})

@bp.route('/api/user/cover/apply', methods=['POST'])
@require_login
def apply_cover(user=None):
    # 应用历史背景或系统预设背景
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('cover'), str):
        return jsonify({'error': 'bad_request'}), 400
    cover = data['cover'].strip()[:255]
    if not cover:
        return jsonify({'error': 'bad_request'}), 400
    # 预设只认单层图片文件名：startswith 放行 '../' 穿越与 ?query，
    # 存进 cover 后浏览器归一化就能指到 presets 之外的路径。
    allowed = bool(re.fullmatch(
        r'/uploads/presets/[A-Za-z0-9_-]+\.(?:png|jpg|jpeg|gif|webp)', cover))
    if not allowed:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute('SELECT id FROM user_covers WHERE user_id=%s AND cover=%s', (user['id'], cover))
                allowed = bool(cur.fetchone())
        finally:
            conn.close()
    if not allowed:
        return jsonify({'error': '该背景不属于你'}), 403
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('UPDATE users SET cover=%s WHERE id=%s', (cover, user['id']))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'cover': cover})

@bp.route('/api/user/cover/reset', methods=['POST'])
@require_login
def reset_cover(user=None):
    # 恢复为初始背景（无 cover，显示系统默认渐变）
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute('UPDATE users SET cover=NULL WHERE id=%s', (user['id'],))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

@bp.route('/api/user/cancel-account/send-code', methods=['POST'])
@require_login
def cancel_account_send_code(user=None):
    """无密码账号注销发码：验证码发到本人绑定邮箱（服务端取真实邮箱）。

    网页/App 拿到的本人邮箱一律脱敏，前端没法自己调 send-code
    （旧流程永远报「联系管理员」）；这里登录后由服务端发。
    有密码的账号明说用密码确认，不发码。
    """
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash, email FROM users WHERE id=%s", (user['id'],))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return jsonify({'error': '账号不存在'}), 400
    if row['password_hash']:
        return jsonify({'error': '你的账号设过密码，注销时输入登录密码确认就行'}), 400
    mail = (row['email'] or '').strip().lower()
    if not mail:
        return jsonify({'error': '账号没绑邮箱又没密码，注销要联系管理员'}), 400
    now = datetime.now()
    prev = EMAIL_CODES.get(mail)
    if prev and prev['last_sent'] and now - prev['last_sent'] < CODE_RESEND:
        return jsonify({'error': '发送太频繁，请 60 秒后再试'}), 429
    code = f'{secrets.randbelow(1000000):06d}'
    EMAIL_CODES[mail] = {'code': code, 'expires': now + CODE_TTL, 'last_sent': now}
    sent = send_email_code(mail, code)
    if not sent:
        EMAIL_CODES.pop(mail, None)
        return jsonify({'error': '验证码没发出去，稍后再试'}), 502
    return jsonify({'success': True, 'email': mask_email(mail)})


@bp.route('/api/user/cancel-account', methods=['POST'])
@require_login
def cancel_account(user=None):
    """账号注销（软注销）：二次确认后打标、令牌全失效，内容不删。

    二次确认口径：账号设过密码 → 验密码（字段 password，兼容改密接口的
    old_password 字段名）；没设过密码（验证码注册的账号）→ 验本人邮箱
    验证码（字段 code，与 /api/auth/send-code 共用 EMAIL_CODES）。
    执行后：users.cancelled_at 打标；tokens 全删、mcp_tokens 置
    revoked_at（get_current_user 对已注销账号一律返回未登录，兜底漏网
    令牌）；密码/验证码登录都回明确的「已注销」错误。公开内容保留、
    作者展示「已注销用户」（utils 里 CASE 表达式收口）；私密
    内容保留在库里但任何接口不可达；物理清理由后续定期任务做。
    """
    data = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT password_hash, email FROM users WHERE id=%s", (user['id'],))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '账号不存在'}), 400
            if row['password_hash']:
                password = text_field(data, 'password') or \
                    text_field(data, 'old_password')
                if not password or not check_password_hash(row['password_hash'], password):
                    return jsonify({'error': '密码不正确'}), 400
            else:
                code = text_field(data, 'code').strip()
                mail = (row['email'] or '').strip().lower()
                rec = EMAIL_CODES.get(mail)
                if (not code or not rec or rec['expires'] < datetime.now()
                        or not hmac.compare_digest(rec['code'], code)):
                    return jsonify({'error': '邮箱验证码不正确'}), 400
                EMAIL_CODES.pop(mail, None)
            cur.execute("UPDATE users SET cancelled_at=NOW() WHERE id=%s AND cancelled_at IS NULL",
                        (user['id'],))
            cur.execute("DELETE FROM tokens WHERE user_id=%s", (user['id'],))
            cur.execute("UPDATE mcp_tokens SET revoked_at=NOW() WHERE user_id=%s AND revoked_at IS NULL",
                        (user['id'],))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

@bp.route('/api/user/today', methods=['GET'])
@require_login
def user_today(user=None):
    """今日概览：今日阅读分钟、AI 已用/额度、知屿币"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT points, ai_used, ai_quota_bonus FROM users WHERE id=%s", (user['id'],))
            u = cur.fetchone()
            _today_cn = datetime.now(timezone(timedelta(hours=8))).date()
            cur.execute("""SELECT COALESCE(SUM(seconds), 0) AS secs FROM read_logs
                           WHERE user_id=%s
                           AND DATE(CONVERT_TZ(created_at,'+00:00','+08:00')) = %s""",
                        (user['id'], str(_today_cn)))
            today_read = cur.fetchone()['secs'] or 0
    finally:
        conn.close()
    return jsonify({
        'points': u['points'],
        'ai_used': u['ai_used'],
        'ai_quota': FREE_AI_QUOTA + (u['ai_quota_bonus'] or 0),
        'today_read_min': int(today_read) // 60,
    })

@bp.route('/api/user/points', methods=['GET'])
@require_login
def user_points(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT points FROM users WHERE id=%s", (user['id'],))
            total = cur.fetchone()['points']
            cur.execute("""SELECT delta, reason, CAST(created_at AS CHAR) AS created_at
                FROM point_logs WHERE user_id=%s ORDER BY created_at DESC, id DESC LIMIT 50""", (user['id'],))
            logs = cur.fetchall()
    finally:
        conn.close()
    return jsonify({'points': total, 'logs': logs})

# ── 学习热力图：最近 N 天阅读时长（本人及他人主页展示，需登录） ──
@bp.route('/api/user/heatmap', methods=['GET'])
@require_login
def user_heatmap(user=None):
    # 他人主页也展示热力图（产品需求）；但主页不公开时不许绕过
    # 看 TA 的阅读活动（口径同 user_notes / can_view_profile）。
    raw_uid = request.args.get('uid')
    if raw_uid is None or raw_uid == '':
        uid = user['id']
    elif raw_uid.isdigit() and len(raw_uid) <= 18 and int(raw_uid) > 0:
        uid = int(raw_uid)
    else:
        # 非法 uid 明说 400，不悄悄当成本人（会把自己的数据
        # 冒充成 TA 的展示在他人主页上）
        return jsonify({'error': 'bad_request'}), 400
    days = 90
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not can_view_profile(cur, user['id'], uid):
                return jsonify({'days': days, 'data': []})
            # 被封禁用户的阅读活动对外隐藏（本人/站长仍可看）
            if not viewer_sees_banned_author(user, uid):
                cur.execute("SELECT COALESCE(banned,0) AS banned "
                            "FROM users WHERE id=%s", (uid,))
                _b = cur.fetchone()
                if _b and _b['banned']:
                    return jsonify({'days': days, 'data': []})
            # 已注销用户的阅读活动对外隐藏（六走，同收藏/点赞口径）
            if uid != user['id']:
                cur.execute("SELECT cancelled_at FROM users WHERE id=%s",
                            (uid,))
                _c = cur.fetchone()
                if _c and _c['cancelled_at']:
                    return jsonify({'days': days, 'data': []})
            # 日期按东八区算（created_at 存 UTC 墙钟，同 achievements
            # 口径）：不转的话凌晨阅读记到昨天格子（六走）。
            # 90 天含今天：起点是 89 天前。
            _today_cn = datetime.now(timezone(timedelta(hours=8))).date()
            _start_cn = _today_cn - timedelta(days=days - 1)
            cur.execute("""SELECT DATE(CONVERT_TZ(created_at,'+00:00','+08:00')) AS d,
                SUM(seconds) AS secs, COUNT(*) AS cnt
                FROM read_logs WHERE user_id=%s
                AND DATE(CONVERT_TZ(created_at,'+00:00','+08:00')) BETWEEN %s AND %s
                GROUP BY d""", (uid, str(_start_cn), str(_today_cn)))
            rows = cur.fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        out.append({'date': str(r['d']), 'seconds': int(r['secs'] or 0), 'count': int(r['cnt'] or 0)})
    return jsonify({'days': days, 'data': out})
