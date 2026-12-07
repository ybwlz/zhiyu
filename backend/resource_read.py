# -*- coding: utf-8 -*-
"""resources 切读开关（00 §3.6 迁移第 5 步，对账 30 步第 23 步段 2）。

切读开关：环境变量 RESOURCES_READ=1 开启切读，=0（默认）回 docs 读。
切回方法（一键）：把运行环境的 RESOURCES_READ 置 0（或删掉）后重启后端，
所有已切读路径立即回到原来的 FROM docs SQL——每个切读点的 else 分支
都是改动前的原 SQL，一字未动。

切读形态（见 resource_sync.py 头注释的再裁决）：
- (a) 纯元数据读（id/user_id/visibility/version/folder_id/计数）：直接读 resources，
  须加 `deleted_at IS NULL`（resources 软删，老表删除是硬删）。
- (b) DOC_SELECT 路径（详情/列表）：`resources r JOIN docs d ON d.id=r.id` 过渡形态——
  行集、可见性、排序以 resources 为准，docs 只补 content 与遗留列（slug/public_id/
  计数类/商城字段/format/type）。slug/public_id 查找仍走 docs（resources 无此二列），
  全文搜索仍走 docs（MATCH 在 docs.content 上）。
- (c) 写路径、DELETE、doc_versions 备份、quota_gc 等不在本批，仍走 docs。

测试可 monkeypatch 本模块的 USE_RESOURCES（use_resources() 每次调用都读它）。
"""
import os

USE_RESOURCES = os.environ.get('RESOURCES_READ', '0') == '1'


def use_resources():
    """本次读是否走 resources。"""
    return USE_RESOURCES
