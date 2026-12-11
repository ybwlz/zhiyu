-- 闪卡分组（2026-12-12）：deck 为用户自起组名，空串=未分组。
-- init_db 已幂等补列，本文件供部署核对；重复执行会报列已存在，属正常。
ALTER TABLE flashcards ADD COLUMN IF NOT EXISTS deck VARCHAR(60) NOT NULL DEFAULT '';
