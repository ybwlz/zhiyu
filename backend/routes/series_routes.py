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
import re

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


def _series_data(r, chapter_count=None, public_count=None,
                 include_source=False):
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
    # 来源文件夹只回作者本人（文件夹名是私人整理信息，不进公开列表/游客详情）
    data['source_folder_id'] = r.get('source_folder_id') if include_source else None
    data['source_folder_name'] = r.get('source_folder_name') if include_source else None
    if include_source and r.get('pending_sync_count') is not None:
        data['pending_sync_count'] = r['pending_sync_count']
    return data


def _fetch_series(cur, series_id):
    cur.execute(
        "SELECT s.id, s.user_id, s.title, s.cover, s.description, "
        "s.source_folder_id, f.name AS source_folder_name, "
        "CAST(s.created_at AS CHAR) AS created_at, "
        "CAST(s.updated_at AS CHAR) AS updated_at, " + _AUTHOR_COLS +
        " FROM note_series s LEFT JOIN users u ON u.id = s.user_id "
        "LEFT JOIN folders f ON f.id = s.source_folder_id "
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
                        public_count=public_count if is_owner else None,
                        include_source=is_owner)
    if is_owner and series_row.get('source_folder_id'):
        data['pending_sync_count'] = len(_pending_folder_docs(
            cur, series_row['user_id'], series_row['source_folder_id'],
            series_row['id']))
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
                    "s.source_folder_id, f.name AS source_folder_name, "
                    "CAST(s.created_at AS CHAR) AS created_at, "
                    "CAST(s.updated_at AS CHAR) AS updated_at, " +
                    _AUTHOR_COLS + ", " + _total_count_sql() +
                    " AS chapter_count, " + _public_count_sql() +
                    " AS public_count "
                    "FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id "
                    "LEFT JOIN folders f ON f.id = s.source_folder_id "
                    "WHERE s.user_id = %s "
                    "ORDER BY s.updated_at DESC, s.id DESC", (user['id'],))
                rows = cur.fetchall()
                for r in rows:
                    if r.get('source_folder_id'):
                        r['pending_sync_count'] = len(_pending_folder_docs(
                            cur, user['id'], r['source_folder_id'], r['id']))
                items = [
                    _series_data(r, public_count=r.get('public_count'),
                                 include_source=True)
                    for r in rows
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


# ── 文件夹与合集打通（2026-12-11，yao：文件夹不就可以作为合集上传吗）──
# 文件夹是私人整理、合集是公开成书，两边不合并；只加来源关联：
# 文件夹一键发布为合集、存量合集认领同名文件夹、文件夹新篇一键同步。
# 同步口径走查定：不自动同步（私下往文件夹塞草稿不该悄悄进公开合集），
# 只在作者侧露出「有 N 篇新笔记」入口，点一下才同步，不打扰。

_CN_DIGITS = {'零': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4,
              '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}


def _cn_number(text):
    """中文数字转 int（十/十一/二十九/一百零三），认不出返回 None。"""
    if not text or any(c not in _CN_DIGITS and c not in '十百' for c in text):
        return None
    total, current = 0, 0
    for c in text:
        if c in _CN_DIGITS:
            current = _CN_DIGITS[c]
        elif c == '十':
            total += (current or 1) * 10
            current = 0
        elif c == '百':
            total += (current or 1) * 100
            current = 0
    return total + current


def natural_title_key(title):
    """标题自然序键：第2篇 < 第10篇、第二章 < 第十章、01-x < 02-x。
    把标题切成文本/数字段，数字段按数值比；中文数字只认「第X」形态，
    避免把标题里普通汉字误当序号。"""
    text = (title or '').strip()
    parts = []
    pos = 0
    for m in re.finditer(r'第(\d+|[零一二两三四五六七八九十百]+)|\d+', text):
        if m.start() > pos:
            parts.append((1, text[pos:m.start()]))
        if m.group(1):
            num = int(m.group(1)) if m.group(1).isdigit() \
                else _cn_number(m.group(1))
            parts.append((0, num if num is not None else 0))
        else:
            parts.append((0, int(m.group(0))))
        pos = m.end()
    if pos < len(text):
        parts.append((1, text[pos:]))
    return parts


def _folder_of(cur, folder_id, user_id):
    cur.execute("SELECT id, name FROM folders WHERE id = %s AND user_id = %s",
                (folder_id, user_id))
    return cur.fetchone()


def _folder_docs(cur, user_id, folder_id):
    """文件夹直属笔记（不含子文件夹），按标题自然序。"""
    if use_resources():
        cur.execute(
            "SELECT r.id, r.title, r.visibility, d.cover FROM resources r "
            "JOIN docs d ON d.id = r.id "
            "WHERE r.user_id = %s AND r.folder_id = %s AND r.deleted_at IS NULL",
            (user_id, folder_id))
    else:
        cur.execute(
            "SELECT id, title, visibility, cover FROM docs "
            "WHERE user_id = %s AND folder_id = %s", (user_id, folder_id))
    rows = cur.fetchall()
    rows.sort(key=lambda r: natural_title_key(r['title']))
    return rows


def _pending_folder_docs(cur, user_id, folder_id, series_id):
    """文件夹里已公开、还没进合集的笔记（自然序），即待同步清单。"""
    cur.execute("SELECT doc_id FROM note_series_items WHERE series_id = %s",
                (series_id,))
    in_series = {r['doc_id'] for r in cur.fetchall()}
    return [d for d in _folder_docs(cur, user_id, folder_id)
            if d['visibility'] == 'public' and d['id'] not in in_series]


def _publish_docs(cur, doc_ids):
    """把勾选的未公开笔记一并公开（作者在发布页明确勾选才走到这）。
    docs 与 resources 两边都写，哪个是当前读源都不落空。"""
    if not doc_ids:
        return
    ph = ','.join(['%s'] * len(doc_ids))
    cur.execute("UPDATE docs SET visibility = 'public' WHERE id IN (" + ph + ")",
                doc_ids)
    try:
        cur.execute("UPDATE resources SET visibility = 'public' "
                    "WHERE id IN (" + ph + ") AND deleted_at IS NULL", doc_ids)
    except Exception:
        pass


def _linked_series(cur, user_id, folder_id):
    cur.execute("SELECT id, title FROM note_series "
                "WHERE user_id = %s AND source_folder_id = %s "
                "ORDER BY id ASC LIMIT 1", (user_id, folder_id))
    return cur.fetchone()


def _valid_doc_ids(raw):
    if raw is None:
        return None, None
    if not isinstance(raw, list) or \
            any(not isinstance(x, int) or isinstance(x, bool) for x in raw):
        return None, _err('validation_error', 'doc_ids 必须是文章 id 数组', 400)
    if len(raw) > MAX_ITEMS:
        return None, _err('validation_error',
                          '一个合集最多 %d 篇' % MAX_ITEMS, 400)
    if len(set(raw)) != len(raw):
        return None, _err('validation_error', '同一篇文章不能重复编入', 400)
    return raw, None


# ── 文件夹一键发布为合集 ───────────────────────────────────
@bp.route('/api/series/from-folder', methods=['POST'])
def series_from_folder():
    """body: {folder_id, title?, cover?, description?, doc_ids?,
    publish_private?}。doc_ids 省略 = 文件夹全部公开笔记按自然序；
    给了 doc_ids 就按给的顺序，未公开的须 publish_private=true 才一并
    公开编入，否则整单拒绝。文件夹已发布过合集时回 409 + 已有合集 id，
    前端直接打开它，不重复建。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    folder_id = body.get('folder_id')
    if not isinstance(folder_id, int) or isinstance(folder_id, bool):
        return _err('validation_error', 'folder_id 必须是文件夹 id', 400)
    doc_ids, err = _valid_doc_ids(body.get('doc_ids'))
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
                folder = _folder_of(cur, folder_id, user['id'])
                if not folder:
                    return _err('not_found', '文件夹不存在', 404)
                linked = _linked_series(cur, user['id'], folder_id)
                if linked:
                    return _err('already_linked',
                                '这个文件夹已经发布为合集《%s》了' % linked['title'],
                                409)
                title = (body.get('title') or '').strip() \
                    if isinstance(body.get('title'), str) else ''
                if not title:
                    title = folder['name']
                title, err = _valid_title(title)
                if err:
                    return err
                docs = _folder_docs(cur, user['id'], folder_id)
                by_id = {d['id']: d for d in docs}
                if doc_ids is None:
                    chosen = [d for d in docs if d['visibility'] == 'public']
                else:
                    chosen = []
                    for did in doc_ids:
                        d = by_id.get(did)
                        if d is None:
                            return _err('validation_error',
                                        '有文章不在这个文件夹里', 400)
                        chosen.append(d)
                if not chosen:
                    return _err('validation_error',
                                '文件夹里还没有可发布的笔记', 400)
                private = [d for d in chosen if d['visibility'] != 'public']
                if private and not body.get('publish_private'):
                    return _err('validation_error',
                                '勾选里有未公开的笔记，确认一并公开后再发布', 400)
                if private:
                    _publish_docs(cur, [d['id'] for d in private])
                if cover is None:
                    cover = next((d['cover'] for d in chosen if d.get('cover')),
                                 None)
                cur.execute(
                    "INSERT INTO note_series "
                    "(user_id, title, cover, description, source_folder_id) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    (user['id'], title, cover, desc, folder_id))
                sid = cur.lastrowid
                for idx, d in enumerate(chosen):
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                        (sid, d['id'], idx))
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


# ── 存量合集认领文件夹（智能小车式并存的一键关联）────────────
@bp.route('/api/series/<int:series_id>/link-folder', methods=['POST'])
def link_series_folder(series_id):
    """body: {folder_id, sync_items?}。把已有合集认领到同名文件夹：
    记住来源；sync_items=true 时目录换成文件夹公开笔记自然序（封面
    为空则取文件夹首篇封面，合集已有封面不动——封面以合集为准统一）。
    文件夹已被别的合集认领时 409。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    folder_id = body.get('folder_id')
    if not isinstance(folder_id, int) or isinstance(folder_id, bool):
        return _err('validation_error', 'folder_id 必须是文件夹 id', 400)
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row or row['user_id'] != user['id']:
                    return _err('not_found', '合集不存在', 404)
                folder = _folder_of(cur, folder_id, user['id'])
                if not folder:
                    return _err('not_found', '文件夹不存在', 404)
                linked = _linked_series(cur, user['id'], folder_id)
                if linked and linked['id'] != series_id:
                    return _err('already_linked',
                                '这个文件夹已经关联合集《%s》了' % linked['title'],
                                409)
                cur.execute("UPDATE note_series SET source_folder_id = %s, "
                            "updated_at = NOW() WHERE id = %s",
                            (folder_id, series_id))
                if body.get('sync_items'):
                    docs = [d for d in _folder_docs(cur, user['id'], folder_id)
                            if d['visibility'] == 'public']
                    if len(docs) > MAX_ITEMS:
                        return _err('validation_error',
                                    '一个合集最多 %d 篇' % MAX_ITEMS, 400)
                    cur.execute("DELETE FROM note_series_items "
                                "WHERE series_id = %s", (series_id,))
                    for idx, d in enumerate(docs):
                        cur.execute(
                            "INSERT INTO note_series_items "
                            "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                            (series_id, d['id'], idx))
                    if not row.get('cover'):
                        cover = next((d['cover'] for d in docs
                                      if d.get('cover')), None)
                        if cover:
                            cur.execute("UPDATE note_series SET cover = %s "
                                        "WHERE id = %s", (cover, series_id))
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


# ── 文件夹新篇同步进合集 ───────────────────────────────────
@bp.route('/api/series/<int:series_id>/sync-from-folder', methods=['POST'])
def sync_series_from_folder(series_id):
    """把来源文件夹里已公开、还没进合集的笔记按自然序追加到目录尾。
    只追加不删改：合集里手工编的顺序与篇目不动。"""
    user, err = _auth_user()
    if err:
        return err
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row or row['user_id'] != user['id']:
                    return _err('not_found', '合集不存在', 404)
                if not row.get('source_folder_id'):
                    return _err('validation_error',
                                '这个合集没有关联文件夹', 400)
                pending = _pending_folder_docs(
                    cur, user['id'], row['source_folder_id'], series_id)
                cur.execute("SELECT COUNT(*) AS c FROM note_series_items "
                            "WHERE series_id = %s", (series_id,))
                current = cur.fetchone()['c']
                if current + len(pending) > MAX_ITEMS:
                    return _err('validation_error',
                                '一个合集最多 %d 篇，同步后会超' % MAX_ITEMS,
                                400)
                cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS m "
                            "FROM note_series_items WHERE series_id = %s",
                            (series_id,))
                nxt = cur.fetchone()['m'] + 1
                for d in pending:
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                        (series_id, d['id'], nxt))
                    nxt += 1
                if pending:
                    cur.execute("UPDATE note_series SET updated_at = NOW() "
                                "WHERE id = %s", (series_id,))
            conn.commit()
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                data = _detail(cur, row, user)
                data['added'] = len(pending)
        finally:
            conn.close()
        return _ok(data)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)
