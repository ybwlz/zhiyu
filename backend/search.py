# -*- coding: utf-8 -*-
"""全文检索（P2-24）：数据库方言抽象。

生产 MySQL：FULLTEXT + ngram 解析器（ft_docs_title / ft_docs_body，
全文索引在 init_db 里建，见 db.py）；本地 MariaDB 没有 ngram 解析器，
运行时自动退回 LIKE（同等语义：多关键词 AND、标题加权、excerpt）。

两条路共用同一份结果成型（excerpt / word_count / matched_in / score），
调用方（/api/search 与 /api/docs?search=）只拿到成型后的行，不碰 SQL。
"""
import html
import re

from resource_read import use_resources
from utils import DOC_SELECT, RES_DOC_SELECT, IMG_RE, author_levels, descendant_folder_ids

MAX_TERMS = 10          # 最多关键词数（空格分词）
MAX_TERM_LEN = 50       # 单个关键词最长
MAX_Q_LEN = 100         # 关键词串最长
DEFAULT_LIMIT = 20
MAX_LIMIT = 50
EXCERPT_LEN = 140       # 摘要总长（命中词前后截取）

FT_TITLE_INDEX = 'ft_docs_title'
FT_BODY_INDEX = 'ft_docs_body'
FT_RES_TITLE_INDEX = 'ft_resources_title'
FT_RES_BODY_INDEX = 'ft_resources_body'

_dialect_cache = None
_ft_cache = None
_ft_res_cache = None
_ink_ocr_cache = None


def _has_ink_ocr(cur):
    """ink_ocr 表在不在（进程内缓存；不在就搜索不查手写，不报错）。"""
    global _ink_ocr_cache
    if _ink_ocr_cache is None:
        cur.execute("SHOW TABLES LIKE 'ink_ocr'")
        _ink_ocr_cache = cur.fetchone() is not None
    return _ink_ocr_cache


def tokenize(q):
    """空格分词：去重、截长、上限。返回 [] 表示没有可用关键词。"""
    terms = []
    for t in re.split(r'\s+', (q or '').strip()):
        t = t.strip()
        if not t:
            continue
        t = t[:MAX_TERM_LEN]
        if t not in terms:
            terms.append(t)
        if len(terms) >= MAX_TERMS:
            break
    return terms


def _escape_like(t):
    r"""LIKE 通配转义：% _ \ 一律按字面匹配（MySQL/MariaDB 默认 LIKE 转义符就是 \\）。"""
    return t.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def _bool_term(t):
    """布尔全文模式专用词：去掉 + - > < ( ) ~ * " @ \\ 这些运算符，剩空则丢弃该词。"""
    return re.sub(r'[+\-<>()~*"@\\]', '', t)


def get_dialect(cur):
    """运行时判库：'mysql' 或 'mariadb'（按 VERSION() 字符串，进程内缓存）。"""
    global _dialect_cache
    if _dialect_cache:
        return _dialect_cache
    cur.execute("SELECT VERSION() AS v")
    v = (cur.fetchone() or {}).get('v', '')
    _dialect_cache = 'mariadb' if 'MariaDB' in v else 'mysql'
    return _dialect_cache


def has_fulltext(cur):
    """生产 MySQL 且两个 ngram 全文索引都在，才走 FULLTEXT；否则 LIKE 兜底。"""
    global _ft_cache
    if _ft_cache is not None:
        return _ft_cache
    if get_dialect(cur) != 'mysql':
        _ft_cache = False
        return False
    cur.execute("""SELECT COUNT(DISTINCT index_name) AS c FROM information_schema.statistics
                   WHERE table_schema = DATABASE() AND table_name = 'docs'
                   AND index_name IN (%s, %s)""", (FT_TITLE_INDEX, FT_BODY_INDEX))
    _ft_cache = (cur.fetchone() or {}).get('c', 0) >= 2
    return _ft_cache


def has_fulltext_res(cur):
    """resources 模式的全文可用性：ft_resources_title/body 都在才走 r.* MATCH
    （写重定向 A1：正文已落 resources，先建索引再切查询——索引不在就 LIKE 兜底，
    不出现 MATCH 报错或索引真空）。"""
    global _ft_res_cache
    if _ft_res_cache is not None:
        return _ft_res_cache
    if get_dialect(cur) != 'mysql':
        _ft_res_cache = False
        return False
    cur.execute("""SELECT COUNT(DISTINCT index_name) AS c FROM information_schema.statistics
                   WHERE table_schema = DATABASE() AND table_name = 'resources'
                   AND index_name IN (%s, %s)""", (FT_RES_TITLE_INDEX, FT_RES_BODY_INDEX))
    _ft_res_cache = (cur.fetchone() or {}).get('c', 0) >= 2
    return _ft_res_cache


def _visibility_sql(scope, user):
    """与 list_docs 同款可见性：mixed=公开+自己的，mine=仅自己的，public=仅公开。"""
    uid = user['id'] if user else None
    if scope == 'mine':
        return " AND d.user_id=%s", [uid]
    # 封禁作者的公开笔记对外隐藏（与详情 can_view_doc 同口径）；
    # 用 NOT EXISTS 而不 join users，计数查询不用改结构
    not_banned = (" AND NOT EXISTS (SELECT 1 FROM users bu"
                  " WHERE bu.id=d.user_id AND bu.banned=1)")
    if scope == 'public':
        return " AND d.visibility='public'" + not_banned, []
    # 无主私密不放行（与详情 can_view_doc 同口径：私密无主仅 admin）
    if uid:
        return (" AND ((d.visibility='public'" + not_banned
                + ") OR d.user_id=%s)"), [uid]
    return " AND d.visibility='public'" + not_banned, []


def _clean_snippet(text):
    """摘要清洗：去图片/链接语法与 markdown 符号，压成单行纯文本。"""
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', text or '')
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'[#>*`~|]', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def make_excerpt(title, content, extracted_md, terms, ink_text=''):
    """命中词前后截取的摘要。
    优先 content，其次 extracted_md（导入文档的提取文本），再 ink
    （自己手写识别文本），最后 title；只命中科目时取正文开头。
    返回 (excerpt_html, excerpt_text, matched_in)，
    html 版先转义再把命中词包进 <mark>（前端 v-html 直接用，安全）。"""
    fields = [('content', content), ('extracted', extracted_md),
              ('ink', ink_text), ('title', title)]
    best_field, best_pos, best_term = None, -1, None
    for name, text in fields:
        if not text:
            continue
        low = text.lower()
        for t in terms:
            p = low.find(t.lower())
            if p >= 0:
                best_field, best_pos, best_term = name, p, t
                break
        if best_field:
            break
    if best_field is None:
        plain = _clean_snippet(content)[:EXCERPT_LEN]
        return html.escape(plain), plain, 'type'
    src = {'content': content, 'extracted': extracted_md,
           'ink': ink_text, 'title': title}[best_field]
    start = max(0, best_pos - 35)
    end = min(len(src), best_pos + len(best_term) + 105)
    window = src[start:end]
    if start > 0:
        window = '…' + window
    if end < len(src):
        window = window + '…'
    plain = _clean_snippet(window)
    # 高亮：先转义全文，再用一个正则同时包所有词（按词长倒序，长的先匹配）
    esc_terms = sorted({html.escape(t) for t in terms if t}, key=len, reverse=True)
    marked = html.escape(plain)
    if esc_terms:
        pat = re.compile('(' + '|'.join(re.escape(t) for t in esc_terms) + ')', re.I)
        marked = pat.sub(lambda m: '<mark>' + m.group(1) + '</mark>', marked)
    return marked, plain, best_field


def _shape_rows(rows, terms):
    """结果成型：excerpt / word_count / matched_in / score；全文 content 不进响应，
    content 只留纯文本摘要（列表预览、字数行直接复用），extracted_md 不返回。"""
    for r in rows:
        content = r.pop('content', None) or ''
        extracted = r.pop('extracted_md', None) or ''
        ink_text = r.pop('ink_text', None) or ''
        score = r.pop('_score', None)
        excerpt_html, excerpt_text, matched_in = make_excerpt(
            r.get('title') or '', content, extracted, terms, ink_text)
        r['excerpt'] = excerpt_html
        r['excerpt_text'] = excerpt_text
        r['matched_in'] = matched_in
        r['score'] = float(score) if score is not None else 0
        r['word_count'] = len(re.sub(r'\s', '', _clean_snippet(content)))
        r['content'] = excerpt_text
    return rows


def enrich_rows(cur, rows, user):
    """列表通用富化（与 list_docs 同款）：作者等级、我赞过/收藏过、preview_imgs。"""
    if not rows:
        return rows
    levels = author_levels(cur, [r.get('user_id') for r in rows])
    for r in rows:
        lv = levels.get(r.get('user_id'))
        if lv:
            r['author_level'] = lv['level']
            r['author_level_title'] = lv['title']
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
    if user:
        cur.execute("SELECT doc_id FROM note_likes WHERE user_id=%s", (user['id'],))
        liked_set = {x['doc_id'] for x in cur.fetchall()}
        cur.execute("SELECT doc_id FROM note_favorites WHERE user_id=%s", (user['id'],))
        faved_set = {x['doc_id'] for x in cur.fetchall()}
        for r in rows:
            r['liked_by_me'] = r['id'] in liked_set
            r['faved_by_me'] = r['id'] in faved_set
    # 章节归属标注（2026-12-29）：mixed/mine 结果里合集章节与散篇
    # 混排，此前行上没有任何标记，看不出是某本书的一章。补
    # series_id/series_title（散篇 None；一篇编进多本时取最先建的
    # 那本），界面可标「《合集名》的一章」或点进整本。
    ids = [r['id'] for r in rows if r.get('id') is not None]
    series_of = {}
    if ids:
        cur.execute(
            "SELECT si.doc_id AS doc_id, si.series_id AS series_id, "
            "s.title AS series_title FROM note_series_items si "
            "JOIN note_series s ON s.id = si.series_id "
            "WHERE si.doc_id IN (%s) ORDER BY si.series_id ASC"
            % ','.join(['%s'] * len(ids)), ids)
        for x in cur.fetchall():
            series_of.setdefault(x['doc_id'], x)
    for r in rows:
        hit = series_of.get(r.get('id'))
        r['series_id'] = hit['series_id'] if hit else None
        r['series_title'] = hit['series_title'] if hit else None
    return rows


def _ink_exists_sql(terms, ink_uid):
    """手写识别文本命中子句：只认搜索者自己的手写（ink_ocr.owner_user_id
    = ink_uid），公开笔记的批注不进别人搜索。返回 (sql, params)。"""
    pats = ['%' + _escape_like(t) + '%' for t in terms]
    conds = " AND ".join("io.text LIKE %s" for _ in pats)
    sql = ("EXISTS (SELECT 1 FROM ink_ocr io WHERE io.resource_id=d.id "
           "AND io.owner_user_id=%s AND " + conds + ")")
    return sql, [ink_uid] + pats


def _tag_exists_sql(terms):
    """标签名命中子句（2026-12-29）：搜标签名要能找到带该标签的笔记，
    此前只搜标题/正文/科目，标签只在标题正文出现才搜得到，点标签
    搜笔记会扑空。多词须在同一个标签名里全中。返回 (sql, params)。"""
    pats = ['%' + _escape_like(t) + '%' for t in terms]
    conds = " AND ".join("t.name LIKE %s" for _ in pats)
    sql = ("EXISTS (SELECT 1 FROM note_tags nt JOIN tags t ON t.id=nt.tag_id "
           "WHERE nt.note_id=d.id AND " + conds + ")")
    return sql, pats


def build_where(terms, bool_q, use_ft, vis_sql, vis_params, extra_sql, extra_params, ft_prefix='d', ink_uid=None):
    """WHERE 子句（不含 ORDER/LIMIT）：SELECT 与 COUNT 共用，保证总数与结果一致。
    ft_prefix：全文 MATCH 的表别名（docs 模式 'd'，resources 模式 'r'——
    A1 正文落点在 resources，resources 模式 MATCH 走 r.* 列配 ft_resources_body）；
    LIKE 兜底仍走 d.*（过渡形态下正文经 JOIN 可读，B4/B5 已立）。
    ink_uid 非空时，自己手写识别文本命中也算命中（多词须在同一块手写里
    全中，与正文多词 AND 同口径；LIKE 路按词 OR 进每词条件）。"""
    if use_ft:
        sql = (vis_sql + extra_sql
               + f" AND (MATCH({ft_prefix}.title, {ft_prefix}.content, {ft_prefix}.extracted_md, {ft_prefix}.type)"
               " AGAINST (%s IN BOOLEAN MODE)")
        params = vis_params + extra_params + [bool_q]
        if ink_uid:
            ink_sql, ink_params = _ink_exists_sql(terms, ink_uid)
            sql += " OR " + ink_sql
            params += ink_params
        tag_sql, tag_params = _tag_exists_sql(terms)
        sql += " OR " + tag_sql
        params += tag_params
        return sql + ")", params
    pats = ['%' + _escape_like(t) + '%' for t in terms]
    where_parts, where_params = [], []
    for p in pats:
        part = ("(d.title LIKE %s OR d.content LIKE %s"
                " OR d.extracted_md LIKE %s OR d.type LIKE %s")
        where_params += [p, p, p, p]
        if ink_uid:
            part += (" OR EXISTS (SELECT 1 FROM ink_ocr io "
                     "WHERE io.resource_id=d.id AND io.owner_user_id=%s "
                     "AND io.text LIKE %s)")
            where_params += [ink_uid, p]
        part += (" OR EXISTS (SELECT 1 FROM note_tags nt "
                 "JOIN tags t ON t.id=nt.tag_id "
                 "WHERE nt.note_id=d.id AND t.name LIKE %s)")
        where_params.append(p)
        where_parts.append(part + ")")
    return vis_sql + extra_sql + " AND " + " AND ".join(where_parts), vis_params + extra_params + where_params


def build_sql(terms, bool_q, use_ft, vis_sql, vis_params, extra_sql, extra_params, limit, use_res=False, ink_uid=None, offset=0):
    """拼搜索 SQL（可单独测试）：返回 (sql, params, engine)。
    use_ft=True 时用布尔全文（bool_q 为 '+词1 +词2'）；否则 LIKE 兜底。
    use_res=True 时走 resources 切读过渡形态（resources r JOIN docs d ON d.id=r.id，
    行集/可见性/排序以 resources 为准；LIKE 兜底仍走 d.* 的 docs 正文列，
    全文 MATCH 在 resources 模式走 r.*（A1 正文落点 + ft_resources_* 索引，
    索引未就绪时调用方 has_fulltext_res 返回 False 自动回落 LIKE），
    type 过滤仍走 join 下的 d.type 谓词——调用方须把 vis_sql/extra_sql 里
    user_id/visibility/folder_id 换成 r. 前缀，d.type 保持不动）。"""
    if use_res:
        select_head = RES_DOC_SELECT + ", d.content AS content, d.extracted_md AS extracted_md, "
        base_from = (" FROM resources r JOIN docs d ON d.id=r.id"
                     " LEFT JOIN users u ON r.user_id=u.id WHERE r.deleted_at IS NULL AND d.trashed_at IS NULL")
        order_tail = " ORDER BY _score DESC, r.updated_at DESC, r.id DESC LIMIT %s OFFSET %s"
    else:
        select_head = DOC_SELECT + ", d.content AS content, d.extracted_md AS extracted_md, "
        base_from = " FROM docs d LEFT JOIN users u ON d.user_id=u.id WHERE d.trashed_at IS NULL"
        order_tail = " ORDER BY _score DESC, d.updated_at DESC, d.id DESC LIMIT %s OFFSET %s"
    ft_prefix = 'r' if use_res else 'd'
    where_sql, where_params = build_where(terms, bool_q, use_ft, vis_sql, vis_params, extra_sql, extra_params, ft_prefix=ft_prefix, ink_uid=ink_uid)
    ink_select, ink_select_params = '', []
    if ink_uid:
        # 摘要用：自己在这篇上的全部手写识别文本拼起来（成型时 pop 掉）
        ink_select = ("(SELECT GROUP_CONCAT(io.text SEPARATOR '\\n') FROM ink_ocr io "
                      "WHERE io.resource_id=d.id AND io.owner_user_id=%s) AS ink_text, ")
        ink_select_params = [ink_uid]
    if use_ft:
        score_sql = (f"(MATCH({ft_prefix}.title) AGAINST (%s IN BOOLEAN MODE) * 10"
                     f" + MATCH({ft_prefix}.title, {ft_prefix}.content, {ft_prefix}.extracted_md, {ft_prefix}.type)"
                     " AGAINST (%s IN BOOLEAN MODE)")
        score_params = [bool_q, bool_q]
        if ink_uid:
            ink_sql, ink_params = _ink_exists_sql(terms, ink_uid)
            score_sql += f" + (CASE WHEN {ink_sql} THEN 2 ELSE 0 END)"
            score_params += ink_params
        score_sql += ") AS _score"
        sql = (select_head + ink_select + score_sql + base_from + where_sql + order_tail)
        return sql, ink_select_params + score_params + where_params + [limit, offset], 'fulltext'
    pats = ['%' + _escape_like(t) + '%' for t in terms]
    score_parts, score_params = [], []
    for p in pats:
        score_parts.append("(CASE WHEN d.title LIKE %s THEN 10 ELSE 0 END)")
        score_params.append(p)
        score_parts.append("(CASE WHEN d.content LIKE %s THEN 1 ELSE 0 END)")
        score_params.append(p)
        if ink_uid:
            score_parts.append(
                "(CASE WHEN EXISTS (SELECT 1 FROM ink_ocr io "
                "WHERE io.resource_id=d.id AND io.owner_user_id=%s "
                "AND io.text LIKE %s) THEN 2 ELSE 0 END)")
            score_params += [ink_uid, p]
    sql = (select_head + ink_select
           + "(" + " + ".join(score_parts) + ") AS _score"
           + base_from + where_sql
           + order_tail)
    return sql, ink_select_params + score_params + where_params + [limit, offset], 'like'


def run_search(conn, q, scope='mixed', user=None, type_filter='', folder_filter='', limit=DEFAULT_LIMIT, offset=0):
    """统一搜索入口。返回 (rows, engine, terms, total)，engine 为 'fulltext' 或 'like'，
    total 为全部命中数（不受 limit 截断）。
    folder_filter：数字 id=该文件夹及全部子夹内（与书房点父夹同口径），
    'root'=未分类，空=不过滤；文件夹不存在或不是本人的 → 返回空列表（不泄露）。"""
    terms = tokenize(q)
    if not terms:
        return [], 'like', [], 0
    limit = max(1, min(MAX_LIMIT, int(limit or DEFAULT_LIMIT)))
    offset = max(0, int(offset or 0))
    # 文件夹归属校验 + 展开子孙夹（与 list_docs 同款：搜父夹含子夹笔记）
    folder_ids, folder_root = None, False
    if folder_filter == 'root':
        folder_root = True
    elif folder_filter:
        try:
            folder_id = int(folder_filter)
        except (TypeError, ValueError):
            return [], 'like', terms, 0
        if not user:
            return [], 'like', terms, 0
        with conn.cursor() as fcur:
            folder_ids = descendant_folder_ids(fcur, user['id'], folder_id)
            if not folder_ids:
                return [], 'like', terms, 0

    with conn.cursor() as cur:
        vis_sql, vis_params = _visibility_sql(scope, user)
        extra_sql, extra_params = '', []
        if scope == 'public':
            # 章节不散列（2026-12-29）：公开搜索与广场信息流/热门词
            # 同口径，已编进合集的章节不一篇篇散在笔记区，整本走
            # 合集区一个入口；mine/mixed 照常（书房搜自己章节）。
            extra_sql += (" AND NOT EXISTS (SELECT 1 FROM "
                          "note_series_items si WHERE si.doc_id = d.id)")
        if type_filter:
            extra_sql += " AND d.type=%s"
            extra_params.append(type_filter)
        if folder_ids:
            extra_sql += " AND d.folder_id IN (%s)" % ','.join(['%s'] * len(folder_ids))
            extra_params.extend(folder_ids)
        elif folder_root:
            # 未分类含孤儿（2026-12-30 书房三走）：folder_id 指向已删/
            # 不属于本人的文件夹时，书房列表归未分类，搜索同口径，
            # 不许列表看得见、搜不到。resources 模式只换 folder_id 前缀，
            # d.user_id 在两模式下都有效（resources 模式 join 了 docs）。
            extra_sql += (" AND (d.folder_id IS NULL OR NOT EXISTS "
                          "(SELECT 1 FROM folders f WHERE f.id=d.folder_id "
                          "AND f.user_id=d.user_id))")
        use_res = use_resources()
        if use_res:
            # 切读（过渡形态）：行集/可见性/排序以 resources 为准；type 过滤是用户
            # 分类标签，仍走 join 下的 d.type 谓词（不许翻译成 resources.kind）。
            vis_sql = vis_sql.replace('d.', 'r.')
            extra_sql = extra_sql.replace('d.folder_id', 'r.folder_id')

        use_ft = has_fulltext_res(cur) if use_res else has_fulltext(cur)
        bool_q = None
        if use_ft:
            ft_terms = [t for t in (_bool_term(t) for t in terms) if t]
            # 单字词（ngram 默认二元切分搜不到）或全是运算符时，回落 LIKE
            if ft_terms and all(len(t) >= 2 for t in ft_terms):
                bool_q = ' +' + ' +'.join(ft_terms)
            else:
                use_ft = False

        # 手写可搜：登录且索引表在时，自己手写识别文本参与命中
        ink_uid = user['id'] if user and _has_ink_ocr(cur) else None
        sql, params, engine = build_sql(
            terms, bool_q, use_ft, vis_sql, vis_params, extra_sql, extra_params, limit,
            use_res=use_res, ink_uid=ink_uid, offset=offset)
        cur.execute(sql, params)
        rows = cur.fetchall()
        # 总数：同一份 WHERE，不带 ORDER/LIMIT
        where_sql, where_params = build_where(
            terms, bool_q, use_ft, vis_sql, vis_params, extra_sql, extra_params,
            ft_prefix='r' if use_res else 'd', ink_uid=ink_uid)
        if use_res:
            cur.execute("SELECT COUNT(*) AS c FROM resources r JOIN docs d ON d.id=r.id "
                        "WHERE r.deleted_at IS NULL AND d.trashed_at IS NULL" + where_sql, where_params)
        else:
            cur.execute("SELECT COUNT(*) AS c FROM docs d WHERE d.trashed_at IS NULL" + where_sql, where_params)
        total = (cur.fetchone() or {}).get('c', 0)
        # 富化要在成型之前做：preview_imgs 需要全文 content
        enrich_rows(cur, rows, user)
        _shape_rows(rows, terms)
        return rows, engine, terms, total
