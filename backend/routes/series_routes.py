# -*- coding: utf-8 -*-
"""广场系列（2026-12-10，yao 点名：文章按套系成书，像一本书一样出现）。

数据模型（新表，不复用文件夹——文件夹是私人整理、没有公开语义）：
- note_series：系列本体（作者 / 标题 / 封面 / 简介）。
- note_series_items：系列↔文章关联，只存归属与顺序（sort_order）。

可见性口径（取严，00 可见性规则）：
- 编入时取严：只能编入**自己已公开**的文章，未公开 / 别人的 / 不存在的
  一律整单拒绝（400 validation_error），不静默跳过。
- 展示时取严：章节可见性实时按文章当前 visibility 判——文章后来转
  私密，游客侧目录里自动消失；作者本人看详情能看到全部章节（带
  visibility 字段，方便他自己发现哪篇掉了）。系列一篇公开章节都没有
  时，游客侧列表不出现、详情 404（不泄露存在）。

整本收藏：复用阅览室 reading_list——把当前全部公开章节批量加入
（source='series'，幂等）。逐篇「收藏为副本」（/api/docs/<id>/collect
的复制语义）太重，不在整本动作里批量复制，仍走单篇原入口。

响应一律走 07 §1.6 新信封 {ok, data/error} + 机器错误码 + Unix 秒 +
null 不省略。写操作非作者一律 404（防泄露，与题库惯例一致）。
"""
from flask import Blueprint, request, jsonify
from datetime import datetime

from db import get_conn
from auth import get_current_user
from resource_read import use_resources
from utils import DOC_SELECT, RES_DOC_SELECT

bp = Blueprint('series', __name__)

MAX_TITLE_LEN = 120
MAX_COVER_LEN = 255
MAX_DESC_LEN = 2000
MAX_ITEMS = 200

_AUTHOR_COLS = ("CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' "
                "ELSE u.nickname END AS author_nickname, "
                "u.username AS author_username, u.avatar AS author_avatar, "
                "u.avatar_index AS author_avatar_index, "
                "u.public_id AS author_public_id")


def _ok(data, status=200):
    return jsonify({'ok': True, 'data': data}), status


def _err(code, message, status):
    return jsonify({'ok': False, 'error': {'code': code, 'message': message}}), status


def _unix(dt):
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return int(dt.timestamp())
    if isinstance(dt, str):
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%dT%H:%M:%S'):
            try:
                return int(datetime.strptime(dt, fmt).timestamp())
            except ValueError:
                continue
    return dt


def _auth_user():
    """写接口鉴权（新信封口径，不用 require_login 的旧式 401）。"""
    user = get_current_user()
    if not user:
        return None, _err('unauthorized', '未登录或登录已过期', 401)
    if user.get('banned'):
        return None, _err('forbidden', '账号已被封禁', 403)
    return user, None


def _public_count_sql():
    """系列当前公开章节数子查询（按切读开关选表，别名 s = note_series）。"""
    if use_resources():
        return ("(SELECT COUNT(*) FROM note_series_items si "
                "JOIN resources r ON r.id = si.doc_id "
                "WHERE si.series_id = s.id AND r.visibility='public' "
                "AND r.deleted_at IS NULL)")
    return ("(SELECT COUNT(*) FROM note_series_items si "
            "JOIN docs d ON d.id = si.doc_id "
            "WHERE si.series_id = s.id AND d.visibility='public')")


def _total_count_sql():
    return ("(SELECT COUNT(*) FROM note_series_items si "
            "WHERE si.series_id = s.id)")


def _series_data(r, chapter_count=None, public_count=None):
    data = {
        'id': r['id'],
        'user_id': r['user_id'],
        'title': r['title'],
        'cover': r.get('cover'),
        'description': r.get('description'),
        'author_nickname': r.get('author_nickname'),
        'author_username': r.get('author_username'),
        'author_avatar': r.get('author_avatar'),
        'author_avatar_index': r.get('author_avatar_index'),
        'author_public_id': r.get('author_public_id'),
        'chapter_count': chapter_count if chapter_count is not None
        else r.get('chapter_count', 0),
        'created_at': _unix(r.get('created_at')),
        'updated_at': _unix(r.get('updated_at')),
    }
    if public_count is not None:
        data['public_count'] = public_count
    return data


def _fetch_series(cur, series_id):
    cur.execute(
        "SELECT s.id, s.user_id, s.title, s.cover, s.description, "
        "CAST(s.created_at AS CHAR) AS created_at, "
        "CAST(s.updated_at AS CHAR) AS updated_at, " + _AUTHOR_COLS +
        " FROM note_series s LEFT JOIN users u ON u.id = s.user_id "
        "WHERE s.id = %s", (series_id,))
    return cur.fetchone()


def _fetch_chapters(cur, series_id, only_public, user_id=None):
    """按目录顺序取章节。only_public=True 时只回当前公开的文章；
    user_id 非空时给每章带 in_reading_list（整本收藏按钮算状态用）。"""
    if use_resources():
        sql = (RES_DOC_SELECT + ", si.sort_order AS sort_order "
               "FROM note_series_items si "
               "JOIN resources r ON r.id = si.doc_id "
               "JOIN docs d ON d.id = r.id "
               "LEFT JOIN users u ON r.user_id = u.id "
               "WHERE si.series_id = %s AND r.deleted_at IS NULL")
        if only_public:
            sql += " AND r.visibility = 'public'"
    else:
        sql = (DOC_SELECT + ", si.sort_order AS sort_order "
               "FROM note_series_items si "
               "JOIN docs d ON d.id = si.doc_id "
               "LEFT JOIN users u ON d.user_id = u.id "
               "WHERE si.series_id = %s")
        if only_public:
            sql += " AND d.visibility = 'public'"
    sql += " ORDER BY si.sort_order ASC, si.id ASC"
    cur.execute(sql, (series_id,))
    rows = cur.fetchall()
    in_list = set()
    if user_id is not None and rows:
        cur.execute("SELECT doc_id FROM reading_list WHERE user_id = %s",
                    (user_id,))
        in_list = {r['doc_id'] for r in cur.fetchall()}
    chapters = []
    for r in rows:
        chapters.append({
            'doc_id': r['id'],
            'title': r['title'],
            'cover': r.get('cover'),
            'type': r.get('type'),
            'public_id': r.get('public_id'),
            'visibility': r.get('visibility'),
            'sort_order': r.get('sort_order'),
            'updated_at': _unix(r.get('updated_at')),
            'in_reading_list': r['id'] in in_list,
        })
    return chapters


def _detail(cur, series_row, user):
    is_owner = bool(user) and user['id'] == series_row['user_id']
    chapters = _fetch_chapters(
        cur, series_row['id'], only_public=not is_owner,
        user_id=user['id'] if user else None)
    public_count = sum(1 for c in chapters if c['visibility'] == 'public') \
        if is_owner else len(chapters)
    data = _series_data(series_row, chapter_count=public_count,
                        public_count=public_count if is_owner else None)
    data['is_mine'] = is_owner
    data['chapters'] = chapters
    return data


def _valid_title(raw):
    title = (raw or '').strip() if isinstance(raw, str) else ''
    if not title:
        return None, _err('validation_error', '系列名不能为空', 400)
    if len(title) > MAX_TITLE_LEN:
        return None, _err('validation_error',
                          '系列名最多 %d 字' % MAX_TITLE_LEN, 400)
    return title, None


def _valid_cover(raw):
    if raw is None:
        return None, None
    if not isinstance(raw, str) or len(raw) > MAX_COVER_LEN:
        return None, _err('validation_error', '封面地址不合法', 400)
    return (raw or None), None


def _valid_desc(raw):
    if raw is None:
        return None, None
    if not isinstance(raw, str) or len(raw) > MAX_DESC_LEN:
        return None, _err('validation_error',
                          '简介最多 %d 字' % MAX_DESC_LEN, 400)
    return raw, None


# ── 广场公开列表（书形）────────────────────────────────────
@bp.route('/api/series', methods=['GET'])
def list_series():
    try:
        page = max(1, request.args.get('page', 1, type=int))
        limit = request.args.get('limit', 50, type=int)
        limit = min(100, max(1, limit))
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                pub = _public_count_sql()
                cur.execute(
                    "SELECT COUNT(*) AS c FROM note_series s "
                    "WHERE " + pub + " > 0")
                total = cur.fetchone()['c']
                cur.execute(
                    "SELECT s.id, s.user_id, s.title, s.cover, s.description, "
                    "CAST(s.created_at AS CHAR) AS created_at, "
                    "CAST(s.updated_at AS CHAR) AS updated_at, " +
                    _AUTHOR_COLS + ", " + pub + " AS chapter_count "
                    "FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id "
                    "WHERE " + pub + " > 0 "
                    "ORDER BY s.updated_at DESC, s.id DESC "
                    "LIMIT %s OFFSET %s",
                    (limit, (page - 1) * limit))
                items = [_series_data(r) for r in cur.fetchall()]
        finally:
            conn.close()
        return _ok({'items': items, 'total': total,
                    'has_more': page * limit < total})
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 我的系列（作者管理入口，含空系列）──────────────────────
@bp.route('/api/series/mine', methods=['GET'])
def my_series():
    user, err = _auth_user()
    if err:
        return err
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT s.id, s.user_id, s.title, s.cover, s.description, "
                    "CAST(s.created_at AS CHAR) AS created_at, "
                    "CAST(s.updated_at AS CHAR) AS updated_at, " +
                    _AUTHOR_COLS + ", " + _total_count_sql() +
                    " AS chapter_count, " + _public_count_sql() +
                    " AS public_count "
                    "FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id "
                    "WHERE s.user_id = %s "
                    "ORDER BY s.updated_at DESC, s.id DESC", (user['id'],))
                items = [
                    _series_data(r, public_count=r.get('public_count'))
                    for r in cur.fetchall()
                ]
        finally:
            conn.close()
        return _ok({'items': items, 'total': len(items), 'has_more': False})
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 系列详情（封面 + 简介 + 目录）──────────────────────────
@bp.route('/api/series/<int:series_id>', methods=['GET'])
def get_series(series_id):
    try:
        user = get_current_user()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row:
                    return _err('not_found', '系列不存在', 404)
                data = _detail(cur, row, user)
                is_owner = user and user['id'] == row['user_id']
                if not is_owner and data['chapter_count'] == 0:
                    # 一篇公开章节都没有：对游客当不存在，不泄露
                    return _err('not_found', '系列不存在', 404)
        finally:
            conn.close()
        return _ok(data)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 新建系列 ───────────────────────────────────────────────
@bp.route('/api/series', methods=['POST'])
def create_series():
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    title, err = _valid_title(body.get('title'))
    if err:
        return err
    cover, err = _valid_cover(body.get('cover'))
    if err:
        return err
    desc, err = _valid_desc(body.get('description'))
    if err:
        return err
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO note_series (user_id, title, cover, description) "
                    "VALUES (%s, %s, %s, %s)",
                    (user['id'], title, cover, desc))
                sid = cur.lastrowid
            conn.commit()
            with conn.cursor() as cur:
                row = _fetch_series(cur, sid)
                data = _detail(cur, row, user)
        finally:
            conn.close()
        return _ok(data, status=201)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 改系列（名 / 封面 / 简介）──────────────────────────────
@bp.route('/api/series/<int:series_id>', methods=['PUT'])
def update_series(series_id):
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row or row['user_id'] != user['id']:
                    return _err('not_found', '系列不存在', 404)
                sets, params = [], []
                if 'title' in body:
                    title, err = _valid_title(body.get('title'))
                    if err:
                        return err
                    sets.append("title = %s")
                    params.append(title)
                if 'cover' in body:
                    cover, err = _valid_cover(body.get('cover'))
                    if err:
                        return err
                    sets.append("cover = %s")
                    params.append(cover)
                if 'description' in body:
                    desc, err = _valid_desc(body.get('description'))
                    if err:
                        return err
                    sets.append("description = %s")
                    params.append(desc)
                if sets:
                    params.append(series_id)
                    cur.execute("UPDATE note_series SET " +
                                ", ".join(sets) + " WHERE id = %s", params)
                    conn.commit()
                row = _fetch_series(cur, series_id)
                data = _detail(cur, row, user)
        finally:
            conn.close()
        return _ok(data)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 删系列（连带目录，文章本身不动）──────────────────────
@bp.route('/api/series/<int:series_id>', methods=['DELETE'])
def delete_series(series_id):
    user, err = _auth_user()
    if err:
        return err
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row or row['user_id'] != user['id']:
                    return _err('not_found', '系列不存在', 404)
                cur.execute("DELETE FROM note_series_items WHERE series_id = %s",
                            (series_id,))
                cur.execute("DELETE FROM note_series WHERE id = %s",
                            (series_id,))
            conn.commit()
        finally:
            conn.close()
        return _ok({'deleted': True})
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 编目：整单替换目录（顺序即数组顺序）────────────────────
@bp.route('/api/series/<int:series_id>/items', methods=['PUT'])
def set_series_items(series_id):
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    doc_ids = body.get('doc_ids')
    if not isinstance(doc_ids, list) or \
            any(not isinstance(x, int) or isinstance(x, bool) for x in doc_ids):
        return _err('validation_error', 'doc_ids 必须是文章 id 数组', 400)
    if len(doc_ids) > MAX_ITEMS:
        return _err('validation_error',
                    '一个系列最多 %d 篇' % MAX_ITEMS, 400)
    if len(set(doc_ids)) != len(doc_ids):
        return _err('validation_error', '同一篇文章不能重复编入', 400)
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row or row['user_id'] != user['id']:
                    return _err('not_found', '系列不存在', 404)
                if doc_ids:
                    # 取严：逐篇核对存在 + 是我的 + 当前公开，一个不合
                    # 格整单拒绝（点名第一篇不合格的）。
                    if use_resources():
                        ph = ','.join(['%s'] * len(doc_ids))
                        cur.execute(
                            "SELECT id, user_id, visibility FROM resources "
                            "WHERE id IN (" + ph + ") AND deleted_at IS NULL",
                            doc_ids)
                    else:
                        ph = ','.join(['%s'] * len(doc_ids))
                        cur.execute(
                            "SELECT id, user_id, visibility FROM docs "
                            "WHERE id IN (" + ph + ")", doc_ids)
                    by_id = {r['id']: r for r in cur.fetchall()}
                    for did in doc_ids:
                        d = by_id.get(did)
                        if d is None:
                            return _err('validation_error',
                                        '文章 %d 不存在' % did, 400)
                        if d['user_id'] != user['id']:
                            return _err('validation_error',
                                        '只能编入自己的文章', 400)
                        if d['visibility'] != 'public':
                            return _err('validation_error',
                                        '未公开的文章不能编入系列', 400)
                cur.execute("DELETE FROM note_series_items WHERE series_id = %s",
                            (series_id,))
                for idx, did in enumerate(doc_ids):
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                        (series_id, did, idx))
                cur.execute("UPDATE note_series SET updated_at = NOW() "
                            "WHERE id = %s", (series_id,))
            conn.commit()
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                data = _detail(cur, row, user)
        finally:
            conn.close()
        return _ok(data)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 整本收藏：全部公开章节加入阅览室 ──────────────────────
@bp.route('/api/series/<int:series_id>/collect', methods=['POST'])
def collect_series(series_id):
    user, err = _auth_user()
    if err:
        return err
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row:
                    return _err('not_found', '系列不存在', 404)
                chapters = _fetch_chapters(cur, series_id, only_public=True)
                if not chapters:
                    return _err('not_found', '系列不存在', 404)
                doc_ids = [c['doc_id'] for c in chapters]
                ph = ','.join(['%s'] * len(doc_ids))
                cur.execute(
                    "SELECT doc_id FROM reading_list WHERE user_id = %s "
                    "AND doc_id IN (" + ph + ")", [user['id']] + doc_ids)
                already = {r['doc_id'] for r in cur.fetchall()}
                added = 0
                for did in doc_ids:
                    # 已在阅览室的章节也要盖上 source='series'：整本
                    # 收藏后阅览室靠这个标记把章节收成一本书，单篇
                    # 先加进来的不盖章就会继续逐篇铺开。
                    cur.execute(
                        "INSERT INTO reading_list (user_id, doc_id, source) "
                        "VALUES (%s, %s, 'series') "
                        "ON DUPLICATE KEY UPDATE source = VALUES(source)",
                        (user['id'], did))
                    if did not in already:
                        added += 1
            conn.commit()
        finally:
            conn.close()
        return _ok({'added': added, 'total': len(doc_ids)})
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


@bp.route('/api/series/<int:series_id>/collect', methods=['DELETE'])
def uncollect_series(series_id):
    """整本移出阅览室：只删整本收藏进来的行（source='series' 且
    属于本合集），单篇收藏的同一篇不动。"""
    user, err = _auth_user()
    if err:
        return err
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE rl FROM reading_list rl "
                    "JOIN note_series_items nsi ON nsi.doc_id = rl.doc_id "
                    "WHERE rl.user_id = %s AND rl.source = 'series' "
                    "AND nsi.series_id = %s", (user['id'], series_id))
                removed = cur.rowcount
            conn.commit()
        finally:
            conn.close()
        return _ok({'removed': removed})
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)
