# -*- coding: utf-8 -*-
"""纯工具函数（不依赖 db/auth），供共享层与各路由使用。"""
import re
import json
import secrets
import urllib.request
from datetime import datetime
from resource_read import use_resources
from resource_write import use_resources_write

from config import DEEPSEEK_API_KEY, DEEPSEEK_RESPONSES_URL, DEEPSEEK_RESPONSES_MODEL

# ── 敏感信息脱敏（安全红线 2026-12-11）──
# 所有 API 响应不许带密码/哈希/他人邮箱电话姓名明文；本人邮箱也只脱敏显示。
_SENSITIVE_DROP_KEYS = {
    'password', 'password_hash', 'passwd', 'pwd', 'old_password',
    'new_password', 'token_hash', 'api_key', 'secret', 'private_key',
}
_EMAIL_KEYS = {'email', 'user_email', 'author_email', 'owner_email'}
_PHONE_KEYS = {'phone', 'mobile', 'telephone', 'phone_number', 'mobile_number'}

def mask_email(email):
    """邮箱脱敏：首字母+***@域名，如 y***@qq.com。空值原样返回。"""
    if not email or not isinstance(email, str) or '@' not in email:
        return email
    local, _, domain = email.partition('@')
    if not local:
        return '***@' + domain
    return f'{local[0]}***@{domain}'

def mask_phone(phone):
    if not phone or not isinstance(phone, str):
        return phone
    digits = re.sub(r'\D', '', phone)
    if len(digits) < 7:
        return '***'
    return digits[:3] + '****' + digits[-4:]

def scrub_sensitive(obj):
    """递归清洗响应对象：删密码类字段，邮箱/电话字段脱敏。返回新对象。"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            lk = str(k).lower()
            if lk in _SENSITIVE_DROP_KEYS:
                continue
            if lk in _EMAIL_KEYS and isinstance(v, str):
                out[k] = mask_email(v)
            elif lk in _PHONE_KEYS and isinstance(v, str):
                out[k] = mask_phone(v)
            else:
                out[k] = scrub_sensitive(v)
        return out
    if isinstance(obj, list):
        return [scrub_sensitive(v) for v in obj]
    return obj

def gen_public_id():
    """生成对外展示用的不可猜测短 ID（去掉易混淆字符 O/0/I/l/1）。"""
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(10))

def client_request_id(data):
    """取幂等键 client_request_id：客户端为一次写操作生成的键，
    超时重试复用同一个，服务端认重不重复执行。没带回 (None, None)
    （旧客户端照常走非幂等路）；带了但不合法回 (None, 错误人话)。"""
    if not isinstance(data, dict) or data.get('client_request_id') is None:
        return None, None
    v = data.get('client_request_id')
    if not isinstance(v, str):
        return None, 'client_request_id 必须是字符串'
    v = v.strip()
    if not v or len(v) > 64 or not re.fullmatch(r'[A-Za-z0-9._:-]+', v):
        return None, 'client_request_id 不合法（1-64 位字母数字与 . _ : -）'
    return v, None


def text_field(data, key, default=''):
    """取请求体里的文字字段：非字符串（数字/列表/字典/布尔）一律当没填，
    回 default。防 (data.get(k) or '').strip() 在非字符串上 500——
    调用方原有的空值校验（不能为空等）会接着给出 400 人话。"""
    if not isinstance(data, dict):
        return default
    v = data.get(key)
    return v if isinstance(v, str) else default


def make_slug(text: str) -> str:
    s = text.strip().lower()
    s = re.sub(r'[^a-z0-9\u4e00-\u9fa5]+', '-', s)
    s = re.sub(r'-{2,}', '-', s).strip('-')
    return s or 'doc'

def ensure_unique_slug(conn, base_slug: str, table: str = 'docs') -> str:
    """生成未被占用的 slug。table 只许 'docs'/'resources'（写重定向后
    新建改查 resources；resources 有 UNIQUE 索引且软删行仍占位，
    计数不许加 deleted_at 过滤，否则会撞唯一键）。"""
    if table not in ('docs', 'resources'):
        raise ValueError(f'ensure_unique_slug: 非法 table={table!r}')
    slug = base_slug
    idx = 1
    with conn.cursor() as cur:
        while True:
            cur.execute(f"SELECT COUNT(*) AS cnt FROM {table} WHERE slug=%s", (slug,))
            if cur.fetchone()['cnt'] == 0:
                return slug
            idx += 1
            slug = f"{base_slug}-{idx}"

def grant_points(conn, user_id, delta, reason):
    """给用户加/减知屿币并记日志"""
    with conn.cursor() as cur:
        cur.execute("UPDATE users SET points = points + %s WHERE id=%s", (delta, user_id))
        cur.execute("INSERT INTO point_logs (user_id, delta, reason) VALUES (%s, %s, %s)", (user_id, delta, reason))

def daily_points(conn, user_id, reason, limit):
    """返回该用户当日某原因已获得知屿币；达到 limit 后不再加币"""
    with conn.cursor() as cur:
        cur.execute("""SELECT COALESCE(SUM(delta),0) AS got FROM point_logs
            WHERE user_id=%s AND reason=%s AND DATE(created_at)=CURDATE()""", (user_id, reason))
        return cur.fetchone()['got']

_ALLOWED_COUNT_COLS = {'likes_count', 'favorites_count', 'comments_count', 'downloads_count'}

def bump_doc_count(conn, doc_id, col, delta):
    # 列名白名单：防止拼接注入
    if col not in _ALLOWED_COUNT_COLS:
        return
    with conn.cursor() as cur:
        # 两表同写（2026-12-12 半成品收口）：此前只写当前模式那张表，
        # 生产实测 53/75 行 downloads_count 与 updated_at 漂移，切读后
        # 会读到旧计数/旧修改时间。updated_at=updated_at 钉住不刷新：
        # 点赞/下载不是改笔记，不该把修改时间顶成现在（docs 的
        # ON UPDATE CURRENT_TIMESTAMP 此前正是漂移来源）。行不存在的
        # UPDATE 是空操作，写重定向新笔记无 docs 行也不受影响。
        cur.execute(f"UPDATE docs SET {col} = GREATEST({col} + %s, 0), "
                    f"updated_at = updated_at WHERE id=%s", (delta, doc_id))
        cur.execute(f"UPDATE resources SET {col} = GREATEST({col} + %s, 0), "
                    f"updated_at = updated_at WHERE id=%s "
                    f"AND deleted_at IS NULL", (delta, doc_id))

def add_friend_row(conn, user_id, friend_id, status):
    with conn.cursor() as cur:
        cur.execute("INSERT INTO friendships (user_id, friend_id, status) VALUES (%s, %s, %s)",
                    (user_id, friend_id, status))

def viewer_sees_banned_author(viewer, author_id):
    """被封禁作者的公开内容：本人与站长仍可看，其余人（含游客）隐藏。
    合集/主页/排行榜/动态流等次要入口与 can_view_doc 同口径共用。"""
    return bool(viewer) and (viewer['id'] == author_id
                             or viewer.get('role') == 'admin')


def can_view_doc(user, doc):
    """文档可见性：public 任何人；private 仅本人或 admin（无主系统笔记同规则）。
    作者被封禁时公开笔记对外隐藏（管理员封禁确认框的承诺口径，
    2026-12-31 真走查发现此前直达/列表/搜索仍可见）；本人与站长仍可看。"""
    if not doc:
        return False
    if doc.get('author_banned'):
        if user and ((doc.get('user_id') and doc['user_id'] == user['id'])
                     or user.get('role') == 'admin'):
            return True
        return False
    if doc.get('visibility') == 'public':
        return True
    if user:
        if doc.get('user_id') and doc['user_id'] == user['id']:
            return True
        if user['role'] == 'admin':
            return True
    return False

# 图片引用：支持 ![alt](url)、![alt](url "=宽x高")(带 title 尺寸参数，空格+引号，不截断 URL)
IMG_RE = re.compile(r'!\[[^\]]*\]\(([^)\s]+)(?:\s+["\'][^"\']*["\'])?\)')
# ── 已注销账号的作者展示名（账号注销·软注销口径）──
# 公开内容保留，但作者一律展示为「已注销用户」。所有拼作者展示名的 SQL
# 都必须用下面这个 CASE 表达式（别名按各查询的 users 别名替换），不许
# 在接口里裸写 u.nickname 当展示名——裸写一处就漏一处。
#   CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END
CANCELLED_USER_NAME = '已注销用户'


DOC_SELECT = """SELECT d.id, d.type, d.title, d.slug, d.public_id, d.visibility, d.cover,
    d.hide_annotations, d.allow_clone,
    d.likes_count, d.favorites_count, d.comments_count, d.downloads_count, d.pinned_until,
    d.downloadable, d.price, d.preview_only, d.format, d.attachment,
    d.origin_id, d.origin_version, d.origin_title, d.origin_author, d.folder_id, d.version,
    (SELECT COUNT(*) FROM handwriting_pages h WHERE h.doc_id=d.id) AS ink_pages,
    (SELECT COUNT(*) FROM note_shares ns WHERE ns.doc_id=d.id) AS shares_count,
    CAST(d.updated_at AS CHAR) as updated_at, CAST(d.created_at AS CHAR) as created_at,
    d.user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS author_nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS author_username, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar END AS author_avatar, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.public_id END AS author_public_id, COALESCE(u.banned,0) AS author_banned"""

# resources 切读过渡形态的 SELECT（与 DOC_SELECT 返回完全相同的键，见 resource_read.py）：
# resources 拥有的列（id/title/visibility/origin/folder/version/时间/user_id）取 r.*，
# resources 没有的列（type/slug/public_id/cover/计数类/商城字段/format/attachment/
# hide_annotations）取 d.*；配合 `FROM resources r JOIN docs d ON d.id=r.id
# LEFT JOIN users u ON r.user_id=u.id ... AND r.deleted_at IS NULL` 使用。
RES_DOC_SELECT = """SELECT r.id, d.type, r.title, d.slug, d.public_id, r.visibility, d.cover,
    d.hide_annotations, r.allow_clone,
    d.likes_count, d.favorites_count, d.comments_count, d.downloads_count, d.pinned_until,
    d.downloadable, d.price, d.preview_only, d.format, d.attachment,
    r.origin_resource_id AS origin_id, r.origin_version, r.origin_title, r.origin_author, r.folder_id, r.version,
    (SELECT COUNT(*) FROM handwriting_pages h WHERE h.doc_id=d.id) AS ink_pages,
    (SELECT COUNT(*) FROM note_shares ns WHERE ns.doc_id=d.id) AS shares_count,
    CAST(r.updated_at AS CHAR) as updated_at, CAST(r.created_at AS CHAR) as created_at,
    r.user_id, CASE WHEN u.cancelled_at IS NOT NULL THEN '已注销用户' ELSE u.nickname END AS author_nickname, CASE WHEN u.cancelled_at IS NOT NULL THEN '' ELSE u.username END AS author_username, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar END AS author_avatar, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.avatar_index END AS author_avatar_index, CASE WHEN u.cancelled_at IS NOT NULL THEN NULL ELSE u.public_id END AS author_public_id, COALESCE(u.banned,0) AS author_banned"""

# ── 用户等级（QQ 式）：写笔记、被点赞、被收藏都涨经验 ──
# 经验 = 笔记数×10 + 被点赞数×2 + 被收藏数×3
LEVEL_LADDER = [
    (0, 1, '见习笔者'),
    (100, 2, '勤奋学徒'),
    (300, 3, '博闻学者'),
    (600, 4, '渊博专家'),
    (1000, 5, '泰山北斗'),
]
LEVEL_TITLES_EN = {1: 'Novice Writer', 2: 'Diligent Apprentice',
                   3: 'Well-read Scholar', 4: 'Erudite Expert',
                   5: 'Grand Master'}

def level_for_score(score):
    level, title = 1, '见习笔者'
    next_at = None
    for threshold, lv, t in LEVEL_LADDER:
        if score >= threshold:
            level, title = lv, t
        elif next_at is None:
            next_at = threshold
    return {'level': level, 'title': title,
            'title_en': LEVEL_TITLES_EN.get(level, ''),
            'score': int(score), 'next_at': next_at}

def author_levels(cur, uids):
    """批量算一批作者的等级（列表页用，一次查询，不逐个查库）。"""
    uids = [u for u in set(uids or []) if u]
    if not uids:
        return {}
    fmt = ','.join(['%s'] * len(uids))
    # 作者等级三路计数（resources 切读：join resources 定归属）
    if use_resources():
        cur.execute(f"""SELECT u.id AS uid,
            (SELECT COUNT(*) FROM resources WHERE user_id=u.id AND deleted_at IS NULL) AS notes,
            (SELECT COUNT(*) FROM note_likes l JOIN resources r ON l.doc_id=r.id WHERE r.user_id=u.id AND r.deleted_at IS NULL) AS likes,
            (SELECT COUNT(*) FROM note_favorites f JOIN resources r ON f.doc_id=r.id WHERE r.user_id=u.id AND r.deleted_at IS NULL) AS favs
            FROM users u WHERE u.id IN ({fmt})""", list(uids))
    else:
        cur.execute(f"""SELECT u.id AS uid,
            (SELECT COUNT(*) FROM docs WHERE user_id=u.id) AS notes,
            (SELECT COUNT(*) FROM note_likes l JOIN docs d ON l.doc_id=d.id WHERE d.user_id=u.id) AS likes,
            (SELECT COUNT(*) FROM note_favorites f JOIN docs d ON f.doc_id=d.id WHERE d.user_id=u.id) AS favs
            FROM users u WHERE u.id IN ({fmt})""", list(uids))
    out = {}
    for r in cur.fetchall():
        out[r['uid']] = level_for_score((r['notes'] or 0) * 10 + (r['likes'] or 0) * 2 + (r['favs'] or 0) * 3)
    return out

def notify(conn, user_id, actor_id, ntype, doc_id=None, extra=None):
    """给 user_id 插入一条通知（actor 触发，排除自己通知自己）。
    用户在设置里关掉的类别不生成（系统通知类不可关，见 notification_prefs）。
    extra 为 dict 时存 JSON（如语音消息 {kind,duration}，只带类型
    与时长，绝不带内容/地址）。"""
    if not user_id or user_id == actor_id:
        return
    from notification_prefs import wants
    with conn.cursor() as cur:
        if not wants(cur, user_id, ntype):
            return
        cur.execute("INSERT INTO notifications (user_id, actor_id, type, doc_id, extra) VALUES (%s, %s, %s, %s, %s)",
                    (user_id, actor_id, ntype, doc_id,
                     json.dumps(extra, ensure_ascii=False)
                     if extra else None))


# ═══════════════ 管理后台：内容审核与审计 ═══════════════

# 内置敏感词库（免费秒拦的第一道防线；AI 负责更精细的二审）
SENSITIVE_WORDS = [
    '赌博', '博彩', '六合彩', '时时彩', '外围赌球', '棋牌代理',
    '裸聊', '约炮', '卖淫', '嫖娼', '援交', '包养', '一夜情',
    '代开发票', '发票代开', '办证', '假证', '代孕', '卵子交易',
    '刷单', '兼职日结', '打字员日结', '加QQ', '加微信', '加vx', 'v信',
    '传销', '资金盘', '庞氏', '拉人头', '直销模式',
    '冰毒', '海洛因', '摇头丸', '大麻出售', '毒品', '制毒',
    '枪支', '弹药', '军火', '爆炸物', '雷管', '手榴弹',
    '法轮', '邪教', '全能神', '颠覆', '恐怖袭击', 'isis', '基地组织',
    '儿童色情', '幼女', '强奸', '迷奸', '诈骗', '电信诈骗', '洗钱',
]
# 拼音/变体常见绕过词（简单覆盖，AI 兜底更全）
SENSITIVE_WORDS += ['du博', 'dubo', 'piao娼', 'maiyin', 'dupin', 'qiangzhi']

def check_sensitive(text):
    """第一道防线：内置敏感词匹配，命中返回词，未命中返回 None"""
    if not text:
        return None
    for w in SENSITIVE_WORDS:
        if w in text:
            return w
    return None

def ai_moderate(text, max_len=3000):
    """AI 内容审核（第二道防线）。返回 {'pass': bool, 'reason': str}；
    AI 不可用（无 key/超时/接口异常）返回 None → 由调用方走"先上架+待审"。"""
    if not DEEPSEEK_API_KEY:
        return None
    content = text[:max_len] if text else ''
    if not content.strip():
        return {'pass': True, 'reason': ''}
    system = ('你是内容安全审核员。判断用户内容是否违规，违规类别：政治敏感、色情低俗、'
              '暴力恐怖、毒品枪支、赌博、诈骗、广告导流（留联系方式引流）、辱骂攻击他人。'
              '仅输出 JSON，格式：{"pass": true} 或 {"pass": false, "reason": "简短违规原因（20字内）"}。')
    try:
        payload = json.dumps({
            'model': DEEPSEEK_RESPONSES_MODEL,
            'instructions': system,
            'input': content,
        }).encode('utf-8')
        req = urllib.request.Request(DEEPSEEK_RESPONSES_URL, data=payload, headers={
            'Content-Type': 'application/json',
            'Authorization': 'Bearer ' + DEEPSEEK_API_KEY,
        })
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        # responses 接口：取 output_text
        out = data.get('output_text') or ''
        m = re.search(r'\{.*\}', out, re.S)
        if m:
            obj = json.loads(m.group(0))
            return {'pass': bool(obj.get('pass', True)), 'reason': obj.get('reason', '')[:60]}
        return {'pass': True, 'reason': ''}
    except Exception:
        return None

def descendant_folder_ids(cur, user_id, folder_id):
    """文件夹自己 + 全部子孙夹 id（书房口径：点父夹/搜父夹含子夹笔记，
    与网页侧栏篇数、App 同口径）。文件夹不存在或不是本人的 → None，
    调用方按空结果处理，不泄露别人文件夹是否存在。防环：访问过的不再进。"""
    cur.execute("SELECT id, parent_id FROM folders WHERE user_id=%s", (user_id,))
    children = {}
    known = set()
    for r in cur.fetchall():
        known.add(r['id'])
        if r.get('parent_id') is not None:
            children.setdefault(r['parent_id'], []).append(r['id'])
    if folder_id not in known:
        return None
    out, seen, stack = [], set(), [folder_id]
    while stack:
        fid = stack.pop()
        if fid in seen:
            continue
        seen.add(fid)
        out.append(fid)
        stack.extend(children.get(fid, []))
    return out

def log_admin(conn, admin_id, action, target_type='', target_id='', detail=''):
    """记录管理操作（审计留痕）"""
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO admin_logs (admin_id, action, target_type, target_id, detail) VALUES (%s,%s,%s,%s,%s)",
                        (admin_id, action, target_type, str(target_id), detail[:255]))
    except Exception:
        pass
