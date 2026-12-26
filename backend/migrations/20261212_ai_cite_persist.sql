-- AI 回答「依据」引用随会话持久化：消息加 citations 列（JSON 数组）。
-- 旧消息为 NULL，重开旧会话如实不挂引用、不回填（当时没存就编不出来）。
-- IF NOT EXISTS 幂等（MariaDB 支持，与 20261207 起的迁移同风格）：
-- init_db 已建列时跑本文件是空操作，全新库 init_db+migrations 链不断。
ALTER TABLE ai_session_messages ADD COLUMN IF NOT EXISTS citations TEXT NULL;
