-- 2026-12-08 写重定向第一片（对账 30 步第 23 步，路线 A）：resources 补齐 18 列
-- 背景：docs 共 28 列，resources 只有 15 列，缺 18 列（type/slug/public_id/
-- content/extracted_md/cover/hide_annotations/四计数/pinned_until/商城三列
-- downloadable/price/preview_only/format/attachment/audit_reason；
-- origin_id 已改名映射到 origin_resource_id，不算缺口）。写路径重定向到
-- resources 之前必须先补齐列（方案 resources-write-redirect-plan.md §2.2/§3
-- 第 1 步）。本迁移只加列：不加索引、不改任何现有列、不动数据；写路径仍
-- docs 先行、双写不停、读路径不动（均属后续片）。
-- 列定义与 docs 实际（SHOW COLUMNS）逐列一致：类型/可空/默认值照抄。
-- slug/public_id 本片不加 UNIQUE：存量行补列时取隐含默认值会撞唯一键，
-- 按方案推迟到回填 + 全量逐行校验通过后另行加。
-- 应用：mysql -u root document < backend/migrations/20261208_resources_full_columns.sql
-- IF NOT EXISTS：重复执行不报错（MariaDB 支持，与 20261207/20261208 迁移同风格）。
ALTER TABLE resources ADD COLUMN IF NOT EXISTS type VARCHAR(100) NOT NULL COMMENT '用户分类标签（如中学公式），与 kind 无对应关系';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS slug VARCHAR(255) NOT NULL COMMENT '对外 URL 键（生成逻辑不变，唯一索引回填校验后另加）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS public_id VARCHAR(16) NULL COMMENT '对外 URL 键（唯一索引回填校验后另加）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS content LONGTEXT NOT NULL COMMENT '正文（路线 A 落点：直接挂 resources）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS extracted_md LONGTEXT NULL COMMENT '导入 md 原文 / 手写 OCR 区块';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS cover VARCHAR(255) NULL COMMENT '封面路径字符串（与 cover_file_id 的文件 id 语义不同，不可混用）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS hide_annotations TINYINT(1) NOT NULL DEFAULT 0 COMMENT '隐藏批注（分歧 #9 防线 2）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS likes_count INT NOT NULL DEFAULT 0 COMMENT '点赞计数（docs bump 同步）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS favorites_count INT NOT NULL DEFAULT 0 COMMENT '收藏计数（docs bump 同步）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS comments_count INT NOT NULL DEFAULT 0 COMMENT '评论计数（docs bump 同步）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS downloads_count INT NOT NULL DEFAULT 0 COMMENT '下载计数（docs bump 同步）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS pinned_until DATETIME NULL COMMENT '知屿币兑换置顶到期时间';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS downloadable TINYINT NOT NULL DEFAULT 1 COMMENT '商城：可下载';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS price INT NOT NULL DEFAULT 0 COMMENT '商城：价格（知屿币）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS preview_only TINYINT NOT NULL DEFAULT 0 COMMENT '商城：仅预览';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS format VARCHAR(16) NOT NULL DEFAULT 'md' COMMENT '原始格式（kind 由其派生）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS attachment VARCHAR(255) NULL COMMENT '附件相对路径';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS audit_reason VARCHAR(255) NULL COMMENT '审核驳回原因，跟随 audit_status';
