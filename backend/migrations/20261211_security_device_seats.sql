-- 安全红线（2026-12-11）：设备席位每类只许 1 个 + 踢旧提醒墓碑
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS device_category VARCHAR(16) NULL;
ALTER TABLE tokens ADD COLUMN IF NOT EXISTS browser_id VARCHAR(64) NULL;
CREATE TABLE IF NOT EXISTS revoked_tokens (
    token_hash CHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL,
    reason VARCHAR(255) NOT NULL,
    expires_at DATETIME NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
