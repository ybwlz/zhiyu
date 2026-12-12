# -*- coding: utf-8 -*-
"""resources 写重定向开关（00 §3.6 迁移，对账 30 步第 23 步片 4）。

写开关：环境变量 RESOURCES_WRITE=1 开启写重定向，=0（默认）回 docs 写。
与读开关 RESOURCES_READ 解耦，但部署口径上 RESOURCES_WRITE=1 必须与
RESOURCES_READ=1 同开（写只落 resources 后，读必须能从 resources 读到）。

- 开关 0（默认）：全部写路径与现状一字不变——写 docs 后调 resource_sync
  双写镜像到 resources。本模块的分支不被走到，行为零变化。
- 开关 1：写路径直接落 resources（28 列全量，归一化口径与
  resource_sync._sync_one 逐字一致），不再写 docs、不再调 sync。
  删除写 deleted_at=NOW() 软删；普通更新不碰 deleted_at；
  updated_at 由写路径显式传值（resources.updated_at 无 ON UPDATE，
  口径决定见 ~/workspace/tmp/resources-write-redirect-slice4-resume.md）。

切回方法（一键）：把运行环境的 RESOURCES_WRITE 置 0（或删掉）后重启
后端，所有写路径立即回到 docs 写 + 双写。

测试可 monkeypatch 本模块的 USE_RESOURCES_WRITE
（use_resources_write() 每次调用都读它）。
"""
import os
from datetime import datetime

from resource_sync import _kind_of

USE_RESOURCES_WRITE = os.environ.get('RESOURCES_WRITE', '0') == '1'

_VISIBILITIES = ('private', 'unlisted', 'public')

_INSERT_SQL = """
INSERT INTO resources
    (user_id, kind, title, visibility, folder_id, version,
     audit_status, origin_resource_id, allow_clone, origin_version,
     origin_title, origin_author, created_at, updated_at, deleted_at,
     type, slug, public_id, content, extracted_md, cover, hide_annotations,
     likes_count, favorites_count, comments_count, downloads_count,
     pinned_until, downloadable, price, preview_only, format, attachment,
     audit_reason)
VALUES (%s, %s, %s, %s, %s, 1, %s, %s, %s, %s, %s, %s, %s, %s, NULL,
        %s, %s, %s, %s, %s, %s, %s, 0, 0, 0, 0, NULL, %s, %s, %s, %s, %s, %s)
"""


def use_resources_write():
    """本次写是否直接落 resources。"""
    return USE_RESOURCES_WRITE


def _nn(value, default):
    return default if value is None else value


def insert_resource(cur, *, user_id, title, visibility='private', format='md',
                    type='', slug='', public_id=None, content='',
                    extracted_md=None, cover=None, hide_annotations=0,
                    folder_id=None, origin_resource_id=None, audit_status='',
                    allow_clone=1, origin_version=None, origin_title=None,
                    origin_author=None,
                    downloadable=1, price=0, preview_only=0, attachment=None,
                    audit_reason=None, created_at=None, updated_at=None):
    """在 resources 新建一行（写重定向模式的新建入口，五处 INSERT 共用）。

    归一化与 resource_sync._sync_one 逐字一致（title 截 255、visibility
    白名单外回 private、format 空回 'md'、计数 0、0/1 标志位 None 才回
    默认——不许用 `or` 冲掉合法的 0）。created_at/updated_at 显式传值
    （resources 两列均无 DEFAULT）。user_id 为空直接抛错：resources.user_id
    NOT NULL，新建入口不许像双写那样静默跳过无主行。
    返回新行 id（cur.lastrowid）。
    """
    if user_id is None:
        raise ValueError('insert_resource: user_id 不能为空（无主笔记不许静默跳过）')
    fmt = format or 'md'
    vis = visibility if visibility in _VISIBILITIES else 'private'
    now = datetime.now()
    created = created_at if created_at is not None else now
    updated = updated_at if updated_at is not None else created
    cur.execute(_INSERT_SQL, (
        user_id, _kind_of(fmt), (title or '')[:255], vis, folder_id,
        audit_status or '', origin_resource_id, _nn(allow_clone, 1),
        origin_version, origin_title, origin_author, created, updated,
        type or '', slug or '', public_id, content or '', extracted_md,
        cover, _nn(hide_annotations, 0), _nn(downloadable, 1),
        _nn(price, 0), _nn(preview_only, 0), fmt, attachment, audit_reason,
    ))
    return cur.lastrowid
