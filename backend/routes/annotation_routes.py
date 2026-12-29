# -*- coding: utf-8 -*-
"""涂鸦批注：列表 / 保存 / 贴图 / 更新 / 删除"""
from flask import Blueprint, request, jsonify
import os
import json
import secrets

from config import UPLOAD_FOLDER
from db import get_conn
from quota import (check_quota, find_file_by_sha256, mime_for_ext,
                   quota_exceeded_response, register_file, release_file,
                   sha256_bytes)
from auth import require_login, get_current_user
from utils import check_sensitive, text_field
from shared import fetch_doc_visible
from signed_uploads import sign_url, strip_signatures

bp = Blueprint('annotations', __name__)


def _audit_status_for_text(note_text, sel_text):
    """分歧 #9 防线 3（00 §9.3）：批注写时过审，返回 audit_status。

    - 无文本可审（纯手绘/贴图行）：'approved'。
    - 敏感词命中（utils.check_sensitive，现有能力）：'blocked'。
    - 其余：'pending'——AI 二审未接线到批注写路径（同步调 AI 会拖慢
      每次防抖保存；需异步任务，当前 ai/tasks 未接批注，见汇报缺口）。
      pending 按 docs 的口径先上架+待审，公开读仍返回。
    """
    text = ((note_text or '') + '\n' + (sel_text or '')).strip()
    if not text:
        return 'approved'
    if check_sensitive(text):
        return 'blocked'
    return 'pending'


def _publicly_visible(row):
    """公开读是否返回这一行（防线 3 读时复核）。

    - blocked：不返回。
    - pending（含建列前就存在的旧行）：读时再跑一次敏感词，命中不返回、
      未命中返回（旧行写时没审过，读时补一道）。
    - approved：返回。
    """
    status = (row.get('audit_status') or 'pending').strip().lower()
    if status == 'blocked':
        return False
    if status == 'pending':
        if check_sensitive((row.get('note_text') or '') + '\n' + (row.get('sel_text') or '')):
            return False
    return True


@bp.route('/api/notes/<int:doc_id>/annotations', methods=['GET'])
def note_annotations_get(doc_id):
    """批注/手绘列表。分歧 #9 三道防线（00 §9.3）后的行为：

    - 公开笔记 + 非作者：hide_annotations 开 → 返回空数组；否则只返回
      过审行（blocked 不返回，pending 读时复核敏感词）。
    - 公开笔记 + 作者本人：全部行可见（含 blocked，带 audit_status）。
    - 私密笔记：仅本人可见（未登录 401），全部行可见。
    """
    user = get_current_user()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT user_id, visibility, hide_annotations FROM docs WHERE id=%s AND trashed_at IS NULL", (doc_id,))
            d = cur.fetchone()
            if not d:
                return jsonify({'error': 'not_found'}), 404
            is_author = bool(user) and user['id'] == d['user_id']
            if d.get('visibility') == 'public':
                # 批注公开关（2026-12-11）：作者关了 annotations_public，
                # 非作者看不到他的批注（作者本人照常）
                _ann_public = True
                if not is_author:
                    cur.execute(
                        "SELECT annotations_public FROM users WHERE id=%s",
                        (d['user_id'],))
                    _ar = cur.fetchone()
                    _ann_public = bool(_ar and _ar['annotations_public'])
                if not is_author and (d.get('hide_annotations') or not _ann_public):
                    # 防线 2：公开时隐藏批注（作者本人不受影响）
                    rows = []
                else:
                    # 公开笔记：批注/手绘 = 笔记作者的那一层，随笔记一起公开
                    cur.execute("""SELECT id, strokes, canvas_w, canvas_h, kind, para_idx, sel_text, note_text, img_path,
                                          anchor_block_id, anchor_start, anchor_end, ann_type, ann_data, audit_status,
                                          CAST(created_at AS CHAR) AS created_at
                        FROM note_annotations WHERE doc_id=%s AND user_id=%s ORDER BY created_at ASC""",
                        (doc_id, d['user_id']))
                    rows = cur.fetchall()
                    if not is_author:
                        # 防线 3：公开读只返回过审行
                        rows = [r for r in rows if _publicly_visible(r)]
            else:
                if not user:
                    return jsonify({'error': 'unauthorized'}), 401
                if not is_author:
                    # 私密笔记非作者：不确认这篇存在（此前回空数组，
                    # 能探出 id 是活的私密笔记）
                    return jsonify({'error': 'not_found'}), 404
                cur.execute("""SELECT id, strokes, canvas_w, canvas_h, kind, para_idx, sel_text, note_text, img_path,
                                      anchor_block_id, anchor_start, anchor_end, ann_type, ann_data, audit_status,
                                      CAST(created_at AS CHAR) AS created_at
                    FROM note_annotations WHERE doc_id=%s AND user_id=%s ORDER BY created_at ASC""",
                    (doc_id, user['id']))
                rows = cur.fetchall()
    finally:
        conn.close()
    for r in rows:
        try:
            r['strokes'] = json.loads(r['strokes'])
        except Exception:
            r['strokes'] = []
        # 旧记录兼容：ann_type 上线前存的批注没有 ann_type，前端批注层只认
        # ann_type 非空的行，手绘保存了重进却整批不显示。读时按 kind 推断——
        # kind='doodle' 在新模型里就是圈画/墨迹，统一按 ink 返回（没笔画的
        # 空记录返回了也画不出东西，无副作用）；段落批注（kind='note'）是
        # 网页时代的 :::annotation，不进批注层，保持原样。只改返回值，不写库。
        if not r.get('ann_type') and r.get('kind') == 'doodle':
            r['ann_type'] = 'ink'
        if r.get('img_path'):
            r['img_path'] = sign_url(r['img_path'])
        # ann_data 存的是 JSON（dict/list），读出来还原；非 JSON 字符串原样返回
        if r.get('ann_data') is not None:
            try:
                r['ann_data'] = json.loads(r['ann_data'])
            except Exception:
                pass
    return jsonify(rows)

@bp.route('/api/notes/<int:doc_id>/annotations', methods=['POST'])
@require_login
def note_annotations_save(doc_id, user=None):
    """保存一页批注（strokes 为 [{points:[[x,y]...], color, width}]，canvas_w/h 为绘制时尺寸）"""
    row, err = fetch_doc_visible(doc_id=doc_id)
    if err:
        return err
    if row.get('user_id') != user['id']:
        # 只有笔记作者能添加批注/手绘（否则会混进公开笔记的手绘层）
        return jsonify({'error': '只能在自己的笔记上添加批注/手绘'}), 403
    data = request.get_json(silent=True) or {}
    kind = (text_field(data, 'kind') or 'doodle')[:12]
    # v2.4 锚定字段（可选；不传时为 NULL，行为与原来一模一样）：
    # ann_type=highlight/underline/ink/margin-note，anchor_* 锚到内容块 + 文字范围，
    # ann_data 是扩展 JSON（dict/list 存 JSON 字符串，字符串原样存）。
    ann_type = str(data.get('ann_type') or '')[:32] or None
    anchor_block_id = str(data.get('anchor_block_id') or '')[:64] or None
    try:
        anchor_start = int(data.get('anchor_start')) if data.get('anchor_start') is not None else None
    except (TypeError, ValueError):
        anchor_start = None
    try:
        anchor_end = int(data.get('anchor_end')) if data.get('anchor_end') is not None else None
    except (TypeError, ValueError):
        anchor_end = None
    _ad = data.get('ann_data')
    ann_data = json.dumps(_ad, ensure_ascii=False) if isinstance(_ad, (dict, list)) else (str(_ad) if _ad is not None else None)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if kind in ('note', 'bookmark', 'image'):
                # 段落级批注 / 书签 / 贴图
                para_idx = data.get('para_idx')
                try:
                    para_idx = int(para_idx) if para_idx is not None else None
                except (TypeError, ValueError):
                    para_idx = None
                sel_text = str(data.get('sel_text') or '')[:500]
                note_text = str(data.get('note_text') or '')[:2000]
                img_path = strip_signatures(str(data.get('img_path') or ''))[:255] or None
                # 分歧 #9 防线 3：写时过审（敏感词命中记 blocked；保存不拦，
                # 作者侧仍可见、可改，公开读才过滤）。
                audit_status = _audit_status_for_text(note_text, sel_text)
                # 批注允许空内容创建（先插占位，文字/笔迹随后防抖保存）
                cur.execute("""INSERT INTO note_annotations (doc_id, user_id, strokes, canvas_w, canvas_h, kind, para_idx, sel_text, note_text, img_path,
                                      anchor_block_id, anchor_start, anchor_end, ann_type, ann_data, audit_status)
                    VALUES (%s, %s, '', 0, 0, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (doc_id, user['id'], kind, para_idx, sel_text, note_text, img_path,
                     anchor_block_id, anchor_start, anchor_end, ann_type, ann_data, audit_status))
                aid = cur.lastrowid
            else:
                strokes = data.get('strokes')
                if not isinstance(strokes, list):
                    return jsonify({'error': 'bad_request'}), 400
                if len(strokes) > 200 or len(json.dumps(strokes)) > 200000:
                    return jsonify({'error': '批注过大'}), 400
                try:
                    w = max(0, min(int(data.get('canvas_w') or 0), 10000))
                    h = max(0, min(int(data.get('canvas_h') or 0), 10000))
                except (TypeError, ValueError):
                    w = h = 0
                cur.execute("""INSERT INTO note_annotations (doc_id, user_id, strokes, canvas_w, canvas_h,
                                      anchor_block_id, anchor_start, anchor_end, ann_type, ann_data, audit_status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (doc_id, user['id'], json.dumps(strokes, ensure_ascii=False), w, h,
                     anchor_block_id, anchor_start, anchor_end, ann_type, ann_data,
                     # 手绘行无文本可审（笔画里的手写字无法 OCR），记 approved。
                     'approved'))
                aid = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'id': aid})

@bp.route('/api/annotations/upload-img', methods=['POST'])
@require_login
def annotation_upload_img(user=None):
    """段落批注贴图（base64 → 附件存储，返回路径）"""
    data = request.get_json(silent=True) or {}
    b64 = str(data.get('img') or '')
    if not b64 or len(b64) > 3 * 1024 * 1024:
        return jsonify({'error': '图片过大或为空'}), 400
    try:
        import base64
        header, sep, body = b64.partition(',')
        raw = base64.b64decode(body if sep else header)
    except Exception:
        return jsonify({'error': '图片格式错误'}), 400
    if len(raw) > 2 * 1024 * 1024:
        return jsonify({'error': '图片不能超过 2MB'}), 400
    # 魔数校验（防伪造扩展名的非图片内容落盘）
    magic = raw[:12]
    is_img = (magic.startswith(b'\x89PNG\r\n\x1a\n')
              or magic.startswith(b'\xff\xd8\xff')
              or magic.startswith(b'GIF87a') or magic.startswith(b'GIF89a')
              or (magic[:4] == b'RIFF' and magic[8:12] == b'WEBP'))
    if not is_img:
        return jsonify({'error': '图片格式不支持'}), 400
    att_dir = os.path.join(UPLOAD_FOLDER, 'attachments')
    try:
        os.makedirs(att_dir, exist_ok=True)
    except Exception:
        pass
    ext = '.png'
    if 'jpeg' in b64[:40] or 'jpg' in b64[:40]: ext = '.jpg'
    elif 'gif' in b64[:40]: ext = '.gif'
    elif 'webp' in b64[:40]: ext = '.webp'
    # 配额接线：内容哈希去重；新内容先查配额再落盘
    digest = sha256_bytes(raw)
    mime = mime_for_ext(ext)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            dup = find_file_by_sha256(cur, digest)
            if dup:
                register_file(cur, user['id'], digest, len(raw), mime,
                              dup['storage_path'])
                conn.commit()
                return jsonify({'success': True, 'path': dup['storage_path']})
            over = check_quota(cur, user['id'], len(raw))
            if over:
                return quota_exceeded_response(*over)
        name = f"ann_{secrets.token_hex(8)}{ext}"
        rel = f"attachments/{name}"
        with open(os.path.join(att_dir, name), 'wb') as f:
            f.write(raw)
        with conn.cursor() as cur:
            register_file(cur, user['id'], digest, len(raw), mime, rel)
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'path': rel})

@bp.route('/api/annotations/<int:aid>', methods=['PUT'])
@require_login
def note_annotations_update(aid, user=None):
    """更新批注：文字(note_text) 或 手绘(strokes+canvas_w/h)。批注框内防抖局部保存用，不碰正文"""
    data = request.get_json(silent=True) or {}
    sets, vals = [], []
    if 'note_text' in data:
        sets.append('note_text=%s'); vals.append(str(data.get('note_text') or '')[:5000])
    if 'img_path' in data:
        sets.append('img_path=%s'); vals.append(str(data.get('img_path') or '')[:255] or None)
    if 'strokes' in data:
        strokes = data.get('strokes')
        if not isinstance(strokes, list):
            return jsonify({'error': 'bad_request'}), 400
        if len(strokes) > 200 or len(json.dumps(strokes)) > 200000:
            return jsonify({'error': '批注过大'}), 400
        sets.append('strokes=%s'); vals.append(json.dumps(strokes, ensure_ascii=False))
    if 'canvas_w' in data or 'canvas_h' in data:
        try:
            w = max(0, min(int(data.get('canvas_w') or 0), 10000))
            h = max(0, min(int(data.get('canvas_h') or 0), 10000))
        except (TypeError, ValueError):
            w = h = 0
        sets.append('canvas_w=%s'); vals.append(w)
        sets.append('canvas_h=%s'); vals.append(h)
    # v2.4 锚定字段：只在传了时更新，不传不碰旧值
    if 'ann_type' in data:
        sets.append('ann_type=%s'); vals.append(str(data.get('ann_type') or '')[:32] or None)
    if 'anchor_block_id' in data:
        sets.append('anchor_block_id=%s'); vals.append(str(data.get('anchor_block_id') or '')[:64] or None)
    if 'anchor_start' in data:
        try:
            _s = int(data.get('anchor_start')) if data.get('anchor_start') is not None else None
        except (TypeError, ValueError):
            _s = None
        sets.append('anchor_start=%s'); vals.append(_s)
    if 'anchor_end' in data:
        try:
            _e = int(data.get('anchor_end')) if data.get('anchor_end') is not None else None
        except (TypeError, ValueError):
            _e = None
        sets.append('anchor_end=%s'); vals.append(_e)
    if 'ann_data' in data:
        _ad = data.get('ann_data')
        sets.append('ann_data=%s')
        vals.append(json.dumps(_ad, ensure_ascii=False) if isinstance(_ad, (dict, list)) else (str(_ad) if _ad is not None else None))
    if 'note_text' in data:
        # 分歧 #9 防线 3：改批注文字重过审（只改文字时；改笔画/画布不重审）。
        # sel_text 不走 PUT，用库里旧值一起审。
        try:
            _cr = get_conn()
            try:
                with _cr.cursor() as _cur:
                    _cur.execute("SELECT sel_text FROM note_annotations WHERE id=%s AND user_id=%s",
                                 (aid, user['id']))
                    _old_sel = ((_cur.fetchone() or {}).get('sel_text')) or ''
            finally:
                _cr.close()
        except Exception:
            _old_sel = ''
        sets.append('audit_status=%s')
        vals.append(_audit_status_for_text(str(data.get('note_text') or '')[:5000], _old_sel))
    if not sets:
        return jsonify({'error': 'nothing_to_update'}), 400
    # 配额接线：换图时记下旧 img_path，更新成功后释放旧图引用
    old_img = None
    if 'img_path' in data:
        new_img = str(data.get('img_path') or '')[:255] or None
    vals.append(aid); vals.append(user['id'])
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if 'img_path' in data:
                cur.execute("SELECT img_path FROM note_annotations WHERE id=%s AND user_id=%s",
                            (aid, user['id']))
                old_img = (cur.fetchone() or {}).get('img_path')
            cur.execute("UPDATE note_annotations SET " + ', '.join(sets) + " WHERE id=%s AND user_id=%s", vals)
            affected = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if affected == 0:
        return jsonify({'error': 'not_found'}), 404
    if 'img_path' in data and old_img and old_img != new_img:
        try:
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    release_file(cur, old_img)
                conn2.commit()
            finally:
                conn2.close()
        except Exception as e:
            print('[quota] release on annotation update failed:', e)
    return jsonify({'success': True})

@bp.route('/api/annotations/<int:aid>', methods=['DELETE'])
@require_login
def note_annotations_delete(aid, user=None):
    """删除自己的批注页"""
    conn = get_conn()
    old_img = None
    try:
        with conn.cursor() as cur:
            # 配额接线：删前记下贴图路径，删后释放引用
            cur.execute("SELECT img_path FROM note_annotations WHERE id=%s AND user_id=%s",
                        (aid, user['id']))
            old_img = (cur.fetchone() or {}).get('img_path')
            cur.execute("DELETE FROM note_annotations WHERE id=%s AND user_id=%s", (aid, user['id']))
            affected = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if affected == 0:
        return jsonify({'error': 'not_found'}), 404
    if old_img:
        try:
            conn2 = get_conn()
            try:
                with conn2.cursor() as cur:
                    release_file(cur, old_img)
                conn2.commit()
            finally:
                conn2.close()
        except Exception as e:
            print('[quota] release on annotation delete failed:', e)
    return jsonify({'success': True})
