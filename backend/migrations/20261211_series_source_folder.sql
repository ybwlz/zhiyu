-- 文件夹与合集打通（2026-12-11）：合集记住来源文件夹。
-- note_series.source_folder_id：由「文件夹发布为合集」或存量合集认领同名
-- 文件夹时写入；手动新建/整套上传的合集为 NULL。只加一列一索引，不动
-- 文件夹与合集各自的数据。db.init_db() 里有等价幂等加列，两边对齐。
-- 生产 MySQL 5.7 不支持 ADD COLUMN IF NOT EXISTS，本文件只跑一次；
-- 重跑报 Duplicate column 属正常（init_db 已加过时跳过本文件即可）。
ALTER TABLE note_series ADD COLUMN IF NOT EXISTS source_folder_id BIGINT NULL;
CREATE INDEX IF NOT EXISTS idx_series_source_folder ON note_series (source_folder_id);
