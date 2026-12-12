# -*- coding: utf-8 -*-
"""docs → resources 双写（00 产品规划 §3.5/§3.6 迁移第 1 步：建新表 + 双写，
老表继续服务）。

迁移第 5–6 步再裁决（2026-12-07，对账 30 步第 23 步段 1，结论先于动手）：
- note_contents 不建：Delta 正文 + md_cache 与正文改 Delta 绑定（未做）。
  写重定向路线 A 已定正文落点为 A1（直接挂 resources.content）：第一片
  （2026-12-08）已给 resources 补齐 content 等 18 列（迁移
  20261208_resources_full_columns.sql）且双写一并同步；读路径仍从 docs
  取正文（去 join 属写重定向后续片），本片不改任何读路径。
- paper_pages 不建：归第 27 步（PDF→纸，未做）；kind='paper' 的行本批只有元数据，无页表。
- 新 annotations 表不建：依赖编辑器输出稳定 block_id（00 §3.6 第 4 步，高风险）；
  编辑器目前不输出稳定 block id；步骤 4 绝不在本批顺手做（需逐篇校验）。
- 切读只做 resources 本体：步骤 3（迁手写）/步骤 4（迁批注锚点）不在本批。
- 切读分两形态：(a) 纯元数据读（id/user_id/visibility/version/folder_id）
  直接读 resources；(b) 详情/列表等 DOC_SELECT 路径用 `resources JOIN docs`
  过渡形态——行集、可见性、排序以 resources 为准，docs 只补遗留列。
  18 列已于写重定向第一片补齐并双写同步（见上），去 join 随写重定向
  后续片逐处做，本片读路径一字未动。
- 切回：环境变量 RESOURCES_READ=1 开启切读，=0（默认）回 docs 读；见 resource_read.py。

映射约定：
- resources.id == docs.id。第二批已确立此约定：ink_strokes.resource_id 与
  ai_tasks.input_ref 里的 resource_id 存的本来就是 docs.id。
- kind（§3.6）：docs.format='md' → 'note'；'pdf'/'xlsx' → 'paper'；
  其余附件格式（图片/压缩包/docx 等）按 §3.1「文件 = 纯附件」归 'file'。
- title/visibility/folder_id/version/created_at/updated_at 原样同步；
  写重定向第一片起，type/slug/public_id/content/extracted_md/cover/
  hide_annotations/四计数/pinned_until/商城三列/format/attachment/
  audit_reason 共 18 列一并原样同步（计数列自此随每次双写对齐——注意
  bump_doc_count 本身不调 sync，计数在下一次该 doc 的双写时才对齐，
  与本片之前“计数从不同步”相比是收敛不是根除，根除靠写重定向）；
  origin_resource_id ← docs.origin_id（克隆来源，§3.4）；
  audit_status 原样拷贝（docs 的 ''/'approved'/'pending'/'blocked' 不做语义翻译，
  保持无损；resources 列默认 'pass' 仅对未来原生建行生效）。
- allow_clone/origin_version/origin_title/origin_author 自克隆三规矩批
  （2026-12-12）起 docs 有对应列，一并双写；cover_file_id/content_size
  在 docs 无对应来源，双写不碰，保留列默认值。
- docs 删除 → resources 软删（deleted_at=NOW()），行保留。

纪律：双写失败不阻断主写。每次同步用 SAVEPOINT 包裹，失败回滚到 savepoint
并 logger.exception，主事务照常提交。调用方须在 docs 写完、conn.commit()
之前、同一连接内调用（能看到自己未提交的写入）。
"""
import logging

logger = logging.getLogger(__name__)

_KIND_BY_FORMAT = {'md': 'note', 'pdf': 'paper', 'xlsx': 'paper'}
_VISIBILITIES = ('private', 'unlisted', 'public')

_UPSERT_SQL = """
INSERT INTO resources
    (id, user_id, kind, title, visibility, folder_id, version,
     audit_status, origin_resource_id, allow_clone, origin_version,
     origin_title, origin_author, created_at, updated_at, deleted_at,
     trashed_at,
     type, slug, public_id, content, extracted_md, cover, hide_annotations,
     likes_count, favorites_count, comments_count, downloads_count,
     pinned_until, downloadable, price, preview_only, format, attachment,
     audit_reason)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
        %s, %s, %s,
        %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
ON DUPLICATE KEY UPDATE
    user_id=VALUES(user_id), kind=VALUES(kind), title=VALUES(title),
    visibility=VALUES(visibility), folder_id=VALUES(folder_id),
    version=VALUES(version), audit_status=VALUES(audit_status),
    origin_resource_id=VALUES(origin_resource_id),
    allow_clone=VALUES(allow_clone), origin_version=VALUES(origin_version),
    origin_title=VALUES(origin_title), origin_author=VALUES(origin_author),
    created_at=VALUES(created_at), updated_at=VALUES(updated_at),
    deleted_at=VALUES(deleted_at), trashed_at=VALUES(trashed_at),
    type=VALUES(type), slug=VALUES(slug), public_id=VALUES(public_id),
    content=VALUES(content), extracted_md=VALUES(extracted_md),
    cover=VALUES(cover), hide_annotations=VALUES(hide_annotations),
    likes_count=VALUES(likes_count), favorites_count=VALUES(favorites_count),
    comments_count=VALUES(comments_count),
    downloads_count=VALUES(downloads_count), pinned_until=VALUES(pinned_until),
    downloadable=VALUES(downloadable), price=VALUES(price),
    preview_only=VALUES(preview_only), format=VALUES(format),
    attachment=VALUES(attachment), audit_reason=VALUES(audit_reason)
"""

_SELECT_SQL = """
SELECT id, user_id, title, visibility, folder_id, version, audit_status,
       origin_id, allow_clone, origin_version, origin_title, origin_author,
       format, created_at, updated_at, trashed_at,
       type, slug, public_id, content, extracted_md, cover, hide_annotations,
       likes_count, favorites_count, comments_count, downloads_count,
       pinned_until, downloadable, price, preview_only, attachment, audit_reason
FROM docs WHERE id=%s
"""


def _kind_of(fmt):
    return _KIND_BY_FORMAT.get((fmt or 'md').strip().lower(), 'file')


def _sync_one(cur, doc_id):
    cur.execute(_SELECT_SQL, (doc_id,))
    row = cur.fetchone()
    if not row:
        # docs 已删（或从未存在）：resources 软删，幂等
        cur.execute(
            "UPDATE resources SET deleted_at=NOW() WHERE id=%s AND deleted_at IS NULL",
            (doc_id,))
        return
    if row.get('user_id') is None:
        # resources.user_id NOT NULL；无主系统笔记无法映射，跳过并留痕
        # （生产现状 user_id 无空值；init_db 启动时也会把无主笔记归给首个 admin）
        logger.warning('[resource_sync] doc_id=%s user_id 为空，跳过双写', doc_id)
        print(f'[resource_sync] doc_id={doc_id} user_id 为空，跳过双写')
        return
    visibility = row.get('visibility')
    if visibility not in _VISIBILITIES:
        visibility = 'private'
    # 写重定向第一片（20261208）起，18 个补齐列一并原样同步。
    # 注意：downloadable/preview_only/hide_annotations 是 0/1 标志位，
    # 不许写 `or 默认值`（会把合法的 0 冲成默认），None 才回默认。
    def _nn(value, default):
        return default if value is None else value

    cur.execute(_UPSERT_SQL, (
        row['id'], row['user_id'], _kind_of(row.get('format')),
        (row.get('title') or '')[:255], visibility, row.get('folder_id'),
        row.get('version') or 1, row.get('audit_status') or '',
        row.get('origin_id'), _nn(row.get('allow_clone'), 1),
        row.get('origin_version'), row.get('origin_title'),
        row.get('origin_author'), row.get('created_at'), row.get('updated_at'),
        # 回收站（2026-12-11）：trashed_at 透传，deleted_at 跟着它走
        # （在回收站=切读隐藏）；不透传的话同步一次就把回收站笔记复活。
        row.get('trashed_at'), row.get('trashed_at'),
        row.get('type') or '', row.get('slug') or '', row.get('public_id'),
        row.get('content') or '', row.get('extracted_md'), row.get('cover'),
        _nn(row.get('hide_annotations'), 0), _nn(row.get('likes_count'), 0),
        _nn(row.get('favorites_count'), 0), _nn(row.get('comments_count'), 0),
        _nn(row.get('downloads_count'), 0), row.get('pinned_until'),
        _nn(row.get('downloadable'), 1), _nn(row.get('price'), 0),
        _nn(row.get('preview_only'), 0), row.get('format') or 'md',
        row.get('attachment'), row.get('audit_reason'),
    ))


def sync_doc(cur, doc_id):
    """把一篇 docs 的当前状态同步到 resources（新建/更新/删除后都调这一个）。
    失败只记日志、回滚 savepoint，绝不抛给调用方。返回是否成功。"""
    try:
        cur.execute("SAVEPOINT resource_sync")
        _sync_one(cur, doc_id)
        cur.execute("RELEASE SAVEPOINT resource_sync")
        return True
    except Exception:
        logger.exception('[resource_sync] 双写失败 doc_id=%s（主写不受影响）', doc_id)
        print(f'[resource_sync] 双写失败 doc_id={doc_id}（主写不受影响）')
        try:
            cur.execute("ROLLBACK TO SAVEPOINT resource_sync")
        except Exception:
            pass
        return False


def sync_docs(cur, doc_ids):
    """批量版（AI 批量移文件夹等）。逐篇独立 savepoint，一篇失败不连累其余。"""
    ok = 0
    for doc_id in doc_ids or []:
        if sync_doc(cur, doc_id):
            ok += 1
    return ok


def sync_user_docs_deleted(cur, user_id):
    """删用户时批量软删其全部 resources（与 DELETE FROM docs WHERE user_id=%s 配对）。"""
    try:
        cur.execute("SAVEPOINT resource_sync")
        cur.execute(
            "UPDATE resources SET deleted_at=NOW() WHERE user_id=%s AND deleted_at IS NULL",
            (user_id,))
        cur.execute("RELEASE SAVEPOINT resource_sync")
        return True
    except Exception:
        logger.exception('[resource_sync] 批量软删失败 user_id=%s（主写不受影响）', user_id)
        print(f'[resource_sync] 批量软删失败 user_id={user_id}（主写不受影响）')
        try:
            cur.execute("ROLLBACK TO SAVEPOINT resource_sync")
        except Exception:
            pass
        return False
