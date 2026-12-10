-- 2026-12-11 登录态维护：tokens 增加公开 session_id 与设备元数据。
-- db.py init_db 同步带这些列，生产启动会自动迁移；本文件供手工核对/补跑。
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS session_id CHAR(36) NULL;
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS device_name VARCHAR(80) NULL;
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS platform VARCHAR(32) NULL;
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS user_agent VARCHAR(255) NULL;
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS ip_address VARCHAR(64) NULL;
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS last_seen_at DATETIME NULL;
UPDATE tokens SET session_id=UUID() WHERE session_id IS NULL OR session_id='';
-- 若索引已存在，MySQL 会报错；init_db 里用 try/except 包裹同一步。
CREATE UNIQUE INDEX IF NOT EXISTS uq_tokens_session_id ON tokens(session_id);
