-- 管理后台第六刀（2026-12-26）：管理员可隐藏合集
-- hidden=1 时广场合集列表不展示、非作者详情 404，章节笔记本身不动。
ALTER TABLE note_series ADD COLUMN IF NOT EXISTS hidden TINYINT NOT NULL DEFAULT 0;
