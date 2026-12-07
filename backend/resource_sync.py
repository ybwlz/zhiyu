# -*- coding: utf-8 -*-
"""docs → resources 双写（00 产品规划 §3.5/§3.6 迁移第 1 步：建新表 + 双写，
老表继续服务）。

迁移第 5–6 步再裁决（2026-12-07，对账 30 步第 23 步段 1，结论先于动手）：
- note_contents 不建：Delta 正文 + md_cache 与正文改 Delta 绑定（未做）；
  本批 resources 无 content 列，正文仍从 docs 取。
- paper_pages 不建：归第 27 步（PDF→纸，未做）；kind='paper' 的行本批只有元数据，无页表。
- 新 annotations 表不建：依赖编辑器输出稳定 block_id（00 §3.6 第 4 步，高风险）；
  编辑器目前不输出稳定 block id；步骤 4 绝不在本批顺手做（需逐篇校验）。
- 切读只做 resources 本体：步骤 3（迁手写）/步骤 4（迁批注锚点）不在本批。
- 新增限制（实测发现）：resources 缺 DOC_SELECT 所需列（content/slug/public_id/
  计数类 likes/favorites/comments/downloads/pinned_until/商城 downloadable/price/
  preview_only/attachment/cover/format 与 type 分类），纯 `FROM resources` 切读对
  详情/列表/搜索不可行。本批切读分两形态：(a) 纯元数据读（id/user_id/visibility/
  version/folder_id/计数）直接读 resources；(b) 详情/列表等 DOC_SELECT 路径用
  `resources JOIN docs` 过渡形态——行集、可见性、排序以 resources 为准，docs 只补
  content 与遗留列；待 note_contents 与遗留列迁移落地后再去 join。
- 切回：环境变量 RESOURCES_READ=1 开启切读，=0（默认）回 docs 读；见 resource_read.py。

映射约定：
- resources.id == docs.id。第二批已确立此约定：ink_strokes.resource_id 与
  ai_tasks.input_ref 里的 resource_id 存的本来就是 docs.id。
- kind（§3.6）：docs.format='md' → 'note'；'pdf'/'xlsx' → 'paper'；
  其余附件格式（图片/压缩包/docx 等）按 §3.1「文件 = 纯附件」归 'file'。
- title/visibility/folder_id/version/created_at/updated_at 原样同步；
  origin_resource_id ← docs.origin_id（克隆来源，§3.4）；
  audit_status 原样拷贝（docs 的 ''/'approved'/'pending'/'blocked' 不做语义翻译，
  保持无损；resources 列默认 'pass' 仅对未来原生建行生效）。
- allow_clone/cover_file_id/content_size 在 docs 无对应来源（cover 是路径不是
  file id，files 表尚未接上传逻辑），双写不碰，保留列默认值。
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
     audit_status, origin_resource_id, created_at, updated_at, deleted_at)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL)
ON DUPLICATE KEY UPDATE
    user_id=VALUES(user_id), kind=VALUES(kind), title=VALUES(title),
    visibility=VALUES(visibility), folder_id=VALUES(folder_id),
    version=VALUES(version), audit_status=VALUES(audit_status),
    origin_resource_id=VALUES(origin_resource_id),
    created_at=VALUES(created_at), updated_at=VALUES(updated_at),
    deleted_at=NULL
"""

_SELECT_SQL = """
SELECT id, user_id, title, visibility, folder_id, version, audit_status,
       origin_id, format, created_at, updated_at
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
    cur.execute(_UPSERT_SQL, (
        row['id'], row['user_id'], _kind_of(row.get('format')),
        (row.get('title') or '')[:255], visibility, row.get('folder_id'),
        row.get('version') or 1, row.get('audit_status') or '',
        row.get('origin_id'), row.get('created_at'), row.get('updated_at'),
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
