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
from routes.import_routes import import_bytes_to_doc
from utils import DOC_SELECT, RES_DOC_SELECT

bp = Blueprint('series', __name__)

MAX_TITLE_LEN = 120
MAX_COVER_LEN = 255
MAX_DESC_LEN = 2000
MAX_ITEMS = 200
MAX_BATCH_FILES = 50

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


def _latest_updated_sql(public_only=False):
    """系列最近更新：系列本体与章节更新取较晚者（别名 s）。"""
    if use_resources():
        where = "si.series_id = s.id AND r.deleted_at IS NULL"
        if public_only:
            where += " AND r.visibility='public'"
        chapter = ("(SELECT MAX(r.updated_at) FROM note_series_items si "
                   "JOIN resources r ON r.id = si.doc_id WHERE " + where + ")")
    else:
        where = "si.series_id = s.id"
        if public_only:
            where += " AND d.visibility='public'"
        chapter = ("(SELECT MAX(d.updated_at) FROM note_series_items si "
                   "JOIN docs d ON d.id = si.doc_id WHERE " + where + ")")
    return "GREATEST(s.updated_at, COALESCE(" + chapter + ", s.updated_at))"


def _chapter_types_sql(public_only=False):
    """章节分类集合（广场分类筛选与 chips 发现用，别名 s）。"""
    if use_resources():
        where = "si.series_id = s.id AND r.deleted_at IS NULL"
        if public_only:
            where += " AND r.visibility='public'"
        return ("(SELECT GROUP_CONCAT(DISTINCT d.type ORDER BY d.type "
                "SEPARATOR '\n') FROM note_series_items si "
                "JOIN resources r ON r.id = si.doc_id "
                "JOIN docs d ON d.id = r.id WHERE " + where + ")")
    where = "si.series_id = s.id"
    if public_only:
        where += " AND d.visibility='public'"
    return ("(SELECT GROUP_CONCAT(DISTINCT d.type ORDER BY d.type "
            "SEPARATOR '\n') FROM note_series_items si "
            "JOIN docs d ON d.id = si.doc_id WHERE " + where + ")")


def _type_exists_sql():
    """系列里有该分类的公开章节（分类筛选时系列仍占一个入口）。"""
    if use_resources():
        return ("EXISTS (SELECT 1 FROM note_series_items si "
                "JOIN resources r ON r.id = si.doc_id "
                "JOIN docs d ON d.id = r.id WHERE si.series_id = s.id "
                "AND r.visibility='public' AND r.deleted_at IS NULL "
                "AND d.type = %s)")
    return ("EXISTS (SELECT 1 FROM note_series_items si "
            "JOIN docs d ON d.id = si.doc_id WHERE si.series_id = s.id "
            "AND d.visibility='public' AND d.type = %s)")


def _type_counts_for_series(cur, series_ids, public_only=False):
    """批量算章节分类计数（广场 chips 发现合集分类用）。"""
    if not series_ids:
        return {}
    ph = ','.join(['%s'] * len(series_ids))
    if use_resources():
        where = "si.series_id IN (" + ph + ") AND r.deleted_at IS NULL"
        if public_only:
            where += " AND r.visibility='public'"
        sql = ("SELECT si.series_id, d.type AS t, COUNT(*) AS c "
               "FROM note_series_items si "
               "JOIN resources r ON r.id = si.doc_id "
               "JOIN docs d ON d.id = r.id WHERE " + where +
               " GROUP BY si.series_id, d.type")
    else:
        where = "si.series_id IN (" + ph + ")"
        if public_only:
            where += " AND d.visibility='public'"
        sql = ("SELECT si.series_id, d.type AS t, COUNT(*) AS c "
               "FROM note_series_items si "
               "JOIN docs d ON d.id = si.doc_id WHERE " + where +
               " GROUP BY si.series_id, d.type")
    cur.execute(sql, list(series_ids))
    out = {}
    for r in cur.fetchall():
        if r.get('t'):
            out.setdefault(r['series_id'], {})[r['t']] = r['c']
    return out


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
        'latest_updated_at': _unix(r.get('latest_updated_at') or
                                   r.get('updated_at')),
        'chapter_types': [x for x in (r.get('chapter_types') or '').split('\n')
                          if x],
        'chapter_type_counts': r.get('chapter_type_counts') or {},
    }
    if public_count is not None:
        data['public_count'] = public_count
    return data


def _fetch_series(cur, series_id):
    cur.execute(
        "SELECT s.id, s.user_id, s.title, s.cover, s.description, "
        "CAST(s.created_at AS CHAR) AS created_at, "
        "CAST(s.updated_at AS CHAR) AS updated_at, "
        "CAST(" + _latest_updated_sql() + " AS CHAR) AS latest_updated_at, "
        + _chapter_types_sql() + " AS chapter_types, " +
        _AUTHOR_COLS +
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
    counts = {}
    for c in chapters:
        if c.get('type'):
            counts[c['type']] = counts.get(c['type'], 0) + 1
    data['chapter_type_counts'] = counts
    data['chapter_types'] = sorted(counts)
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
        type_filter = (request.args.get('type') or '').strip()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                pub = _public_count_sql()
                where = pub + " > 0"
                params = []
                if type_filter:
                    where += " AND " + _type_exists_sql()
                    params.append(type_filter)
                cur.execute(
                    "SELECT COUNT(*) AS c FROM note_series s WHERE " + where,
                    params)
                total = cur.fetchone()['c']
                latest = _latest_updated_sql(public_only=True)
                cur.execute(
                    "SELECT s.id, s.user_id, s.title, s.cover, s.description, "
                    "CAST(s.created_at AS CHAR) AS created_at, "
                    "CAST(s.updated_at AS CHAR) AS updated_at, "
                    "CAST(" + latest + " AS CHAR) AS latest_updated_at, " +
                    _chapter_types_sql(public_only=True) +
                    " AS chapter_types, " +
                    _AUTHOR_COLS + ", " + pub + " AS chapter_count "
                    "FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id "
                    "WHERE " + where + " "
                    "ORDER BY " + latest + " DESC, s.id DESC "
                    "LIMIT %s OFFSET %s",
                    params + [limit, (page - 1) * limit])
                rows = cur.fetchall()
                counts = _type_counts_for_series(
                    cur, [r['id'] for r in rows], public_only=True)
                items = []
                for r in rows:
                    r['chapter_type_counts'] = counts.get(r['id'], {})
                    items.append(_series_data(r))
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
                    "CAST(s.updated_at AS CHAR) AS updated_at, "
                    "CAST(" + _latest_updated_sql() +
                    " AS CHAR) AS latest_updated_at, " +
                    _chapter_types_sql() + " AS chapter_types, " +
                    _AUTHOR_COLS + ", " + _total_count_sql() +
                    " AS chapter_count, " + _public_count_sql() +
                    " AS public_count "
                    "FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id "
                    "WHERE s.user_id = %s "
                    "ORDER BY " + _latest_updated_sql() +
                    " DESC, s.id DESC", (user['id'],))
                rows = cur.fetchall()
                counts = _type_counts_for_series(
                    cur, [r['id'] for r in rows])
                items = []
                for r in rows:
                    r['chapter_type_counts'] = counts.get(r['id'], {})
                    items.append(_series_data(
                        r, public_count=r.get('public_count')))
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
                cur.execute(
                    "SELECT doc_id, upload_key FROM note_series_items "
                    "WHERE series_id = %s", (series_id,))
                old_keys = {r['doc_id']: r.get('upload_key')
                            for r in cur.fetchall()}
                cur.execute("DELETE FROM note_series_items WHERE series_id = %s",
                            (series_id,))
                for idx, did in enumerate(doc_ids):
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order, upload_key) "
                        "VALUES (%s, %s, %s, %s)",
                        (series_id, did, idx, old_keys.get(did)))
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


# ── 单章归属：直达打开时知道它属于哪本合集 ───────────────────
@bp.route('/api/series/by-doc/<int:doc_id>', methods=['GET'])
def series_by_doc(doc_id):
    """返回包含该文章的系列上下文（位置 + 上一章/下一章）。

    游客只看得到还有公开章节、且本章公开的系列；作者本人能看到自己
    系列的全部章节。文章可同时编入多本，故 items 是数组。
    """
    try:
        user = get_current_user()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT DISTINCT s.id FROM note_series s "
                    "JOIN note_series_items si ON si.series_id = s.id "
                    "WHERE si.doc_id = %s ORDER BY s.updated_at DESC, s.id DESC",
                    (doc_id,))
                series_ids = [r['id'] for r in cur.fetchall()]
                items = []
                for sid in series_ids:
                    row = _fetch_series(cur, sid)
                    if not row:
                        continue
                    is_owner = bool(user) and user['id'] == row['user_id']
                    chapters = _fetch_chapters(
                        cur, sid, only_public=not is_owner,
                        user_id=user['id'] if user else None)
                    pos = next((i for i, c in enumerate(chapters)
                                if c['doc_id'] == doc_id), -1)
                    if pos < 0:
                        continue
                    public_count = sum(
                        1 for c in chapters if c['visibility'] == 'public')
                    data = _series_data(
                        row, chapter_count=public_count,
                        public_count=public_count if is_owner else None)
                    data['is_mine'] = is_owner
                    items.append({
                        'series': data,
                        'position': pos + 1,
                        'total': len(chapters),
                        'previous': chapters[pos - 1] if pos > 0 else None,
                        'next': (chapters[pos + 1]
                                 if pos + 1 < len(chapters) else None),
                    })
        finally:
            conn.close()
        return _ok({'items': items})
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


def _escape_like(text):
    return (text.replace('\\', '\\\\').replace('%', '\\%')
            .replace('_', '\\_'))


def search_series(cur, query, scope='mixed', user=None, type_filter='',
                  limit=10):
    """搜索命中的系列（合集优先展示）：标题/简介/作者/章节标题命中。

    可见性与笔记搜索同口径：public 只回有公开章节的；mine 只回自己的；
    mixed 回公开的 + 自己的。每个关键词都必须在某一处命中（AND）。
    """
    terms = [t for t in (query or '').strip().split() if t][:10]
    if not terms:
        return []
    pub = _public_count_sql()
    where = []
    params = []
    if scope == 'mine':
        if not user:
            return []
        where.append('s.user_id = %s')
        params.append(user['id'])
    elif scope == 'public':
        where.append(pub + ' > 0')
    elif user:
        where.append('(' + pub + ' > 0 OR s.user_id = %s)')
        params.append(user['id'])
    else:
        where.append(pub + ' > 0')
    if type_filter:
        where.append(_type_exists_sql())
        params.append(type_filter)
    for term in terms:
        pat = '%' + _escape_like(term) + '%'
        where.append(
            "(s.title LIKE %s OR s.description LIKE %s "
            "OR u.nickname LIKE %s OR u.username LIKE %s OR EXISTS ("
            "SELECT 1 FROM note_series_items si "
            "JOIN docs d ON d.id = si.doc_id "
            "WHERE si.series_id = s.id AND d.title LIKE %s))")
        params += [pat, pat, pat, pat, pat]
    latest = _latest_updated_sql(public_only=(scope == 'public'))
    score_parts = []
    score_params = []
    for term in terms:
        pat = '%' + _escape_like(term) + '%'
        score_parts.append(
            "(CASE WHEN s.title = %s THEN 100 "
            "WHEN s.title LIKE %s THEN 60 "
            "WHEN s.title LIKE %s THEN 40 "
            "WHEN s.description LIKE %s THEN 15 ELSE 5 END)")
        score_params += [term, _escape_like(term) + '%', pat, pat]
    cur.execute(
        "SELECT s.id, s.user_id, s.title, s.cover, s.description, "
        "CAST(s.created_at AS CHAR) AS created_at, "
        "CAST(s.updated_at AS CHAR) AS updated_at, "
        "CAST(" + latest + " AS CHAR) AS latest_updated_at, " +
        _chapter_types_sql(public_only=(scope == 'public')) +
        " AS chapter_types, " +
        _AUTHOR_COLS + ", " + pub +
        " AS chapter_count, (" + " + ".join(score_parts) + ") AS _score "
        "FROM note_series s LEFT JOIN users u ON u.id = s.user_id "
        "WHERE " + " AND ".join(where) +
        " ORDER BY _score DESC, " + latest + " DESC, s.id DESC LIMIT %s",
        score_params + params + [max(1, min(20, limit))])
    rows = cur.fetchall()
    counts = _type_counts_for_series(
        cur, [r['id'] for r in rows],
        public_only=(scope == 'public'))
    out = []
    for r in rows:
        r['chapter_type_counts'] = counts.get(r['id'], {})
        data = _series_data(r)
        data['score'] = float(r.get('_score') or 0)
        out.append(data)
    return out


# ── 整套上传：一次多选，逐篇公开并编入目录 ───────────────────
def _batch_files():
    files = [f for f in request.files.getlist('files')
             if f and (f.filename or '').strip()]
    titles = request.form.getlist('titles')
    keys = request.form.getlist('upload_keys')
    positions = request.form.getlist('positions')
    items = []
    for i, f in enumerate(files):
        try:
            f.stream.seek(0)
            raw = f.stream.read()
        except Exception:
            raw = b''
        try:
            position = int(positions[i]) if i < len(positions) else i
        except (TypeError, ValueError):
            position = i
        items.append({
            'filename': f.filename.strip(),
            'raw': raw,
            'title': titles[i].strip() if i < len(titles) else '',
            'upload_key': (keys[i].strip()[:80]
                           if i < len(keys) and keys[i].strip() else None),
            'position': max(0, position),
        })
    return items


def _run_batch_upload(user, series_id, items, type_val,
                      insert_at_positions=False):
    """逐篇导入并编入；单篇失败不影响已成功的，逐篇回报结果。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) AS c, COALESCE(MAX(sort_order), -1) AS m "
                "FROM note_series_items WHERE series_id = %s", (series_id,))
            stat = cur.fetchone() or {}
            item_count = stat.get('c') or 0
            base_order = (stat.get('m') or -1) + 1
    finally:
        conn.close()

    results = []
    for item in items:
        result = {
            'upload_key': item['upload_key'],
            'filename': item['filename'],
            'title': item['title'] or item['filename'].rsplit('.', 1)[0],
            'status': 'failed',
            'doc_id': None,
            'public_id': None,
            'error': None,
        }
        # 幂等：同一 upload_key 已编入就认回原章节，不重复建文章。
        if item['upload_key']:
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT si.doc_id, d.public_id, d.title "
                        "FROM note_series_items si "
                        "JOIN docs d ON d.id = si.doc_id "
                        "WHERE si.series_id = %s AND si.upload_key = %s",
                        (series_id, item['upload_key']))
                    old = cur.fetchone()
            finally:
                conn.close()
            if old:
                result.update(status='existing', doc_id=old['doc_id'],
                              public_id=old.get('public_id'),
                              title=old.get('title') or result['title'])
                results.append(result)
                continue
        if item_count >= MAX_ITEMS:
            result['error'] = '一个系列最多 %d 篇，这篇没有传进去' % MAX_ITEMS
            results.append(result)
            continue
        imported, error, _status = import_bytes_to_doc(
            user, item['raw'], item['filename'], title=item['title'],
            type_val=type_val or '笔记', visibility='public')
        if error or not imported:
            raw_error = (error or {}).get('error')
            if isinstance(raw_error, dict):
                raw_error = raw_error.get('message')
            result['error'] = raw_error or '这篇没有传成功，请重试'
            results.append(result)
            continue
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if insert_at_positions:
                    # positions 是目录下标：把新章插到那个位置，
                    # 后面的章节整体后移并重编序号。失败篇重试回
                    # 原位、补章插队都靠这条，不受旧序号空洞影响。
                    cur.execute(
                        "SELECT doc_id FROM note_series_items "
                        "WHERE series_id = %s AND doc_id <> %s "
                        "ORDER BY sort_order ASC, id ASC",
                        (series_id, imported['id']))
                    ordered = [r['doc_id'] for r in cur.fetchall()]
                    index = max(0, min(item['position'], len(ordered)))
                    ordered.insert(index, imported['id'])
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order, upload_key) "
                        "VALUES (%s, %s, %s, %s) "
                        "ON DUPLICATE KEY UPDATE "
                        "upload_key = VALUES(upload_key)",
                        (series_id, imported['id'], index,
                         item['upload_key']))
                    for idx, did in enumerate(ordered):
                        cur.execute(
                            "UPDATE note_series_items SET sort_order = %s "
                            "WHERE series_id = %s AND doc_id = %s",
                            (idx, series_id, did))
                else:
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order, upload_key) "
                        "VALUES (%s, %s, %s, %s) "
                        "ON DUPLICATE KEY UPDATE "
                        "sort_order = VALUES(sort_order), "
                        "upload_key = VALUES(upload_key)",
                        (series_id, imported['id'],
                         base_order + item['position'],
                         item['upload_key']))
                cur.execute(
                    "UPDATE note_series SET updated_at = NOW() WHERE id = %s",
                    (series_id,))
            conn.commit()
        finally:
            conn.close()
        item_count += 1
        result.update(status='created', doc_id=imported['id'],
                      public_id=imported.get('public_id'),
                      title=imported.get('title') or result['title'])
        results.append(result)

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_series(cur, series_id)
            detail = _detail(cur, row, user)
    finally:
        conn.close()
    return {'series': detail, 'results': results}


@bp.route('/api/series/batch-upload', methods=['POST'])
def batch_upload_new_series():
    """发布合集：建系列 + 一次多文件逐篇导入公开并按序编入。

    multipart：title / description / cover / type + files[]，
    titles[] / upload_keys[] / positions[] 与 files[] 一一对应。
    单篇失败只在 results 里报那一篇，已成功的照常成书；失败篇之后
    走 append 接口带同一 upload_key 重试，不重复建文章。
    """
    user, err = _auth_user()
    if err:
        return err
    title, err = _valid_title(request.form.get('title'))
    if err:
        return err
    cover, err = _valid_cover(request.form.get('cover') or None)
    if err:
        return err
    desc, err = _valid_desc(request.form.get('description') or None)
    if err:
        return err
    items = _batch_files()
    if not items:
        return _err('validation_error', '请先选择要上传的文件', 400)
    if len(items) > MAX_BATCH_FILES:
        return _err('validation_error',
                    '一次最多传 %d 个文件' % MAX_BATCH_FILES, 400)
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
        finally:
            conn.close()
        data = _run_batch_upload(
            user, sid, items,
            (request.form.get('type') or '').strip() or '笔记')
        return _ok(data, status=201)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


@bp.route('/api/series/<int:series_id>/batch-upload', methods=['POST'])
def batch_upload_append(series_id):
    """补章 / 单篇重试：往已有系列追加文件。

    insert_at_positions=1 时 positions 是目录里的绝对位置（重试失败篇
    回到原位）；默认 positions 是相对追加顺序（补章排在现有目录后）。
    """
    user, err = _auth_user()
    if err:
        return err
    items = _batch_files()
    if not items:
        return _err('validation_error', '请先选择要上传的文件', 400)
    if len(items) > MAX_BATCH_FILES:
        return _err('validation_error',
                    '一次最多传 %d 个文件' % MAX_BATCH_FILES, 400)
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row or row['user_id'] != user['id']:
                    return _err('not_found', '系列不存在', 404)
        finally:
            conn.close()
        data = _run_batch_upload(
            user, series_id, items,
            (request.form.get('type') or '').strip() or '笔记',
            insert_at_positions=request.form.get('insert_at_positions') == '1')
        return _ok(data)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 章节改名（编辑页里改，不用进文章编辑器）──────────────────
@bp.route('/api/series/<int:series_id>/items/<int:doc_id>',
          methods=['PUT'])
def rename_series_chapter(series_id, doc_id):
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    title = (body.get('title') or '').strip()         if isinstance(body.get('title'), str) else ''
    if not title:
        return _err('validation_error', '章节名不能为空', 400)
    if len(title) > 255:
        return _err('validation_error', '章节名最多 255 字', 400)
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row or row['user_id'] != user['id']:
                    return _err('not_found', '系列不存在', 404)
                cur.execute(
                    "SELECT doc_id FROM note_series_items "
                    "WHERE series_id = %s AND doc_id = %s",
                    (series_id, doc_id))
                if not cur.fetchone():
                    return _err('not_found', '章节不在这个系列里', 404)
                cur.execute(
                    "UPDATE docs SET title = %s, updated_at = NOW() "
                    "WHERE id = %s AND user_id = %s",
                    (title, doc_id, user['id']))
                try:
                    cur.execute(
                        "UPDATE resources SET title = %s, updated_at = NOW() "
                        "WHERE id = %s AND user_id = %s",
                        (title, doc_id, user['id']))
                except Exception:
                    pass
                cur.execute(
                    "UPDATE note_series SET updated_at = NOW() WHERE id = %s",
                    (series_id,))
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
                    if did in already:
                        continue
                    cur.execute(
                        "INSERT INTO reading_list (user_id, doc_id, source) "
                        "VALUES (%s, %s, 'series') "
                        "ON DUPLICATE KEY UPDATE source = VALUES(source)",
                        (user['id'], did))
                    added += 1
            conn.commit()
        finally:
            conn.close()
        return _ok({'added': added, 'total': len(doc_ids)})
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)
