-- 专注暂停/恢复（2026-12-27）：paused_at 非空=暂停中，paused_total_sec
-- 为历次暂停累计秒。db.init_db() 同步幂等补列，本文件留痕；
-- MySQL 无 ADD COLUMN IF NOT EXISTS，重复执行报 Duplicate column 属正常。
ALTER TABLE focus_sessions ADD COLUMN paused_at DATETIME NULL;
ALTER TABLE focus_sessions ADD COLUMN paused_total_sec INT NOT NULL DEFAULT 0;
