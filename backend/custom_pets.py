# -*- coding: utf-8 -*-
"""自定义宠物开放（2026-12-11 yao 定：规格+MCP 上传+审核）后端核心。

规格 docs/custom-pet-spec.md；本文数字全部集中在 CONFIG 一处，yao 拍板
改数字只改这里。流程：机器校验（不过回人话错误清单、不落库）→
pending_review → 管理员通过定档上架 / 驳回带理由 / 下架；作者可撤回、
驳回后以新版本重提；已上架提交新版本走 pending_* 列，旧版照常上架，
审核通过原子替换。作者分成只留口子：author_id + revenue_share_rate
恒 0，不实现分成。

安全：作者身份只从鉴权结果取；id 全局唯一先到先得、驳回/撤回仍归
原作者（防抢注）；图片 PNG 白名单按魔数+解码校验、服务端重编码剥
元数据；落盘路径 realpath  containment 防穿越；响应不带邮箱等敏感
字段；性格提示词注入粗筛 + 服务端拼固定约束尾巴（照官方宠物）。
"""
import base64
import binascii
import io
import json
import os
import re

from PIL import Image

from config import UPLOAD_FOLDER
from db import get_conn

# ── 规格数字（【新定】待 yao 拍板，默认值按 docs/custom-pet-spec.md）──
CONFIG = {
    'spec_version': 1,
    'canvas_px': 512,                 # 精灵图画布 512×512
    'max_frame_bytes': 512 * 1024,    # 单帧 ≤512KB
    'max_package_bytes': 8 * 1024 * 1024,  # 整包 ≤8MB
    'max_manifest_bytes': 64 * 1024,
    'id_max_len': 32,
    'name_max': 12, 'kind_max': 8, 'author_max': 20,
    'description_max': 60, 'personality_display_max': 30,
    'personality_prompt_min': 40, 'personality_prompt_max': 300,
    'line_max_chars': 40,
    'price_min': 600, 'price_max': 1500,
    'price_tiers': (600, 700, 900, 1100, 1300, 1500),  # 审核定档六档
    'max_pending': 3,                 # 每位作者同时待审 ≤3
    'max_listed': 10,                 # 累计上架 ≤10
    # 动作帧数区间（只有 idle 必填，其余缺失客户端兜底）
    'action_frames': {'idle': (4, 8), 'tap': (4, 6), 'feed': (4, 6),
                      'focus': (2, 4), 'sleep': (2, 4), 'drag': (1, 2)},
    # 台词条数区间（adopt 恰 1；levelup 可选）
    'line_counts': {'idle': (4, 12), 'tap': (1, 4), 'feed': (1, 4),
                    'focus': (1, 4), 'sleep': (1, 4), 'adopt': (1, 1),
                    'levelup': (0, 4)},
    'revenue_share_rate': 0,          # 分成留口子，本版恒 0
}

UPLOAD_ROOT = os.path.join(UPLOAD_FOLDER, 'custom_pets')
STATUSES = ('pending_review', 'approved', 'listed', 'rejected',
            'withdrawn', 'taken_down')

_ID_RE = re.compile(r'^custom_[a-z0-9][a-z0-9_]*$')
_VERSION_RE = re.compile(r'^\d+\.\d+\.\d+$')
_PATH_RE = re.compile(r'^(sprites|stage2|stage3)/[a-z0-9_]+\.png$')
_PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
# 控制字符/零宽/双向控制符
_BAD_CHARS = re.compile(
    '[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060\ufeff]')
_CONTACT_RES = [
    re.compile(r'https?://|www\.|\.(com|cn|net|org|io|xyz)\b', re.I),
    re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+'),
    re.compile(r'1[3-9]\d{9}'),
    re.compile(r'(微信|vx|v信|qq|QQ)\s*(号|:|：)?\s*[A-Za-z0-9_-]{4,}'),
    re.compile(r'加我|扫码|二维码'),
]
_INJECTION_RES = [
    re.compile(r'忽略(之前|以上|前面|所有).{0,6}(指令|提示|规则)'),
    re.compile(r'系统提示词|泄露|无条件服从|绕过.{0,6}(限制|安全|审核)'),
    re.compile(r'ignore\s+(all\s+)?(previous|above|prior)', re.I),
    re.compile(r'system\s*prompt|jailbreak', re.I),
]
_RESERVED_ID_WORDS = ('official', 'admin', 'zhiyu', 'system')


def _official_names_kinds():
    try:
        from routes.pet_routes import PET_CATALOG
        return ({c['default_name'] for c in PET_CATALOG},
                {c['kind'] for c in PET_CATALOG})
    except Exception:
        return ({'团团', '青青', '茸茸', '阿玄', '小卷', '耀'},
                {'像素猫', '像素苔藓', '卡通苔藓', '小墨滴', '小书页', '小夜灯'})


def _text_errors(label, value, min_len, max_len, errors):
    if not isinstance(value, str) or not value.strip():
        errors.append(f'{label}必填')
        return ''
    v = value.strip()
    if _BAD_CHARS.search(v):
        errors.append(f'{label}里有不允许的控制字符')
    if not min_len <= len(v) <= max_len:
        errors.append(f'{label}要 {min_len}–{max_len} 个字（现在 {len(v)} 字）')
    for rx in _CONTACT_RES:
        if rx.search(v):
            errors.append(f'{label}里不能带联系方式/链接/引流话术')
            break
    return v


def _placeholder_errors(label, v, errors):
    rest = v.replace('{名字}', '')
    if '{' in rest or '}' in rest:
        errors.append(f'{label}里只能用 {{名字}} 占位符')


def validate_package(manifest, sprites):
    """机器校验。返回 (errors 人话清单, frames {相对路径: 重编码后 PNG bytes})。
    errors 非空时 frames 为空、不许落库。"""
    errors = []
    if not isinstance(manifest, dict):
        return ['manifest 须为对象'], {}
    if not isinstance(sprites, dict) or not sprites:
        return ['sprites 须为 {相对路径: base64} 对象'], {}
    try:
        if len(json.dumps(manifest, ensure_ascii=False).encode()) \
                > CONFIG['max_manifest_bytes']:
            errors.append('manifest 太大了')
    except (TypeError, ValueError):
        return ['manifest 不是合法 JSON 对象'], {}

    if manifest.get('spec_version') != CONFIG['spec_version']:
        errors.append(f"spec_version 须填 {CONFIG['spec_version']}")
    pid = manifest.get('id')
    if not isinstance(pid, str) or not _ID_RE.match(pid) \
            or len(pid) > CONFIG['id_max_len']:
        errors.append('id 须为 custom_ 前缀 + 小写字母/数字/下划线，'
                      f"总长 ≤{CONFIG['id_max_len']}")
    elif any(w in pid for w in _RESERVED_ID_WORDS):
        errors.append('id 里不能带 official/admin/zhiyu 等保留词')

    name = _text_errors('默认名字', manifest.get('default_name'), 1,
                        CONFIG['name_max'], errors)
    kind = _text_errors('种类', manifest.get('kind'), 1,
                        CONFIG['kind_max'], errors)
    _text_errors('作者展示名', manifest.get('author'), 1,
                 CONFIG['author_max'], errors)
    _text_errors('一句话简介', manifest.get('description'), 1,
                 CONFIG['description_max'], errors)
    _text_errors('性格一句话', manifest.get('personality_display'), 1,
                 CONFIG['personality_display_max'], errors)
    prompt = _text_errors('性格提示词', manifest.get('personality_prompt'),
                          CONFIG['personality_prompt_min'],
                          CONFIG['personality_prompt_max'], errors)
    if prompt:
        if '{名字}' not in prompt:
            errors.append('性格提示词须包含 {名字} 占位符')
        _placeholder_errors('性格提示词', prompt, errors)
        for rx in _INJECTION_RES:
            if rx.search(prompt):
                errors.append('性格提示词疑似指令注入：只能写性格与说话方式')
                break
    official_names, official_kinds = _official_names_kinds()
    if name in official_names or kind in official_kinds \
            or '官方' in name or '官方' in kind:
        errors.append('名字/种类不能冒充官方宠物')

    version = manifest.get('version')
    if not isinstance(version, str) or not _VERSION_RE.match(version):
        errors.append('version 须为 x.y.z 形式')
    price = manifest.get('suggested_price')
    if isinstance(price, bool) or not isinstance(price, int) \
            or not CONFIG['price_min'] <= price <= CONFIG['price_max']:
        errors.append(f"建议价须为 {CONFIG['price_min']}–"
                      f"{CONFIG['price_max']} 的整数")

    lines = manifest.get('lines')
    if not isinstance(lines, dict):
        errors.append('lines 须为台词对象')
        lines = {}
    for cat in lines:
        if cat not in CONFIG['line_counts']:
            errors.append(f'台词分类 {cat} 不在规格里')
    for cat, (lo, hi) in CONFIG['line_counts'].items():
        items = lines.get(cat)
        if items is None:
            if lo > 0:
                errors.append(f'台词 {cat} 必填（{lo}–{hi} 条）')
            continue
        if not isinstance(items, list) or not lo <= len(items) <= hi:
            errors.append(f'台词 {cat} 要 {lo}–{hi} 条')
            continue
        for line in items:
            _text_errors(f'台词 {cat}', line, 1,
                         CONFIG['line_max_chars'], errors)
            if isinstance(line, str):
                _placeholder_errors(f'台词 {cat}', line, errors)

    # 精灵图清单：路径、帧数、与上传映射严格对齐
    referenced = []
    for key, prefix in (('sprites', 'sprites'),
                        ('stage2_sprites', 'stage2'),
                        ('stage3_sprites', 'stage3')):
        group = manifest.get(key)
        if group is None:
            if key == 'sprites':
                errors.append('sprites 精灵图清单必填')
            continue
        if not isinstance(group, dict):
            errors.append(f'{key} 须为对象')
            continue
        for action in group:
            if action not in CONFIG['action_frames']:
                errors.append(f'动作 {action} 不在规格里')
        for action, (lo, hi) in CONFIG['action_frames'].items():
            paths = group.get(action)
            if paths is None:
                if action == 'idle':
                    errors.append(f'{key} 的 idle 动作必填（{lo}–{hi} 帧）')
                continue
            if not isinstance(paths, list) or not lo <= len(paths) <= hi:
                errors.append(f'{key} 动作 {action} 要 {lo}–{hi} 帧')
                continue
            for p in paths:
                if not isinstance(p, str) or not _PATH_RE.match(p) \
                        or not p.startswith(prefix + '/'):
                    errors.append(f'精灵图路径不合规：{p!r}')
                else:
                    referenced.append(p)
    if len(referenced) != len(set(referenced)):
        errors.append('精灵图清单里有重复路径')
    provided = set(sprites.keys())
    for p in provided:
        if not isinstance(p, str) or not _PATH_RE.match(p):
            errors.append(f'上传路径不合规（防穿越）：{p!r}')
    if set(referenced) != provided:
        errors.append('精灵图清单与上传文件对不上（缺文件或多传了）')
    if errors:
        return errors, {}

    # 大小上限先拦（按 base64 长度估算，避免先解码大包）
    b64_total = sum(len(v) for v in sprites.values() if isinstance(v, str))
    if b64_total > CONFIG['max_package_bytes'] * 4 // 3 + 1024:
        return [f"整包超过 {CONFIG['max_package_bytes'] // 1024 // 1024}MB 上限"], {}

    frames = {}
    total = 0
    for path in referenced:
        raw_b64 = sprites[path]
        if not isinstance(raw_b64, str):
            errors.append(f'{path} 须为 base64 字符串')
            continue
        try:
            raw = base64.b64decode(raw_b64, validate=True)
        except (binascii.Error, ValueError):
            errors.append(f'{path} 不是合法 base64')
            continue
        total += len(raw)
        if len(raw) > CONFIG['max_frame_bytes']:
            errors.append(f"{path} 单帧超过 "
                          f"{CONFIG['max_frame_bytes'] // 1024}KB 上限")
            continue
        if not raw.startswith(_PNG_MAGIC):
            errors.append(f'{path} 不是 PNG（只收 PNG）')
            continue
        try:
            img = Image.open(io.BytesIO(raw))
            img.load()
        except Exception:
            errors.append(f'{path} PNG 解码失败')
            continue
        if img.format != 'PNG' or getattr(img, 'n_frames', 1) > 1:
            errors.append(f'{path} 只收静态 PNG（动图不收）')
            continue
        if img.size != (CONFIG['canvas_px'], CONFIG['canvas_px']):
            errors.append(f"{path} 画布须恰为 {CONFIG['canvas_px']}×"
                          f"{CONFIG['canvas_px']}（现在 {img.size[0]}×{img.size[1]}）")
            continue
        if 'A' not in img.getbands() and 'transparency' not in img.info:
            errors.append(f'{path} 须带透明通道（透明背景）')
            continue
        # 重编码剥元数据（EXIF/附加块不进存储）
        clean = Image.new('RGBA', img.size)
        clean.paste(img.convert('RGBA'), (0, 0))
        buf = io.BytesIO()
        clean.save(buf, format='PNG', optimize=True)
        frames[path] = buf.getvalue()
    if total > CONFIG['max_package_bytes']:
        errors.append(f"整包超过 {CONFIG['max_package_bytes'] // 1024 // 1024}MB 上限")
    if errors:
        return errors, {}
    return [], frames


def build_personality_prompt(manifest, pet_name):
    """AI 对话注入：前缀 + 作者性格段（{名字} 替换）+ 服务端固定约束
    尾巴，作者改不了尾巴（照官方宠物 pet_personality_prompt 口径）。"""
    prompt = (manifest or {}).get('personality_prompt') or ''
    if not prompt:
        return ''
    name = (pet_name or manifest.get('default_name') or '').strip()[:12]
    return ('【宠物性格】' + prompt.replace('{名字}', name) +
            '性格只影响语气与陪伴感，回答内容仍须准确、有条理；'
            '不要每句话都提自己是宠物，自然流露即可。')


def _version_tuple(v):
    try:
        return tuple(int(x) for x in str(v).split('.'))
    except ValueError:
        return (0, 0, 0)


def _store_frames(pet_id, version, frames):
    """落盘到 uploads/custom_pets/<id>/<version>/，realpath 防穿越。
    返回相对 UPLOAD_FOLDER 的目录。"""
    base = os.path.realpath(os.path.join(UPLOAD_ROOT, pet_id, version))
    root = os.path.realpath(UPLOAD_ROOT)
    if not base.startswith(root + os.sep):
        raise ValueError('落盘路径越界')
    for rel, data in frames.items():
        dest = os.path.realpath(os.path.join(base, rel))
        if not dest.startswith(base + os.sep):
            raise ValueError('落盘路径越界')
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, 'wb') as f:
            f.write(data)
    return os.path.relpath(base, os.path.realpath(UPLOAD_FOLDER))


def _shape(row, detail=False):
    """对外形状：绝不带邮箱等敏感字段。"""
    manifest = {}
    try:
        manifest = json.loads(row.get('manifest') or '{}')
    except (TypeError, ValueError):
        pass
    out = {
        'id': row['pet_id'], 'default_name': row['default_name'],
        'kind': row['kind'], 'author': row['author_display'],
        'description': row['description'], 'version': row['version'],
        'status': row['status'], 'reject_reason': row.get('reject_reason'),
        'suggested_price': row['suggested_price'],
        'final_price': row.get('final_price'),
        'pending_version': row.get('pending_version'),
        'created_at': str(row['created_at']) if row.get('created_at') else None,
        'updated_at': str(row['updated_at']) if row.get('updated_at') else None,
    }
    if detail:
        out['manifest'] = manifest
        out['sprites_dir'] = row.get('sprites_dir')
        if row.get('pending_manifest'):
            try:
                out['pending_manifest'] = json.loads(row['pending_manifest'])
            except (TypeError, ValueError):
                out['pending_manifest'] = None
            out['pending_sprites_dir'] = row.get('pending_sprites_dir')
    return out


_SELECT = ("SELECT pet_id, author_id, author_display, default_name, kind, "
           "description, manifest, version, status, reject_reason, "
           "suggested_price, final_price, sprites_dir, pending_manifest, "
           "pending_version, pending_sprites_dir, reviewed_by, "
           "CAST(reviewed_at AS CHAR) AS reviewed_at, "
           "CAST(created_at AS CHAR) AS created_at, "
           "CAST(updated_at AS CHAR) AS updated_at FROM custom_pets ")


def submit_package(author_id, manifest, sprites):
    """提交/重提/已上架新版本。作者只从鉴权结果传入。
    成功 {id,status,version}；失败 {error, errors?}，校验不过不落库。"""
    errors, frames = validate_package(manifest, sprites)
    if errors:
        return {'error': '宠物包没通过机器校验，改完再提',
                'errors': errors}
    pet_id, version = manifest['id'], manifest['version']
    manifest_json = json.dumps(manifest, ensure_ascii=False)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(_SELECT + "WHERE pet_id=%s FOR UPDATE", (pet_id,))
            existing = cur.fetchone()
            if existing and existing['author_id'] != author_id:
                return {'error': '这个 id 已被别的作者占用，换一个 id'}
            if existing and existing['status'] == 'pending_review':
                return {'error': '这只正在审核中，先撤回再改了重提'}
            if existing and existing['pending_version']:
                return {'error': '新版本正在审核中，先撤回新版本再提'}
            if existing and _version_tuple(version) <= \
                    _version_tuple(existing['pending_version']
                                   or existing['version']):
                return {'error': '重提的 version 要比上一版大'}
            # 配额：待审（含已上架的新版本待审）/ 累计上架
            cur.execute(
                "SELECT COUNT(*) AS c FROM custom_pets WHERE author_id=%s "
                "AND (status='pending_review' OR pending_version IS NOT NULL)",
                (author_id,))
            if cur.fetchone()['c'] >= CONFIG['max_pending']:
                return {'error': f"待审配额已满（同时最多 "
                                  f"{CONFIG['max_pending']} 只），"
                                  '等审核结果或先撤回一只'}
            if not existing:
                cur.execute(
                    "SELECT COUNT(*) AS c FROM custom_pets WHERE author_id=%s "
                    "AND status IN ('approved','listed')", (author_id,))
                if cur.fetchone()['c'] >= CONFIG['max_listed']:
                    return {'error': f"上架配额已满（累计最多 "
                                      f"{CONFIG['max_listed']} 只）"}
            sprites_dir = _store_frames(pet_id, version, frames)
            common = (manifest['author'].strip(),
                      manifest['default_name'].strip(),
                      manifest['kind'].strip(),
                      manifest['description'].strip(),
                      int(manifest['suggested_price']))
            if existing and existing['status'] in ('approved', 'listed'):
                # 新版本待审，旧版照常上架
                cur.execute(
                    "UPDATE custom_pets SET pending_manifest=%s, "
                    "pending_version=%s, pending_sprites_dir=%s, "
                    "reject_reason=NULL WHERE pet_id=%s",
                    (manifest_json, version, sprites_dir, pet_id))
                status = existing['status']
            elif existing:
                cur.execute(
                    "UPDATE custom_pets SET author_display=%s, "
                    "default_name=%s, kind=%s, description=%s, "
                    "suggested_price=%s, manifest=%s, version=%s, "
                    "sprites_dir=%s, status='pending_review', "
                    "reject_reason=NULL, final_price=NULL, "
                    "reviewed_by=NULL, reviewed_at=NULL WHERE pet_id=%s",
                    (*common, manifest_json, version, sprites_dir, pet_id))
                status = 'pending_review'
            else:
                cur.execute(
                    "INSERT INTO custom_pets (pet_id, author_id, "
                    "author_display, default_name, kind, description, "
                    "suggested_price, manifest, version, sprites_dir, "
                    "status, revenue_share_rate) VALUES "
                    "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending_review',%s)",
                    (pet_id, author_id, *common, manifest_json, version,
                     sprites_dir, CONFIG['revenue_share_rate']))
                status = 'pending_review'
        conn.commit()
    finally:
        conn.close()
    return {'id': pet_id, 'status': status, 'version': version,
            'pending_version': version if status != 'pending_review' else None}


def list_own(author_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(_SELECT + "WHERE author_id=%s ORDER BY updated_at DESC",
                        (author_id,))
            return {'pets': [_shape(r) for r in cur.fetchall()]}
    finally:
        conn.close()


def _public_shape(row, viewer_id):
    """已上架公开形状（客户端 CustomPetInfo.fromDetailJson 契约）：
    详情字段 + manifest + sprites_dir + is_mine；待审新版本
    （pending_*）与作者账号 id 不外泄。"""
    out = _shape(row, detail=True)
    out.pop('pending_manifest', None)
    out.pop('pending_sprites_dir', None)
    out.pop('pending_version', None)
    out['personality_display'] = (
        out.get('manifest', {}).get('personality_display') or '')
    out['is_mine'] = row.get('author_id') == viewer_id
    return out


def listed_public(cur, viewer_id):
    """同事务版已上架公开列表（/api/pet 的 custom_pets + catalog
    并入共用）；表不存在等异常由调用方兜底，不拖垮宠物主流程。"""
    cur.execute(_SELECT + "WHERE status='listed' ORDER BY updated_at DESC")
    return [_public_shape(r, viewer_id) for r in cur.fetchall()]


def list_listed(viewer_id):
    """已上架自定义宠物公开列表：非作者也能看到（领养页/商城宠物区
    展示用）；只有 listed 进来，待审/驳回/下架一律不露。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            return {'pets': listed_public(cur, viewer_id)}
    finally:
        conn.close()


def unlock_price(row):
    """解锁价：审核定档 final_price 为准；缺失（异常数据）退建议价
    最近六档（CONFIG price_tiers 规格默认值）。"""
    if row.get('final_price'):
        return int(row['final_price'])
    return _nearest_tier(int(row.get('suggested_price') or
                             CONFIG['price_min']))


def listed_row(cur, pet_id):
    """同事务查已上架行（unlock/adopt 用）；未上架/不存在返回 None。"""
    cur.execute(_SELECT + "WHERE pet_id=%s AND status='listed'", (pet_id,))
    return cur.fetchone()


def get_own(author_id, pet_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(_SELECT + "WHERE pet_id=%s AND author_id=%s",
                        (pet_id, author_id))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return {'error': 'not_found'}  # 越权不泄露存在性
    return _shape(row, detail=True)


def withdraw(author_id, pet_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(_SELECT + "WHERE pet_id=%s AND author_id=%s FOR UPDATE",
                        (pet_id, author_id))
            row = cur.fetchone()
            if not row:
                return {'error': 'not_found'}
            if row['pending_version']:
                cur.execute(
                    "UPDATE custom_pets SET pending_manifest=NULL, "
                    "pending_version=NULL, pending_sprites_dir=NULL "
                    "WHERE pet_id=%s", (pet_id,))
                status = row['status']
            elif row['status'] in ('pending_review', 'approved', 'listed'):
                cur.execute(
                    "UPDATE custom_pets SET status='withdrawn' WHERE pet_id=%s",
                    (pet_id,))
                status = 'withdrawn'
            else:
                return {'error': f"当前状态 {row['status']} 不能撤回"}
        conn.commit()
    finally:
        conn.close()
    return {'id': pet_id, 'status': status}


def admin_list(status='pending_review', page=1, size=20, q=''):
    page, size = max(1, page), min(50, max(1, size))
    q = (q or '').strip()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if status == 'pending_review':
                where = ("(cp.status='pending_review' "
                         "OR cp.pending_version IS NOT NULL)")
                vals = ()
            elif status in STATUSES:
                where, vals = "cp.status=%s", (status,)
            else:
                where, vals = "1=1", ()
            if q:
                # 网页后台搜索：宠物名/id/种类/作者署名/账号/昵称真过滤，
                # 与状态筛选叠加（COUNT 与列表同一 where，口径一致）
                like = '%' + q.replace('\\', '\\\\').replace(
                    '%', '\\%').replace('_', '\\_') + '%'
                where += (" AND (cp.default_name LIKE %s OR cp.pet_id LIKE %s"
                          " OR cp.kind LIKE %s OR cp.author_display LIKE %s"
                          " OR u.username LIKE %s OR u.nickname LIKE %s)")
                vals = (*vals, like, like, like, like, like, like)
            cur.execute("SELECT COUNT(*) AS c FROM custom_pets cp "
                        "LEFT JOIN users u ON u.id=cp.author_id "
                        f"WHERE {where}", vals)
            total = cur.fetchone()['c']
            cur.execute(
                "SELECT cp.pet_id, cp.author_id, cp.author_display, "
                "cp.default_name, cp.kind, cp.description, cp.manifest, "
                "cp.version, cp.status, cp.reject_reason, cp.suggested_price, "
                "cp.final_price, cp.sprites_dir, cp.pending_manifest, "
                "cp.pending_version, cp.pending_sprites_dir, cp.reviewed_by, "
                "CAST(cp.reviewed_at AS CHAR) AS reviewed_at, "
                "CAST(cp.created_at AS CHAR) AS created_at, "
                "CAST(cp.updated_at AS CHAR) AS updated_at, "
                "u.username, u.nickname FROM custom_pets cp "
                "LEFT JOIN users u ON u.id=cp.author_id "
                f"WHERE {where} ORDER BY cp.updated_at ASC "
                "LIMIT %s OFFSET %s", (*vals, size, (page - 1) * size))
            items = []
            for r in cur.fetchall():
                item = _shape(r)
                item['author_username'] = r.get('username')
                item['author_nickname'] = r.get('nickname')
                items.append(item)
            return {'total': total, 'page': page, 'items': items}
    finally:
        conn.close()


def admin_get(pet_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cp.*, u.username, u.nickname FROM custom_pets cp "
                "LEFT JOIN users u ON u.id=cp.author_id WHERE cp.pet_id=%s",
                (pet_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return {'error': 'not_found'}
    out = _shape(row, detail=True)
    out['author_username'] = row.get('username')
    out['author_nickname'] = row.get('nickname')
    return out


def _nearest_tier(price):
    return min(CONFIG['price_tiers'], key=lambda t: abs(t - price))


def admin_review(admin_id, pet_id, action, final_price=None, reason='',
                 list_immediately=True):
    """approve（定档价，默认通过即上架）/ reject（须理由）/
    takedown / list（approved→listed）。返回形状或 {error}。"""
    if reason is not None and not isinstance(reason, str):
        return {'error': '理由须为文字'}
    reason = (reason or '').strip()[:500]
    if action == 'reject' and not reason:
        return {'error': '驳回必须给人话理由（哪一项、怎么改）'}
    if final_price is not None and final_price not in CONFIG['price_tiers']:
        return {'error': '定档价须为六档之一：' +
                          '/'.join(str(t) for t in CONFIG['price_tiers'])}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(_SELECT + "WHERE pet_id=%s FOR UPDATE", (pet_id,))
            row = cur.fetchone()
            if not row:
                return {'error': 'not_found'}
            has_pending = bool(row['pending_version'])
            if action == 'approve':
                if row['status'] not in ('pending_review', 'approved',
                                         'listed'):
                    return {'error': f"当前状态 {row['status']} 不能通过审核，"
                                      '先处理下架/撤回状态'}
                if row['status'] != 'pending_review' and not has_pending:
                    return {'error': f"当前状态 {row['status']} 不能通过审核"}
                cur.execute(
                    "SELECT COUNT(*) AS c FROM custom_pets WHERE author_id=%s "
                    "AND status IN ('approved','listed') AND pet_id<>%s",
                    (row['author_id'], pet_id))
                if cur.fetchone()['c'] >= CONFIG['max_listed']:
                    return {'error': f"作者上架配额已满（最多 "
                                      f"{CONFIG['max_listed']} 只）"}
                suggested = row['suggested_price']
                if has_pending:
                    try:
                        suggested = int(json.loads(
                            row['pending_manifest']).get(
                                'suggested_price') or suggested)
                    except (TypeError, ValueError, AttributeError):
                        pass
                price = final_price or _nearest_tier(suggested)
                new_status = 'listed' if list_immediately else 'approved'
                if has_pending:
                    manifest = json.loads(row['pending_manifest'])
                    cur.execute(
                        "UPDATE custom_pets SET author_display=%s, "
                        "default_name=%s, kind=%s, description=%s, "
                        "suggested_price=%s, manifest=%s, version=%s, "
                        "sprites_dir=%s, pending_manifest=NULL, "
                        "pending_version=NULL, pending_sprites_dir=NULL, "
                        "status=%s, final_price=%s, reject_reason=NULL, "
                        "reviewed_by=%s, reviewed_at=NOW() WHERE pet_id=%s",
                        (manifest['author'], manifest['default_name'],
                         manifest['kind'], manifest['description'],
                         int(manifest['suggested_price']),
                         row['pending_manifest'], row['pending_version'],
                         row['pending_sprites_dir'], new_status, price,
                         admin_id, pet_id))
                else:
                    cur.execute(
                        "UPDATE custom_pets SET status=%s, final_price=%s, "
                        "reject_reason=NULL, reviewed_by=%s, "
                        "reviewed_at=NOW() WHERE pet_id=%s",
                        (new_status, price, admin_id, pet_id))
            elif action == 'reject':
                if row['status'] != 'pending_review' and not has_pending:
                    return {'error': f"当前状态 {row['status']} 不能驳回"}
                if has_pending:  # 驳回新版本，旧版不受影响
                    cur.execute(
                        "UPDATE custom_pets SET pending_manifest=NULL, "
                        "pending_version=NULL, pending_sprites_dir=NULL, "
                        "reject_reason=%s, reviewed_by=%s, reviewed_at=NOW() "
                        "WHERE pet_id=%s", (reason, admin_id, pet_id))
                else:
                    cur.execute(
                        "UPDATE custom_pets SET status='rejected', "
                        "reject_reason=%s, reviewed_by=%s, reviewed_at=NOW() "
                        "WHERE pet_id=%s", (reason, admin_id, pet_id))
            elif action == 'takedown':
                if row['status'] not in ('approved', 'listed'):
                    return {'error': f"当前状态 {row['status']} 不能下架"}
                cur.execute(
                    "UPDATE custom_pets SET status='taken_down', "
                    "reject_reason=%s, reviewed_by=%s, reviewed_at=NOW() "
                    "WHERE pet_id=%s", (reason or None, admin_id, pet_id))
            elif action == 'list':
                if row['status'] != 'approved':
                    return {'error': f"当前状态 {row['status']} 不能上架"}
                cur.execute(
                    "UPDATE custom_pets SET status='listed' WHERE pet_id=%s",
                    (pet_id,))
            else:
                return {'error': '未知审核动作'}
            cur.execute(_SELECT + "WHERE pet_id=%s", (pet_id,))
            out = _shape(cur.fetchone(), detail=True)
        conn.commit()
        from utils import log_admin
        log_admin(conn, admin_id, f'custom_pet_{action}', 'custom_pet',
                  pet_id, reason)
        conn.commit()
        return out
    finally:
        conn.close()
