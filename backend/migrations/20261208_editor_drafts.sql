-- 2026-12-08 编辑器草稿机制（yao 2026-12-08 21:51 定案）
-- 背景：① 新建笔记先进草稿箱（note_drafts 独立表，与 docs 隔离，
--   点「完成」才转正进书房）；② 改已发布笔记先进草稿——复用
--   doc_drafts 扩三列：title=草稿标题、base_version=复制线上版时的
--   版本号（NULL=AI 草稿）、cover=草稿里改过的封面（NULL=没动过）。
-- 本文件幂等：已有表/列的库跑了是空操作。db.py 的 init_db 也带同一
-- 套建表/补列，两边都跑不冲突（生产 MySQL 5.7 无 IF NOT EXISTS 时
-- 先查 information_schema 再逐句执行，或直接靠 init_db 启动迁移）。
-- 应用：mysql -u root document < backend/migrations/20261208_editor_drafts.sql
CREATE TABLE IF NOT EXISTS note_drafts (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    title VARCHAR(255),
    content LONGTEXT,
    type VARCHAR(100),
    folder_id BIGINT DEFAULT NULL,
    cover VARCHAR(255),
    tags TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_user_updated (user_id, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
ALTER TABLE doc_drafts ADD COLUMN IF NOT EXISTS title VARCHAR(255) NULL COMMENT '用户编辑草稿的标题（AI 草稿为 NULL）';
ALTER TABLE doc_drafts ADD COLUMN IF NOT EXISTS base_version INT NULL COMMENT '草稿复制线上版时的版本号（NULL=AI 草稿）';
ALTER TABLE doc_drafts ADD COLUMN IF NOT EXISTS cover VARCHAR(255) NULL COMMENT '草稿里改过的封面（NULL=没动过，空串=清掉）';
