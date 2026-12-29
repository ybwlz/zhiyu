# -*- coding: utf-8 -*-
"""文件夹树（P1）：树查询 / 创建 / 改名 / 移动 / 删除，以及笔记移入文件夹。
全部要求登录，只能操作自己的文件夹和笔记。"""
from flask import Blueprint, request, jsonify

from db import get_conn
from utils import text_field
from resource_read import use_resources
from resource_sync import sync_doc
from resource_write import use_resources_write
from auth import require_login

bp = Blueprint('folders', __name__)

MAX_NAME_LEN = 100


def _folder_of(cur, fid, user_id):
    """取属于该用户的文件夹行，不存在或非本人返回 None。"""
    cur.execute("SELECT id, user_id, parent_id, name, sort_order, "
                "CAST(created_at AS CHAR) AS created_at, CAST(updated_at AS CHAR) AS updated_at "
                "FROM folders WHERE id=%s AND user_id=%s", (fid, user_id))
    return cur.fetchone()


def _sibling_name_taken(cur, user_id, parent_id, name, exclude_id=None):
    """同用户同父级下是否已有同名文件夹（排除自身）。parent_id 为 NULL 时用 IS NULL 比较。"""
    if parent_id is None:
        sql = ("SELECT id FROM folders WHERE user_id=%s AND parent_id IS NULL AND name=%s")
        params = [user_id, name]
    else:
        sql = ("SELECT id FROM folders WHERE user_id=%s AND parent_id=%s AND name=%s")
        params = [user_id, parent_id, name]
    if exclude_id is not None:
        sql += " AND id<>%s"
        params.append(exclude_id)
    cur.execute(sql + " LIMIT 1", params)
    return cur.fetchone() is not None


def _descendant_ids(cur, user_id, fid):
    """BFS 收集某文件夹的全部子孙 id（含自身，用于防循环移动）。"""
    seen = {fid}
    frontier = [fid]
    while frontier:
        placeholders = ','.join(['%s'] * len(frontier))
        cur.execute(f"SELECT id FROM folders WHERE user_id=%s AND parent_id IN ({placeholders})",
                    [user_id] + frontier)
        nxt = [r['id'] for r in cur.fetchall() if r['id'] not in seen]
        seen.update(nxt)
        frontier = nxt
    return seen


def _build_tree(rows, doc_counts, linked=None):
    """把平铺的行组装成嵌套树；每节点附直接子笔记数 doc_count。
    linked = {folder_id: {series_id, series_title, series_cover,
    pending_sync_count}}：文件夹已发布/认领为合集时的关联信息
    （2026-12-11 文件夹与合集打通），没关联的节点三字段为 null。"""
    linked = linked or {}
    nodes = {}
    for r in rows:
        info = linked.get(r['id']) or {}
        nodes[r['id']] = {
            'id': r['id'],
            'parent_id': r['parent_id'],
            'name': r['name'],
            'sort_order': r['sort_order'],
            'doc_count': doc_counts.get(r['id'], 0),
            'series_id': info.get('series_id'),
            'series_title': info.get('series_title'),
            'series_cover': info.get('series_cover'),
            'pending_sync_count': info.get('pending_sync_count', 0),
            'created_at': r['created_at'],
            'updated_at': r['updated_at'],
            'children': [],
        }
    roots = []
    for r in rows:
        node = nodes[r['id']]
        if r['parent_id'] is None or r['parent_id'] not in nodes:
            roots.append(node)
        else:
            nodes[r['parent_id']]['children'].append(node)
    return roots


@bp.route('/api/folders', methods=['GET'])
@require_login
def list_folders(user=None):
    """返回当前用户的整棵文件夹树（嵌套 children；parent_id 为 null 的是顶层）。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, user_id, parent_id, name, sort_order, "
                            "CAST(created_at AS CHAR) AS created_at, CAST(updated_at AS CHAR) AS updated_at "
                            "FROM folders WHERE user_id=%s ORDER BY sort_order ASC, id ASC", (user['id'],))
                rows = cur.fetchall()
                # 文件夹计数（resources 切读：folder_id 在 resources）
                if use_resources():
                    cur.execute("SELECT folder_id, COUNT(*) AS c FROM resources "
                                "WHERE user_id=%s AND deleted_at IS NULL AND folder_id IS NOT NULL GROUP BY folder_id", (user['id'],))
                else:
                    cur.execute("SELECT folder_id, COUNT(*) AS c FROM docs "
                                "WHERE user_id=%s AND folder_id IS NOT NULL AND trashed_at IS NULL GROUP BY folder_id", (user['id'],))
                doc_counts = {r['folder_id']: r['c'] for r in cur.fetchall()}
                # 已发布/认领为合集的文件夹：带合集 id/名/封面 + 待同步
                # 篇数（文件夹公开笔记还没进合集的），前端据此显示
                # 「已发布为合集 / 同步 N 篇」入口。老库还没 source_folder_id
                # 列时静默跳过，文件夹树照常返回。
                linked = {}
                try:
                    cur.execute(
                        "SELECT s.id AS series_id, s.title AS series_title, "
                        "s.cover AS series_cover, s.source_folder_id "
                        "FROM note_series s WHERE s.user_id=%s "
                        "AND s.source_folder_id IS NOT NULL", (user['id'],))
                    for r in cur.fetchall():
                        linked[r['source_folder_id']] = {
                            'series_id': r['series_id'],
                            'series_title': r['series_title'],
                            'series_cover': r['series_cover'],
                            'pending_sync_count': 0,
                        }
                    for fid, info in linked.items():
                        if use_resources():
                            cur.execute(
                                "SELECT COUNT(*) AS c FROM resources r "
                                "WHERE r.user_id=%s AND r.folder_id=%s "
                                "AND r.visibility='public' "
                                "AND r.deleted_at IS NULL AND r.id NOT IN "
                                "(SELECT doc_id FROM note_series_items "
                                "WHERE series_id=%s)",
                                (user['id'], fid, info['series_id']))
                        else:
                            cur.execute(
                                "SELECT COUNT(*) AS c FROM docs d "
                                "WHERE d.user_id=%s AND d.folder_id=%s "
                                "AND d.visibility='public' AND d.trashed_at IS NULL AND d.id NOT IN "
                                "(SELECT doc_id FROM note_series_items "
                                "WHERE series_id=%s)",
                                (user['id'], fid, info['series_id']))
                        info['pending_sync_count'] = cur.fetchone()['c']
                except Exception:
                    linked = {}
        finally:
            conn.close()
        return jsonify(_build_tree(rows, doc_counts, linked))
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/folders', methods=['POST'])
@require_login
def create_folder(user=None):
    """新建文件夹。body: {name, parent_id?（null=顶层）, sort_order?}"""
    try:
        data = request.get_json(silent=True) or {}
        name = text_field(data, 'name').strip()
        if not name:
            return jsonify({'error': '文件夹名不能为空'}), 400
        if len(name) > MAX_NAME_LEN:
            return jsonify({'error': '文件夹名不能超过 100 字'}), 400
        parent_id = data.get('parent_id')
        if parent_id is not None:
            try:
                parent_id = int(parent_id)
            except (TypeError, ValueError):
                return jsonify({'error': 'parent_id 非法'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if parent_id is not None and not _folder_of(cur, parent_id, user['id']):
                    return jsonify({'error': '父文件夹不存在'}), 400
                if _sibling_name_taken(cur, user['id'], parent_id, name):
                    return jsonify({'error': '同级已有同名文件夹'}), 400
                if parent_id is None:
                    cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS m FROM folders "
                                "WHERE user_id=%s AND parent_id IS NULL", (user['id'],))
                else:
                    cur.execute("SELECT COALESCE(MAX(sort_order), -1) AS m FROM folders "
                                "WHERE user_id=%s AND parent_id=%s", (user['id'], parent_id))
                sort_order = int(data.get('sort_order') if data.get('sort_order') is not None
                                 else cur.fetchone()['m'] + 1)
                cur.execute("INSERT INTO folders (user_id, parent_id, name, sort_order) "
                            "VALUES (%s, %s, %s, %s)", (user['id'], parent_id, name, sort_order))
                new_id = cur.lastrowid
                cur.execute("SELECT id, user_id, parent_id, name, sort_order, "
                            "CAST(created_at AS CHAR) AS created_at, CAST(updated_at AS CHAR) AS updated_at "
                            "FROM folders WHERE id=%s", (new_id,))
                row = cur.fetchone()
            conn.commit()
        finally:
            conn.close()
        row['doc_count'] = 0
        row['children'] = []
        return jsonify(row), 201
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/folders/<int:fid>', methods=['PATCH'])
@require_login
def update_folder(fid: int, user=None):
    """改名 / 移动 / 改排序。body 可含 {name?, parent_id?, sort_order?}。
    parent_id 为 null 表示移到顶层；禁止移入自己或自己的子孙。"""
    try:
        data = request.get_json(silent=True) or {}
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                folder = _folder_of(cur, fid, user['id'])
                if not folder:
                    return jsonify({'error': 'not_found'}), 404
                new_name = folder['name']
                if 'name' in data:
                    new_name = text_field(data, 'name').strip()
                    if not new_name:
                        return jsonify({'error': '文件夹名不能为空'}), 400
                    if len(new_name) > MAX_NAME_LEN:
                        return jsonify({'error': '文件夹名不能超过 100 字'}), 400
                new_parent = folder['parent_id']
                parent_changed = False
                if 'parent_id' in data:
                    new_parent = data.get('parent_id')
                    if new_parent is not None:
                        try:
                            new_parent = int(new_parent)
                        except (TypeError, ValueError):
                            return jsonify({'error': 'parent_id 非法'}), 400
                        if new_parent == fid:
                            return jsonify({'error': '不能把文件夹移到自己下面'}), 400
                        if not _folder_of(cur, new_parent, user['id']):
                            return jsonify({'error': '目标父文件夹不存在'}), 400
                        # 移入自己子孙会形成环：目标父级不得在自己的子树里
                        if new_parent in _descendant_ids(cur, user['id'], fid):
                            return jsonify({'error': '不能把文件夹移到自己的子文件夹里'}), 400
                    parent_changed = (new_parent != folder['parent_id'])
                # 同级重名校验（改名或移动到新父级时都要查）
                if (new_name != folder['name'] or parent_changed) and \
                        _sibling_name_taken(cur, user['id'], new_parent, new_name, exclude_id=fid):
                    return jsonify({'error': '同级已有同名文件夹'}), 400
                sets = ["name=%s"]
                params = [new_name]
                if parent_changed:
                    sets.append("parent_id=%s")
                    params.append(new_parent)
                if 'sort_order' in data and data.get('sort_order') is not None:
                    try:
                        sets.append("sort_order=%s")
                        params.append(int(data['sort_order']))
                    except (TypeError, ValueError):
                        return jsonify({'error': 'sort_order 非法'}), 400
                params.append(fid)
                cur.execute(f"UPDATE folders SET {', '.join(sets)} WHERE id=%s", params)
                cur.execute("SELECT id, user_id, parent_id, name, sort_order, "
                            "CAST(created_at AS CHAR) AS created_at, CAST(updated_at AS CHAR) AS updated_at "
                            "FROM folders WHERE id=%s", (fid,))
                row = cur.fetchone()
            conn.commit()
        finally:
            conn.close()
        return jsonify(row)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/folders/<int:fid>', methods=['DELETE'])
@require_login
def delete_folder(fid: int, user=None):
    """仅当无子文件夹且无未进回收站的笔记时才能删除。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                folder = _folder_of(cur, fid, user['id'])
                if not folder:
                    return jsonify({'error': 'not_found'}), 404
                cur.execute("SELECT COUNT(*) AS c FROM folders WHERE user_id=%s AND parent_id=%s",
                            (user['id'], fid))
                if cur.fetchone()['c'] > 0:
                    return jsonify({'error': '文件夹下还有子文件夹，不能删除'}), 400
                # 删文件夹守卫：只算没进回收站的笔记（两模式同口径；
                # 回收站里的不挡删除，书房里看着空的文件夹要能删）
                if use_resources():
                    cur.execute("SELECT COUNT(*) AS c FROM resources WHERE user_id=%s AND deleted_at IS NULL AND trashed_at IS NULL AND folder_id=%s",
                                (user['id'], fid))
                else:
                    cur.execute("SELECT COUNT(*) AS c FROM docs WHERE user_id=%s AND trashed_at IS NULL AND folder_id=%s",
                                (user['id'], fid))
                if cur.fetchone()['c'] > 0:
                    return jsonify({'error': '文件夹里还有笔记，不能删除'}), 400
                # 回收站笔记先摘掉文件夹归属：恢复后回「未分类」，
                # 不许 folder_id 指向已删文件夹（网页书架上会消失）
                cur.execute("UPDATE docs SET folder_id=NULL WHERE user_id=%s AND folder_id=%s AND trashed_at IS NOT NULL",
                            (user['id'], fid))
                cur.execute("UPDATE resources SET folder_id=NULL WHERE user_id=%s AND folder_id=%s AND trashed_at IS NOT NULL",
                            (user['id'], fid))
                cur.execute("DELETE FROM folders WHERE id=%s", (fid,))
            conn.commit()
        finally:
            conn.close()
        return jsonify({'success': True})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/docs/<int:doc_id>/move', methods=['POST'])
@require_login
def move_doc(doc_id: int, user=None):
    """把笔记移入文件夹。body: {folder_id}，为 null 表示移回根目录（不属于任何文件夹）。"""
    try:
        data = request.get_json(silent=True) or {}
        if 'folder_id' not in data:
            return jsonify({'error': '缺少 folder_id'}), 400
        folder_id = data.get('folder_id')
        if folder_id is not None:
            try:
                folder_id = int(folder_id)
            except (TypeError, ValueError):
                return jsonify({'error': 'folder_id 非法'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 移文件夹归属校验（resources 切读：纯元数据）
                if use_resources():
                    cur.execute("SELECT id, user_id FROM resources WHERE id=%s AND deleted_at IS NULL", (doc_id,))
                else:
                    cur.execute("SELECT id, user_id FROM docs WHERE id=%s", (doc_id,))
                doc = cur.fetchone()
                if not doc:
                    return jsonify({'error': 'not_found'}), 404
                # 归属校验（与 update_doc 一致）：无主系统笔记仅 admin；有主仅本人
                if doc['user_id'] is None:
                    if user['role'] != 'admin':
                        return jsonify({'error': 'forbidden'}), 403
                elif doc['user_id'] != user['id']:
                    return jsonify({'error': 'forbidden'}), 403
                if folder_id is not None and not _folder_of(cur, folder_id, user['id']):
                    return jsonify({'error': '目标文件夹不存在'}), 400
                if use_resources_write():
                    cur.execute("UPDATE resources SET folder_id=%s, updated_at=NOW() WHERE id=%s AND deleted_at IS NULL", (folder_id, doc_id))
                else:
                    cur.execute("UPDATE docs SET folder_id=%s WHERE id=%s", (folder_id, doc_id))
                    sync_doc(cur, doc_id)  # resources 双写（失败不阻断主写）
            conn.commit()
        finally:
            conn.close()
        return jsonify({'success': True, 'id': doc_id, 'folder_id': folder_id})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500
