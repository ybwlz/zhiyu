-- 专注暂停/恢复（2026-12-27）：paused_at 非空=暂停中，paused_total_sec
-- 为历次暂停累计秒。db.init_db() 同步幂等补列，本文件留痕；
-- 本地与生产均为 MariaDB，支持 ADD COLUMN IF NOT EXISTS，重复执行
-- 无副作用（2026-12-28 本地库重建时按文件名序全量补跑发现原写法
-- 在 init_db 已建列后报 Duplicate column，改为幂等写法）。
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS paused_at DATETIME NULL;
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS paused_total_sec INT NOT NULL DEFAULT 0;
