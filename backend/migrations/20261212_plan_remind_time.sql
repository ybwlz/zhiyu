-- 2026-12-12 计划自设提醒时间：plans 增加 remind_time（空=沿用截止日默认提醒）。
-- db.py init_db 同步带这一列，生产启动会自动迁移；本文件供手工核对/补跑。
ALTER TABLE plans ADD COLUMN IF NOT EXISTS remind_time DATETIME NULL;
