# -*- coding: utf-8 -*-
"""文档：列表 / 按 key / 创建 / 复制到书房 / 收藏副本 / 更新 / 草稿 / 删除"""
from flask import Blueprint, request, jsonify
import os
import json
import re
import secrets
from datetime import datetime

from config import UPLOAD_FOLDER
from db import get_conn
from quota import (add_reference, check_quota, find_file_by_sha256,
                   mime_for_ext, quota_exceeded_response, register_file,
                   sha256_bytes, sha256_file,
                   storage_path_to_url)
from resource_read import use_resources
from resource_sync import sync_doc
from resource_write import use_resources_write, insert_resource
from auth import get_current_user, require_login
from shared import fetch_doc_visible
from signed_uploads import rewrite_content, sign_doc_row, sign_url, strip_signatures
from recycle_bin import fetch_note, trash_doc
from seo_static import doc_static_keys, purge_note_static
from notification_prefs import wants as _notif_wants
from utils import (IMG_RE, DOC_SELECT, RES_DOC_SELECT, can_view_doc, make_slug, ensure_unique_slug,
                   gen_public_id, check_sensitive, ai_moderate, grant_points, daily_points, bump_doc_count,
                   author_levels, descendant_folder_ids, text_field)

bp = Blueprint('docs', __name__)


def _as_flag(v):
    """分歧 #9 防线 2：把 0/1、布尔、'0'/'1'/'true'/'false' 归一成 0/1。
    注意 '0' 字符串在 Python 里是真值，不能直接 bool(v)。"""
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return 1 if v else 0
    if isinstance(v, str):
        return 1 if v.strip().lower() in ('1', 'true', 'yes', 'on') else 0
    return 0


# ── 克隆三规矩（00 §3.4/§9.2，2026-12-12）──────────────────
# ①不带原批注 ②显示来源署名+原文链接 ③原文更新只提示不自动同步；
# 作者可关闭「允许克隆」（allow_clone，默认开，作者自己不受限）。
_ANNOTATION_BLOCK_RE = re.compile(r'(?ms)^:::annotation\b.*?^:::[ \t]*$\n?')
_INK_ANCHOR_RE = re.compile(r'(?m)^:::ink\b.*$\n?')


def _clone_content(content):
    """克隆进副本的正文：批注容器与手写锚点整段去掉（规矩①——批注/
    手写是作者的私人思考，不随克隆走；批注表/墨迹表本就不复制）。"""
    text = _ANNOTATION_BLOCK_RE.sub('', content or '')
    text = _INK_ANCHOR_RE.sub('', text)
    return text


def _clone_blocked(row, user):
    """作者关了允许克隆且克隆者不是作者本人 → 403 明说。"""
    if row.get('user_id') == user['id']:
        return None
    allow = row.get('allow_clone')
    if allow is not None and not allow:
        return jsonify({'error': '作者已关闭允许克隆，这篇不能复制到你的书房',
                        'code': 'allow_clone_off'}), 403
    return None


def _origin_snapshot(row):
    """克隆时快照：署名/标题/版本，原文删或转私密后仍能署名（规矩②）。"""
    return {
        'origin_version': row.get('version') or 1,
        'origin_title': (row.get('title') or '')[:255],
        'origin_author': (row.get('author_nickname')
                          or row.get('author_username') or '')[:128],
    }


def _attach_clone_origin(row):
    """副本详情补原文状态：origin_available（原文还公开/是自己的）、
    origin_has_update（原文版本比克隆快照新，只提示不自动同步，规矩③）。
    原文删/转私密时 available=False，署名快照保留、副本不受影响。"""
    row.setdefault('origin_available', False)
    row.setdefault('origin_has_update', False)
    oid = row.get('origin_id')
    if not oid:
        return
    user = get_current_user()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if use_resources():
                cur.execute("SELECT user_id, visibility, version FROM resources "
                            "WHERE id=%s AND deleted_at IS NULL AND trashed_at IS NULL", (oid,))
            else:
                cur.execute("SELECT user_id, visibility, version FROM docs "
                            "WHERE id=%s AND trashed_at IS NULL", (oid,))
            origin = cur.fetchone()
    finally:
        conn.close()
    if not origin:
        return
    if origin.get('visibility') == 'public' or (
            user and origin.get('user_id') == user['id']):
        row['origin_available'] = True
    snap = row.get('origin_version')
    if snap is not None and (origin.get('version') or 1) > snap:
        row['origin_has_update'] = True


def _attach_tags(cur, rows):
    """批量一次取回这些 doc 的标签名，挂在每条上（tags: [名字...]，没标签为空数组）。"""
    if not rows:
        return
    ids = [r['id'] for r in rows]
    placeholders = ','.join(['%s'] * len(ids))
    cur.execute("SELECT nt.note_id AS doc_id, t.name FROM note_tags nt "
                "JOIN tags t ON t.id=nt.tag_id "
                f"WHERE nt.note_id IN ({placeholders}) ORDER BY t.name ASC", ids)
    by_doc = {}
    for r in cur.fetchall():
        by_doc.setdefault(r['doc_id'], []).append(r['name'])
    for r in rows:
        r['tags'] = by_doc.get(r['id'], [])


def _attach_tags_single(row):
    """单篇文档挂标签（get_doc_by_key / by-slug / get_doc 用；列表走 _attach_tags）。"""
    if not row:
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _attach_tags(cur, [row])
    finally:
        conn.close()



# ── 单篇订阅 + 引用（00 §3.4 关系模型）──
# 订阅：关注别人的一篇笔记，作者更新公开版时站内通知（type=doc_update）。
# 引用：正文里一行 :::cite <doc_id> <标题快照> 嵌一张引用卡，跟随原文；
# 保存时解析落 doc_references，被引作者收到通知（type=doc_cited，
# 只有引用方公开时才发，私密引用不打扰）。
_CITE_RE = re.compile(r'^\s{0,3}:::cite\s+(\d+)(?:\s+.*)?$', re.M)

def _parse_cites(content):
    ids=[]
    for m in _CITE_RE.finditer(content or ''):
        i=int(m.group(1))
        if i not in ids: ids.append(i)
        if len(ids)>=50: break
    return ids

def _sync_references(cur, from_id, from_user_id, from_title, content, visibility):
    """正文引用标记 → doc_references 同步。只认存在且（公开或自己的）
    目标；新引用且引用方公开时通知被引作者（不通知自己）。"""
    try:
        desired=[]
        for tid in _parse_cites(content):
            if tid==from_id: continue
            cur.execute("SELECT id,user_id,visibility FROM docs WHERE id=%s AND trashed_at IS NULL",(tid,))
            row=cur.fetchone()
            if row and (row['visibility']=='public' or row['user_id']==from_user_id):
                desired.append(row)
        cur.execute("SELECT to_doc_id FROM doc_references WHERE from_doc_id=%s",(from_id,))
        existing={r['to_doc_id'] for r in cur.fetchall()}
        keep={r['id'] for r in desired}
        for tid in existing-keep:
            cur.execute("DELETE FROM doc_references WHERE from_doc_id=%s AND to_doc_id=%s",(from_id,tid))
        for row in desired:
            if row['id'] in existing: continue
            cur.execute("INSERT IGNORE INTO doc_references (from_doc_id,to_doc_id,from_user_id) VALUES (%s,%s,%s)",(from_id,row['id'],from_user_id))
            if visibility=='public' and row['user_id'] and row['user_id']!=from_user_id and _notif_wants(cur,row['user_id'],'doc_cited'):
                extra=json.dumps({'from_doc_id':from_id,'from_title':from_title or ''},ensure_ascii=False)
                cur.execute("INSERT INTO notifications (user_id,actor_id,type,doc_id,extra) VALUES (%s,%s,'doc_cited',%s,%s)",(row['user_id'],from_user_id,from_id,extra))
    except Exception as e:
        print('[cite-sync]',e)

def _notify_subscribers(cur, doc_id, author_id, title):
    try:
        cur.execute("SELECT user_id FROM doc_subscriptions WHERE doc_id=%s AND user_id<>%s",(doc_id,author_id))
        subs=[r['user_id'] for r in cur.fetchall()]
        extra=json.dumps({'doc_title':title or ''},ensure_ascii=False)
        sent=0
        for uid in subs:
            if not _notif_wants(cur,uid,'doc_update'): continue
            cur.execute("INSERT INTO notifications (user_id,actor_id,type,doc_id,extra) VALUES (%s,%s,'doc_update',%s,%s)",(uid,author_id,doc_id,extra)); sent+=1
        return sent
    except Exception as e:
        print('[doc-subscribe-notify]',e); return 0

def _attach_subscribe_refs(row):
    """详情挂订阅状态 + 引用/被引清单（被引只露公开的引用方）。"""
    if not row: return
    row['is_subscribed']=False; row['subscriber_count']=0
    row['references']=[]; row['cited_by']=[]; row['cited_by_count']=0
    try:
        user=get_current_user()
        conn=get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) AS c FROM doc_subscriptions WHERE doc_id=%s",(row['id'],))
                row['subscriber_count']=cur.fetchone()['c']
                if user:
                    cur.execute("SELECT 1 FROM doc_subscriptions WHERE doc_id=%s AND user_id=%s",(row['id'],user['id']))
                    row['is_subscribed']=cur.fetchone() is not None
                cur.execute("""SELECT d.id AS doc_id,d.title,d.public_id,d.visibility,
                    COALESCE(NULLIF(u.nickname,''),u.username,'') AS author_name
                    FROM doc_references r JOIN docs d ON d.id=r.to_doc_id
                    LEFT JOIN users u ON u.id=d.user_id
                    WHERE r.from_doc_id=%s AND d.trashed_at IS NULL
                    AND (d.visibility='public' OR d.user_id=%s)
                    ORDER BY r.id""",(row['id'],user['id'] if user else 0))
                row['references']=cur.fetchall()
                cur.execute("""SELECT d.id AS doc_id,d.title,d.public_id,
                    COALESCE(NULLIF(u.nickname,''),u.username,'') AS author_name
                    FROM doc_references r JOIN docs d ON d.id=r.from_doc_id
                    LEFT JOIN users u ON u.id=d.user_id
                    WHERE r.to_doc_id=%s AND d.trashed_at IS NULL AND d.visibility='public'
                    ORDER BY r.id DESC LIMIT 20""",(row['id'],))
                row['cited_by']=cur.fetchall()
                cur.execute("""SELECT COUNT(*) AS c FROM doc_references r
                    JOIN docs d ON d.id=r.from_doc_id
                    WHERE r.to_doc_id=%s AND d.trashed_at IS NULL AND d.visibility='public'""",(row['id'],))
                row['cited_by_count']=cur.fetchone()['c']
        finally: conn.close()
    except Exception as e:
        print('[attach-subscribe-refs]',e)

@bp.route('/api/docs/<int:doc_id>/subscribe', methods=['POST'])
@require_login
def subscribe_doc(doc_id, user=None):
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err: return err
    if row.get('user_id')==user['id']:
        return jsonify({'error':'自己的笔记不用订阅'}),400
    if row.get('visibility')!='public':
        return jsonify({'error':'not_found'}),404
    conn=get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT IGNORE INTO doc_subscriptions (user_id,doc_id) VALUES (%s,%s)",(user['id'],doc_id))
            cur.execute("SELECT COUNT(*) AS c FROM doc_subscriptions WHERE doc_id=%s",(doc_id,))
            count=cur.fetchone()['c']
        conn.commit()
    finally: conn.close()
    return jsonify({'is_subscribed':True,'subscriber_count':count})

@bp.route('/api/docs/<int:doc_id>/subscribe', methods=['DELETE'])
@require_login
def unsubscribe_doc(doc_id, user=None):
    conn=get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM doc_subscriptions WHERE user_id=%s AND doc_id=%s",(user['id'],doc_id))
            cur.execute("SELECT COUNT(*) AS c FROM doc_subscriptions WHERE doc_id=%s",(doc_id,))
            count=cur.fetchone()['c']
        conn.commit()
    finally: conn.close()
    return jsonify({'is_subscribed':False,'subscriber_count':count})

@bp.route('/api/docs/subscriptions', methods=['GET'])
@require_login
def my_subscriptions(user=None):
    conn=get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT d.id AS doc_id,d.title,d.public_id,d.updated_at,
                COALESCE(NULLIF(u.nickname,''),u.username,'') AS author_name
                FROM doc_subscriptions s JOIN docs d ON d.id=s.doc_id
                LEFT JOIN users u ON u.id=d.user_id
                WHERE s.user_id=%s AND d.trashed_at IS NULL AND d.visibility='public'
                ORDER BY d.updated_at DESC""",(user['id'],))
            items=cur.fetchall()
    finally: conn.close()
    for it in items:
        if it.get('updated_at') is not None: it['updated_at']=str(it['updated_at'])
    return jsonify({'items':items})

@bp.route('/api/docs/types', methods=['GET'])
def public_doc_types():
    """分类 chips 用：分类与篇数（合集章节不计，与信息流同口径）。
    信息流改服务端分页后前端只拿到一页，分类不能再靠本地数。
    scope 不带=广场公开分类；scope=mine 只数我自己的（含私密，
    与动态「我的动态」同口径，章节照数——我的动态里章节是散列的）；
    scope=following 只数我关注的人的公开笔记。mine/following 须登录。"""
    scope = (request.args.get('scope') or '').strip()
    if scope not in ('', 'mine', 'following'):
        return jsonify({'error': 'scope 非法，可选 mine/following'}), 400
    user = get_current_user()
    if scope and not user:
        return jsonify({'error': '登录后才能看这个分类列表'}), 401
    where = ("d.trashed_at IS NULL AND d.type IS NOT NULL AND d.type<>''")
    params = []
    if scope == 'mine':
        where += " AND d.user_id=%s"
        params.append(user['id'])
    elif scope == 'following':
        where += (" AND d.visibility='public' AND COALESCE(u.banned,0)=0 "
                  "AND d.user_id IN (SELECT followee_id FROM follows "
                  "WHERE follower_id=%s) "
                  "AND NOT EXISTS (SELECT 1 FROM note_series_items si "
                  "WHERE si.doc_id=d.id)")
        params.append(user['id'])
    else:
        where += (" AND d.visibility='public' AND COALESCE(u.banned,0)=0 "
                  "AND NOT EXISTS (SELECT 1 FROM note_series_items si "
                  "WHERE si.doc_id=d.id)")
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT d.type AS type, COUNT(*) AS count FROM docs d "
                "LEFT JOIN users u ON u.id = d.user_id "
                "WHERE " + where +
                " GROUP BY d.type ORDER BY count DESC, d.type ASC LIMIT 50",
                params)
            rows = cur.fetchall()
    finally:
        conn.close()
    return jsonify(rows)


@bp.route('/api/docs', methods=['GET'])
def list_docs():
    try:
        user = get_current_user()
        scope = request.args.get('scope', 'mixed')  # mixed|mine|public
        type_filter = request.args.get('type', '').strip()
        search = request.args.get('search', '').strip()
        # 标签过滤：只返回贴了该名字标签的笔记（按名字匹配，不限标签归属用户）
        tag_filter = request.args.get('tag', '').strip()
        # folder_id 过滤：数字 id=该文件夹内；root=不属于任何文件夹（根目录）
        folder_filter = request.args.get('folder_id', '').strip()
        # 可选分页（广场滑到底加载下一页）：带 page 或 limit 才分页，
        # 响应仍是裸列表，总数/还有没有下一页走响应头，老客户端不破。
        page_raw = request.args.get('page')
        limit_raw = request.args.get('limit')
        paging = page_raw is not None or limit_raw is not None
        page = 1
        limit = 20
        if paging:
            try:
                page = int(page_raw) if page_raw is not None else 1
                limit = int(limit_raw) if limit_raw is not None else 20
            except ValueError:
                return jsonify({'error': 'page/limit 非法'}), 400
            if page < 1 or limit < 1:
                return jsonify({'error': 'page/limit 非法'}), 400
            limit = min(limit, 100)
        # 广场信息流服务端排序（2026-12-27）：sort=latest（默认，旧口径）|
        # recommend（置顶>点赞>更新）| hot（置顶>热度>更新）；following=1
        # 只看我关注的人（游客回空列表）。旧调用不带参数行为不变；
        # 排序在服务端做，分页才不重不漏（以前全量拉回前端排）。
        sort_mode = (request.args.get('sort') or 'latest').strip()
        if sort_mode not in ('latest', 'recommend', 'hot', 'updated'):
            return jsonify({'error': 'sort 非法，可选 latest/recommend/hot/updated'}), 400
        following_only = request.args.get('following') in ('1', 'true')
        if search and (sort_mode != 'latest' or following_only):
            return jsonify({'error': '搜索结果按相关度排，不支持 sort/following'}), 400
        folder_ids = None
        folder_root = False
        if folder_filter == 'root':
            folder_root = True
        elif folder_filter:
            try:
                folder_id = int(folder_filter)
            except ValueError:
                return jsonify({'error': 'folder_id 非法'}), 400
            # 只能按自己的文件夹过滤（不存在或别人的 → 直接返回空列表，不泄露）；
            # 父夹含全部子夹笔记（与书房点父夹、搜索同口径）
            if not user:
                return jsonify([])
            fconn = get_conn()
            try:
                with fconn.cursor() as fcur:
                    folder_ids = descendant_folder_ids(fcur, user['id'], folder_id)
                    if not folder_ids:
                        return jsonify([])
            finally:
                fconn.close()
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if use_resources():
                    # 切读（过渡形态）：行集/可见性/排序以 resources 为准，docs 只补 content 与遗留列。
                    # 注意：无主笔记（docs.user_id IS NULL）双写时跳过（已记账漂移），resources
                    # 模式下不会出现在 mixed 列表里；生产现状 user_id 无空值。
                    sql = RES_DOC_SELECT + ", d.content AS content FROM resources r JOIN docs d ON d.id=r.id LEFT JOIN users u ON r.user_id=u.id WHERE r.deleted_at IS NULL AND d.trashed_at IS NULL"
                    a = 'r'
                else:
                    sql = DOC_SELECT + ", d.content AS content FROM docs d LEFT JOIN users u ON d.user_id=u.id WHERE d.trashed_at IS NULL"
                    a = 'd'
                params = []
                uid = user['id'] if user else None
                if scope == 'mine':
                    sql += f" AND {a}.user_id=%s"; params.append(uid)
                elif scope == 'public':
                    sql += f" AND {a}.visibility='public'"
                    # 封禁作者的公开笔记对外隐藏（与详情 can_view_doc 同口径）
                    sql += " AND COALESCE(u.banned,0)=0"
                    # include_series=1（gen_seo 生成分享静态页用）：合集
                    # 章节的公开笔记也回，否则章节分享链接没有 OG 卡片。
                    # 只放宽已公开内容的列举，私密口径不变。
                    if not search and request.args.get('include_series') != '1':
                        # 广场信息流只占一个入口（2026-12-10 yao 定案）：
                        # 已编进合集的章节不在推荐/热门/分类里散列，
                        # 系列卡是唯一入口。直达链接、作者主页、搜索
                        # （search 参数）仍能找到单章；移出系列后自动
                        # 回到信息流（NOT EXISTS 实时判，含存量）。
                        sql += (" AND NOT EXISTS (SELECT 1 FROM "
                                "note_series_items si WHERE si.doc_id = d.id)")
                else:  # mixed：公开 + 自己的
                    # 无主笔记不按「无主」放行：私密无主仅 admin（与详情
                    # can_view_doc 同口径），公开无主靠 visibility='public' 进。
                    if uid:
                        sql += f" AND (({a}.visibility='public' AND COALESCE(u.banned,0)=0) OR {a}.user_id=%s)"; params.append(uid)
                    else:
                        sql += f" AND {a}.visibility='public' AND COALESCE(u.banned,0)=0"
                if type_filter:
                    sql += " AND d.type=%s"; params.append(type_filter)
                if tag_filter:
                    sql += (" AND EXISTS (SELECT 1 FROM note_tags nt JOIN tags t ON t.id=nt.tag_id "
                            "WHERE nt.note_id=d.id AND t.name=%s)"); params.append(tag_filter)
                if folder_ids:
                    sql += f" AND {a}.folder_id IN (%s)" % ','.join(['%s'] * len(folder_ids))
                    params.extend(folder_ids)
                elif folder_root:
                    # 未分类含孤儿（2026-12-30 书房三走）：folder_id 指向
                    # 已删/不属于本人的文件夹也归未分类，与书房列表、
                    # 搜索同口径，不许按未分类拉不到。
                    sql += (f" AND ({a}.folder_id IS NULL OR NOT EXISTS "
                            f"(SELECT 1 FROM folders f WHERE f.id={a}.folder_id "
                            f"AND f.user_id={a}.user_id))")
                if following_only:
                    if uid:
                        sql += (f" AND {a}.user_id IN (SELECT followee_id FROM follows "
                                "WHERE follower_id=%s)")
                        params.append(uid)
                    else:
                        sql += " AND 1=0"  # 游客没有关注流：空列表，不装有
                if search:
                    # 未切：全文搜索 MATCH 在 docs.content 上，仍走 run_search（docs 读）。
                    # 全文检索（P2-24）：生产 MySQL 走 FULLTEXT+ngram，本地 MariaDB 走 LIKE 兜底；
                    # 相关度排序（标题加权）+ 命中摘要 + 上限 50 条，由 search.py 统一实现
                    from search import run_search, MAX_LIMIT as SEARCH_MAX
                    if paging and not tag_filter:
                        # 真分页（2026-12-26）：旧写法先截 50 条再切页，
                        # 超 50 的结果永远翻不到、总数也是假的。现在把
                        # page/limit 换算成 offset 交给搜索层，总数只数
                        # 当前用户可见的；一页最多 SEARCH_MAX 条，
                        # 实际页长如实写进 X-Limit。
                        eff_limit = min(limit, SEARCH_MAX)
                        rows, _engine, _terms, _total = run_search(
                            conn, search, scope=scope, user=user,
                            type_filter=type_filter,
                            folder_filter=folder_filter,
                            limit=eff_limit, offset=(page - 1) * eff_limit)
                        _attach_tags(cur, rows)
                        for r in rows:
                            sign_doc_row(r)
                        resp = jsonify(rows)
                        resp.headers['X-Total-Count'] = str(_total)
                        resp.headers['X-Page'] = str(page)
                        resp.headers['X-Limit'] = str(eff_limit)
                        resp.headers['X-Has-More'] = \
                            '1' if page * eff_limit < _total else '0'
                        return resp
                    rows, _engine, _terms, _total = run_search(
                        conn, search, scope=scope, user=user,
                        type_filter=type_filter, folder_filter=folder_filter, limit=50)
                    if tag_filter:
                        # search.py 不接标签参数：这里按标签再筛一遍（批量取标签名）
                        _attach_tags(cur, rows)
                        rows = [r for r in rows if tag_filter in r.get('tags', [])]
                    else:
                        _attach_tags(cur, rows)
                    for r in rows:
                        sign_doc_row(r)
                    if paging:
                        # 带标签时总数只能按筛完的算（维持旧口径）
                        total = len(rows)
                        rows = rows[(page - 1) * limit: page * limit]
                        resp = jsonify(rows)
                        resp.headers['X-Total-Count'] = str(total)
                        resp.headers['X-Page'] = str(page)
                        resp.headers['X-Limit'] = str(limit)
                        resp.headers['X-Has-More'] = \
                            '1' if page * limit < total else '0'
                        return resp
                    return jsonify(rows)
                total = None
                if paging:
                    cur.execute(
                        f"SELECT COUNT(*) AS c FROM ({sql}) _cnt", params)
                    total = cur.fetchone()['c']
                # 排序键带 id 兜底，翻页顺序稳定；计数列在 docs 上（resources 模式 d 亦在）
                _pin = "(d.pinned_until IS NOT NULL AND d.pinned_until > NOW()) DESC"
                if sort_mode == 'updated':
                    # 纯按更新时间（动态时间线服务端翻页）：置顶是广场
                    # 运营位，不许插队到动态第一页把新动态挤到第二页
                    sql += f" ORDER BY {a}.updated_at DESC, d.id DESC"
                elif sort_mode == 'recommend':
                    sql += f" ORDER BY {_pin}, d.likes_count DESC, {a}.updated_at DESC, d.id DESC"
                elif sort_mode == 'hot':
                    sql += (f" ORDER BY {_pin}, (d.likes_count * 2 + d.favorites_count * 3 "
                            f"+ d.comments_count) DESC, {a}.updated_at DESC, d.id DESC")
                else:
                    sql += f" ORDER BY {_pin}, {a}.updated_at DESC, d.id DESC"
                if paging:
                    sql += " LIMIT %s OFFSET %s"
                    params = params + [limit, (page - 1) * limit]
                cur.execute(sql, params)
                rows = cur.fetchall()
                # 作者等级徽章（批量算一次，挂在每条笔记上供广场展示）
                levels = author_levels(cur, [r.get('user_id') for r in rows])
                for r in rows:
                    lv = levels.get(r.get('user_id'))
                    if lv:
                        r['author_level'] = lv['level']
                        r['author_level_title'] = lv['title']
                # 列表只返回前 2000 字做预览，但提前从完整正文提取图片列表（不受截断影响）
                for r in rows:
                    c = r.get('content') or ''
                    imgs = []
                    for m in IMG_RE.finditer(c):
                        u = m.group(1)
                        if u.startswith('/uploads/') or re.search(r'\.(?:png|jpe?g|gif|webp)(?:[?#]|$)', u, re.I):
                            imgs.append(u)
                        if len(imgs) >= 5:
                            break
                    r['preview_imgs'] = imgs
                    r['content'] = c[:2000]
                # 登录用户：标记我赞过/收藏过
                if user:
                    cur.execute("SELECT doc_id FROM note_likes WHERE user_id=%s", (user['id'],))
                    liked_set = {r['doc_id'] for r in cur.fetchall()}
                    cur.execute("SELECT doc_id FROM note_favorites WHERE user_id=%s", (user['id'],))
                    faved_set = {r['doc_id'] for r in cur.fetchall()}
                    for r in rows:
                        r['liked_by_me'] = r['id'] in liked_set
                        r['faved_by_me'] = r['id'] in faved_set
                    # 作者是否已关注：广场关注按钮此前只靠关注列表前
                    # 200 人判断，关注超 200 时已关注作者谎报「+ 关注」，
                    # 点下去无确认地取关。按本页作者批量查，如实带回。
                    author_ids = sorted({r['user_id'] for r in rows
                                         if r.get('user_id')})
                    followed_set = set()
                    if author_ids:
                        ph = ','.join(['%s'] * len(author_ids))
                        cur.execute(
                            "SELECT followee_id FROM follows "
                            "WHERE follower_id=%s AND followee_id IN (" + ph + ")",
                            [user['id']] + author_ids)
                        followed_set = {r['followee_id'] for r in cur.fetchall()}
                    for r in rows:
                        r['author_followed_by_me'] = r.get('user_id') in followed_set
                # 每篇挂标签（批量一次查询，不 N+1；登录与否都挂）
                _attach_tags(cur, rows)
                # 私有笔记的封面/预览图/正文图片换签名 URL（公开原样）
                for r in rows:
                    sign_doc_row(r)
        finally:
            conn.close()
        resp = jsonify(rows)
        if paging:
            resp.headers['X-Total-Count'] = str(total)
            resp.headers['X-Page'] = str(page)
            resp.headers['X-Limit'] = str(limit)
            resp.headers['X-Has-More'] = '1' if page * limit < total else '0'
        return resp
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


def _attach_attachment_size(row):
    """附件大小（字节）：详情页附件卡显示用。按落盘相对路径 stat，
    只认本站 uploads 下的干净相对路径；查不到给 0，前端不显示大小。"""
    row['attachment_size'] = 0
    att = (row.get('attachment') or '').strip()
    if att and not att.startswith('/') and '://' not in att:
        path = os.path.normpath(os.path.join(UPLOAD_FOLDER, att))
        if path.startswith(os.path.normpath(UPLOAD_FOLDER)) and os.path.isfile(path):
            row['attachment_size'] = os.path.getsize(path)


@bp.route('/api/docs/by-key/<key>', methods=['GET'])
def get_doc_by_key(key: str):
    """按对外 key（public_id）取文档；兼容旧链接（明文 slug / 数字 id）。"""
    try:
        row, err = fetch_doc_visible(key=key)
        if err:
            return err
        _attach_tags_single(row)
        _attach_subscribe_refs(row)
        _attach_clone_origin(row)
        _attach_attachment_size(row)
        sign_doc_row(row)
        return jsonify(row)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

@bp.route('/api/docs/by-slug/<slug>', methods=['GET'])
def get_doc_by_slug(slug: str):
    try:
        row, err = fetch_doc_visible(slug=slug)
        if err:
            return err
        _attach_tags_single(row)
        _attach_subscribe_refs(row)
        _attach_clone_origin(row)
        _attach_attachment_size(row)
        sign_doc_row(row)
        return jsonify(row)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

@bp.route('/api/docs/<int:doc_id>', methods=['GET'])
def get_doc(doc_id: int):
    try:
        row, err = fetch_doc_visible(doc_id=doc_id)
        if err:
            return err
        _attach_tags_single(row)
        _attach_subscribe_refs(row)
        _attach_clone_origin(row)
        _attach_attachment_size(row)
        sign_doc_row(row)
        return jsonify(row)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

_ATT_EXTRACTABLE = {'pdf', 'docx', 'pptx', 'xlsx'}
_ATT_IMAGE = {'png', 'jpg', 'jpeg', 'gif', 'webp'}


def _attachment_content(ext, att_path, attachment_rel, user_id=None):
    """附件上传的正文生成（2026-12-29 yao 真机：此前非 md/图片一律
    只写「这是一篇 PDF 笔记。附件已保存…」占位，正文无内容）。

    可抽取格式走 import_routes 同一条抽取链（扫描件 PDF 自动 OCR、
    Office 标题层级/段落、内嵌图片进正文），附件保留可下载，
    format 转 'md' 让阅读器直接读正文；图片附件正文直接嵌图；
    抽不出/抽不了的格式保留占位并明说原因，不假装有正文。
    返回 (content, format, extracted_md, meta)。"""
    ext = (ext or '').lower()
    label = ext.upper() if ext else '附件'
    placeholder = '这是一篇 %s 笔记。\n\n> 附件已保存，可在预览中打开或下载。' % label
    if ext in _ATT_IMAGE:
        content = '![附件图片](/uploads/%s)' % attachment_rel
        return content, 'md', content, {'method': 'image', 'stage': 'done'}
    if ext == 'csv':
        try:
            with open(att_path, 'r', encoding='utf-8', errors='ignore') as f:
                text = f.read().strip()
        except Exception:
            text = ''
        if text:
            md = '```csv\n%s\n```' % text[:200_000]
            return md, 'md', md, {'method': 'text', 'stage': 'done'}
        return placeholder, ext, '', {'method': 'none', 'stage': 'extract_failed'}
    if ext not in _ATT_EXTRACTABLE:
        reason = ('旧版 Office 格式没法自动读正文，转成 docx/pptx/xlsx 再传就能读'
                  if ext in ('doc', 'ppt', 'xls')
                  else '这类文件没法自动抽正文')
        content = placeholder + '\n>\n> %s，附件可下载查看。' % reason
        return content, ext or 'file', '', {'method': 'none', 'stage': 'unsupported'}
    from routes import import_routes as ir
    meta = {}
    md, err = ir._extract(att_path, ext, meta=meta)
    if err or not md:
        content = placeholder + '\n>\n> 正文没能自动读出来：%s' % (err or '没读到文字内容')
        return content, ext, '', meta
    if meta.get('method') != 'ocr':
        img_urls, img_skipped = ir.extract_embedded_images(
            att_path, ext, user_id=user_id)
        if img_urls or img_skipped:
            md = ir.append_image_gallery(md, img_urls, img_skipped)
            meta['images'] = len(img_urls)
            meta['images_skipped'] = img_skipped
    if len(md) > ir.MAX_MD_CHARS:
        md = md[:ir.MAX_MD_CHARS].rstrip() + '\n\n> （内容过长，已截断前 20 万字）'
        meta['truncated'] = True
    content = '> 原文件已存为附件，可下载。\n\n' + md
    return content, 'md', md, meta


@bp.route('/api/docs', methods=['POST'])
@require_login
def create_doc(user=None):
    """创建笔记：md 文本 / 附件（pdf/ppt/word/图片等）/ JSON 文本创建（编辑器/AI 构建/涂鸦）"""
    try:
        file = request.files.get('file')
        if request.is_json:
            _j = request.json if isinstance(request.json, dict) else {}
            type_val = text_field(_j, 'type').strip()
            title_val = text_field(_j, 'title').strip()
            visibility = text_field(_j, 'visibility').strip()
        else:
            type_val = (request.form.get('type') or '').strip()
            title_val = (request.form.get('title') or '').strip()
            visibility = (request.form.get('visibility') or 'private').strip()
        if not type_val or not title_val:
            return jsonify({'error': 'bad_request'}), 400
        if len(title_val) > 255:
            return jsonify({'error': '标题太长了，最多 255 字'}), 400
        if len(type_val) > 100:
            return jsonify({'error': '分类名太长了，最多 100 字'}), 400
        if request.is_json:
            # 正文/格式/附件传了非字符串明说 400，不转成垃圾文本存进去、
            # 也不在切片时 500。
            for _f in ('content', 'format', 'attachment'):
                if _j.get(_f) is not None and not isinstance(_j.get(_f), str):
                    return jsonify({'error': '笔记内容要是文字，核对一下再保存'}), 400
        if visibility not in ('public', 'private'):
            visibility = 'private'
        # 分歧 #9 防线 2：新建时可直接带 hide_annotations（JSON 与表单同理）。
        if request.is_json:
            hide_annotations = _as_flag(request.json.get('hide_annotations'))
            _ac = request.json.get('allow_clone')
        else:
            hide_annotations = _as_flag(request.form.get('hide_annotations'))
            _ac = request.form.get('allow_clone')
        allow_clone = 1 if _ac is None else _as_flag(_ac)
        downloadable = 1
        price = 0
        preview_only = 0
        if request.is_json:
            downloadable = _as_flag(request.json.get('downloadable', 1))
        elif request.form.get('downloadable') is not None:
            downloadable = 0 if str(request.form.get('downloadable')).strip() in ('0', 'false', '') else 1
            # 付费文档已下线（2026-12-12）：price/preview_only 恒 0，
            # 客户端传了也忽略；列保留供 resources 同步，不再有收费门禁。
        fmt = 'md'
        attachment = None
        digest = None  # 配额接线：附件内容哈希（md/txt 读作正文时不登记）
        content_val = ''
        extracted_val = None  # 附件抽出的正文（extracted_md 列）
        extract_meta = None   # 抽取真实阶段/方法，回给前端任务中心
        if file:
            ext = (file.filename or '').rsplit('.', 1)[-1].lower() if '.' in (file.filename or '') else ''
            # 真实大小校验（FileStorage.content_length 通常不可用）
            try:
                file.stream.seek(0, os.SEEK_END)
                fsize = file.stream.tell()
                file.stream.seek(0)
            except Exception:
                fsize = 0
            if fsize == 0:
                return jsonify({'error': '文件为空，换一个试试'}), 400
            if fsize > 5 * 1024 * 1024:
                return jsonify({'error': '文件不能超过 5MB'}), 400
            os.makedirs(UPLOAD_FOLDER, exist_ok=True)
            tmp_name = f"tmp_{secrets.token_hex(8)}"
            tmp_path = os.path.join(UPLOAD_FOLDER, tmp_name)
            file.save(tmp_path)
            if ext in ('md', 'txt'):
                with open(tmp_path, 'r', encoding='utf-8', errors='ignore') as f:
                    content_val = f.read()
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
            else:
                # 附件扩展名白名单（禁止 .html/.svg 等可执行/嗅探类型落盘）
                ALLOWED_ATT = {'pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'zip', 'rar', '7z',
                               'png', 'jpg', 'jpeg', 'gif', 'webp', 'mp3', 'mp4', 'csv', 'txt'}
                if ext not in ALLOWED_ATT:
                    try:
                        os.remove(tmp_path)
                    except Exception:
                        pass
                    return jsonify({'error': '不支持的文件类型：附件仅支持 pdf / Word / Excel / PPT / zip / 图片 / 音视频 / csv / txt'}), 400
                # 配额接线：先按内容哈希查去重；全新内容才做上传前配额检查
                # （去重命中时不产生新字节，不计费、也不拦截）。
                digest = sha256_file(tmp_path)
                conn_q = get_conn()
                try:
                    with conn_q.cursor() as cur:
                        dup = find_file_by_sha256(cur, digest)
                        if not dup:
                            over = check_quota(cur, user['id'], fsize)
                            if over:
                                try:
                                    os.remove(tmp_path)
                                except Exception:
                                    pass
                                return quota_exceeded_response(*over)
                finally:
                    conn_q.commit()
                    conn_q.close()
                att_dir = os.path.join(UPLOAD_FOLDER, 'attachments')
                try:
                    os.makedirs(att_dir, exist_ok=True)
                except Exception:
                    pass
                att_name = f"{secrets.token_hex(8)}.{ext}" if ext else f"{secrets.token_hex(8)}"
                att_path = os.path.join(att_dir, att_name)
                try:
                    os.replace(tmp_path, att_path)
                except Exception:
                    import shutil
                    try:
                        shutil.move(tmp_path, att_path)
                    except Exception:
                        with open(att_path, 'wb') as wf, open(tmp_path, 'rb') as rf:
                            wf.write(rf.read())
                        try:
                            os.remove(tmp_path)
                        except Exception:
                            pass
                if dup:
                    # 内容已存过：删刚落盘的重复文件，复用已有路径
                    try:
                        os.remove(att_path)
                    except Exception:
                        pass
                    attachment = dup['storage_path']
                else:
                    attachment = f"attachments/{att_name}"
                # 正文真落地：可抽取格式走导入同一条抽取链（扫描件
                # 自动 OCR），不再只写附件占位（2026-12-29）
                real_path = os.path.join(UPLOAD_FOLDER, attachment)
                content_val, fmt, extracted_val, extract_meta = \
                    _attachment_content(ext, real_path, attachment,
                                        user_id=user['id'])
        elif request.is_json and request.json.get('content'):
            content_val = strip_signatures(request.json.get('content'))
            fmt = (request.json.get('format') or 'md')[:16]
            if request.json.get('attachment'):
                attachment = strip_signatures(request.json.get('attachment'))[:255]
        # ── 公开笔记内容审核（敏感词秒拦 → AI 二审；AI 不可用先上架+待审） ──
        audit_status = ''
        if visibility == 'public' and content_val:
            bad = check_sensitive(content_val)
            if bad:
                return jsonify({'error': f'内容含敏感词「{bad}」，无法公开。请修改内容或保存为私密'}), 400
            ai = ai_moderate(content_val)
            if ai is not None and not ai['pass']:
                return jsonify({'error': f'内容审核未通过：{ai["reason"]}。请修改内容或保存为私密'}), 400
            audit_status = 'approved' if ai is not None else 'pending'
        # 新建时可直接放进文件夹（可选；不传则在根目录）
        folder_id = None
        _fid = request.json.get('folder_id') if request.is_json else request.form.get('folder_id')
        if _fid is not None and str(_fid).strip() != '':
            try:
                folder_id = int(_fid)
            except (TypeError, ValueError):
                return jsonify({'error': 'folder_id 非法'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if folder_id is not None:
                    cur.execute("SELECT id FROM folders WHERE id=%s AND user_id=%s",
                                (folder_id, user['id']))
                    if not cur.fetchone():
                        return jsonify({'error': '目标文件夹不存在'}), 400
                base_slug = make_slug(title_val)
                # 写重定向（片 4）：开关开时 slug 唯一性改查 resources、新行直接落 resources
                slug_val = ensure_unique_slug(conn, base_slug, table='resources') if use_resources_write() else ensure_unique_slug(conn, base_slug)
                pid_val = gen_public_id()
                if use_resources_write():
                    _now = datetime.now()
                    new_id = insert_resource(
                        cur, user_id=user['id'], type=type_val, title=title_val,
                        slug=slug_val, public_id=pid_val, content=content_val,
                        extracted_md=extracted_val or None,
                        visibility=visibility, audit_status=audit_status,
                        format=fmt, attachment=attachment,
                        downloadable=downloadable, price=price,
                        preview_only=preview_only, folder_id=folder_id,
                        hide_annotations=hide_annotations,
                        allow_clone=allow_clone,
                        created_at=_now, updated_at=_now)
                else:
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, content, extracted_md, user_id, visibility, audit_status, format, attachment, downloadable, price, preview_only, folder_id, hide_annotations, allow_clone, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                        (type_val, title_val, slug_val, pid_val, content_val, extracted_val or None, user['id'], visibility, audit_status, fmt, attachment, downloadable, price, preview_only, folder_id, hide_annotations, allow_clone, datetime.now(), datetime.now())
                    )
                    new_id = cur.lastrowid
                if attachment and digest:
                    # 配额接线：附件落盘成功后登记 files 行（去重命中时只加引用）
                    try:
                        register_file(cur, user['id'], digest, fsize,
                                      mime_for_ext(ext), attachment)
                    except Exception:
                        pass  # 登记失败不阻断建笔记（文件已落盘，孤儿扫描可找回）
                if not use_resources_write():
                    sync_doc(cur, new_id)  # resources 双写（失败不阻断主写）
                _sync_references(cur, new_id, user['id'], title_val, content_val, visibility)
            if visibility == 'public':
                from routes.mall_routes import EARN_PUBLISH, EARN_PUBLISH_DAILY_CAP
                if daily_points(conn, user['id'], 'note_published', EARN_PUBLISH_DAILY_CAP) + EARN_PUBLISH <= EARN_PUBLISH_DAILY_CAP:
                    grant_points(conn, user['id'], EARN_PUBLISH, 'note_published')
            conn.commit()
        finally:
            conn.close()
        resp = {'id': new_id, 'slug': slug_val, 'public_id': pid_val}
        if extract_meta is not None:
            resp['stage'] = extract_meta.get('stage')
            resp['extract'] = extract_meta
        return jsonify(resp)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

@bp.route('/api/docs/<int:doc_id>/copy-to-studio', methods=['POST'])
@require_login
def copy_doc_to_studio(doc_id: int, user=None):
    """涂鸦保存：广场笔记 → 复制一份到我的书房（含涂鸦，原版不动）；书房笔记 → 涂鸦直接挂到当前笔记（仅本人可见）。"""
    try:
        data = request.get_json(silent=True) or {}
        strokes = data.get('strokes') or []
        if not isinstance(strokes, list):
            strokes = []
        try:
            canvas_w = int(data.get('canvas_w') or 0)
            canvas_h = int(data.get('canvas_h') or 0)
        except (TypeError, ValueError):
            return jsonify({'error': '画布尺寸不对'}), 400
        if not (0 <= canvas_w <= 100000 and 0 <= canvas_h <= 100000):
            return jsonify({'error': '画布尺寸不对'}), 400
        strokes_json = json.dumps(strokes, ensure_ascii=False)
        row, err = fetch_doc_visible(doc_id=doc_id)
        if err:
            return err
        if row.get('preview'):
            return jsonify({'error': '该笔记需购买后才能复制到书房'}), 403
        blocked = _clone_blocked(row, user)
        if blocked:
            return blocked
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if row.get('user_id') == user['id']:
                    # 已是自己的笔记：不复制，涂鸦直接挂到当前笔记
                    if strokes:
                        cur.execute(
                            "INSERT INTO note_annotations (doc_id, user_id, strokes, canvas_w, canvas_h, kind) VALUES (%s, %s, %s, %s, %s, 'doodle')",
                            (doc_id, user['id'], strokes_json, canvas_w, canvas_h)
                        )
                    conn.commit()
                    return jsonify({'id': doc_id, 'copied': False, 'title': row['title']})
                # 别人的笔记：复制副本到书房（含涂鸦），原版不动
                new_title = row['title'] + '（批注版）'
                base_slug = make_slug(new_title)
                slug_val = ensure_unique_slug(conn, base_slug, table='resources') if use_resources_write() else ensure_unique_slug(conn, base_slug)
                pid_val = gen_public_id()
                snap = _origin_snapshot(row)
                if use_resources_write():
                    _now = datetime.now()
                    new_id = insert_resource(
                        cur, user_id=user['id'], type=row['type'], title=new_title,
                        slug=slug_val, public_id=pid_val,
                        content=_clone_content(row['content']),
                        visibility='private', format=row.get('format') or 'md',
                        attachment=row.get('attachment'), downloadable=0,
                        price=0, preview_only=0, origin_resource_id=doc_id,
                        **snap, created_at=_now, updated_at=_now)
                else:
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, format, attachment, downloadable, price, preview_only, origin_id, origin_version, origin_title, origin_author, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, 'private', %s, %s, 0, 0, 0, %s, %s, %s, %s, %s, %s)",
                        (row['type'], new_title, slug_val, pid_val, _clone_content(row['content']), user['id'], row.get('format') or 'md', row.get('attachment'), doc_id, snap['origin_version'], snap['origin_title'], snap['origin_author'], datetime.now(), datetime.now())
                    )
                    new_id = cur.lastrowid
                if row.get('attachment'):
                    # 配额接线：副本共用原附件，引用数 +1（历史未登记文件静默跳过）
                    try:
                        add_reference(cur, row['attachment'])
                    except Exception:
                        pass
                if not use_resources_write():
                    sync_doc(cur, new_id)  # resources 双写（失败不阻断主写）
                if strokes:
                    cur.execute(
                        "INSERT INTO note_annotations (doc_id, user_id, strokes, canvas_w, canvas_h, kind) VALUES (%s, %s, %s, %s, %s, 'doodle')",
                        (new_id, user['id'], strokes_json, canvas_w, canvas_h)
                    )
            conn.commit()
        finally:
            conn.close()
        return jsonify({'id': new_id, 'copied': True, 'title': new_title})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

@bp.route('/api/docs/<int:doc_id>/collect', methods=['POST'])
@require_login
def collect_doc(doc_id: int, user=None):
    # 收藏为副本：把公开笔记复制成自己的私有副本并加入阅览室（幂等，原版不动，副本可编辑）
    try:
        row, err = fetch_doc_visible(doc_id=doc_id)
        if err:
            return err
        if row.get('preview'):
            return jsonify({'error': '该笔记需购买后才能收藏'}), 403
        blocked = _clone_blocked(row, user)
        if blocked:
            return blocked
        if row.get('user_id') == user['id']:
            # 自己的笔记：不复制副本（与 copy-to-studio 同口径），
            # 原篇直接加入阅览室，copied=False 明说没复制
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("INSERT INTO reading_list (user_id, doc_id, source) VALUES (%s, %s, %s) ON DUPLICATE KEY UPDATE source=VALUES(source)",
                                (user['id'], doc_id, 'collect'))
                conn.commit()
            finally:
                conn.close()
            return jsonify({'id': doc_id, 'copied': False,
                            'title': row['title'], 'own': True})
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 幂等：已有同源副本则直接返回（resources 切读：origin_id→origin_resource_id）
                if use_resources():
                    cur.execute("SELECT id FROM resources WHERE user_id=%s AND origin_resource_id=%s AND deleted_at IS NULL LIMIT 1", (user['id'], doc_id))
                else:
                    cur.execute("SELECT id FROM docs WHERE user_id=%s AND origin_id=%s AND trashed_at IS NULL LIMIT 1", (user['id'], doc_id))
                exist = cur.fetchone()
                if exist:
                    return jsonify({'id': exist['id'], 'copied': False, 'title': row['title']})
                new_title = row['title']  # 加入书房：标题保留原名，来源用 origin_id 角标标识
                base_slug = make_slug(new_title)
                slug_val = ensure_unique_slug(conn, base_slug, table='resources') if use_resources_write() else ensure_unique_slug(conn, base_slug)
                pid_val = gen_public_id()
                snap = _origin_snapshot(row)
                if use_resources_write():
                    _now = datetime.now()
                    new_id = insert_resource(
                        cur, user_id=user['id'], type=row['type'], title=new_title,
                        slug=slug_val, public_id=pid_val,
                        content=_clone_content(row['content']),
                        visibility='private', format=row.get('format') or 'md',
                        attachment=row.get('attachment'), downloadable=0,
                        price=0, preview_only=0, origin_resource_id=doc_id,
                        **snap, created_at=_now, updated_at=_now)
                else:
                    cur.execute(
                        "INSERT INTO docs (type, title, slug, public_id, content, user_id, visibility, format, attachment, downloadable, price, preview_only, origin_id, origin_version, origin_title, origin_author, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, 'private', %s, %s, 0, 0, 0, %s, %s, %s, %s, %s, %s)",
                        (row['type'], new_title, slug_val, pid_val, _clone_content(row['content']), user['id'], row.get('format') or 'md', row.get('attachment'), doc_id, snap['origin_version'], snap['origin_title'], snap['origin_author'], datetime.now(), datetime.now())
                    )
                    new_id = cur.lastrowid
                if row.get('attachment'):
                    # 配额接线：副本共用原附件，引用数 +1（历史未登记文件静默跳过）
                    try:
                        add_reference(cur, row['attachment'])
                    except Exception:
                        pass
                if not use_resources_write():
                    sync_doc(cur, new_id)  # resources 双写（失败不阻断主写）
                # 副本自动加入阅览室
                cur.execute("INSERT INTO reading_list (user_id, doc_id, source) VALUES (%s, %s, %s) ON DUPLICATE KEY UPDATE source=VALUES(source)",
                            (user['id'], new_id, 'collect'))
            conn.commit()
        finally:
            conn.close()
        return jsonify({'id': new_id, 'copied': True, 'title': new_title})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

@bp.route('/api/docs/<int:doc_id>', methods=['PUT', 'PATCH'])
@require_login
def update_doc(doc_id: int, user=None):
    try:
        data = request.get_json(silent=True) or {}
        type_val = data.get('type')
        title_val = data.get('title')
        content_val = strip_signatures(data.get('content'))
        cover_val = strip_signatures(data.get('cover')) if isinstance(data.get('cover'), str) else data.get('cover')
        if type_val is None or title_val is None or content_val is None:
            return jsonify({'error': 'bad_request'}), 400
        # 非字符串/空标题/超长明说 400：以前标题传列表在 make_slug
        # 处 500、超长在落库时 500、正文传列表被转成垃圾文本存进去。
        if not isinstance(type_val, str) or not isinstance(title_val, str) \
                or not isinstance(data.get('content'), str):
            return jsonify({'error': '笔记内容要是文字，核对一下再保存'}), 400
        if not title_val.strip():
            return jsonify({'error': '标题不能为空'}), 400
        if not type_val.strip():
            return jsonify({'error': '分类不能为空'}), 400
        if len(title_val) > 255:
            return jsonify({'error': '标题太长了，最多 255 字'}), 400
        if len(type_val) > 100:
            return jsonify({'error': '分类名太长了，最多 100 字'}), 400
        if cover_val is not None and (not isinstance(cover_val, str)
                                      or len(cover_val) > 255):
            return jsonify({'error': '封面地址不对'}), 400
        visibility = data.get('visibility')
        # ── 公开审核（敏感词秒拦 → AI 二审；AI 不可用先上架+待审；转私密清空审核状态） ──
        audit_status = ''
        if visibility == 'public' and content_val:
            bad = check_sensitive(content_val)
            if bad:
                return jsonify({'error': f'内容含敏感词「{bad}」，无法公开。请修改内容或保存为私密'}), 400
            ai = ai_moderate(content_val)
            if ai is not None and not ai['pass']:
                return jsonify({'error': f'内容审核未通过：{ai["reason"]}。请修改内容或保存为私密'}), 400
            audit_status = 'approved' if ai is not None else 'pending'
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 归属+乐观锁版本（resources 切读：纯元数据）
                if use_resources():
                    cur.execute("SELECT id, user_id, version, title, content, visibility FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
                else:
                    cur.execute("SELECT id, user_id, version, title, content, visibility FROM docs WHERE id=%s AND trashed_at IS NULL", (doc_id,))
                doc = cur.fetchone()
                if not doc:
                    return jsonify({'error': 'not_found'}), 404
                _seo_old_keys = doc_static_keys(cur, doc_id)
                # 归属校验：无主系统笔记仅 admin 可改；有主笔记仅本人
                if doc['user_id'] is None:
                    if user['role'] != 'admin':
                        return jsonify({'error': 'forbidden'}), 403
                elif doc['user_id'] != user['id']:
                    return jsonify({'error': 'forbidden'}), 403
                # 乐观锁（07 契约）：请求带了 version 且与当前值不一致 → 409 version_conflict；
                # 没带 version 照常更新（向后兼容，现网 App 不传 version，不能让它保存失败）
                req_version = data.get('version')
                if req_version is not None:
                    try:
                        req_version = int(req_version)
                    except (TypeError, ValueError):
                        req_version = None
                    if req_version != doc['version']:
                        return jsonify({'error': 'version_conflict', 'version': doc['version']}), 409
                base_slug = make_slug(title_val)
                slug_val = ensure_unique_slug(conn, base_slug, table='resources') if use_resources_write() else ensure_unique_slug(conn, base_slug)
                # 修改前备份旧版本到 doc_versions（改错可回滚）；写重定向时备份源改 resources（A1 正文落点）
                if use_resources_write():
                    cur.execute("INSERT INTO doc_versions (doc_id, title, content) SELECT id, title, content FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
                else:
                    cur.execute("INSERT INTO doc_versions (doc_id, title, content) SELECT id, title, content FROM docs WHERE id=%s", (doc_id,))
                dl = data.get('downloadable')
                # 付费文档已下线：改价/仅预览一律归零（存量收费笔记
                # 一经编辑即转免费；未编辑的存量靠迁移脚本归零）。
                pv = 0
                new_price = 0
                # 改文件夹（P1-39）：只有请求里显式带了 folder_id 才动
                # （不带=不动）；null=移回根目录（未分类）；数字 id 必须
                # 存在且属于本人，不存在 400、不是本人的 403。
                move_folder = 'folder_id' in data
                folder_id_val = None
                if move_folder:
                    fid = data.get('folder_id')
                    if fid is not None:
                        try:
                            fid = int(fid)
                        except (TypeError, ValueError):
                            return jsonify({'error': 'folder_id 非法'}), 400
                        cur.execute("SELECT id, user_id FROM folders WHERE id=%s", (fid,))
                        frow = cur.fetchone()
                        if not frow:
                            return jsonify({'error': '文件夹不存在'}), 400
                        if frow['user_id'] != user['id']:
                            return jsonify({'error': 'forbidden'}), 403
                        folder_id_val = fid
                if visibility in ('public', 'private'):
                    if use_resources_write():
                        cur.execute(
                            "UPDATE resources SET type=%s, title=%s, slug=%s, content=%s, visibility=%s, audit_status=%s, downloadable=%s, price=%s, preview_only=%s, version=version+1, updated_at=%s WHERE id=%s AND deleted_at IS NULL",
                            (type_val, title_val, slug_val, content_val, visibility, audit_status,
                             1 if dl is None else (1 if dl else 0),
                             new_price,
                             1 if pv else 0, datetime.now(), doc_id)
                        )
                    else:
                        cur.execute(
                            "UPDATE docs SET type=%s, title=%s, slug=%s, content=%s, visibility=%s, audit_status=%s, downloadable=%s, price=%s, preview_only=%s, version=version+1, updated_at=%s WHERE id=%s",
                            (type_val, title_val, slug_val, content_val, visibility, audit_status,
                             1 if dl is None else (1 if dl else 0),
                             new_price,
                             1 if pv else 0, datetime.now(), doc_id)
                        )
                else:
                    if use_resources_write():
                        cur.execute(
                            "UPDATE resources SET type=%s, title=%s, slug=%s, content=%s, downloadable=%s, price=%s, preview_only=%s, version=version+1, updated_at=%s WHERE id=%s AND deleted_at IS NULL",
                            (type_val, title_val, slug_val, content_val,
                             1 if dl is None else (1 if dl else 0),
                             new_price,
                             1 if pv else 0, datetime.now(), doc_id)
                        )
                    else:
                        cur.execute(
                            "UPDATE docs SET type=%s, title=%s, slug=%s, content=%s, downloadable=%s, price=%s, preview_only=%s, version=version+1, updated_at=%s WHERE id=%s",
                            (type_val, title_val, slug_val, content_val,
                             1 if dl is None else (1 if dl else 0),
                             new_price,
                             1 if pv else 0, datetime.now(), doc_id)
                        )
                # 封面：只有编辑器显式传了才改（空字符串=清除），不传则保留原封面
                if cover_val is not None:
                    if use_resources_write():
                        cur.execute("UPDATE resources SET cover=%s, updated_at=NOW() WHERE id=%s AND deleted_at IS NULL", (cover_val or None, doc_id))
                    else:
                        cur.execute("UPDATE docs SET cover=%s WHERE id=%s", (cover_val or None, doc_id))
                # 文件夹：同上，只有显式带了 folder_id 才改
                if move_folder:
                    if use_resources_write():
                        cur.execute("UPDATE resources SET folder_id=%s, updated_at=NOW() WHERE id=%s AND deleted_at IS NULL", (folder_id_val, doc_id))
                    else:
                        cur.execute("UPDATE docs SET folder_id=%s WHERE id=%s", (folder_id_val, doc_id))
                # 分歧 #9 防线 2：只有请求里显式带了 hide_annotations 才改
                # （不带=不动；与 folder_id/cover 同一口径）。
                if 'hide_annotations' in data:
                    if use_resources_write():
                        cur.execute("UPDATE resources SET hide_annotations=%s, updated_at=NOW() WHERE id=%s AND deleted_at IS NULL",
                                    (_as_flag(data.get('hide_annotations')), doc_id))
                    else:
                        cur.execute("UPDATE docs SET hide_annotations=%s WHERE id=%s",
                                    (_as_flag(data.get('hide_annotations')), doc_id))
                # 克隆开关：同口径，只有显式带了 allow_clone 才改。
                if 'allow_clone' in data:
                    if use_resources_write():
                        cur.execute("UPDATE resources SET allow_clone=%s, updated_at=NOW() WHERE id=%s AND deleted_at IS NULL",
                                    (_as_flag(data.get('allow_clone')), doc_id))
                    else:
                        cur.execute("UPDATE docs SET allow_clone=%s WHERE id=%s",
                                    (_as_flag(data.get('allow_clone')), doc_id))
                if not use_resources_write():
                    sync_doc(cur, doc_id)  # resources 双写（失败不阻断主写）
                _eff_vis = visibility if visibility in ('public','private') else doc.get('visibility')
                _sync_references(cur, doc_id, user['id'], title_val, content_val, _eff_vis)
                if _eff_vis=='public' and (content_val!=(doc.get('content') or '') or title_val!=(doc.get('title') or '')):
                    _notify_subscribers(cur, doc_id, user['id'], title_val)
            conn.commit()
        finally:
            conn.close()
        # 保存成功后清除对应草稿（AI 草稿已应用）
        try:
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur2:
                    cur2.execute("DELETE FROM doc_drafts WHERE doc_id=%s", (doc_id,))
                conn2.commit()
            finally:
                conn2.close()
        except Exception:
            pass
        # SEO 静态页即时清理：转私密后旧页含正文，不等下次部署；
        # 仍公开但 slug 变了，旧 slug 页是过期副本一并清。
        if _eff_vis != 'public':
            purge_note_static(*_seo_old_keys)
        elif _seo_old_keys[1] and _seo_old_keys[1] != slug_val:
            purge_note_static(None, _seo_old_keys[1])
        return jsonify({'success': True, 'slug': slug_val, 'version': doc['version'] + 1})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

def _draft_owner_check(cur, doc_id, user):
    """草稿读写归属校验（仅本人；口径同原 get_doc_draft）。返回 (doc, err)。"""
    if use_resources():
        cur.execute("SELECT id, user_id FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
    else:
        cur.execute("SELECT id, user_id FROM docs WHERE id=%s AND trashed_at IS NULL", (doc_id,))
    d = cur.fetchone()
    if not d or d['user_id'] != user['id']:
        return None, (jsonify({'error': 'forbidden'}), 403)
    return d, None


@bp.route('/api/docs/<int:doc_id>/draft', methods=['GET'])
@require_login
def get_doc_draft(doc_id: int, user=None):
    # 读取编辑草稿（AI 工具 save_draft 写入 / 用户编辑已发布笔记时写入），仅本人可读。
    # title/base_version/cover 是 2026-12-08 草稿机制扩的列：base_version 非空
    # = 用户编辑草稿（值是复制线上版时的版本号）；AI 草稿三列皆 NULL。
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _, err = _draft_owner_check(cur, doc_id, user)
            if err:
                return err
            cur.execute("SELECT content, title, base_version, cover, type, visibility FROM doc_drafts WHERE doc_id=%s", (doc_id,))
            r = cur.fetchone()
    finally:
        conn.close()
    return jsonify({
        'draft': rewrite_content(r['content']) if r and r['content'] else (r['content'] if r else None),
        'title': r['title'] if r else None,
        'base_version': r['base_version'] if r else None,
        'cover': sign_url(r['cover']) if r and r['cover'] else (r['cover'] if r else None),
        'type': r.get('type') if r else None,
        'visibility': r.get('visibility') if r else None,
    })


@bp.route('/api/docs/<int:doc_id>/draft', methods=['PUT'])
@require_login
def put_doc_draft(doc_id: int, user=None):
    # 存编辑草稿（改已发布笔记的自动保存落点）：只写 doc_drafts，线上版不动。
    # base_version 只在草稿行新建时落（COALESCE 不覆盖），后续自动保存不刷新——
    # 它是「更新发布」时的乐观锁基准，发布走既有 PUT /api/docs/<id>。
    data = request.get_json(silent=True) or {}
    if data.get('content') is None:
        return jsonify({'error': 'bad_request'}), 400
    if not isinstance(data.get('content'), str):
        return jsonify({'error': '笔记内容要是文字，核对一下再保存'}), 400
    if data.get('title') is not None and \
            (not isinstance(data.get('title'), str)
             or len(data.get('title')) > 255):
        return jsonify({'error': '标题太长了，最多 255 字'}), 400
    if data.get('cover') is not None and not isinstance(data.get('cover'), str):
        return jsonify({'error': '封面地址不对'}), 400
    base_version = data.get('base_version')
    if isinstance(base_version, bool):
        return jsonify({'error': 'bad_request'}), 400
    if base_version is not None:
        try:
            base_version = int(base_version)
        except (TypeError, ValueError):
            return jsonify({'error': 'bad_request'}), 400
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _, err = _draft_owner_check(cur, doc_id, user)
            if err:
                return err
            cur.execute(
                "INSERT INTO doc_drafts (doc_id, content, title, base_version) VALUES (%s, %s, %s, %s) "
                "ON DUPLICATE KEY UPDATE content=VALUES(content), title=VALUES(title), "
                "base_version=COALESCE(base_version, VALUES(base_version))",
                (doc_id, strip_signatures(data.get('content')), (data.get('title') or None), base_version))
            if 'cover' in data:
                # cover 原样存（''=草稿里清掉了封面，与 NULL=没动过封面区分）
                cover_val = strip_signatures(data.get('cover')) if isinstance(data.get('cover'), str) else data.get('cover')
                cur.execute("UPDATE doc_drafts SET cover=%s WHERE doc_id=%s",
                            (cover_val if isinstance(cover_val, str) else None, doc_id))
            # 分类/可见性随修改稿一起存（只认合法值，没带就不动旧值）
            if isinstance(data.get('type'), str) and data['type'].strip():
                cur.execute("UPDATE doc_drafts SET type=%s WHERE doc_id=%s",
                            (data['type'].strip()[:100], doc_id))
            if data.get('visibility') in ('public', 'private'):
                cur.execute("UPDATE doc_drafts SET visibility=%s WHERE doc_id=%s",
                            (data['visibility'], doc_id))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


@bp.route('/api/docs/<int:doc_id>/draft', methods=['DELETE'])
@require_login
def delete_doc_draft(doc_id: int, user=None):
    # 丢弃草稿：只删 doc_drafts 行，线上版不动。无草稿行也算成功（幂等）。
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _, err = _draft_owner_check(cur, doc_id, user)
            if err:
                return err
            cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s", (doc_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})

# ── 编辑草稿对比/确认 + 历史版本（2026-12-12）：用户自己的编辑草稿
# 在这里看对比、确认替换线上版（旧版进 doc_versions 快照），丢弃只删
# 草稿。MCP 改已发布已改为直接生效，不走这里；历史版本可查可回退
# （回退前当前版也进快照），AI 改错了靠这个回退。 ──

def _live_doc(cur, doc_id, lock=False):
    # lock=True 时 SELECT ... FOR UPDATE：confirm/reject 与并发确认、
    # 丢弃、线上版改动串行化，避免双确认双快照/丢弃后草稿仍上线的
    # 竞态（base_version 检查与替换之间线上版被改也靠它挡住）。
    suffix = " FOR UPDATE" if lock else ""
    if use_resources():
        cur.execute("SELECT id, user_id, title, content, visibility, version "
                    "FROM resources WHERE id=%s AND deleted_at IS NULL" + suffix,
                    (doc_id,))
    else:
        cur.execute("SELECT id, user_id, title, content, visibility, version "
                    "FROM docs WHERE id=%s" + suffix, (doc_id,))
    return cur.fetchone()


def _apply_doc_content(cur, doc, title, content):
    """替换线上版标题/正文：先快照旧版，再更新并 version+1。"""
    if use_resources_write():
        cur.execute("INSERT INTO doc_versions (doc_id, title, content) "
                    "SELECT id, title, content FROM resources "
                    "WHERE id=%s AND deleted_at IS NULL", (doc['id'],))
        cur.execute("UPDATE resources SET title=%s, content=%s, "
                    "version=version+1, updated_at=NOW() "
                    "WHERE id=%s AND deleted_at IS NULL",
                    (title, content, doc['id']))
    else:
        cur.execute("INSERT INTO doc_versions (doc_id, title, content) "
                    "SELECT id, title, content FROM docs WHERE id=%s",
                    (doc['id'],))
        cur.execute("UPDATE docs SET title=%s, content=%s, "
                    "version=version+1, updated_at=NOW() WHERE id=%s",
                    (title, content, doc['id']))
        sync_doc(cur, doc['id'])


@bp.route('/api/docs/<int:doc_id>/edit-proposal', methods=['GET'])
@require_login
def get_edit_proposal(doc_id: int, user=None):
    """修改稿对比数据：线上版 vs 草稿版（仅本人）。无草稿 proposal=null。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _live_doc(cur, doc_id)
            if not doc or doc['user_id'] != user['id']:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT content, title, base_version, cover, "
                        "CAST(updated_at AS CHAR) AS updated_at "
                        "FROM doc_drafts WHERE doc_id=%s", (doc_id,))
            draft = cur.fetchone()
    finally:
        conn.close()
    if not draft:
        return jsonify({'proposal': None,
                        'live': {'title': doc['title'],
                                 'content': doc['content'],
                                 'version': doc['version']}})
    return jsonify({
        'proposal': {'title': draft['title'] or doc['title'],
                     'content': draft['content'],
                     'cover': (sign_url(draft['cover'])
                               if draft.get('cover') else draft.get('cover')),
                     'base_version': draft['base_version'],
                     'updated_at': draft['updated_at'],
                     'stale': draft['base_version'] is not None
                     and draft['base_version'] != doc['version']},
        'live': {'title': doc['title'], 'content': doc['content'],
                 'version': doc['version']},
    })


@bp.route('/api/docs/<int:doc_id>/edit-proposal/confirm', methods=['POST'])
@require_login
def confirm_edit_proposal(doc_id: int, user=None):
    """确认修改稿：快照旧版→替换线上版→删草稿。线上版已变（base_version
    对不上）回 409，让用户先看新对比，不盲盖。公开笔记过敏感词检查。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _live_doc(cur, doc_id, lock=True)
            if not doc or doc['user_id'] != user['id']:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT content, title, base_version, cover "
                        "FROM doc_drafts WHERE doc_id=%s FOR UPDATE",
                        (doc_id,))
            draft = cur.fetchone()
            if not draft:
                return jsonify({'error': '没有待确认的修改稿'}), 404
            if draft['base_version'] is not None and \
                    draft['base_version'] != doc['version']:
                return jsonify({'error': 'version_conflict',
                                'version': doc['version']}), 409
            content = draft['content'] or ''
            title = (draft['title'] or doc['title'] or '').strip()[:255]
            if doc['visibility'] == 'public' and content:
                bad = check_sensitive(content)
                if bad:
                    return jsonify({'error': f'内容含敏感词「{bad}」，'
                                             '无法替换公开笔记'}), 400
            _apply_doc_content(cur, doc, title, content)
            # 草稿里改过的封面一并落地（cover 非 NULL 才动、''=清除，
            # 口径同 PUT /api/docs/<id> 与草稿写入）；旧实现只换标题
            # 正文就删草稿，封面改动被静默丢掉。
            if draft.get('cover') is not None:
                if use_resources_write():
                    cur.execute("UPDATE resources SET cover=%s, "
                                "updated_at=NOW() WHERE id=%s "
                                "AND deleted_at IS NULL",
                                (draft['cover'] or None, doc_id))
                else:
                    cur.execute("UPDATE docs SET cover=%s WHERE id=%s",
                                (draft['cover'] or None, doc_id))
            _sync_references(cur, doc_id, user['id'], title, content, doc['visibility'])
            if doc['visibility']=='public' and (content!=(doc.get('content') or '') or title!=(doc.get('title') or '')):
                _notify_subscribers(cur, doc_id, user['id'], title)
            cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s", (doc_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'version': doc['version'] + 1})


@bp.route('/api/docs/<int:doc_id>/edit-proposal/reject', methods=['POST'])
@require_login
def reject_edit_proposal(doc_id: int, user=None):
    """丢弃修改稿：只删 doc_drafts，线上版不动（幂等）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _live_doc(cur, doc_id, lock=True)
            if not doc or doc['user_id'] != user['id']:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s", (doc_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


def _version_preview(content):
    """列表里的一行预览：脱掉 Markdown 标记，截 120 字。"""
    t = content or ''
    t = re.sub(r'```.*?```', ' ', t, flags=re.S)
    t = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', t)
    t = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', t)
    t = re.sub(r'[#>*_`~\-]+', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    return t[:120]


@bp.route('/api/docs/<int:doc_id>/versions', methods=['GET'])
@require_login
def list_doc_versions(doc_id: int, user=None):
    """历史快照列表（仅本人）：id/标题/时间/字数/一行预览，不带全文。
    自动保存连着备份出的相同旧版折叠成一条（留最新时间）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _live_doc(cur, doc_id)
            if not doc or doc['user_id'] != user['id']:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT id, title, content, "
                        "CAST(created_at AS CHAR) AS created_at "
                        "FROM doc_versions WHERE doc_id=%s "
                        "ORDER BY id DESC LIMIT 200", (doc_id,))
            rows = cur.fetchall()
    finally:
        conn.close()
    out, prev_key = [], None
    for r in rows:
        key = (r['title'], r['content'])
        if key == prev_key:
            continue
        prev_key = key
        out.append({
            'id': r['id'], 'title': r['title'] or '',
            'created_at': r['created_at'],
            'preview': _version_preview(r['content']),
            'char_count': len(r['content'] or ''),
            'chars': len(r['content'] or ''),
        })
        if len(out) >= 50:
            break
    return jsonify({'versions': out})


@bp.route('/api/docs/<int:doc_id>/versions/<int:version_id>',
          methods=['GET'])
@require_login
def get_doc_version(doc_id: int, version_id: int, user=None):
    """读一条历史版本全文（预览/红绿对比，仅本人）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _live_doc(cur, doc_id)
            if not doc or doc['user_id'] != user['id']:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT id, title, content, "
                        "CAST(created_at AS CHAR) AS created_at "
                        "FROM doc_versions WHERE id=%s AND doc_id=%s",
                        (version_id, doc_id))
            ver = cur.fetchone()
            if not ver:
                return jsonify({'error': 'not_found'}), 404
    finally:
        conn.close()
    return jsonify({
        'id': ver['id'], 'title': ver['title'] or '',
        'content': ver['content'] or '',
        'preview': _version_preview(ver['content']),
        'char_count': len(ver['content'] or ''),
        'created_at': ver['created_at'],
    })


@bp.route('/api/docs/<int:doc_id>/versions/<int:version_id>/restore',
          methods=['POST'])
@require_login
def restore_doc_version(doc_id: int, version_id: int, user=None):
    """回退到某历史快照：当前版先快照，再替换，可再回退回来。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            doc = _live_doc(cur, doc_id)
            if not doc or doc['user_id'] != user['id']:
                return jsonify({'error': 'not_found'}), 404
            cur.execute("SELECT title, content FROM doc_versions "
                        "WHERE id=%s AND doc_id=%s", (version_id, doc_id))
            ver = cur.fetchone()
            if not ver:
                return jsonify({'error': 'not_found'}), 404
            # 公开笔记回退旧版同样过敏感词检查，不许借回退绕审核
            # 把含敏感词的旧版直接上线（口径同修改稿确认）。
            if doc['visibility'] == 'public' and ver['content']:
                bad = check_sensitive(ver['content'])
                if bad:
                    return jsonify({'error': f'内容含敏感词「{bad}」，'
                                             '无法回退公开笔记'}), 400
            _title = ver['title'] or doc['title']
            _content = ver['content'] or ''
            _apply_doc_content(cur, doc, _title, _content)
            _sync_references(cur, doc_id, user['id'], _title, _content,
                             doc['visibility'])
            if doc['visibility'] == 'public' and \
                    (_content != (doc.get('content') or '')
                     or _title != (doc.get('title') or '')):
                _notify_subscribers(cur, doc_id, user['id'], _title)
            cur.execute("DELETE FROM doc_drafts WHERE doc_id=%s", (doc_id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'version': doc['version'] + 1,
                    'title': ver['title'] or doc['title'],
                    'content': ver['content'] or ''})


@bp.route('/api/docs/<int:doc_id>', methods=['DELETE'])
@require_login
def delete_doc(doc_id: int, user=None):
    """删笔记 = 软删除进回收站（2026-12-11，保留 30 天可恢复）。

    关联数据（点赞/评论/批注/合集目录/阅读记录…）与配额文件引用
    一律不动，恢复即原样；彻底删走 DELETE /api/recycle-bin/<id>
    （那时才级联清理 + 释放配额）。已在回收站的再删 → 404
    （与删不存在的同语义，不续期）。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                doc = fetch_note(cur, doc_id)
                if not doc or doc['trashed_at']:
                    return jsonify({'error': 'not_found'}), 404
                # 归属校验：无主系统笔记仅 admin 可改；有主笔记仅本人
                if doc['user_id'] is None:
                    if user['role'] != 'admin':
                        return jsonify({'error': 'forbidden'}), 403
                elif doc['user_id'] != user['id']:
                    return jsonify({'error': 'forbidden'}), 403
                _seo_keys = doc_static_keys(cur, doc_id)
                trash_doc(cur, doc_id)
            conn.commit()
        finally:
            conn.close()
        purge_note_static(*_seo_keys)  # 进回收站立刻清 SEO 静态页
        return jsonify({'success': True})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500

@bp.route('/api/upload/image', methods=['POST'])
@require_login
def upload_note_image(user=None):
    """笔记图片上传（编辑器/上传流程用）：存 uploads/images/，返回可引用 URL。
    魔数校验真实图片格式 + 2MB 上限，防伪造扩展名落盘。"""
    file = request.files.get('file') or request.files.get('image')
    if not file or not file.filename:
        return jsonify({'error': 'bad_request'}), 400
    data = file.read()
    if not data:
        return jsonify({'error': 'bad_request'}), 400
    magic = data[:12]
    is_img = (magic.startswith(b'\x89PNG\r\n\x1a\n')
              or magic.startswith(b'\xff\xd8\xff')
              or magic.startswith(b'GIF87a') or magic.startswith(b'GIF89a')
              or (magic[:4] == b'RIFF' and magic[8:12] == b'WEBP'))
    if not is_img:
        return jsonify({'error': '仅支持图片格式'}), 400
    if len(data) > 2 * 1024 * 1024:
        return jsonify({'error': '图片不能超过 2MB'}), 400
    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ('.png', '.jpg', '.jpeg', '.gif', '.webp'):
        ext = '.png'
    # 配额接线：内容哈希去重；新内容先查配额再落盘，登记与落盘同事务
    digest = sha256_bytes(data)
    mime = mime_for_ext(ext)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            dup = find_file_by_sha256(cur, digest)
            if dup:
                # 内容已存过：只加引用，复用已有路径，不写新文件、不计费
                register_file(cur, user['id'], digest, len(data), mime,
                              dup['storage_path'])
                conn.commit()
                return jsonify({'success': True,
                                'url': sign_url(storage_path_to_url(dup['storage_path']))})
            over = check_quota(cur, user['id'], len(data))
            if over:
                return quota_exceeded_response(*over)
        img_dir = os.path.join(UPLOAD_FOLDER, 'images')
        os.makedirs(img_dir, exist_ok=True)
        fname = f"n{user['id']}_{secrets.token_hex(6)}{ext}"
        rel = f"images/{fname}"
        with open(os.path.join(img_dir, fname), 'wb') as f:
            f.write(data)
        with conn.cursor() as cur:
            register_file(cur, user['id'], digest, len(data), mime, rel)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'url': sign_url(f'/uploads/images/{fname}')})
