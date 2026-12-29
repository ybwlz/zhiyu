# -*- coding: utf-8 -*-
"""标签：用户自定义标签，一篇笔记可贴多个；与 type（分类/文件夹）逻辑无关，
是叠加的维度。全部要求登录，只能操作自己的标签和笔记（别人的返回 404）。"""
from flask import Blueprint, request, jsonify

from db import get_conn
from utils import text_field
from resource_read import use_resources
from auth import require_login

bp = Blueprint('tags', __name__)

MAX_TAG_LEN = 20
MAX_TAGS_PER_NOTE = 10


def _get_or_create_tag(cur, user_id, name):
    """按名字取标签，不存在则新建；返回 id。"""
    cur.execute("SELECT id FROM tags WHERE user_id=%s AND name=%s", (user_id, name))
    row = cur.fetchone()
    if row:
        return row['id']
    cur.execute("INSERT INTO tags (user_id, name) VALUES (%s, %s)", (user_id, name))
    return cur.lastrowid


def _note_tags(cur, doc_id):
    """某篇笔记的标签列表（按名字正序）。"""
    cur.execute("SELECT t.id, t.name FROM note_tags nt JOIN tags t ON t.id=nt.tag_id "
                "WHERE nt.note_id=%s ORDER BY t.name ASC", (doc_id,))
    return [{'id': r['id'], 'name': r['name']} for r in cur.fetchall()]


def _own_doc(cur, doc_id, user_id):
    """取属于该用户的笔记行；不存在或非本人返回 None（统一 404，不泄露）。
    （resources 切读：纯元数据）"""
    if use_resources():
        cur.execute("SELECT id FROM resources WHERE id=%s AND user_id=%s AND deleted_at IS NULL", (doc_id, user_id))
    else:
        cur.execute("SELECT id FROM docs WHERE id=%s AND user_id=%s", (doc_id, user_id))
    return cur.fetchone()


def _normalize_names(raw):
    """标签名列表归一化：去首尾空白、去重（保序）、跳过空串与超 20 字的、最多 10 个。"""
    seen = []
    if not isinstance(raw, list):
        return None
    for item in raw:
        name = (item or '').strip() if isinstance(item, str) else ''
        if not name or len(name) > MAX_TAG_LEN or name in seen:
            continue
        seen.append(name)
        if len(seen) >= MAX_TAGS_PER_NOTE:
            break
    return seen


@bp.route('/api/tags', methods=['GET'])
@require_login
def list_tags(user=None):
    """当前用户的全部标签，附每标签贴了几篇自己的笔记；按 count 倒序、name 正序。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                # 标签计数（resources 切读：归属在 resources）
                if use_resources():
                    cur.execute(
                        "SELECT t.id, t.name, COUNT(r.id) AS `count` FROM tags t "
                        "LEFT JOIN note_tags nt ON nt.tag_id=t.id "
                        "LEFT JOIN resources r ON r.id=nt.note_id AND r.user_id=%s AND r.deleted_at IS NULL "
                        "WHERE t.user_id=%s GROUP BY t.id, t.name "
                        "ORDER BY `count` DESC, t.name ASC",
                        (user['id'], user['id']))
                else:
                    cur.execute(
                        "SELECT t.id, t.name, COUNT(d.id) AS `count` FROM tags t "
                        "LEFT JOIN note_tags nt ON nt.tag_id=t.id "
                        "LEFT JOIN docs d ON d.id=nt.note_id AND d.user_id=%s "
                        "WHERE t.user_id=%s GROUP BY t.id, t.name "
                        "ORDER BY `count` DESC, t.name ASC",
                        (user['id'], user['id']))
                rows = [{'id': r['id'], 'name': r['name'], 'count': int(r['count'])}
                        for r in cur.fetchall()]
        finally:
            conn.close()
        return jsonify({'tags': rows})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/tags', methods=['POST'])
@require_login
def create_tag(user=None):
    """新建标签。body: {name}；同名已存在时幂等返回已有的（200，不报错）。"""
    try:
        data = request.get_json(silent=True) or {}
        name = text_field(data, 'name').strip()
        if not name:
            return jsonify({'error': '标签名不能为空'}), 400
        if len(name) > MAX_TAG_LEN:
            return jsonify({'error': '标签名不能超过 20 字'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                tag_id = _get_or_create_tag(cur, user['id'], name)
            conn.commit()
        finally:
            conn.close()
        return jsonify({'tag': {'id': tag_id, 'name': name}})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/tags/<int:tag_id>', methods=['DELETE'])
@require_login
def delete_tag(tag_id: int, user=None):
    """删标签（级联删掉 note_tags 里对应行）；不是自己的标签 404。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id FROM tags WHERE id=%s AND user_id=%s",
                            (tag_id, user['id']))
                if not cur.fetchone():
                    return jsonify({'error': 'not_found'}), 404
                cur.execute("DELETE FROM note_tags WHERE tag_id=%s", (tag_id,))
                cur.execute("DELETE FROM tags WHERE id=%s", (tag_id,))
            conn.commit()
        finally:
            conn.close()
        return jsonify({'ok': True})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/tags/<int:tag_id>/rename', methods=['POST'])
@require_login
def rename_tag(tag_id: int, user=None):
    """标签原子改名/合并（2026-12-26）。body: {name}。

    旧路是客户端逐篇搬（建新名→逐篇换→删旧名）：回收站里的笔记
    不进笔记列表、删旧标签时连带被摘，恢复后标签没了；中途失败
    还会一半新一半旧。这里事务内一次完成：新名不存在就直接改
    tags.name（贴着的笔记含回收站的一篇不动）；新名是自己已有的
    另一个标签就是合并——贴旧标签的本人笔记整组转到目标标签、
    两边都贴着的只留一个、旧标签删掉。别人的同名标签不受影响；
    不是自己的标签 404，未登录 401，非法名 400 说人话。
    回执 {tag, merged, moved_count, old_name}，moved_count 是贴着
    旧标签的本人笔记数。"""
    data = request.get_json(silent=True) or {}
    raw = data.get('name')
    name = raw.strip() if isinstance(raw, str) else ''
    if not name:
        return jsonify({'error': '标签名不能为空：不要这个标签了，可以直接删掉'}), 400
    if len(name) > MAX_TAG_LEN:
        return jsonify({'error': '标签名不能超过 20 字，短一点再试'}), 400
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, name FROM tags WHERE id=%s AND user_id=%s",
                            (tag_id, user['id']))
                old = cur.fetchone()
                if not old:
                    return jsonify({'error': 'not_found'}), 404
                if name == old['name']:
                    return jsonify({'error': '和现在的名字一样，没改：换个新名字，或者改成已有标签的名字就是合并'}), 400
                cur.execute("SELECT id FROM tags WHERE user_id=%s AND name=%s",
                            (user['id'], name))
                target = cur.fetchone()
                # 只数/只动本人笔记（含回收站）；孤儿关联不算
                cur.execute(
                    "SELECT COUNT(DISTINCT nt.note_id) AS c FROM note_tags nt "
                    "JOIN docs d ON d.id=nt.note_id AND d.user_id=%s "
                    "WHERE nt.tag_id=%s", (user['id'], tag_id))
                moved = int(cur.fetchone()['c'])
                if target:
                    cur.execute(
                        "INSERT IGNORE INTO note_tags (note_id, tag_id) "
                        "SELECT nt.note_id, %s FROM note_tags nt "
                        "JOIN docs d ON d.id=nt.note_id AND d.user_id=%s "
                        "WHERE nt.tag_id=%s",
                        (target['id'], user['id'], tag_id))
                    cur.execute("DELETE FROM note_tags WHERE tag_id=%s", (tag_id,))
                    cur.execute("DELETE FROM tags WHERE id=%s AND user_id=%s",
                                (tag_id, user['id']))
                    result = {'tag': {'id': target['id'], 'name': name},
                              'merged': True, 'moved_count': moved,
                              'old_name': old['name']}
                else:
                    cur.execute("UPDATE tags SET name=%s WHERE id=%s AND user_id=%s",
                                (name, tag_id, user['id']))
                    result = {'tag': {'id': tag_id, 'name': name},
                              'merged': False, 'moved_count': moved,
                              'old_name': old['name']}
            conn.commit()
        finally:
            conn.close()
        return jsonify(result)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/notes/<int:doc_id>/tags', methods=['GET'])
@require_login
def get_note_tags(doc_id: int, user=None):
    """某篇笔记的标签；不是自己的笔记 404。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if not _own_doc(cur, doc_id, user['id']):
                    return jsonify({'error': 'not_found'}), 404
                tags = _note_tags(cur, doc_id)
        finally:
            conn.close()
        return jsonify({'tags': tags})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/notes/<int:doc_id>/tags', methods=['POST'])
@require_login
def set_note_tags(doc_id: int, user=None):
    """替换一篇笔记的全部标签。body: {tags: [名字...]}；
    不存在的标签名自动建；去重、去空白、单个超 20 字跳过、最多 10 个。
    传空数组 = 摘掉全部标签；不是自己的笔记 404。"""
    try:
        data = request.get_json(silent=True) or {}
        names = _normalize_names(data.get('tags'))
        if names is None:
            return jsonify({'error': 'tags 须为数组'}), 400
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if not _own_doc(cur, doc_id, user['id']):
                    return jsonify({'error': 'not_found'}), 404
                cur.execute("DELETE FROM note_tags WHERE note_id=%s", (doc_id,))
                for name in names:
                    tag_id = _get_or_create_tag(cur, user['id'], name)
                    cur.execute("INSERT IGNORE INTO note_tags (note_id, tag_id) VALUES (%s, %s)",
                                (doc_id, tag_id))
                tags = _note_tags(cur, doc_id)
            conn.commit()
        finally:
            conn.close()
        return jsonify({'tags': tags})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500
