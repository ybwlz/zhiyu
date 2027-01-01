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
from flask import Blueprint, request, jsonify, send_file
from datetime import datetime
import io
import json
import zipfile
import re

from db import get_conn
from seo_static import purge_series_static
from notification_prefs import wants as _notif_wants
from auth import get_current_user, get_current_viewer, require_login
from resource_read import use_resources
from routes.import_routes import import_bytes_to_doc
from utils import DOC_SELECT, RES_DOC_SELECT, viewer_sees_banned_author
from signed_uploads import sign_url, strip_signatures
from recycle_bin import fetch_note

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
                "u.public_id AS author_public_id, "
                "COALESCE(u.banned,0) AS author_banned")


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
            "WHERE si.series_id = s.id AND d.visibility='public' "
            "AND d.trashed_at IS NULL)")


def _total_count_sql():
    # 回收站章节目录隐藏、计数也隐藏（恢复后原位回来再计入）
    if use_resources():
        return ("(SELECT COUNT(*) FROM note_series_items si "
                "JOIN resources r ON r.id = si.doc_id "
                "WHERE si.series_id = s.id AND r.deleted_at IS NULL)")
    return ("(SELECT COUNT(*) FROM note_series_items si "
            "JOIN docs d ON d.id = si.doc_id "
            "WHERE si.series_id = s.id AND d.trashed_at IS NULL)")


def _latest_updated_sql(public_only=False):
    """系列最近更新：系列本体与章节更新取较晚者（别名 s）。"""
    if use_resources():
        where = "si.series_id = s.id AND r.deleted_at IS NULL"
        if public_only:
            where += " AND r.visibility='public'"
        chapter = ("(SELECT MAX(r.updated_at) FROM note_series_items si "
                   "JOIN resources r ON r.id = si.doc_id WHERE " + where + ")")
    else:
        where = "si.series_id = s.id AND d.trashed_at IS NULL"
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
    where = "si.series_id = s.id AND d.trashed_at IS NULL"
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
            "AND d.visibility='public' AND d.trashed_at IS NULL "
            "AND d.type = %s)")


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
        where = "si.series_id IN (" + ph + ") AND d.trashed_at IS NULL"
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
        'latest_updated_at': _unix(r.get('latest_updated_at') or
                                   r.get('updated_at')),
        'chapter_types': [x for x in (r.get('chapter_types') or '').split('\n')
                          if x],
        'chapter_type_counts': r.get('chapter_type_counts') or {},
        'hidden': bool(r.get('hidden')),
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
        "SELECT s.id, s.user_id, s.title, s.cover, s.description, COALESCE(s.hidden,0) AS hidden, "
        "s.source_folder_id, f.name AS source_folder_name, "
        "CAST(s.created_at AS CHAR) AS created_at, "
        "CAST(s.updated_at AS CHAR) AS updated_at, "
        "CAST(" + _latest_updated_sql() + " AS CHAR) AS latest_updated_at, "
        + _chapter_types_sql() + " AS chapter_types, " +
        _AUTHOR_COLS +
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
               "WHERE si.series_id = %s AND r.deleted_at IS NULL "
               "AND d.trashed_at IS NULL")
        if only_public:
            sql += " AND r.visibility = 'public'"
    else:
        sql = (DOC_SELECT + ", si.sort_order AS sort_order "
               "FROM note_series_items si "
               "JOIN docs d ON d.id = si.doc_id "
               "LEFT JOIN users u ON d.user_id = u.id "
               "WHERE si.series_id = %s AND d.trashed_at IS NULL")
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
            'cover': (r.get('cover') if r.get('visibility') == 'public'
                      else sign_url(r.get('cover'))),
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
    if not is_owner:
        # 最近更新只认公开章：私密章何时动过不给外人看
        pub_latest = max([c['updated_at'] or 0 for c in chapters] +
                         [_unix(series_row.get('updated_at')) or 0])
        data['latest_updated_at'] = pub_latest
    data['is_mine'] = is_owner
    data['is_following'], data['follower_count'] = _follow_state(cur, series_row['id'], user)
    data['chapters'] = chapters
    counts = {}
    for c in chapters:
        if c.get('type'):
            counts[c['type']] = counts.get(c['type'], 0) + 1
    data['chapter_type_counts'] = counts
    data['chapter_types'] = sorted(counts)
    return data

def _follow_state(cur, series_id, user):
    cur.execute("SELECT COUNT(*) AS c FROM series_follows WHERE series_id=%s",(series_id,))
    count=cur.fetchone()['c']
    following=False
    if user:
        cur.execute("SELECT 1 FROM series_follows WHERE series_id=%s AND user_id=%s",(series_id,user['id']))
        following=cur.fetchone() is not None
    return following,count

def _notify_new_chapters(cur, series_row, new_doc_ids):
    """新章节进合集：给追更者发站内通知（作者本人不发）。"""
    if not new_doc_ids: return 0
    cur.execute("SELECT user_id FROM series_follows WHERE series_id=%s AND user_id<>%s",(series_row['id'],series_row['user_id']))
    followers=[r['user_id'] for r in cur.fetchall()]
    if not followers: return 0
    ph=','.join(['%s']*len(new_doc_ids))
    cur.execute("SELECT id,title FROM docs WHERE id IN ("+ph+")",new_doc_ids)
    titles={r['id']:r['title'] for r in cur.fetchall()}
    n=0
    for did in new_doc_ids:
        extra=json.dumps({'series_id':series_row['id'],'series_title':series_row['title'],'chapter_title':titles.get(did,'')},ensure_ascii=False)
        for uid in followers:
            if not _notif_wants(cur,uid,'series_update'): continue
            cur.execute("INSERT INTO notifications (user_id,actor_id,type,doc_id,extra) VALUES (%s,%s,'series_update',%s,%s)",(uid,series_row['user_id'],did,extra)); n+=1
    return n


def _trashed_items(cur, series_id):
    """目录里正躺在回收站的章节（doc_id/sort_order/upload_key）。
    整单替换目录（编目/认领文件夹同步）时先记下、换完再原位放回，
    免得作者改一次目录，回收站章节恢复后就回不了合集。"""
    cur.execute(
        "SELECT si.doc_id, si.sort_order, si.upload_key "
        "FROM note_series_items si WHERE si.series_id = %s AND ("
        "EXISTS (SELECT 1 FROM docs d WHERE d.id = si.doc_id "
        "AND d.trashed_at IS NOT NULL) OR "
        "EXISTS (SELECT 1 FROM resources r WHERE r.id = si.doc_id "
        "AND r.trashed_at IS NOT NULL))", (series_id,))
    return cur.fetchall()


def _restore_trashed_items(cur, series_id, preserved, exclude_ids):
    for it in preserved:
        if it['doc_id'] in exclude_ids:
            continue
        cur.execute(
            "INSERT INTO note_series_items "
            "(series_id, doc_id, sort_order, upload_key) "
            "VALUES (%s, %s, %s, %s)",
            (series_id, it['doc_id'], it['sort_order'],
             it.get('upload_key')))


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
    return (strip_signatures(raw) or None), None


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
    """广场公开合集列表；带 q= 时是真搜索（2026-12-26）：匹配合集
    标题/简介/作者 + 公开章节的标题/正文，多词 AND，相关度排序，
    分页 total/has_more 与列表同口径。只回有公开章节的合集——
    私密合集、私密章节都不进结果，未登录与登录同口径（自己的私密
    合集走 /series/mine 与 /api/search scope=mine）。

    带 author_id= 时按作者过滤（2026-12-26，他人主页合集 tab）：
    游客/他人/管理员看别人只回有公开章节且未被管理员隐藏的合集，
    chapter_count 只数公开章节，私密/空/隐藏合集的标题与篇数不
    泄露（管理员看全量走 /api/admin/series，公开列表不开后门，
    与详情非作者 hidden 404 同口径）；作者本人查自己回自己的全部
    （含空合集/全私密/被隐藏，hidden 如实带回，chapter_count 是
    总篇数、另带 public_count，与 /series/mine 同口径）。分页与
    广场列表一致；author_id 非法 400，作者不存在回空列表。"""
    try:
        page = max(1, request.args.get('page', 1, type=int))
        limit = request.args.get('limit', 50, type=int)
        limit = min(100, max(1, limit))
        type_filter = (request.args.get('type') or '').strip()
        q = request.args.get('q', '') or ''
        if len(q) > 100:
            return _err('validation_error', '关键词太长，最多 100 字', 400)
        author_id = None
        author_raw = request.args.get('author_id')
        if author_raw is not None:
            author_raw = author_raw.strip()
            if not author_raw.isdigit() or int(author_raw) <= 0:
                return _err('validation_error', 'author_id 不合法', 400)
            author_id = int(author_raw)
        viewer = get_current_viewer(author_id)
        is_owner = bool(viewer) and viewer['id'] == author_id
        is_admin = bool(viewer) and viewer.get('role') == 'admin'
        from search import tokenize
        terms = tokenize(q)
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                pub = _public_count_sql()
                params = []
                if author_id is not None and not is_owner and not is_admin:
                    # 按作者查=主页合集 tab：主页不公开时对外隐藏
                    # （广场不带 author_id 的列表不受影响）
                    from privacy import can_view_profile
                    if not can_view_profile(
                            cur, viewer['id'] if viewer else None,
                            author_id):
                        return _ok({'items': [], 'total': 0, 'page': page,
                                    'limit': limit, 'has_more': False})
                if is_owner:
                    # 本人查自己：自己的全部（含空/全私密/被隐藏）
                    where = "s.user_id = %s"
                    params.append(author_id)
                elif author_id is not None:
                    where = (pub + " > 0 AND COALESCE(s.hidden, 0) = 0 "
                             "AND s.user_id = %s")
                    params.append(author_id)
                    if not is_admin:
                        # 被封禁作者的合集对外隐藏（本人走 is_owner、站长可看）
                        where += " AND COALESCE(u.banned,0) = 0"
                else:
                    where = pub + " > 0 AND COALESCE(s.hidden, 0) = 0"
                    if not is_admin:  # 站长看全量含被封禁作者（审核需要）
                        where += " AND COALESCE(u.banned,0) = 0"
                # following=1（动态关注流）：服务端只回关注的人的合集，
                # 与 /api/docs following 同口径；游客回空不回全站。
                # 此前前端拉全站前 100 本再筛，关注者的合集会被挤掉。
                if request.args.get('following') in ('1', 'true') \
                        and author_id is None:
                    if viewer:
                        where += (" AND s.user_id IN (SELECT followee_id "
                                  "FROM follows WHERE follower_id=%s)")
                        params.append(viewer['id'])
                    else:
                        where += " AND 1=0"
                if type_filter:
                    where += " AND " + _type_exists_sql()
                    params.append(type_filter)
                score_sql, score_params = '', []
                order = None
                if terms:
                    parts, part_params = _series_term_where(
                        cur, terms,
                        viewer_id=author_id if is_owner else None)
                    where += " AND " + " AND ".join(parts)
                    params += part_params
                    score_parts, score_params = _series_score(terms)
                    score_sql = ", (" + " + ".join(score_parts) + ") AS _score"
                    order = "_score DESC, "
                cur.execute(
                    "SELECT COUNT(*) AS c FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id WHERE " + where,
                    params)
                total = cur.fetchone()['c']
                latest = _latest_updated_sql(public_only=not is_owner)
                # 本人：篇数是总篇数 + public_count（与 /series/mine 同
                # 口径）；别人：只数公开章节，私密章不进篇数不进分类
                count_sql = (_total_count_sql() + " AS chapter_count, " +
                             pub + " AS public_count") if is_owner \
                    else (pub + " AS chapter_count")
                cur.execute(
                    "SELECT s.id, s.user_id, s.title, s.cover, s.description, COALESCE(s.hidden,0) AS hidden, "
                    "CAST(s.created_at AS CHAR) AS created_at, "
                    "CAST(s.updated_at AS CHAR) AS updated_at, "
                    "CAST(" + latest + " AS CHAR) AS latest_updated_at, " +
                    _chapter_types_sql(public_only=not is_owner) +
                    " AS chapter_types, " +
                    _AUTHOR_COLS + ", " + count_sql +
                    score_sql + " "
                    "FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id "
                    "WHERE " + where + " "
                    "ORDER BY " + (order or '') + latest + " DESC, s.id DESC "
                    "LIMIT %s OFFSET %s",
                    score_params + params + [limit, (page - 1) * limit])
                rows = cur.fetchall()
                counts = _type_counts_for_series(
                    cur, [r['id'] for r in rows],
                    public_only=not is_owner)
                items = []
                for r in rows:
                    r['chapter_type_counts'] = counts.get(r['id'], {})
                    data = _series_data(
                        r, public_count=r.get('public_count')
                        if is_owner else None)
                    if terms:
                        data['score'] = float(r.get('_score') or 0)
                    items.append(data)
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
    # 带 limit/page 才分页（网页合集页翻页用）；不带保持全量旧口径
    paging = 'limit' in request.args or 'page' in request.args
    page = max(1, request.args.get('page', 1, type=int) or 1)
    limit = request.args.get('limit', 50, type=int) or 50
    limit = min(500, max(1, limit))
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM note_series "
                            "WHERE user_id=%s", (user['id'],))
                total = cur.fetchone()['c']
                cur.execute(
                    "SELECT s.id, s.user_id, s.title, s.cover, s.description, COALESCE(s.hidden,0) AS hidden, "
                    "s.source_folder_id, f.name AS source_folder_name, "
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
                    "LEFT JOIN folders f ON f.id = s.source_folder_id "
                    "WHERE s.user_id = %s "
                    "ORDER BY " + _latest_updated_sql() +
                    " DESC, s.id DESC" +
                    (" LIMIT %s OFFSET %s" if paging else ""),
                    (user['id'], limit, (page - 1) * limit) if paging
                    else (user['id'],))
                rows = cur.fetchall()
                counts = _type_counts_for_series(
                    cur, [r['id'] for r in rows])
                items = []
                for r in rows:
                    r['chapter_type_counts'] = counts.get(r['id'], {})
                    if r.get('source_folder_id'):
                        r['pending_sync_count'] = len(_pending_folder_docs(
                            cur, user['id'], r['source_folder_id'], r['id']))
                    items.append(_series_data(
                        r, public_count=r.get('public_count'),
                        include_source=True))
        finally:
            conn.close()
        return _ok({'items': items, 'total': total,
                    'has_more': paging and page * limit < total})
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
                user = get_current_viewer(row['user_id'])
                data = _detail(cur, row, user)
                is_owner = user and user['id'] == row['user_id']
                if row.get('author_banned') and not viewer_sees_banned_author(user, row['user_id']):
                    return _err('not_found', '系列不存在', 404)
                if not is_owner and row.get('hidden'):
                    # 管理员已隐藏：对非作者当不存在，不泄露
                    return _err('not_found', '系列不存在', 404)
                if not is_owner and data['chapter_count'] == 0:
                    # 一篇公开章节都没有：对游客当不存在，不泄露
                    return _err('not_found', '系列不存在', 404)
        finally:
            conn.close()
        return _ok(data)
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '服务器开小差了，请稍后再试', 500)


# ── 合集批量详情（广场栏预览，2026-12-27 批量接口组）────────
@bp.route('/api/series/batch', methods=['POST'])
def series_batch():
    """一次传多个合集 id，回广场栏预览所需的最小字段。

    此前 App 合集栏为前 3 章标题逐本调详情（封顶 6 本）；本接口
    {ids:[...]} 一次最多 100 本，回 {items: {"<id>": {...}}}，
    每本带标题/封面/简介/作者/chapter_count（公开篇数，与单查
    详情同口径）/first_chapters（前 3 章 doc_id/title/public_id/
    visibility/sort_order）。不带全量 chapters/is_following/
    follower_count/pending_sync_count，要全量走单查详情。

    可见性与单查 GET /api/series/<id> 完全一致：非作者看管理员
    隐藏的、无公开章节的合集直接不在 items 里（不泄露存在，同
    单查 404，管理员也不开后门）；游客只见公开；作者本人见自己
    的全部（含隐藏/空/全私密，hidden 如实、另带 public_count，
    first_chapters 含私密章并带 visibility）。不存在的 id 同样
    不在 items 里。非法参数 400 说人话，空列表回空 items。"""
    data = request.get_json(silent=True) or {}
    raw_ids = data.get('ids')
    if not isinstance(raw_ids, list):
        return _err('validation_error',
                    '请把要查的合集编号放成一个列表传过来', 400)
    if len(raw_ids) > 100:
        return _err('validation_error',
                    '一次最多查 100 本合集，分几次查吧', 400)
    ids = []
    seen = set()
    for v in raw_ids:
        # bool 是 int 子类，True 不算合集编号
        if isinstance(v, bool) or not isinstance(v, int) or v <= 0:
            return _err('validation_error',
                        '合集编号不对，应该是正整数', 400)
        if v not in seen:
            seen.add(v)
            ids.append(v)
    if not ids:
        return _ok({'items': {}})
    try:
        user = get_current_user()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                ph = ','.join(['%s'] * len(ids))
                cur.execute(
                    "SELECT s.id, s.user_id, s.title, s.cover, "
                    "s.description, COALESCE(s.hidden,0) AS hidden, "
                    "s.source_folder_id, f.name AS source_folder_name, "
                    "CAST(s.created_at AS CHAR) AS created_at, "
                    "CAST(s.updated_at AS CHAR) AS updated_at, "
                    "CAST(" + _latest_updated_sql() +
                    " AS CHAR) AS latest_updated_at, " + _AUTHOR_COLS +
                    " FROM note_series s "
                    "LEFT JOIN users u ON u.id = s.user_id "
                    "LEFT JOIN folders f ON f.id = s.source_folder_id "
                    "WHERE s.id IN (" + ph + ")", ids)
                rows = {r['id']: r for r in cur.fetchall()}
                # 章节只取预览与计数所需列；回收站章节不进（与单查
                # _fetch_chapters 同口径），私密章在组装时按作者过滤
                if use_resources():
                    cur.execute(
                        "SELECT si.series_id, si.doc_id, r.title, "
                        "d.public_id, r.visibility, d.type, si.sort_order "
                        "FROM note_series_items si "
                        "JOIN resources r ON r.id = si.doc_id "
                        "JOIN docs d ON d.id = r.id "
                        "WHERE si.series_id IN (" + ph + ") "
                        "AND r.deleted_at IS NULL "
                        "AND d.trashed_at IS NULL "
                        "ORDER BY si.series_id, si.sort_order, si.id", ids)
                else:
                    cur.execute(
                        "SELECT si.series_id, si.doc_id, d.title, "
                        "d.public_id, d.visibility, d.type, si.sort_order "
                        "FROM note_series_items si "
                        "JOIN docs d ON d.id = si.doc_id "
                        "WHERE si.series_id IN (" + ph + ") "
                        "AND d.trashed_at IS NULL "
                        "ORDER BY si.series_id, si.sort_order, si.id", ids)
                chapters = {}
                for c in cur.fetchall():
                    chapters.setdefault(c['series_id'], []).append(c)
        finally:
            conn.close()
        items = {}
        for sid in ids:
            row = rows.get(sid)
            if not row:
                continue
            user = get_current_viewer(row['user_id'])
            is_owner = bool(user) and user['id'] == row['user_id']
            if row.get('author_banned') and not viewer_sees_banned_author(user, row['user_id']):
                continue
            all_chapters = chapters.get(sid, [])
            public_chapters = [c for c in all_chapters
                               if c['visibility'] == 'public']
            if not is_owner and (row.get('hidden')
                                 or not public_chapters):
                # 与单查同口径：当不存在，不泄露
                continue
            visible = all_chapters if is_owner else public_chapters
            data = _series_data(
                row, chapter_count=len(public_chapters),
                public_count=len(public_chapters) if is_owner else None,
                include_source=is_owner)
            data['is_mine'] = is_owner
            data['first_chapters'] = [{
                'doc_id': c['doc_id'],
                'title': c['title'],
                'public_id': c['public_id'],
                'visibility': c['visibility'],
                'sort_order': c['sort_order'],
            } for c in visible[:3]]
            counts = {}
            for c in visible:
                if c.get('type'):
                    counts[c['type']] = counts.get(c['type'], 0) + 1
            data['chapter_type_counts'] = counts
            data['chapter_types'] = sorted(counts)
            items[str(sid)] = data
        return _ok({'items': items})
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
        purge_series_static(series_id)  # 删合集立刻清 SEO 静态页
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
                # 先取旧目录：已在目录里的章后来转私密仍可保留/排序，
                # 公开校验只对新增章做（否则一章转私密整个目录冻住）
                cur.execute(
                    "SELECT doc_id FROM note_series_items WHERE series_id = %s",
                    (series_id,))
                _existing_ids = {r['doc_id'] for r in cur.fetchall()}
                if doc_ids:
                    # 取严：逐篇核对存在 + 是我的 + 新增须当前公开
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
                            "WHERE id IN (" + ph + ") "
                            "AND trashed_at IS NULL", doc_ids)
                    by_id = {r['id']: r for r in cur.fetchall()}
                    for did in doc_ids:
                        d = by_id.get(did)
                        if d is None:
                            return _err('validation_error',
                                        '文章 %d 不存在' % did, 400)
                        if d['user_id'] != user['id']:
                            return _err('validation_error',
                                        '只能编入自己的文章', 400)
                        if d['visibility'] != 'public' and did not in _existing_ids:
                            return _err('validation_error',
                                        '未公开的文章不能编入系列', 400)
                cur.execute(
                    "SELECT doc_id, upload_key FROM note_series_items "
                    "WHERE series_id = %s", (series_id,))
                _old_rows = cur.fetchall()
                old_keys = {r['doc_id']: r.get('upload_key') for r in _old_rows}
                _old_ids = set(old_keys)
                preserved = _trashed_items(cur, series_id)
                cur.execute("DELETE FROM note_series_items WHERE series_id = %s",
                            (series_id,))
                for idx, did in enumerate(doc_ids):
                    cur.execute(
                        "INSERT INTO note_series_items "
                        "(series_id, doc_id, sort_order, upload_key) "
                        "VALUES (%s, %s, %s, %s)",
                        (series_id, did, idx, old_keys.get(did)))
                _restore_trashed_items(cur, series_id, preserved,
                                       set(doc_ids))
                cur.execute("UPDATE note_series SET updated_at = NOW() "
                            "WHERE id = %s", (series_id,))
                _notify_new_chapters(cur, row, [d for d in doc_ids if d not in _old_ids])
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
                    user = get_current_viewer(row['user_id'])
                    is_owner = bool(user) and user['id'] == row['user_id']
                    if row.get('author_banned') and not viewer_sees_banned_author(user, row['user_id']):
                        continue
                    if not is_owner and row.get('hidden'):
                        continue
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


def _series_score(terms):
    """合集相关度：标题全等/前缀/包含 > 简介 > 章节命中。"""
    parts, params = [], []
    for term in terms:
        pat = '%' + _escape_like(term) + '%'
        parts.append(
            "(CASE WHEN s.title = %s THEN 100 "
            "WHEN s.title LIKE %s THEN 60 "
            "WHEN s.title LIKE %s THEN 40 "
            "WHEN s.description LIKE %s THEN 15 ELSE 5 END)")
        params += [term, _escape_like(term) + '%', pat, pat]
    return parts, params


def _chapter_exists_sql(cur, term, viewer_id):
    """某词在系列某章（标题/正文/提取文本）命中的 EXISTS 子句。

    章节可见性真拦截：只认公开章节，viewer 本人的私密章节除外
    （viewer_id 非空时）；回收站章节不算。生产 MySQL 有 ngram 全文
    索引时走 MATCH（复用笔记搜索的 ft_docs_body / ft_resources_body，
    单字词 ngram 搜不到回落 LIKE，与 search.py 同口径），本地
    MariaDB 走 LIKE。别名约定：外层 note_series s、users u。"""
    pat = '%' + _escape_like(term) + '%'
    use_res = use_resources()
    # 全文可用性（与 search.run_search 同判据）
    use_ft, bool_q = False, None
    try:
        from search import has_fulltext, has_fulltext_res, _bool_term
        bt = _bool_term(term)
        if bt and len(bt) >= 2:
            use_ft = has_fulltext_res(cur) if use_res else has_fulltext(cur)
            bool_q = '+' + bt
    except Exception:
        use_ft = False
    if use_res:
        base = ("EXISTS (SELECT 1 FROM note_series_items si "
                "JOIN resources r ON r.id = si.doc_id "
                "JOIN docs d ON d.id = r.id "
                "WHERE si.series_id = s.id AND r.deleted_at IS NULL "
                "AND d.trashed_at IS NULL AND (r.visibility='public'")
        vis_params = []
        if viewer_id:
            base += " OR r.user_id = %s"
            vis_params.append(viewer_id)
        base += ") AND "
        if use_ft:
            return (base + "MATCH(r.title, r.content, r.extracted_md, r.type) "
                    "AGAINST (%s IN BOOLEAN MODE))", vis_params + [bool_q])
        return (base + "(r.title LIKE %s OR d.content LIKE %s "
                "OR d.extracted_md LIKE %s))",
                vis_params + [pat, pat, pat])
    base = ("EXISTS (SELECT 1 FROM note_series_items si "
            "JOIN docs d ON d.id = si.doc_id "
            "WHERE si.series_id = s.id AND d.trashed_at IS NULL "
            "AND (d.visibility='public'")
    vis_params = []
    if viewer_id:
        base += " OR d.user_id = %s"
        vis_params.append(viewer_id)
    base += ") AND "
    if use_ft:
        return (base + "MATCH(d.title, d.content, d.extracted_md, d.type) "
                "AGAINST (%s IN BOOLEAN MODE))", vis_params + [bool_q])
    return (base + "(d.title LIKE %s OR d.content LIKE %s "
            "OR d.extracted_md LIKE %s))", vis_params + [pat, pat, pat])


def _series_term_where(cur, terms, viewer_id=None):
    """多词 AND：每词须在合集标题/简介/作者或某章标题/正文命中一处。
    已注销作者的昵称不参与匹配（展示已是「已注销用户」）。"""
    parts, params = [], []
    for term in terms:
        pat = '%' + _escape_like(term) + '%'
        chapter_sql, chapter_params = _chapter_exists_sql(cur, term, viewer_id)
        parts.append(
            "(s.title LIKE %s OR s.description LIKE %s "
            "OR (u.cancelled_at IS NULL AND u.nickname LIKE %s) "
            "OR u.username LIKE %s OR " + chapter_sql + ")")
        params += [pat, pat, pat, pat] + chapter_params
    return parts, params


def search_series(cur, query, scope='mixed', user=None, type_filter='',
                  limit=10):
    rows, _total = search_series_page(
        cur, query, scope=scope, user=user, type_filter=type_filter,
        limit=limit, offset=0)
    return rows


def search_series_page(cur, query, scope='mixed', user=None,
                       type_filter='', limit=10, offset=0):
    """搜索命中的系列一页 + 总数（合集优先展示）。

    可见性与笔记搜索同口径：public 只回有公开章节的；mine 只回自己的；
    mixed 回公开的 + 自己的。每个关键词都必须在某一处命中（AND）。
    总数与结果同一 where（只数看得见的），私密合集不靠总数泄露；
    旧版封顶 10 本无总数无分页，超出的合集静默消失（2026-12-28 修）。
    """
    from search import tokenize
    terms = tokenize(query or '')
    if not terms:
        return [], 0
    pub = _public_count_sql()
    where = []
    params = []
    if scope == 'mine':
        if not user:
            return [], 0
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
    # 隐藏合集与封禁/注销作者的合集不进搜索（与广场合集列表同口径）；
    # 本人自己的照常（mine/mixed 里找自己的不误伤）
    if user:
        where.append("(s.user_id = %s OR (COALESCE(s.hidden,0)=0 "
                     "AND COALESCE(u.banned,0)=0 AND u.cancelled_at IS NULL))")
        params.append(user['id'])
    else:
        where.append("COALESCE(s.hidden,0)=0 AND COALESCE(u.banned,0)=0 "
                     "AND u.cancelled_at IS NULL")
    # 章节匹配只认看得见的章节：public 口径只认公开章节；mixed/mine
    # 额外认自己的私密章节（别人的私密章节标题/正文不许把合集带出来）。
    viewer_id = user['id'] if (user and scope != 'public') else None
    parts, part_params = _series_term_where(cur, terms, viewer_id=viewer_id)
    where += parts
    params += part_params
    # mixed 下别人的合集也只认公开章节：私密章的分类/篇数/最近
    # 编辑时间不许进响应（自己的全量走 scope=mine）
    latest = _latest_updated_sql(public_only=(scope != 'mine'))
    score_parts, score_params = _series_score(terms)
    cur.execute(
        "SELECT COUNT(*) AS c FROM note_series s "
        "LEFT JOIN users u ON u.id = s.user_id "
        "WHERE " + " AND ".join(where), params)
    total = int(cur.fetchone()['c'])
    cur.execute(
        "SELECT s.id, s.user_id, s.title, s.cover, s.description, COALESCE(s.hidden,0) AS hidden, "
        "CAST(s.created_at AS CHAR) AS created_at, "
        "CAST(s.updated_at AS CHAR) AS updated_at, "
        "CAST(" + latest + " AS CHAR) AS latest_updated_at, " +
        _chapter_types_sql(public_only=(scope != 'mine')) +
        " AS chapter_types, " +
        _AUTHOR_COLS + ", " + pub +
        " AS chapter_count, (" + " + ".join(score_parts) + ") AS _score "
        "FROM note_series s LEFT JOIN users u ON u.id = s.user_id "
        "WHERE " + " AND ".join(where) +
        " ORDER BY _score DESC, " + latest + " DESC, s.id DESC "
        "LIMIT %s OFFSET %s",
        score_params + params + [max(1, min(50, limit)),
                                 max(0, int(offset))])
    rows = cur.fetchall()
    counts = _type_counts_for_series(
        cur, [r['id'] for r in rows],
        public_only=(scope != 'mine'))
    out = []
    for r in rows:
        r['chapter_type_counts'] = counts.get(r['id'], {})
        data = _series_data(r)
        data['score'] = float(r.get('_score') or 0)
        out.append(data)
    return out, total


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
                      kind=imported.get('kind', 'text'),
                      chars=imported.get('chars', 0),
                      truncated=bool(imported.get('truncated')),
                      title=imported.get('title') or result['title'])
        results.append(result)

    _created=[r['doc_id'] for r in results if r['status']=='created' and r['doc_id']]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_series(cur, series_id)
            if _created and row:
                _notify_new_chapters(cur, row, _created)
            detail = _detail(cur, row, user)
        conn.commit()
    finally:
        conn.close()
    # 合集整套也建导入任务（2026-12-31）：任务中心对账总字数/
    # 截断；建任务失败不挡已成的合集。
    task_id = None
    total_chars = sum(r.get('chars') or 0 for r in results
                      if r['status'] == 'created')
    any_truncated = any(r.get('truncated') for r in results
                        if r['status'] == 'created')
    try:
        import import_tasks as _it
        series_title = (row or {}).get('title') or '合集整套上传'
        task_id = _it.create_task(user['id'], series_title,
                                  title=series_title, mode='auto')
        if _created:
            _it.finish_task(task_id, user['id'], {
                'id': series_id, 'title': series_title,
                'kind': 'archive', 'chars': total_chars,
                'truncated': any_truncated,
                'ok_count': len(_created), 'series_id': series_id})
        else:
            _it.fail_task(task_id, user['id'],
                          '这一套没有一篇传成功', title=series_title)
    except Exception as e:
        print('[series-batch] 建导入任务失败：', e, flush=True)
    return {'series': detail, 'results': results, 'task_id': task_id,
            'chars': total_chars, 'truncated': any_truncated}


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
                note = fetch_note(cur, doc_id)
                if not note or note['trashed_at']:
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
                if not row or (row.get('hidden')
                               and row['user_id'] != user['id']):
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
                # 整本收藏自动追更（yao 定）
                if row['user_id'] != user['id']:
                    cur.execute("INSERT IGNORE INTO series_follows (user_id,series_id) VALUES (%s,%s)",(user['id'],series_id))
            conn.commit()
        finally:
            conn.close()
        return _ok({'added': added, 'total': len(doc_ids), 'is_following': row['user_id'] != user['id']})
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
            "WHERE user_id = %s AND folder_id = %s "
            "AND trashed_at IS NULL", (user_id, folder_id))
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
                    preserved = _trashed_items(cur, series_id)
                    cur.execute("DELETE FROM note_series_items "
                                "WHERE series_id = %s", (series_id,))
                    for idx, d in enumerate(docs):
                        cur.execute(
                            "INSERT INTO note_series_items "
                            "(series_id, doc_id, sort_order) VALUES (%s, %s, %s)",
                            (series_id, d['id'], idx))
                    _restore_trashed_items(
                        cur, series_id, preserved,
                        {d['id'] for d in docs})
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
                    _notify_new_chapters(cur, row, [d['id'] for d in pending])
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

@bp.route('/api/series/<int:series_id>/follow', methods=['POST'])
def follow_series(series_id):
    user, err = _auth_user()
    if err: return err
    try:
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                row=_fetch_series(cur,series_id)
                if not row or row.get('hidden') or not _fetch_chapters(cur,series_id,only_public=True):
                    return _err('not_found','合集不存在',404)
                if row['user_id']==user['id']:
                    return _err('validation_error','自己的合集不用追更',400)
                cur.execute("INSERT IGNORE INTO series_follows (user_id,series_id) VALUES (%s,%s)",(user['id'],series_id))
                following,count=_follow_state(cur,series_id,user)
            conn.commit()
        finally: conn.close()
        return _ok({'is_following':True,'follower_count':count})
    except Exception as e:
        print('[ERROR]',e); return _err('server_error','服务器开小差了，请稍后再试',500)

@bp.route('/api/series/<int:series_id>/follow', methods=['DELETE'])
def unfollow_series(series_id):
    user, err = _auth_user()
    if err: return err
    try:
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM series_follows WHERE user_id=%s AND series_id=%s",(user['id'],series_id))
                following,count=_follow_state(cur,series_id,user)
            conn.commit()
        finally: conn.close()
        return _ok({'is_following':False,'follower_count':count})
    except Exception as e:
        print('[ERROR]',e); return _err('server_error','服务器开小差了，请稍后再试',500)


# ── 整本导出（2026-12-27）：打包 zip，目录+分章 md+合并版，图片跟随 ──
# 权限口径：作者本人导全部章节（含未公开）；他人只导公开且作者开放下载
# 的章节，未公开章节标题/正文都不进包；一篇公开章节都没有（或被隐藏）
# 的合集对他人当不存在（404，不泄露）。游客 401，前端唤起登录带回跳。
@bp.route('/api/series/<int:series_id>/export', methods=['POST'])
@require_login
def export_series(series_id, user=None):
    from export_bundle import ImageCollector, safe_name
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                row = _fetch_series(cur, series_id)
                if not row:
                    return _err('not_found', '系列不存在', 404)
                is_owner = user['id'] == row['user_id']
                if use_resources():
                    sql = (RES_DOC_SELECT + ", d.content, si.sort_order AS sort_order "
                           "FROM note_series_items si "
                           "JOIN resources r ON r.id = si.doc_id "
                           "JOIN docs d ON d.id = r.id "
                           "LEFT JOIN users u ON r.user_id = u.id "
                           "WHERE si.series_id = %s AND r.deleted_at IS NULL "
                           "AND d.trashed_at IS NULL "
                           "ORDER BY si.sort_order ASC, si.id ASC")
                else:
                    sql = (DOC_SELECT + ", d.content, si.sort_order AS sort_order "
                           "FROM note_series_items si "
                           "JOIN docs d ON d.id = si.doc_id "
                           "LEFT JOIN users u ON d.user_id = u.id "
                           "WHERE si.series_id = %s AND d.trashed_at IS NULL "
                           "ORDER BY si.sort_order ASC, si.id ASC")
                cur.execute(sql, (series_id,))
                chapters = cur.fetchall()
        finally:
            conn.close()
        public = [c for c in chapters if c.get('visibility') == 'public']
        if not is_owner and (row.get('hidden') or not public):
            return _err('not_found', '系列不存在', 404)
        if is_owner:
            picked, skipped = chapters, []
        else:
            picked = [c for c in public if c.get('downloadable') != 0]
            skipped = [c for c in public if c.get('downloadable') == 0]
        if not picked:
            return _err('validation_error',
                        '这本合集还没有可导出的章节'
                        + ('（公开章节都未开放下载）' if skipped else ''), 400)
        collector = ImageCollector()
        cover_arc = collector.add_cover(row.get('cover'))
        width = max(2, len(str(len(picked))))
        chapter_texts = []
        toc_lines = ['# %s' % (row['title'] or '未命名合集'), '']
        if cover_arc:
            toc_lines += ['![封面](%s)' % cover_arc, '']
        elif row.get('cover'):
            toc_lines += ['封面：%s' % row['cover'], '']
        if row.get('description'):
            toc_lines += [row['description'], '']
        toc_lines += ['## 目录', '']
        used_names = set()
        for i, c in enumerate(picked, 1):
            title = c.get('title') or '未命名'
            fname = '%0*d-%s.md' % (width, i, safe_name(title))
            n = 2
            while fname in used_names:
                fname = '%0*d-%s（%d）.md' % (width, i, safe_name(title), n)
                n += 1
            used_names.add(fname)
            toc_lines.append('%d. [%s](%s)%s' % (
                i, title, fname,
                '（未公开）' if c.get('visibility') != 'public' else ''))
            body = collector.rewrite(c.get('content') or '').strip()
            if not body:
                body = '（这一章正文为空）'
            chapter_texts.append((fname, '# %s\n\n%s\n' % (title, body)))
        toc_lines += ['', '共 %d 章。' % len(picked)]
        if skipped:
            toc_lines.append('另有 %d 章作者未开放下载，未带进导出包：%s' % (
                len(skipped), '、'.join(c.get('title') or '未命名' for c in skipped)))
        merged = ['# %s' % (row['title'] or '未命名合集'), '']
        if row.get('description'):
            merged += [row['description'], '']
        for _fname, text in chapter_texts:
            merged += ['---', '', text]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('00-目录.md', '\n'.join(toc_lines) + '\n')
            for fname, text in chapter_texts:
                zf.writestr(fname, text)
            zf.writestr('合并版.md', '\n'.join(merged))
            collector.write_into(zf)
        buf.seek(0)
        return send_file(buf, mimetype='application/zip', as_attachment=True,
                         download_name=safe_name(row['title'], '未命名合集') + '.zip')
    except Exception as e:
        print('[ERROR]', e)
        return _err('server_error', '导出失败，请稍后再试', 500)
