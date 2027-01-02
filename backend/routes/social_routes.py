# -*- coding: utf-8 -*-
"""通知 / 好友 / 关注"""
from flask import Blueprint, request, jsonify
import pymysql

from db import get_conn
from resource_read import use_resources
from auth import get_current_user, require_login
from utils import notify
from privacy import can_view_follow_list
from notification_prefs import CATEGORIES, get_prefs, save_prefs, disabled_types

bp = Blueprint('social', __name__)

# 通知类型白名单（列表 types 筛选与已读 types 范围共用同一口径）。
# mention：评论/群聊 @人时生成（mentions.py），归「评论与回复」偏好类。
KNOWN_NOTI_TYPES = {'like', 'favorite', 'comment', 'reply', 'mention', 'message',
                    'friend_request', 'friend_accepted', 'follow', 'series_update',
                    'doc_update', 'doc_cited', 'digest', 'admin_notice',
                    'admin_coins', 'redeem', 'import_done', 'import_failed'}

# 规范六类（2026-12-29 契约核补）：unread_by_type 的 key 是原始 type，
# App 按 admin_notice/system/... 认「系统」类，认不出 admin_coins（发币）
# 与 redeem（兑换），会把这两类未读算进互动。补 unread_by_category 六个
# 规范 key，与网页通知中心六 tab 同一分区（不重叠、求和=全量未读）；
# unread_by_type 原样保留，不加别名键（网页「全部」徽标按值求和，
# 加别名会双计）。不认识的旧 type 归 updates，不冒充系统。
NOTI_CATEGORIES = {
    'like': ('like', 'favorite'),
    'comment': ('comment', 'reply', 'mention'),
    'friend': ('friend_request', 'friend_accepted', 'follow'),
    'message': ('message',),
    'updates': ('series_update', 'doc_update', 'doc_cited', 'digest',
                'import_done', 'import_failed'),
    'system': ('admin_notice', 'admin_coins', 'redeem'),
}
_TYPE_TO_NOTI_CATEGORY = {t: c for c, types in NOTI_CATEGORIES.items()
                          for t in types}


def _clean_types(raw):
    """types 入参归一：数组或逗号串 → 已知类型列表（去重保序）。
    没传返回 None；传了但全不认识返回 []（调用方明说/回空，不回全部）。"""
    if raw is None:
        return None
    if isinstance(raw, str):
        parts = raw.split(',')
    elif isinstance(raw, list):
        parts = [str(v) for v in raw]
    else:
        return []
    out = []
    for t in parts:
        t = t.strip()
        if t in KNOWN_NOTI_TYPES and t not in out:
            out.append(t)
    return out

@bp.route('/api/notifications', methods=['GET'])
@require_login
def notifications_list(user=None):
    # 分页：通知中心查看更多用；面板不传参仍是最近 30 条。
    # 以前写死 LIMIT 30，第 31 条起永远看不到，全部已读还会把没见过的也清掉。
    try:
        limit = min(max(int(request.args.get('limit', 30)), 1), 100)
        offset = max(int(request.args.get('offset', 0)), 0)
    except (TypeError, ValueError):
        return jsonify({'error': '分页参数不对'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 关掉的类别不显（旧通知不删，重新打开还在；生成侧也已拦截）
            hidden = disabled_types(get_prefs(cur, user['id']))
            hide_sql = ''
            hide_args = []
            if hidden:
                hide_sql = ' AND n.type NOT IN (' + ','.join(['%s'] * len(hidden)) + ')'
                hide_args = list(hidden)
            # 分类筛选（通知中心）：types=like,favorite，只认已知类型。
            # mention 由评论/群聊 @人生成（mentions.py），
            # App「提到我」类传 types=mention 只回这类。
            # 带 types 时 unread 只数该 types（App 互动 tab 不再客户端扣账）；
            # 不带 types 旧口径不变。types 传了但全不认识：回空，不回全部。
            base_hide_sql, base_hide_args = hide_sql, list(hide_args)
            raw_types = request.args.get('types')
            want = [t for t in (raw_types or '').split(',') if t in KNOWN_NOTI_TYPES]
            if raw_types:
                if want:
                    hide_sql += ' AND n.type IN (' + ','.join(['%s'] * len(want)) + ')'
                    hide_args += want
                else:
                    hide_sql += ' AND 1=0'
            unread_hide_sql, unread_hide_args = hide_sql, list(hide_args)
            # 通知附带的笔记 public_id/标题（resources 切读：JOIN 过渡形态）
            if use_resources():
                # 笔记转私密/进回收站后，非作者的被 @ 者不再看到标题与
                # public_id（标题泄露+点开吃 403）；作者自己的通知照常带。
                vis = "(d.user_id=%s OR (d.visibility<>'private' AND d.trashed_at IS NULL))"
                cur.execute("""SELECT n.id, n.type, n.doc_id, n.actor_id,
                CASE WHEN """ + vis + """ THEN d.public_id END AS public_id, n.is_read, n.extra, CAST(n.created_at AS CHAR) AS created_at,
                CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar_index AS author_avatar_index, u.public_id AS actor_public_id,
                CASE WHEN """ + vis + """ THEN r.title END AS doc_title
                FROM notifications n
                LEFT JOIN users u ON n.actor_id=u.id
                LEFT JOIN resources r ON n.doc_id=r.id AND r.deleted_at IS NULL
                LEFT JOIN docs d ON d.id=r.id
                WHERE n.user_id=%s""" + hide_sql + " ORDER BY n.created_at DESC, n.id DESC LIMIT %s OFFSET %s", [user['id'], user['id'], user['id']] + hide_args + [limit + 1, offset])
            else:
                vis = "(d.user_id=%s OR (d.visibility<>'private' AND d.trashed_at IS NULL))"
                cur.execute("""SELECT n.id, n.type, n.doc_id, n.actor_id,
                CASE WHEN """ + vis + """ THEN d.public_id END AS public_id, n.is_read, n.extra, CAST(n.created_at AS CHAR) AS created_at,
                CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.username, u.avatar_index AS author_avatar_index, u.public_id AS actor_public_id,
                CASE WHEN """ + vis + """ THEN d.title END AS doc_title
                FROM notifications n
                LEFT JOIN users u ON n.actor_id=u.id
                LEFT JOIN docs d ON n.doc_id=d.id
                WHERE n.user_id=%s""" + hide_sql + " ORDER BY n.created_at DESC, n.id DESC LIMIT %s OFFSET %s", [user['id'], user['id'], user['id']] + hide_args + [limit + 1, offset])
            rows = cur.fetchall()
            has_more = len(rows) > limit
            rows = rows[:limit]
            unread_sql = "SELECT COUNT(*) AS c FROM notifications n WHERE n.user_id=%s AND n.is_read=0" + unread_hide_sql
            cur.execute(unread_sql, [user['id']] + unread_hide_args)
            unread = cur.fetchone()['c']
            # tab 徽标按类数：全量口径（不跟 types 筛选走，切 tab 不跳数；
            # 只排除偏好关掉的类，与全部页未读同源，各类分区求和=全部未读）
            cur.execute("SELECT n.type AS t, COUNT(*) AS c FROM notifications n "
                        "WHERE n.user_id=%s AND n.is_read=0" + base_hide_sql +
                        " GROUP BY n.type", [user['id']] + base_hide_args)
            unread_by_type = {r['t']: r['c'] for r in cur.fetchall()}
            unread_by_category = {c: 0 for c in NOTI_CATEGORIES}
            for t, c in unread_by_type.items():
                unread_by_category[_TYPE_TO_NOTI_CATEGORY.get(t, 'updates')] += c
    finally:
        conn.close()
    return jsonify({'list': rows, 'unread': unread, 'has_more': has_more,
                    'unread_by_type': unread_by_type,
                    'unread_by_category': unread_by_category})

@bp.route('/api/notifications/prefs', methods=['GET', 'PUT'])
@require_login
def notification_prefs(user=None):
    """本人通知偏好：GET 默认全开；PUT 部分更新（只认已知类别+布尔值）。
    系统通知（站长通知/发币/兑换）不可关，传进来直接 400 明说。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            prefs = get_prefs(cur, user['id'])
            if request.method == 'PUT':
                data = request.get_json(silent=True)
                if not isinstance(data, dict) or not data:
                    return jsonify({'error': '请传要改的通知开关'}), 400
                for k, v in data.items():
                    if k not in CATEGORIES:
                        return jsonify({'error': f'「{k}」不是可设置的通知类别（系统通知不可关闭）'}), 400
                    if not isinstance(v, bool):
                        return jsonify({'error': '通知开关只能是开或关'}), 400
                prefs.update(data)
                save_prefs(cur, user['id'], prefs)
                conn.commit()
        return jsonify({'prefs': prefs})
    finally:
        conn.close()

@bp.route('/api/notifications/read', methods=['POST'])
@require_login
def notifications_read(user=None):
    """标记全部已读（或指定 id / ids 一批，只动本人）。
    带 types（数组或逗号串）只标该 types——互动 tab 全部已读不误清
    系统通知、超一页也一次清完；不带 types 旧口径（全部）不变。
    types 全不认识 / ids 全非法：400 明说，绝不顺手全清。"""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '参数不对'}), 400
    want = _clean_types(data.get('types'))
    if want is not None and not want:
        return jsonify({'error': '没有认得出的通知类别，什么都没标'}), 400
    if 'ids' in data and not _clean_ids(data):
        return jsonify({'error': '没有认得出的通知，什么都没标'}), 400
    type_sql, type_args = '', []
    if want:
        type_sql = ' AND type IN (' + ','.join(['%s'] * len(want)) + ')'
        type_args = want
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ids = _clean_ids(data)
            if ids:
                ph = ','.join(['%s'] * len(ids))
                cur.execute(f"UPDATE notifications SET is_read=1 WHERE user_id=%s AND id IN ({ph})" + type_sql, [user['id']] + ids + type_args)
            elif data.get('id') and not isinstance(data.get('id'), bool):
                cur.execute("UPDATE notifications SET is_read=1 WHERE id=%s AND user_id=%s" + type_sql, [data['id'], user['id']] + type_args)
            else:
                # 不带 types 的全部已读只标看得见的：偏好关掉的类别列表里
                # 不显、未读不算，不能被全部已读偷偷标掉（重开偏好就没了，
                # 人根本没看过）。带 types 是明确点名，照标。
                hide_sql, hide_args = '', []
                if not want:
                    hidden = disabled_types(get_prefs(cur, user['id']))
                    if hidden:
                        hide_sql = ' AND type NOT IN (' + ','.join(['%s'] * len(hidden)) + ')'
                        hide_args = list(hidden)
                cur.execute("UPDATE notifications SET is_read=1 WHERE user_id=%s" + type_sql + hide_sql, [user['id']] + type_args + hide_args)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

def _clean_ids(data):
    raw = data.get('ids') if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    out = []
    for v in raw[:200]:
        # bool 是 int 子类、float 会被截断：true/1.5 不许误标 1 号
        if isinstance(v, bool):
            continue
        if isinstance(v, int):
            n = v
        elif isinstance(v, str) and v.strip().isdigit():
            n = int(v.strip())
        else:
            continue
        if n > 0 and n not in out:
            out.append(n)
    return out


@bp.route('/api/notifications/delete', methods=['POST'])
@require_login
def notifications_delete_batch(user=None):
    """批量删除通知（ids，只删本人；不存在的跳过，回实际删掉条数）"""
    data = request.get_json(silent=True) or {}
    ids = _clean_ids(data)
    if not ids:
        return jsonify({'error': '没有要删除的通知'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ph = ','.join(['%s'] * len(ids))
            cur.execute(f"DELETE FROM notifications WHERE user_id=%s AND id IN ({ph})", [user['id']] + ids)
            deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'deleted': deleted})


@bp.route('/api/notifications/<int:nid>', methods=['DELETE'])
@require_login
def notification_delete(nid, user=None):
    """删除单条通知（仅本人）"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM notifications WHERE id=%s AND user_id=%s", (nid, user['id']))
            deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if not deleted:
        return jsonify({'error': '消息不存在'}), 404
    return jsonify({'success': True})

# ── 好友系统 ──
# 关系状态双口径：state 是规范值（none/pending_out/pending_in/friends，
# App 重进他人主页靠它显「已申请/已是好友」，不靠本机态）；
# friend_state 是网页旧值（''/outgoing/incoming/accepted），两边都回。
_REL_LEGACY = {'none': '', 'pending_out': 'outgoing',
               'pending_in': 'incoming', 'friends': 'accepted', 'self': ''}

def _relation(cur, me_id, other_id):
    """(state, relationship_id)：查我与对方的好友关系。"""
    if me_id == other_id:
        return 'self', None
    cur.execute("SELECT id, user_id, status FROM friendships WHERE "
                "(user_id=%s AND friend_id=%s) OR (user_id=%s AND friend_id=%s)",
                (me_id, other_id, other_id, me_id))
    row = cur.fetchone()
    if not row:
        return 'none', None
    if row['status'] == 'accepted':
        return 'friends', row['id']
    return ('pending_out' if row['user_id'] == me_id else 'pending_in'), row['id']

def _state_payload(state, rid=None):
    return {'state': state, 'friend_state': _REL_LEGACY.get(state, ''),
            'relationship_id': rid}

def _friend_target_raw(data):
    """发申请入参归一：body 必须是对象；user_id（兼容 friend_id/target_id）
    只认正整数或非空字符串（数字编号/@用户名/public_id）。
    返回 (raw_str, by_name, error_response)；非法类型 400 明说，绝不 500。
    by_name=True 表示带 @ 的用户名写法——纯数字用户名也只按用户名查，
    不许剥掉 @ 后当数字 id 发给另一个人。"""
    if not isinstance(data, dict):
        return None, False, (jsonify({'error': '参数不对，请刷新后重试'}), 400)
    val = None
    for k in ('user_id', 'friend_id', 'target_id'):
        if data.get(k) is not None:
            val = data.get(k)
            break
    if isinstance(val, bool) or not isinstance(val, (int, str)):
        return None, False, (jsonify({'error': '请输入用户 ID'}), 400)
    if isinstance(val, int):
        if val <= 0:
            return None, False, (jsonify({'error': '请输入用户 ID'}), 400)
        return str(val), False, None
    raw = val.strip()
    # @用户名是界面上教的写法（搜人框/主页 ID 都带 @），带 @ 直加也要认
    by_name = raw.startswith('@')
    if by_name:
        raw = raw[1:].strip()
    if not raw or len(raw) > 128:
        return None, False, (jsonify({'error': '请输入用户 ID'}), 400)
    return raw, by_name, None

# 真接口 /friends/request；POST /friends 是 App 他人主页的推测契约，
# 同一处理函数兼容两条路径，字段 user_id 两边一致，App 无需改。
@bp.route('/api/friends/request', methods=['POST'])
@bp.route('/api/friends', methods=['POST'])
@require_login
def friend_request(user=None):
    raw, by_name, err = _friend_target_raw(request.get_json(silent=True))
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # user_id 三种口径都认：数字编号（阅读页传的）、@用户名、public_id。
            # 旧版只按用户名查，阅读页点「加好友」必报用户不存在。
            if raw.isdigit() and not by_name:
                cur.execute("SELECT id, username, cancelled_at, banned, search_visible FROM users WHERE id=%s", (int(raw),))
            else:
                cur.execute("SELECT id, username, cancelled_at, banned, search_visible FROM users WHERE username=%s OR public_id=%s", (raw, raw))
            r = cur.fetchone()
            # 注销/封禁装不存在，不泄露账号状态
            if not r or r.get('cancelled_at') or r.get('banned'):
                return jsonify({'error': '用户不存在'}), 404
            friend_id = r['id']
            if friend_id == user['id']:
                return jsonify({'error': '不能添加自己'}), 400
            # 双向同时互发申请：唯一键是方向性的，拦不住反方向各插一行，
            # 之后删好友只删一行另一行还在。按 id 顺序锁两行用户串行化
            # 「查关系→插入」，后到的一方会看到先到的 pending 走自动同意。
            lo, hi = sorted((user['id'], friend_id))
            cur.execute("SELECT id FROM users WHERE id IN (%s,%s) "
                        "ORDER BY id FOR UPDATE", (lo, hi))
            cur.fetchall()
            cur.execute("SELECT id, user_id, friend_id, status FROM friendships WHERE (user_id=%s AND friend_id=%s) OR (user_id=%s AND friend_id=%s)",
                        (user['id'], friend_id, friend_id, user['id']))
            exist = cur.fetchone()
            if exist:
                if exist['status'] == 'accepted':
                    return jsonify({'error': '已是好友',
                                    **_state_payload('friends', exist['id'])}), 409
                if exist['user_id'] == friend_id:  # 对方已申请我 → 直接成为好友
                    cur.execute("UPDATE friendships SET status='accepted' WHERE id=%s AND status='pending'", (exist['id'],))
                    if cur.rowcount != 1:
                        conn.rollback()
                        return jsonify({'error': '这条申请已经处理过了'}), 409
                    # 通知原申请人已通过（偏好关好友类则不生成，见 notification_prefs）
                    notify(conn, friend_id, user['id'], 'friend_accepted')
                    conn.commit()
                    return jsonify({'success': True, 'auto_accepted': True,
                                    **_state_payload('friends', exist['id'])})
                return jsonify({'error': '已发送过申请',
                                **_state_payload('pending_out', exist['id'])}), 409
            # 关了「允许被搜到」的人，按 ID 直加也不通（与搜人同口径）
            if not r.get('search_visible', 1):
                return jsonify({'error': '用户不存在'}), 404
            try:
                cur.execute("INSERT INTO friendships (user_id, friend_id, status) VALUES (%s, %s, 'pending')",
                            (user['id'], friend_id))
            except pymysql.err.IntegrityError:
                # 同方向并发撞唯一键：申请其实已发出，回 409 不 500
                conn.rollback()
                return jsonify({'error': '已发送过申请'}), 409
            new_rid = cur.lastrowid
        notify(conn, friend_id, user['id'], 'friend_request')
        conn.commit()
        return jsonify({'success': True, **_state_payload('pending_out', new_rid)})
    finally:
        conn.close()

@bp.route('/api/friends/state/<int:uid>', methods=['GET'])
@require_login
def friend_state_query(uid, user=None):
    """我与某人的好友关系：state=none/pending_out/pending_in/friends
    （自己=self），friend_state 为网页旧值，can_request 表示现在点
    「加好友」能不能发（关了被搜到/已有关系/自己都不能）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, cancelled_at, banned, search_visible "
                        "FROM users WHERE id=%s", (uid,))
            r = cur.fetchone()
            if not r or r.get('cancelled_at') or r.get('banned'):
                return jsonify({'error': '用户不存在'}), 404
            state, rid = _relation(cur, user['id'], uid)
            can = state == 'none' and bool(r.get('search_visible', 1))
            return jsonify({'user_id': uid, 'can_request': can,
                            **_state_payload(state, rid)})
    finally:
        conn.close()

@bp.route('/api/friends', methods=['GET'])
@require_login
def friend_list(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # direction 让前端分清：accepted 好友 / incoming 待我处理 / outgoing 我发出的。
            # 关主页者币数简介遮蔽、注销者头像简介币数遮蔽（与关注列表同口径）。
            cur.execute("""SELECT f.id, f.status, f.created_at,
                CASE WHEN f.status='accepted' THEN 'accepted'
                     WHEN f.friend_id=%s THEN 'incoming' ELSE 'outgoing' END AS direction,
                u.id AS other_id, CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN '已注销用户' ELSE u.nickname END AS nickname,
                CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN NULL ELSE u.avatar END AS avatar,
                u.avatar_index AS author_avatar_index,
                CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 OR u.profile_visible=0 THEN NULL ELSE u.bio END AS bio,
                CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 OR u.profile_visible=0 THEN 0 ELSE u.points END AS points,
                CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN NULL ELSE u.public_id END AS other_public_id,
                COALESCE(fr.remark, '') AS remark
                FROM friendships f JOIN users u ON u.id = IF(f.user_id=%s, f.friend_id, f.user_id)
                LEFT JOIN friend_remarks fr ON fr.user_id=%s AND fr.friend_id=u.id
                WHERE (f.user_id=%s OR f.friend_id=%s)
                ORDER BY f.created_at DESC""", (user['id'], user['id'], user['id'], user['id'], user['id']))
            rows = cur.fetchall()
            cur.execute("""SELECT f.id, f.status, u.id AS other_id, CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN '已注销用户' ELSE u.nickname END AS nickname,
                CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN NULL ELSE u.avatar END AS avatar,
                u.avatar_index AS author_avatar_index, CASE WHEN u.cancelled_at IS NOT NULL OR COALESCE(u.banned,0)=1 THEN NULL ELSE u.public_id END AS other_public_id
                FROM friendships f JOIN users u ON u.id=f.user_id
                WHERE f.friend_id=%s AND f.status='pending'""", (user['id'],))
            incoming = cur.fetchall()
    finally:
        conn.close()
    return jsonify({'list': rows, 'incoming': incoming})

@bp.route('/api/friends/<int:rid>', methods=['POST'])
@require_login
def friend_respond(rid, user=None):
    """同意/拒绝好友申请：{action: accept|reject}，只处理待处理申请"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '操作不对，请刷新后重试'}), 400
    action = data.get('action')
    if action not in ('accept', 'reject'):
        return jsonify({'error': '操作不对，请刷新后重试'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT f.id, f.user_id, f.status, u.cancelled_at, u.banned FROM friendships f JOIN users u ON u.id=f.user_id WHERE f.id=%s AND f.friend_id=%s", (rid, user['id']))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '这条好友申请不存在了'}), 404
            if row['status'] != 'pending':
                # 已是好友时 reject 旧版会把好友删掉，必须拦
                return jsonify({'error': '这条申请已经处理过了'}), 409
            if action == 'accept' and (row.get('cancelled_at') or row.get('banned')):
                cur.execute("DELETE FROM friendships WHERE id=%s AND status='pending'", (rid,))
                conn.commit()
                # 注销与封禁共用中性文案：不谎称已注销，也不泄露封禁状态
                return jsonify({'error': '这条申请作废了'}), 404
            # 条件更新：两个设备一同意一拒绝时只有先到的生效，后到的
            # rowcount=0 回 409，不许两边都报成功还发通过通知
            if action == 'accept':
                cur.execute("UPDATE friendships SET status='accepted' WHERE id=%s AND status='pending'", (rid,))
                if cur.rowcount != 1:
                    conn.rollback()
                    return jsonify({'error': '这条申请已经处理过了'}), 409
                # 通知申请人已通过；只在 pending→accepted 这一刻发，重复处理走上面 409 不重复发
                notify(conn, row['user_id'], user['id'], 'friend_accepted')
            else:
                cur.execute("DELETE FROM friendships WHERE id=%s AND status='pending'", (rid,))
                if cur.rowcount != 1:
                    conn.rollback()
                    return jsonify({'error': '这条申请已经处理过了'}), 409
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()

@bp.route('/api/friends/<int:rid>', methods=['DELETE'])
@require_login
def friend_remove(rid, user=None):
    """删除好友（双向解除）"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id, friend_id FROM friendships WHERE id=%s AND (user_id=%s OR friend_id=%s)", (rid, user['id'], user['id']))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '好友关系不存在了'}), 404
            cur.execute("DELETE FROM friendships WHERE id=%s", (rid,))
            cur.execute("DELETE FROM friend_remarks WHERE (user_id=%s AND friend_id=%s) OR (user_id=%s AND friend_id=%s)",
                        (row['user_id'], row['friend_id'], row['friend_id'], row['user_id']))
        conn.commit()
        return jsonify({'success': True})
    finally:
        conn.close()

@bp.route('/api/friends/<int:rid>/remark', methods=['PUT'])
@require_login
def friend_remark(rid, user=None):
    """给好友设备注（单向私有，对方看不到）；空串=清空。只许已是好友时设。"""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '备注要是文字'}), 400
    raw = data.get('remark')
    if raw is None:
        raw = ''
    if not isinstance(raw, str):
        return jsonify({'error': '备注要是文字'}), 400
    remark = raw.strip()
    if len(remark) > 30:
        return jsonify({'error': '备注最多 30 个字'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id, friend_id, status FROM friendships WHERE id=%s AND (user_id=%s OR friend_id=%s)",
                        (rid, user['id'], user['id']))
            row = cur.fetchone()
            if not row:
                return jsonify({'error': '好友关系不存在了'}), 404
            if row['status'] != 'accepted':
                return jsonify({'error': '成为好友后才能设备注'}), 409
            other_id = row['friend_id'] if row['user_id'] == user['id'] else row['user_id']
            if remark:
                cur.execute("INSERT INTO friend_remarks (user_id, friend_id, remark) VALUES (%s,%s,%s) "
                            "ON DUPLICATE KEY UPDATE remark=VALUES(remark)",
                            (user['id'], other_id, remark))
            else:
                cur.execute("DELETE FROM friend_remarks WHERE user_id=%s AND friend_id=%s",
                            (user['id'], other_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'remark': remark})

# ═══════════════ 单向关注（follow） ═══════════════
@bp.route('/api/follows/toggle', methods=['POST'])
@require_login
def follow_toggle(user=None):
    """关注/取关。带 following 布尔时按期望状态落账（六走）：
    弱网响应丢了重试同一期望不翻转、不重复通知；不带保持旧
    toggle 语义（App 在用）。期望写坏 400 明说，不猜。"""
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '参数错误'}), 400
    desired = data.get('following')
    if desired is not None and not isinstance(desired, bool):
        return jsonify({'error': '关注状态只能是开或关'}), 400
    # user_id 只认正整数：小数此前 int() 截断会关注到别人（六走）
    target = data.get('user_id')
    if isinstance(target, str) and target.isdigit():
        target = int(target)
    if isinstance(target, bool) or not isinstance(target, int) \
            or target <= 0 or target == user['id']:
        return jsonify({'error': '参数错误'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, cancelled_at, banned, profile_visible,"
                        " search_visible, following_public FROM users"
                        " WHERE id=%s", (target,))
            _t = cur.fetchone()
            if not _t:
                return jsonify({'error': '用户不存在'}), 404
            cur.execute("SELECT id FROM follows WHERE follower_id=%s AND followee_id=%s", (user['id'], target))
            row = cur.fetchone()
            # 封禁/注销只拦新建关注；封禁前已关注的必须能取关掉，
            # 否则关注列表里永远躺着删不掉的人。主页未公开/关了
            # 被搜到的人同样不能新关注（与加好友/搜人同口径，六走），
            # 已关注的取关不受影响。
            if not row and (_t.get('cancelled_at') or _t.get('banned')
                            or not _t.get('profile_visible', 1)
                            or not _t.get('search_visible', 1)):
                return jsonify({'error': '用户不存在'}), 404
            want = desired if desired is not None else not row
            newly = False
            if row and not want:
                cur.execute("DELETE FROM follows WHERE id=%s", (row['id'],))
            elif not row and want:
                cur.execute("INSERT IGNORE INTO follows (follower_id, followee_id) VALUES (%s, %s)", (user['id'], target))
                newly = cur.rowcount == 1
            following = want
            cur.execute("SELECT COUNT(*) AS c FROM follows WHERE followee_id=%s", (target,))
            followers_count = cur.fetchone()['c']
            # 关注列表不公开/主页未公开时计数同主页口径遮蔽，
            # 不能从关注响应里拿到真粉丝数（六走）
            if not _t.get('following_public', 1) \
                    or not _t.get('profile_visible', 1):
                if user.get('role') != 'admin':
                    followers_count = 0
            if newly:
                # 新关注通知（通知中心/App 早有 follow 分类，后端此前从未生成；
                # 偏好里关掉 follow 的人不生成，见 notification_prefs）
                notify(conn, target, user['id'], 'follow')
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'following': following, 'followers_count': followers_count})


def _follow_page_params():
    """关注/粉丝翻页参数：不带参数保持旧口径（最多回 200 人）；
    带 offset/limit 就按页回，超 200 人也能翻到底。非法参数回
    (None, None) 由调用方 400 说人话。"""
    try:
        limit = int(request.args.get('limit', 200))
        offset = int(request.args.get('offset', 0))
    except (TypeError, ValueError):
        return None, None
    if limit < 1 or offset < 0:
        return None, None
    return min(limit, 200), offset


def _mark_following(cur, viewer, rows):
    """批量标 is_following/is_me（此前逐行查，200 人就是 200 次查询）。"""
    following = set()
    if viewer and rows:
        ids = [r['id'] for r in rows if r['id'] != viewer['id']]
        if ids:
            ph = ','.join(['%s'] * len(ids))
            cur.execute(
                f"SELECT followee_id FROM follows WHERE follower_id=%s "
                f"AND followee_id IN ({ph})", [viewer['id']] + ids)
            following = {r['followee_id'] for r in cur.fetchall()}
    for r in rows:
        r['is_following'] = r['id'] in following
        r['is_me'] = bool(viewer and viewer['id'] == r['id'])


def _follow_list_visible(cur, viewer, uid):
    """关注/粉丝列表目标门禁（六走）：主页未公开/已注销/被封禁
    的人的名单对外隐藏（主页计数本就归零，列表不能直查绕过）；
    本人照常，站长可看封禁者名单。"""
    if viewer and viewer['id'] == uid:
        return True
    cur.execute("SELECT profile_visible, cancelled_at,"
                " COALESCE(banned,0) AS banned FROM users WHERE id=%s",
                (uid,))
    r = cur.fetchone()
    if not r:
        return False
    if r.get('cancelled_at'):
        return bool(viewer and viewer.get('role') == 'admin')
    if r.get('banned'):
        return bool(viewer and viewer.get('role') == 'admin')
    return bool(r.get('profile_visible', 1))


@bp.route('/api/users/<int:uid>/followers', methods=['GET'])
def user_followers(uid):
    """关注 TA 的人（粉丝）"""
    limit, offset = _follow_page_params()
    if limit is None:
        return jsonify({'error': '分页参数不对'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            viewer = get_current_user()
            if not can_view_follow_list(cur, viewer['id'] if viewer else None, uid):
                return jsonify([])
            if not _follow_list_visible(cur, viewer, uid):
                resp = jsonify([])
                resp.headers['X-Total-Count'] = '0'
                resp.headers['X-Has-More'] = '0'
                return resp
            # f.id 兜底排序：同一秒关注多个人时翻页不重不漏
            cur.execute("""SELECT u.id, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar END AS avatar, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, CASE WHEN u.cancelled_at IS NOT NULL OR (u.profile_visible=0 AND u.id<>%s) THEN 0 ELSE u.points END AS points, CASE WHEN u.cancelled_at IS NOT NULL OR (u.profile_visible=0 AND u.id<>%s) THEN NULL ELSE u.bio END AS bio, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.public_id END AS public_id, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.public_id END AS other_public_id
                FROM follows f JOIN users u ON u.id=f.follower_id
                WHERE f.followee_id=%s ORDER BY f.created_at DESC, f.id DESC LIMIT %s OFFSET %s""", (viewer['id'] if viewer else 0, viewer['id'] if viewer else 0, uid, limit, offset))
            rows = cur.fetchall()
            _mark_following(cur, viewer, rows)
            # 真总数走响应头（前端 tab 不拿已加载人数冒充总数）
            cur.execute("SELECT COUNT(*) AS c FROM follows WHERE followee_id=%s", (uid,))
            total = cur.fetchone()['c']
    finally:
        conn.close()
    resp = jsonify(rows)
    resp.headers['X-Total-Count'] = str(total)
    resp.headers['X-Has-More'] = '1' if offset + len(rows) < total else '0'
    return resp

@bp.route('/api/users/<int:uid>/following', methods=['GET'])
def user_following(uid):
    """TA 关注的人（following_public 关时他人不可见，本人照常）"""
    limit, offset = _follow_page_params()
    if limit is None:
        return jsonify({'error': '分页参数不对'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            viewer = get_current_user()
            cur.execute("SELECT following_public FROM users WHERE id=%s", (uid,))
            _row = cur.fetchone()
            if _row and not _row['following_public'] and not (viewer and viewer['id'] == uid):
                return jsonify([])
            if not _follow_list_visible(cur, viewer, uid):
                resp = jsonify([])
                resp.headers['X-Total-Count'] = '0'
                resp.headers['X-Has-More'] = '0'
                return resp
            cur.execute("""SELECT u.id, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS username, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar END AS avatar, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, CASE WHEN u.cancelled_at IS NOT NULL OR (u.profile_visible=0 AND u.id<>%s) THEN 0 ELSE u.points END AS points, CASE WHEN u.cancelled_at IS NOT NULL OR (u.profile_visible=0 AND u.id<>%s) THEN NULL ELSE u.bio END AS bio, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.public_id END AS public_id, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.public_id END AS other_public_id
                FROM follows f JOIN users u ON u.id=f.followee_id
                WHERE f.follower_id=%s ORDER BY f.created_at DESC, f.id DESC LIMIT %s OFFSET %s""", (viewer['id'] if viewer else 0, viewer['id'] if viewer else 0, uid, limit, offset))
            rows = cur.fetchall()
            _mark_following(cur, viewer, rows)
            cur.execute("SELECT COUNT(*) AS c FROM follows WHERE follower_id=%s", (uid,))
            total = cur.fetchone()['c']
    finally:
        conn.close()
    resp = jsonify(rows)
    resp.headers['X-Total-Count'] = str(total)
    resp.headers['X-Has-More'] = '1' if offset + len(rows) < total else '0'
    return resp

@bp.route('/api/users/recommended', methods=['GET'])
@require_login
def users_recommended(user=None):
    """为你推荐：有公开笔记、未关注、非本人，按粉丝数倒序，20 个"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 推荐用户：有公开笔记（resources 切读：EXISTS 子查询）
            exists_sql = ("EXISTS (SELECT 1 FROM resources r WHERE r.user_id=u.id "
                          "AND r.visibility='public' AND r.deleted_at IS NULL)") if use_resources() else \
                         ("EXISTS (SELECT 1 FROM docs d WHERE d.user_id=u.id AND d.visibility='public')")
            cur.execute(f"""SELECT u.id, u.username, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS nickname, u.avatar, u.avatar_index AS author_avatar_index, CASE WHEN u.profile_visible=0 THEN 0 ELSE u.points END AS points, CASE WHEN u.profile_visible=0 THEN NULL ELSE u.bio END AS bio, u.public_id,
                (SELECT COUNT(*) FROM follows f2 WHERE f2.followee_id=u.id) AS fans
                FROM users u
                WHERE u.id<>%s AND u.search_visible=1 AND COALESCE(u.banned,0)=0 AND u.cancelled_at IS NULL AND u.id NOT IN (SELECT followee_id FROM follows WHERE follower_id=%s)
                AND {exists_sql}
                ORDER BY fans DESC, u.id DESC LIMIT 20""", (user['id'], user['id']))
            rows = cur.fetchall()
            for r in rows:
                r['is_following'] = False
                r['is_me'] = False
    finally:
        conn.close()
    return jsonify(rows)

@bp.route('/api/users/search', methods=['GET'])
@require_login
def user_search(user=None):
    """按 ID（@用户名）/昵称搜索用户。

    分页：带 offset/limit 时回 {items,total,offset,limit,has_more}，
    total 只数可见的人（注销/关了被搜到的不计）；不带分页参数保持
    旧口径直接回列表（App 在用），最多 20 个。
    """
    q = (request.args.get('q') or '').strip()
    # 搜人框提示「输入 ID（@用户名）」，用户真带 @ 搜须剥掉再匹配，
    # 否则 LIKE '%@xiaolin%' 永远搜不到 xiaolin 本人
    if q.startswith('@'):
        q = q[1:].strip()
    if not q or len(q) > 32:
        return jsonify({'error': '请输入搜索关键词'}), 400
    paged = 'offset' in request.args or 'limit' in request.args
    try:
        limit = min(max(int(request.args.get('limit', 20)), 1), 50)
        offset = max(int(request.args.get('offset', 0)), 0)
    except (TypeError, ValueError):
        return jsonify({'error': '分页参数不对'}), 400
    # LIKE 通配符转义：搜 %/_ 只按字面找，不许放大成全站匹配
    esc = q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    like = '%' + esc + '%'
    # 封禁用户不进搜人结果（搜到了也关注/加好友不了，纯误导）；本人搜自己除外
    where = """(username LIKE %s ESCAPE '\\\\' OR nickname LIKE %s ESCAPE '\\\\')
                AND cancelled_at IS NULL AND (search_visible=1 OR id=%s)
                AND (COALESCE(banned,0)=0 OR id=%s)"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            total = None
            if paged:
                cur.execute(f"SELECT COUNT(*) AS n FROM users WHERE {where}",
                            (like, like, user['id'], user['id']))
                total = cur.fetchone()['n']
            # search_visible 关的人搜不到（本人搜自己除外）；
            # 主页关了的人币数遮蔽（与关注/粉丝列表同口径）；
            # 排序：用户名完全一致在前、用户名开头命中次之、其余按 id 稳定排
            cur.execute(f"""SELECT id, username, nickname, avatar,
                avatar_index AS author_avatar_index,
                CASE WHEN profile_visible=0 AND id<>%s THEN 0 ELSE points END AS points,
                public_id, public_id AS other_public_id FROM users
                WHERE {where}
                ORDER BY (username=%s) DESC, (username LIKE %s ESCAPE '\\\\') DESC, id ASC
                LIMIT %s OFFSET %s""",
                (user['id'], like, like, user['id'], user['id'], q, esc + '%', limit, offset))
            rows = cur.fetchall()
            if rows:
                ids = [r['id'] for r in rows if r['id'] != user['id']]
                following = set()
                if ids:
                    ph = ','.join(['%s'] * len(ids))
                    cur.execute(f"SELECT followee_id FROM follows WHERE follower_id=%s AND followee_id IN ({ph})",
                                [user['id']] + ids)
                    following = {r['followee_id'] for r in cur.fetchall()}
                for r in rows:
                    r['is_me'] = (r['id'] == user['id'])
                    r['is_following'] = r['id'] in following
    finally:
        conn.close()
    if not paged:
        return jsonify(rows)
    return jsonify({'items': rows, 'total': total, 'offset': offset,
                    'limit': limit, 'has_more': offset + len(rows) < total})
