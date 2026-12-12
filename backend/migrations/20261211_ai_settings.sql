-- 2026-12-11 AI 设置与自带密钥：用户级模型选择/联网开关/BYOK 加密密钥。
-- db.py init_db 同步建表，生产启动自动迁移；本文件供手工核对/补跑。
CREATE TABLE IF NOT EXISTS user_ai_settings (
    user_id BIGINT PRIMARY KEY,
    model_id VARCHAR(64) NOT NULL DEFAULT 'deepseek-v4-flash',
    web_search_enabled TINYINT NOT NULL DEFAULT 1,
    byok_key_enc TEXT NULL,
    byok_key_tail VARCHAR(8) NULL,
    byok_enabled TINYINT NOT NULL DEFAULT 0,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
