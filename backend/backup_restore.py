# -*- coding: utf-8 -*-
"""整库备份打包 + 一键恢复（2026-12-27）。

核真旧包（manifest 裸数组）：只有 file/title/type/visibility/folder_id/
时间，无标签、无文件夹名、无合集、无封面。新导出升 manifest v2 补齐
文件夹路径/标签/合集（含顺序与简介）/封面；恢复兼容旧包，旧包缺的
在预览里明说，不假装全恢复。

恢复安全口径（覆盖性操作）：
- 先预览（新增/相同/冲突各多少、将建哪些文件夹标签合集、什么恢复不了），
  执行必须带 confirm，且冲突策略三选一：skip（默认，不动现有）/
  copy（另存恢复副本）/ overwrite（覆盖，旧版先进 doc_versions）。
- 执行前自动给当前数据留一份同格式快照 zip，可下载、可再恢复回来。
- 只恢复到当前登录账号；包里的作者/用户字段一律忽略，不冒充；
  新增笔记一律先落私密（备份里是公开也一样，恢复后自己再公开），
  覆盖不改现有可见性。
- 逐项结果明说，单篇失败不拖死整包，也不装成功。
不恢复：回收站、评论/点赞/收藏、批注/手写、阅读进度、知屿币与宠物等
账号数据——备份包里本来就没有，预览与说明里都明说。
"""
import hashlib
import io
import json
import os
import posixpath
import re
import secrets
import zipfile
from datetime import datetime

from config import UPLOAD_FOLDER
from db import get_conn
from export_bundle import ImageCollector, safe_name
from quota import check_quota, find_file_by_sha256, mime_for_ext, register_file, sha256_bytes
from resource_sync import sync_doc
from resource_write import insert_resource, use_resources_write
from utils import ensure_unique_slug, gen_public_id, make_slug

MAX_PACKAGE_SIZE = 50 * 1024 * 1024       # 备份 zip 本体 50MB
MAX_PACKAGE_ENTRIES = 5000                # 一包最多 5000 个文件
MAX_PACKAGE_TOTAL = 200 * 1024 * 1024     # 解开总大小 200MB
MAX_NOTE_BYTES = 5 * 1024 * 1024          # 单篇 Markdown 5MB
MAX_IMAGE_BYTES = 10 * 1024 * 1024        # 单张图片 10MB
IMAGE_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
SNAPSHOT_KEEP = 5
_SNAPSHOT_NAME_RE = re.compile(r'^\d{8}-\d{6}-[0-9a-f]{8}\.zip$')

UNSUPPORTED_ALWAYS = [
    '回收站里的笔记不在备份里，恢复不了',
    '评论、点赞、收藏、批注和手写不在备份里，恢复不了',
    '阅读进度、知屿币、宠物等账号数据不在备份里，恢复不了',
    '新增恢复的笔记一律先是私密，备份里原本公开的也要恢复后自己再公开',
]


class RestoreError(Exception):
    """给用户看的人话错误（400）。"""


# ── 打包（导出与恢复前快照共用同一格式）────────────────────────────
def _folder_paths(folders):
    by_id = {f['id']: f for f in folders}
    paths = {}
    for f in folders:
        parts, seen, cur = [], set(), f
        while cur and cur['id'] not in seen and len(parts) < 10:
            seen.add(cur['id'])
            parts.append(cur['name'])
            cur = by_id.get(cur.get('parent_id'))
        paths[f['id']] = list(reversed(parts))
    return paths


def build_backup_zip(user_id):
    """把某用户全部未删除笔记打成整库备份 zip，返回 (bytes, 篇数)。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, type, title, content, visibility, folder_id, cover, "
                "CAST(created_at AS CHAR) AS created_at, "
                "CAST(updated_at AS CHAR) AS updated_at "
                "FROM docs WHERE user_id=%s AND trashed_at IS NULL "
                "ORDER BY updated_at DESC, id DESC", (user_id,))
            rows = cur.fetchall()
            cur.execute("SELECT id, parent_id, name FROM folders WHERE user_id=%s",
                        (user_id,))
            folders = cur.fetchall()
            cur.execute(
                "SELECT nt.note_id, t.name FROM note_tags nt "
                "JOIN tags t ON t.id=nt.tag_id WHERE t.user_id=%s", (user_id,))
            tags_by_doc = {}
            for r in cur.fetchall():
                tags_by_doc.setdefault(r['note_id'], []).append(r['name'])
            cur.execute(
                "SELECT id, title, description, cover FROM note_series "
                "WHERE user_id=%s ORDER BY id", (user_id,))
            series_rows = cur.fetchall()
            cur.execute(
                "SELECT nsi.series_id, nsi.doc_id, nsi.sort_order "
                "FROM note_series_items nsi JOIN note_series ns ON ns.id=nsi.series_id "
                "WHERE ns.user_id=%s ORDER BY nsi.series_id, nsi.sort_order", (user_id,))
            series_by_doc = {}
            series_title = {s['id']: s['title'] for s in series_rows}
            for r in cur.fetchall():
                if r['series_id'] in series_title:
                    series_by_doc.setdefault(r['doc_id'], []).append(
                        {'title': series_title[r['series_id']],
                         'sort_order': r['sort_order']})
    finally:
        conn.close()
    paths = _folder_paths(folders)
    collector = ImageCollector()
    width = max(3, len(str(len(rows))))
    notes, files, used = [], [], set()
    for i, r in enumerate(rows, 1):
        title = r.get('title') or '未命名'
        fname = '笔记/%0*d-%s.md' % (width, i, safe_name(title))
        n = 2
        while fname in used:
            fname = '笔记/%0*d-%s（%d）.md' % (width, i, safe_name(title), n)
            n += 1
        used.add(fname)
        body = collector.rewrite(r.get('content') or '').strip() or '（正文为空）'
        files.append((fname, '# %s\n\n%s\n' % (title, body)))
        cover_file = collector.add_named(r.get('cover'), 'covers/note-%d' % i)
        notes.append({
            'file': fname, 'title': title, 'type': r.get('type') or '笔记',
            'visibility': r.get('visibility') or 'private',
            'folder_path': paths.get(r.get('folder_id'), []),
            'tags': sorted(tags_by_doc.get(r['id'], [])),
            'series': series_by_doc.get(r['id'], []),
            'cover_file': cover_file,
            'cover_url': r.get('cover') if (r.get('cover') or '').startswith(('http://', 'https://')) else None,
            'created_at': r.get('created_at'), 'updated_at': r.get('updated_at'),
        })
    series_meta = []
    for i, s in enumerate(series_rows, 1):
        series_meta.append({
            'title': s['title'], 'description': s.get('description') or '',
            'cover_file': collector.add_named(s.get('cover'), 'covers/series-%d' % i),
            'cover_url': s.get('cover') if (s.get('cover') or '').startswith(('http://', 'https://')) else None,
        })
    stamp = datetime.now().strftime('%Y-%m-%d')
    manifest = {'version': 2, 'exported_at': stamp, 'notes': notes,
                'series': series_meta}
    readme = (
        '# 知屿整库备份\n\n导出于 %s，共 %d 篇（只含你自己的笔记，含私密；'
        '回收站里的不在内）。\n\n每篇一个 Markdown 文件在「笔记/」里，图片在'
        '「images/」里，封面在「covers/」里，清单见 manifest.json'
        '（含文件夹、标签、合集）。\n'
        '恢复：在任务中心点「整库备份与恢复」，选这个 zip 先预览，确认后'
        '一键恢复；恢复前会自动给当前数据留一份快照。\n'
        '备份里没有的：回收站、评论/点赞/收藏、批注/手写、阅读进度、'
        '知屿币与宠物等账号数据，恢复时也不会有。\n' % (stamp, len(rows)))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('说明.md', readme)
        zf.writestr('manifest.json',
                    json.dumps(manifest, ensure_ascii=False, indent=2))
        for fname, text in files:
            zf.writestr(fname, text)
        collector.write_into(zf)
    return buf.getvalue(), len(rows)


# ── 解析备份包 ────────────────────────────────────────────────────
def _archive_name(raw):
    name = (raw or '').replace('\\', '/')
    try:
        fixed = name.encode('cp437').decode('gbk')
        if fixed and '�' not in fixed:
            name = fixed
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return name


def _unsafe(name):
    if not name or name.startswith('/') or re.match(r'^[a-zA-Z]:', name):
        return True
    return '..' in posixpath.normpath(name).split('/')


def _clean_str_list(v, limit, each=100):
    if not isinstance(v, list):
        return []
    out = []
    for x in v[:limit]:
        if isinstance(x, str) and x.strip():
            out.append(x.strip()[:each])
    return out


def parse_package(raw):
    """校验并解析备份 zip。坏包抛 RestoreError（人话）。"""
    raw = raw or b''
    if not raw:
        raise RestoreError('备份包是空的，换一个试试')
    if len(raw) > MAX_PACKAGE_SIZE:
        raise RestoreError('备份包不能超过 50MB')
    if not raw.startswith(b'PK\x03\x04'):
        raise RestoreError('这不是 zip 压缩包，整库恢复要选导出的备份 zip')
    try:
        zf = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise RestoreError('这个 zip 打不开，可能已损坏，换一个试试')
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_PACKAGE_ENTRIES:
        raise RestoreError('这个包文件太多（超过 %d 个），不像整库备份' % MAX_PACKAGE_ENTRIES)
    if sum(i.file_size for i in infos) > MAX_PACKAGE_TOTAL:
        raise RestoreError('备份包解开后不能超过 200MB')
    entries = {}
    for info in infos:
        name = _archive_name(info.filename)
        if _unsafe(name):
            raise RestoreError('备份包里有路径不安全的文件（%s），已拒绝整个包' % name)
        if info.flag_bits & 0x1:
            raise RestoreError('备份包里有加密文件，解不开；请用未加密的备份 zip')
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise RestoreError('备份包里有链接文件，已拒绝整个包')
        if name in entries:
            raise RestoreError('备份包里有同名文件（%s），已拒绝整个包' % name)
        entries[name] = info
    if 'manifest.json' not in entries:
        raise RestoreError('这不是知屿整库备份包（缺 manifest.json）；'
                           '普通文件请用任务中心的「导入文件」')
    try:
        manifest = json.loads(zf.read(entries['manifest.json']).decode('utf-8'))
    except Exception:
        raise RestoreError('备份包的清单（manifest.json）读不出来，可能已损坏')
    unsupported = list(UNSUPPORTED_ALWAYS)
    if isinstance(manifest, list):          # 旧版 v1 裸数组
        version, raw_notes, raw_series = 1, manifest, []
        unsupported.insert(0, '这是旧版备份：包里没记文件夹、标签、合集和封面，'
                              '恢复后笔记进未分类、没有标签，内容本身能恢复')
    elif isinstance(manifest, dict) and isinstance(manifest.get('notes'), list):
        version = manifest.get('version') or 2
        if version not in (2,):
            raise RestoreError('这个备份包版本（%s）当前恢复不了，请用新版重新导出' % version)
        raw_notes = manifest['notes']
        raw_series = manifest.get('series') if isinstance(manifest.get('series'), list) else []
    else:
        raise RestoreError('备份包的清单格式不对，可能不是知屿整库备份')
    if len(raw_notes) > MAX_PACKAGE_ENTRIES:
        raise RestoreError('备份包里笔记太多，恢复不了')
    notes = []
    for item in raw_notes:
        if not isinstance(item, dict):
            continue
        title = str(item.get('title') or '未命名').strip()[:255] or '未命名'
        fname = _archive_name(str(item.get('file') or ''))
        note = {
            'file': fname, 'title': title,
            'type': str(item.get('type') or '笔记')[:100],
            'visibility': item.get('visibility') if item.get('visibility') in ('private', 'public', 'unlisted') else 'private',
            'folder_path': _clean_str_list(item.get('folder_path'), 10),
            'tags': _clean_str_list(item.get('tags'), 50, 20),
            'series': [{'title': str(s.get('title') or '')[:120],
                        'sort_order': int(s.get('sort_order') or 0)}
                       for s in (item.get('series') or [])
                       if isinstance(s, dict) and str(s.get('title') or '').strip()],
            'cover_file': _archive_name(str(item['cover_file'])) if item.get('cover_file') else None,
            'cover_url': item.get('cover_url') if str(item.get('cover_url') or '').startswith(('http://', 'https://')) else None,
            'content': '', 'error': '',
        }
        info = entries.get(fname)
        if info is None or _unsafe(fname):
            note['error'] = '备份包里缺这篇的文件，恢复不了'
        elif info.file_size > MAX_NOTE_BYTES:
            note['error'] = '这篇太大（超过 5MB），恢复不了'
        else:
            try:
                text = zf.read(info).decode('utf-8')
            except Exception:
                note['error'] = '这篇读不出来，可能已损坏'
                text = ''
            text = text.replace('\r\n', '\n').strip()
            # 导出时每篇以「# 标题」开头，恢复时去掉，避免标题重复进正文
            first, _, rest = text.partition('\n')
            if first.strip() == '# ' + title:
                text = rest.strip()
            if text == '（正文为空）':
                text = ''
            note['content'] = text
        notes.append(note)
    images = {}
    for name, info in entries.items():
        if name.startswith(('images/', 'covers/')):
            ext = name.rsplit('.', 1)[-1].lower() if '.' in name else ''
            if ext in IMAGE_EXT and info.file_size <= MAX_IMAGE_BYTES:
                try:
                    images[name] = zf.read(info)
                except Exception:
                    pass
    series = []
    for s in raw_series:
        if isinstance(s, dict) and str(s.get('title') or '').strip():
            series.append({
                'title': str(s['title']).strip()[:120],
                'description': str(s.get('description') or '')[:2000],
                'cover_file': _archive_name(str(s['cover_file'])) if s.get('cover_file') else None,
                'cover_url': s.get('cover_url') if str(s.get('cover_url') or '').startswith(('http://', 'https://')) else None,
            })
    return {'version': version, 'notes': notes, 'images': images,
            'series': series, 'unsupported': unsupported}


# ── 预览（只读，不落任何数据）─────────────────────────────────────
def _current_state(cur, user_id):
    cur.execute("SELECT id, title, content FROM docs WHERE user_id=%s "
                "AND trashed_at IS NULL", (user_id,))
    by_title = {}
    for r in cur.fetchall():
        by_title.setdefault(r['title'], []).append(r)
    cur.execute("SELECT id, parent_id, name FROM folders WHERE user_id=%s", (user_id,))
    folder_paths = set(tuple(p) for p in _folder_paths(cur.fetchall()).values())
    cur.execute("SELECT name FROM tags WHERE user_id=%s", (user_id,))
    tag_names = set(r['name'] for r in cur.fetchall())
    cur.execute("SELECT title FROM note_series WHERE user_id=%s", (user_id,))
    series_titles = set(r['title'] for r in cur.fetchall())
    return by_title, folder_paths, tag_names, series_titles


def _classify(note, by_title):
    if note['error']:
        return 'failed'
    same = by_title.get(note['title']) or []
    if not same:
        return 'new'
    body = note['content'].strip()
    for r in same:
        cur_body = (r.get('content') or '').strip()
        # 导出正文图片引用是相对路径、库里是站内路径，粗比时先归一图片引用
        norm = lambda t: re.sub(r'!\[[^\]]*\]\([^)]*\)', '![图]', t)
        if norm(cur_body) == norm(body):
            return 'identical'
    return 'conflict'


def preview(user_id, pkg):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            by_title, folder_paths, tag_names, series_titles = _current_state(cur, user_id)
    finally:
        conn.close()
    items, counts = [], {'new': 0, 'identical': 0, 'conflict': 0, 'failed': 0}
    want_folders, want_tags, want_series = set(), set(), set()
    for note in pkg['notes']:
        action = _classify(note, by_title)
        counts[action] += 1
        items.append({'title': note['title'], 'action': action,
                      'folder': '/'.join(note['folder_path']),
                      'tags': note['tags'], 'error': note['error']})
        for i in range(1, len(note['folder_path']) + 1):
            want_folders.add(tuple(note['folder_path'][:i]))
        want_tags.update(note['tags'])
        want_series.update(s['title'] for s in note['series'])
    want_series.update(s['title'] for s in pkg['series'])
    return {
        'version': pkg['version'],
        'total': len(pkg['notes']),
        'counts': counts,
        'items': items,
        'new_folders': sorted('/'.join(p) for p in want_folders - folder_paths),
        'new_tags': sorted(want_tags - tag_names),
        'new_series': sorted(want_series - series_titles),
        'existing_series': sorted(want_series & series_titles),
        'image_count': len(pkg['images']),
        'public_in_backup': sum(1 for n in pkg['notes'] if n['visibility'] == 'public'),
        'unsupported': pkg['unsupported'],
    }


# ── 快照 ──────────────────────────────────────────────────────────
def _snapshot_dir(user_id):
    path = os.path.join(UPLOAD_FOLDER, 'backups', str(int(user_id)))
    os.makedirs(path, exist_ok=True)
    return path


def save_snapshot(user_id):
    raw, count = build_backup_zip(user_id)
    name = '%s-%s.zip' % (datetime.now().strftime('%Y%m%d-%H%M%S'),
                          secrets.token_hex(4))
    path = os.path.join(_snapshot_dir(user_id), name)
    with open(path, 'wb') as f:
        f.write(raw)
    # 只留最近几份，防快照无限涨
    files = sorted((f for f in os.listdir(_snapshot_dir(user_id))
                    if _SNAPSHOT_NAME_RE.match(f)), reverse=True)
    for old in files[SNAPSHOT_KEEP:]:
        try:
            os.remove(os.path.join(_snapshot_dir(user_id), old))
        except OSError:
            pass
    return {'name': name, 'note_count': count, 'size': len(raw)}


def list_snapshots(user_id):
    folder = _snapshot_dir(user_id)
    out = []
    for name in sorted(os.listdir(folder), reverse=True):
        if _SNAPSHOT_NAME_RE.match(name):
            st = os.stat(os.path.join(folder, name))
            out.append({'name': name, 'size': st.st_size,
                        'created_at': datetime.fromtimestamp(st.st_mtime)
                        .strftime('%Y-%m-%d %H:%M')})
    return out


def snapshot_path(user_id, name):
    if not _SNAPSHOT_NAME_RE.match(name or ''):
        return None
    path = os.path.join(_snapshot_dir(user_id), name)
    return path if os.path.isfile(path) else None


# ── 执行恢复 ──────────────────────────────────────────────────────
def _upload_images(cur, user_id, pkg):
    """包内图片落盘并登记配额，返回 {包内路径: 站内URL} 与失败说明。"""
    urls, failed = {}, []
    batch = secrets.token_hex(6)
    for arc, raw in pkg['images'].items():
        ext = arc.rsplit('.', 1)[-1].lower()
        digest = sha256_bytes(raw)
        dup = find_file_by_sha256(cur, digest)
        if dup:
            rel = dup['storage_path']
            try:
                register_file(cur, user_id, digest, len(raw), mime_for_ext(ext), rel)
            except Exception:
                pass
        else:
            if check_quota(cur, user_id, len(raw)):
                failed.append(arc)
                continue
            folder = os.path.join(UPLOAD_FOLDER, 'restore', batch)
            os.makedirs(folder, exist_ok=True)
            safe_base = re.sub(r'[^\w.\-]', '_', posixpath.basename(arc)) or ('图.' + ext)
            att = '%s-%s' % (secrets.token_hex(4), safe_base)
            with open(os.path.join(folder, att), 'wb') as f:
                f.write(raw)
            rel = 'restore/%s/%s' % (batch, att)
            try:
                register_file(cur, user_id, digest, len(raw), mime_for_ext(ext), rel)
            except Exception:
                pass
        urls[arc] = '/uploads/' + rel
    return urls, failed


def _rewrite_images(content, note_file, image_urls, warnings, title):
    base = posixpath.dirname(note_file)

    def resolve(ref):
        ref = (ref or '').split('#')[0].split('?')[0].replace('\\', '/')
        for cand in (posixpath.normpath(posixpath.join(base, ref)),
                     posixpath.normpath(ref.lstrip('./')),
                     posixpath.normpath(ref)):
            if cand in image_urls:
                return image_urls[cand]
        hits = [u for k, u in image_urls.items()
                if posixpath.basename(k) == posixpath.basename(ref)]
        return hits[0] if len(hits) == 1 else None

    def md(m):
        url = resolve(m.group(2))
        if url:
            return '![%s](%s)' % (m.group(1), url)
        warnings.append('《%s》有一张图片没跟回来（%s）' % (title, m.group(2)))
        return '> ［图片「%s」没能跟随恢复］' % (m.group(1) or '未命名')

    text = re.sub(r'!\[([^\]]*)\]\((?!https?://|data:|/uploads/)([^)\s]+)\)',
                  md, content or '')
    return re.sub(r'(<img\b[^>]*?\bsrc=["\'])(?!https?://|data:|/uploads/)([^"\']+)(["\'])',
                  lambda m: m.group(1) + (resolve(m.group(2)) or m.group(2)) + m.group(3),
                  text, flags=re.I)


def _ensure_folder(cur, user_id, path_parts, cache):
    parent_id, key = None, ()
    for part in path_parts:
        key = key + (part,)
        if key in cache:
            parent_id = cache[key]
            continue
        if parent_id is None:
            cur.execute("SELECT id FROM folders WHERE user_id=%s AND parent_id IS NULL "
                        "AND name=%s ORDER BY id LIMIT 1", (user_id, part))
        else:
            cur.execute("SELECT id FROM folders WHERE user_id=%s AND parent_id=%s "
                        "AND name=%s ORDER BY id LIMIT 1", (user_id, parent_id, part))
        row = cur.fetchone()
        if row:
            parent_id = row['id']
        else:
            cur.execute("INSERT INTO folders (user_id,parent_id,name) VALUES (%s,%s,%s)",
                        (user_id, parent_id, part))
            parent_id = cur.lastrowid
        cache[key] = parent_id
    return parent_id


def _ensure_tag(cur, user_id, name, cache):
    if name in cache:
        return cache[name]
    cur.execute("SELECT id FROM tags WHERE user_id=%s AND name=%s", (user_id, name))
    row = cur.fetchone()
    if row:
        cache[name] = row['id']
    else:
        cur.execute("INSERT INTO tags (user_id,name) VALUES (%s,%s)", (user_id, name))
        cache[name] = cur.lastrowid
    return cache[name]


def _set_tags(cur, user_id, doc_id, names, cache, replace):
    if replace:
        cur.execute("DELETE FROM note_tags WHERE note_id=%s", (doc_id,))
    for name in names:
        tid = _ensure_tag(cur, user_id, name, cache)
        cur.execute("INSERT IGNORE INTO note_tags (note_id,tag_id) VALUES (%s,%s)",
                    (doc_id, tid))


def _ensure_series(cur, user_id, meta, image_urls, cache):
    title = meta['title']
    if title in cache:
        return cache[title]
    cur.execute("SELECT id FROM note_series WHERE user_id=%s AND title=%s "
                "ORDER BY id LIMIT 1", (user_id, title))
    row = cur.fetchone()
    if row:
        cache[title] = row['id']
        return row['id']
    cover = image_urls.get(meta.get('cover_file') or '') or meta.get('cover_url')
    cur.execute("INSERT INTO note_series (user_id,title,description,cover) "
                "VALUES (%s,%s,%s,%s)",
                (user_id, title, meta.get('description') or '', cover))
    cache[title] = cur.lastrowid
    return cache[title]


def _create_doc(conn, cur, user_id, note, title, content, folder_id, cover):
    slug = ensure_unique_slug(conn, make_slug(title),
                              table='resources' if use_resources_write() else 'docs')
    pid = gen_public_id()
    now = datetime.now()
    if use_resources_write():
        return insert_resource(
            cur, user_id=user_id, type=note['type'], title=title, slug=slug,
            public_id=pid, content=content, extracted_md=content,
            visibility='private', audit_status='', format='md', cover=cover,
            folder_id=folder_id, created_at=now, updated_at=now)
    cur.execute(
        "INSERT INTO docs (type,title,slug,public_id,content,extracted_md,"
        "user_id,visibility,audit_status,format,cover,folder_id,created_at,updated_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,'private','','md',%s,%s,%s,%s)",
        (note['type'], title, slug, pid, content, content, user_id,
         cover, folder_id, now, now))
    doc_id = cur.lastrowid
    sync_doc(cur, doc_id)
    return doc_id


def execute_restore(user_id, pkg, strategy):
    if strategy not in ('skip', 'copy', 'overwrite'):
        raise RestoreError('冲突处理方式不对，请重新选')
    snapshot = save_snapshot(user_id)     # 先留快照，失败则整单不执行
    conn = get_conn()
    results, warnings = [], []
    counts = {'created': 0, 'overwritten': 0, 'copied': 0,
              'skipped': 0, 'failed': 0}
    try:
        with conn.cursor() as cur:
            image_urls, img_failed = _upload_images(cur, user_id, pkg)
            for arc in img_failed:
                warnings.append('图片 %s 没恢复（空间不够）' % arc)
            by_title, _, _, _ = _current_state(cur, user_id)
            folder_cache, tag_cache, series_cache = {}, {}, {}
            series_meta = {s['title']: s for s in pkg['series']}
            for note in pkg['notes']:
                title = note['title']
                if note['error']:
                    counts['failed'] += 1
                    results.append({'title': title, 'status': 'failed',
                                    'error': note['error']})
                    continue
                action = _classify(note, by_title)
                if action == 'identical':
                    counts['skipped'] += 1
                    results.append({'title': title, 'status': 'skipped',
                                    'error': '已有相同笔记，没动它'})
                    continue
                if action == 'conflict' and strategy == 'skip':
                    counts['skipped'] += 1
                    results.append({'title': title, 'status': 'skipped',
                                    'error': '已有同名但内容不同，按你的选择跳过'})
                    continue
                cur.execute("SAVEPOINT restore_one")
                try:
                    content = _rewrite_images(note['content'], note['file'],
                                              image_urls, warnings, title)
                    folder_id = _ensure_folder(cur, user_id, note['folder_path'],
                                               folder_cache)
                    cover = (image_urls.get(note.get('cover_file') or '')
                             or note.get('cover_url'))
                    if action == 'conflict' and strategy == 'overwrite':
                        target = by_title[title][0]
                        doc_id = target['id']
                        cur.execute("INSERT INTO doc_versions (doc_id,title,content) "
                                    "VALUES (%s,%s,%s)",
                                    (doc_id, title, target.get('content') or ''))
                        if use_resources_write():
                            cur.execute(
                                "UPDATE resources SET content=%s, extracted_md=%s, "
                                "type=%s, folder_id=%s, cover=COALESCE(%s,cover), "
                                "version=version+1, updated_at=NOW() "
                                "WHERE id=%s AND user_id=%s",
                                (content, content, note['type'], folder_id,
                                 cover, doc_id, user_id))
                        else:
                            cur.execute(
                                "UPDATE docs SET content=%s, extracted_md=%s, type=%s, "
                                "folder_id=%s, cover=COALESCE(%s,cover), "
                                "version=version+1, updated_at=NOW() "
                                "WHERE id=%s AND user_id=%s",
                                (content, content, note['type'], folder_id,
                                 cover, doc_id, user_id))
                            sync_doc(cur, doc_id)
                        _set_tags(cur, user_id, doc_id, note['tags'], tag_cache,
                                  replace=True)
                        status, key = 'overwritten', 'overwritten'
                    else:
                        new_title = title
                        if action == 'conflict':      # copy
                            base = title + '（恢复副本）'
                            new_title, n = base, 2
                            while new_title in by_title:
                                new_title = '%s（%d）' % (base, n)
                                n += 1
                        doc_id = _create_doc(conn, cur, user_id, note, new_title,
                                             content, folder_id, cover)
                        _set_tags(cur, user_id, doc_id, note['tags'], tag_cache,
                                  replace=False)
                        status = 'copied' if action == 'conflict' else 'created'
                        key = status
                        by_title.setdefault(new_title, []).append(
                            {'id': doc_id, 'title': new_title, 'content': content})
                    for ref in note['series']:
                        meta = series_meta.get(ref['title']) or {'title': ref['title']}
                        sid = _ensure_series(cur, user_id, meta, image_urls,
                                             series_cache)
                        cur.execute(
                            "INSERT IGNORE INTO note_series_items "
                            "(series_id,doc_id,sort_order) VALUES (%s,%s,%s)",
                            (sid, doc_id, ref['sort_order']))
                    cur.execute("RELEASE SAVEPOINT restore_one")
                    counts[key] += 1
                    results.append({'title': title, 'status': status,
                                    'doc_id': doc_id})
                except Exception as e:
                    print('[backup-restore] 单篇失败', title, e)
                    cur.execute("ROLLBACK TO SAVEPOINT restore_one")
                    counts['failed'] += 1
                    results.append({'title': title, 'status': 'failed',
                                    'error': '这篇没恢复成，其他篇不受影响'})
            # 包里有、但没有章节引用的合集也建出来（空合集不丢）
            for meta in pkg['series']:
                _ensure_series(cur, user_id, meta, image_urls, series_cache)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return {'counts': counts, 'results': results, 'warnings': warnings,
            'snapshot': snapshot, 'strategy': strategy,
            'unsupported': pkg['unsupported']}
