-- AI 回答「依据」引用随会话持久化：消息加 citations 列（JSON 数组）。
-- 旧消息为 NULL，重开旧会话如实不挂引用、不回填（当时没存就编不出来）。
-- MySQL/MariaDB 无 ADD COLUMN IF NOT EXISTS 通用写法，重复执行报错可忽略；
-- init_db 里同款 try/except 补列，部署自动生效。
ALTER TABLE ai_session_messages ADD COLUMN citations TEXT NULL;
