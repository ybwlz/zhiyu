-- 网页群聊走查（2026-12-27）：群公告
ALTER TABLE chat_groups ADD COLUMN IF NOT EXISTS announcement TEXT NULL;
