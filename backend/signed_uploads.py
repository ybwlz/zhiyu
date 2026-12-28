# -*- coding: utf-8 -*-
"""私有文件签名 URL（2026-12-12 yao 批准止血）。

现状：文件在本地磁盘 backend/uploads/，DB 存相对路径；此前
/uploads/<path> 静态路由无鉴权，谁拿到链接谁能看，私有笔记的
图/附件转发即漏。本模块给私有内容生成带过期时间的 HMAC 签名
URL，公开内容保持公开地址：

- 签名格式：/uploads/<rel>?exp=<unix秒>&sig=<hmac-sha256前32hex>
  签名只绑相对路径 + 过期时间，不绑用户（链接在有效期内可转发，
  但过期即废，窗口 5–30 分钟）。
- 密钥走 env UPLOAD_SIGN_SECRET；未配时从 DB_PASSWORD 派生
  （同为 env 里的现成秘密、多 worker 一致，部署不用先改配置；
  建议生产在 .env 里补一个专用 UPLOAD_SIGN_SECRET）。
  两者都没有时用进程随机密钥（仅本地开发，重启后旧签名失效）。
- 有效期 env UPLOAD_SIGN_TTL 秒，默认 1800，钳制 300–1800。
- 去重共用路径按引用方定性：同一物理文件被公开笔记引用过，
  无签名也可读（公开引用使它公开）；只被私有内容引用时必须
  带签名、或登录且为归属方（文件首传者/引用笔记作者/聊天
  参与方/管理员）。
- 头像、主页背景、预设封面天生公开（本来就是给所有人看的）。
"""
import hashlib
import hmac
import os
import re
import secrets
import time

# 天生公开的目录：头像 / 主页背景 / 预设封面
ALWAYS_PUBLIC_PREFIXES = ('avatars/', 'covers/', 'presets/')

_UPLOAD_URL_RE = re.compile(r'/uploads/([A-Za-z0-9_.\-/]+)')
# 正文里带签名参数的 /uploads URL（保存回写时剥掉，DB 只存干净路径）
_SIGNED_IN_TEXT_RE = re.compile(
    r'(/uploads/[A-Za-z0-9_.\-/]+)\?(?:exp=\d+&sig=[0-9a-f]+|sig=[0-9a-f]+&exp=\d+)')

_ephemeral_secret = None


def _secret():
    s = os.getenv('UPLOAD_SIGN_SECRET') or ''
    if s:
        return s.encode('utf-8')
    db_pw = os.getenv('DB_PASSWORD') or ''
    if db_pw:
        return hashlib.sha256(
            ('zhiyu-upload-sign:' + db_pw).encode('utf-8')).digest()
    global _ephemeral_secret
    if _ephemeral_secret is None:
        _ephemeral_secret = secrets.token_bytes(32)
    return _ephemeral_secret


def sign_ttl():
    try:
        ttl = int(os.getenv('UPLOAD_SIGN_TTL', '1800'))
    except ValueError:
        ttl = 1800
    return max(300, min(1800, ttl))


def normalize_rel(path):
    """任意存法 → uploads 相对路径（images/x.png）；不是本站文件回 None。
    认：/uploads/images/x.png、uploads/images/x.png、images/x.png、
    attachments/x.pdf、带签名 query 的（剥掉）。外链/空值回 None。"""
    if not path:
        return None
    p = str(path).strip().replace('\\', '/')
    if '://' in p:
        # 绝对地址只认本站 /uploads/ 段
        m = _UPLOAD_URL_RE.search(p)
        if not m:
            return None
        p = m.group(1)
    else:
        p = p.split('?', 1)[0].split('#', 1)[0]
        if p.startswith('/uploads/'):
            p = p[len('/uploads/'):]
        elif p.startswith('uploads/'):
            p = p[len('uploads/'):]
        elif p.startswith('/'):
            return None
    p = p.strip('/')
    if not p or '..' in p.split('/'):
        return None
    return p


def _sig(rel, exp):
    msg = ('%s\n%d' % (rel, exp)).encode('utf-8')
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:32]


def sign_rel(rel, ttl=None):
    """相对路径 → 带签名 URL。"""
    exp = int(time.time()) + (ttl or sign_ttl())
    return '/uploads/%s?exp=%d&sig=%s' % (rel, exp, _sig(rel, exp))


def sign_url(url, ttl=None):
    """本站文件地址（任意存法）→ 带签名 URL；外链/空值原样返回。"""
    rel = normalize_rel(url)
    if not rel:
        return url
    return sign_rel(rel, ttl=ttl)


def verify(rel, exp, sig):
    """校验签名：过期/不匹配/格式坏都回 False。"""
    try:
        exp_i = int(exp)
    except (TypeError, ValueError):
        return False
    if exp_i < int(time.time()):
        return False
    if not sig:
        return False
    return hmac.compare_digest(str(sig), _sig(rel, exp_i))


# ── 签名直传（MCP 封面上传，2026-12-14）：PUT 专用签名 ──────────
# 与下载签名分开绑方法：下载 sig 不能拿来覆盖文件，PUT sig 也不能
# 当下载链接用。签名绑相对路径 + 过期时间，路径里带用户 id 与随机
# 段（调用方生成），过期即废。

def _put_sig(rel, exp):
    msg = ('PUT\n%s\n%d' % (rel, exp)).encode('utf-8')
    return hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:32]


def sign_upload_put(rel, ttl=None):
    """相对路径 → (exp, sig)，供拼 PUT 直传地址。"""
    exp = int(time.time()) + (ttl or sign_ttl())
    return exp, _put_sig(rel, exp)


def verify_upload_put(rel, exp, sig):
    """校验 PUT 直传签名：过期/不匹配/格式坏都回 False。"""
    try:
        exp_i = int(exp)
    except (TypeError, ValueError):
        return False
    if exp_i < int(time.time()):
        return False
    if not sig:
        return False
    return hmac.compare_digest(str(sig), _put_sig(rel, exp_i))


def is_always_public(rel):
    return bool(rel) and rel.startswith(ALWAYS_PUBLIC_PREFIXES)


def rewrite_content(content):
    """正文 Markdown/HTML 里的本站图片地址换成签名 URL（私有笔记
    详情序列化时用）。已带签名的先剥再重签，外链不动。"""
    if not content:
        return content
    text = strip_signatures(content)

    def _sub(m):
        return sign_rel(m.group(1))

    return _UPLOAD_URL_RE.sub(_sub, text)


def strip_signatures(text):
    """剥掉正文/字段里 /uploads URL 的签名参数（保存回写前用，
    保证 DB 里永远存干净相对路径，不存会过期的签名）。"""
    if not text:
        return text
    return _SIGNED_IN_TEXT_RE.sub(r'\1', str(text))


def sign_doc_row(row):
    """私有笔记行序列化：cover/attachment/content 里的本站文件
    换签名 URL。公开笔记原样（公开地址照常）。原地改并返回。"""
    if not row or row.get('visibility') == 'public':
        return row
    for key in ('cover', 'attachment'):
        v = row.get(key)
        if v and normalize_rel(v):
            # attachment 存法是 attachments/x.pdf（无 /uploads 前缀），
            # 签名后统一成 /uploads/...?exp&sig，客户端两种都认
            row[key] = sign_url(v)
    if row.get('content'):
        row['content'] = rewrite_content(row['content'])
    if row.get('excerpt'):
        row['excerpt'] = rewrite_content(row['excerpt'])
    if row.get('preview_imgs'):
        row['preview_imgs'] = [sign_url(u) for u in row['preview_imgs']]
    return row


# ── 引用方定性（/uploads 路由与换签接口共用） ──────────────────
# 公开引用判定结果进程内缓存 60 秒：公开图每次加载都查库太贵，
# 笔记转私密后最多 60 秒内旧链接还能读（签名窗口同量级，可接受）。
_public_ref_cache = {}
_PUBLIC_REF_TTL = 60


def _like_escape(s):
    return s.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def _custom_pet_id(rel):
    parts = rel.split('/')
    if len(parts) >= 3 and parts[0] == 'custom_pets' and parts[1]:
        return parts[1]
    return None


def has_public_reference(cur, rel):
    """文件是否被公开内容引用（公开笔记封面/附件/正文、合集封面、
    用户头像/主页背景）。被公开引用 → 按公开文件对待。"""
    now = time.time()
    hit = _public_ref_cache.get(rel)
    if hit and hit[1] > now:
        return hit[0]
    url = '/uploads/' + rel
    like = '%' + _like_escape(url) + '%'
    found = False
    pet_id = _custom_pet_id(rel)
    if pet_id:
        # 自定义宠物：已上架且是当前版精灵图 → 商城/领养页公开可见；
        # 待审新版（pending_sprites_dir）不公开，只走归属校验。
        try:
            cur.execute(
                "SELECT sprites_dir FROM custom_pets "
                "WHERE pet_id=%s AND status='listed' LIMIT 1", (pet_id,))
            row = cur.fetchone()
            sd = (row or {}).get('sprites_dir') if row else None
            if sd and (rel == sd or rel.startswith(sd.rstrip('/') + '/')):
                _public_ref_cache[rel] = (True, now + _PUBLIC_REF_TTL)
                return True
        except Exception:
            pass
    queries = [
        # attachment 引用只在作者开放下载时才算公开：downloadable=0
        # 的公开笔记，猜到/拿到原文件路径也不能无签名直读整份原件
        # （封面与正文引用照常公开，那是作者摆出来给人看的）。
        ("SELECT 1 FROM docs WHERE visibility='public' "
         "AND trashed_at IS NULL AND "
         "(cover=%s OR ((attachment=%s OR attachment=%s) "
         "AND COALESCE(downloadable,1)<>0) OR content LIKE %s) "
         "LIMIT 1", (url, rel, url, like)),
        ("SELECT 1 FROM note_series WHERE cover=%s "
         "AND COALESCE(hidden,0)=0 LIMIT 1", (url,)),
        ("SELECT 1 FROM users WHERE avatar=%s OR cover=%s LIMIT 1",
         (url, url)),
    ]
    for sql, params in queries:
        try:
            cur.execute(sql, params)
            if cur.fetchone():
                found = True
                break
        except Exception:
            # 表/列不存在（旧库）不拖垮文件访问，按无公开引用处理
            continue
    _public_ref_cache[rel] = (found, now + _PUBLIC_REF_TTL)
    if len(_public_ref_cache) > 4096:
        _public_ref_cache.clear()
    return found


def chat_file_revoked(cur, rel):
    """聊天文件是否已被撤回/清空：引用它的消息全撤回了，或消息
    已删且引用释放到 0。撤回/删后旧签名链接也必须播不了——
    签名只绑路径+过期，不查这一步的话 30 分钟窗口内转发照播。
    还有任一未撤回消息引用（同一文件发了多处）则不算撤销；
    刚上传未发送（无引用、ref_count>0）不算，发送方预览照常。"""
    if not rel or not rel.startswith('chat/'):
        return False
    like = '%' + _like_escape(rel) + '%'
    try:
        for table in ('messages', 'group_messages'):
            cur.execute(
                "SELECT 1 FROM " + table + " WHERE attachment LIKE %s "
                "AND recalled_at IS NULL LIMIT 1", (like,))
            if cur.fetchone():
                return False
        for table in ('messages', 'group_messages'):
            cur.execute(
                "SELECT 1 FROM " + table + " WHERE attachment LIKE %s "
                "LIMIT 1", (like,))
            if cur.fetchone():
                return True  # 只剩撤回引用
        cur.execute("SELECT ref_count FROM files WHERE storage_path=%s "
                    "LIMIT 1", (rel,))
        row = cur.fetchone()
        return bool(row and int(row.get('ref_count') or 0) <= 0)
    except Exception:
        return False


def user_may_access(cur, rel, user):
    """登录用户是否有权读这个文件（无签名时的归属校验）：
    管理员 / 文件首传者 / 引用它的笔记作者（私有也算）/
    聊天文件参与方。"""
    if not user:
        return False
    if user.get('role') == 'admin':
        return True
    if chat_file_revoked(cur, rel):
        return False
    uid = user['id']
    url = '/uploads/' + rel
    like = '%' + _like_escape(url) + '%'
    checks = [
        ("SELECT 1 FROM files WHERE storage_path=%s AND owner_user_id=%s "
         "LIMIT 1", (rel, uid)),
        # 去重后传者：owner 是首传者，但这份字节他也真传过
        ("SELECT 1 FROM file_uploaders fu JOIN files f ON f.id=fu.file_id "
         "WHERE f.storage_path=%s AND fu.user_id=%s LIMIT 1", (rel, uid)),
        ("SELECT 1 FROM docs WHERE user_id=%s AND "
         "(cover=%s OR attachment=%s OR attachment=%s OR content LIKE %s) "
         "LIMIT 1", (uid, url, rel, url, like)),
        ("SELECT 1 FROM note_drafts WHERE user_id=%s AND "
         "(cover=%s OR content LIKE %s) LIMIT 1", (uid, url, like)),
        # 批注贴图：批注作者本人，或所在笔记公开/为本人笔记
        ("SELECT 1 FROM note_annotations a JOIN docs d ON d.id=a.doc_id "
         "WHERE (a.img_path=%s OR a.img_path=%s) AND "
         "(a.user_id=%s OR d.user_id=%s OR d.visibility='public') LIMIT 1",
         (rel, url, uid, uid)),
    ]
    pet_id = _custom_pet_id(rel)
    if pet_id and user.get('role') == 'moderator':
        # 有审核权限的辅助管理员要能看待审精灵图（网页/App 审核页预览），
        # 与 /api/admin/custom-pets 的 require_perm('audit') 同口径
        try:
            import json as _json
            if 'audit' in _json.loads(user.get('admin_perms') or '[]'):
                return True
        except Exception:
            pass
    if pet_id:
        # 自定义宠物作者（含待审版预览）；已解锁/正在用的用户
        # （下架后已买的还能陪，pet_state.unlocked 逗号分隔）。
        checks.append((
            "SELECT 1 FROM custom_pets WHERE pet_id=%s AND author_id=%s "
            "LIMIT 1", (pet_id, uid)))
        checks.append((
            "SELECT 1 FROM pet_state WHERE user_id=%s AND "
            "(species=%s OR FIND_IN_SET(%s, unlocked) > 0) LIMIT 1",
            (uid, pet_id, pet_id)))
    if rel.startswith('chat/'):
        checks.append((
            "SELECT 1 FROM messages WHERE (sender_id=%s OR receiver_id=%s) "
            "AND recalled_at IS NULL AND attachment LIKE %s LIMIT 1",
            (uid, uid, '%' + _like_escape(rel) + '%')))
        checks.append((
            "SELECT 1 FROM group_messages gm "
            "JOIN chat_group_members m ON m.group_id=gm.group_id "
            "WHERE m.user_id=%s AND gm.recalled_at IS NULL "
            "AND gm.attachment LIKE %s LIMIT 1",
            (uid, '%' + _like_escape(rel) + '%')))
    for sql, params in checks:
        try:
            cur.execute(sql, params)
            if cur.fetchone():
                return True
        except Exception:
            continue
    return False
