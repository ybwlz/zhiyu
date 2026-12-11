-- 2026-12-12 MCP 扫码配对：agent 发起、用户确认、agent 领钥匙。
-- db.py init_db 同步带这张表，生产启动自动迁移；本文件供手工核对/补跑。
CREATE TABLE IF NOT EXISTS mcp_pairings (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_code VARCHAR(16) NOT NULL UNIQUE,
    device_secret_hash CHAR(64) NOT NULL UNIQUE,
    client_name VARCHAR(64) NOT NULL DEFAULT '未命名助手',
    perm_read TINYINT NOT NULL DEFAULT 1,
    perm_draft TINYINT NOT NULL DEFAULT 0,
    perm_publish TINYINT NOT NULL DEFAULT 0,
    perm_pets_submit TINYINT NOT NULL DEFAULT 0,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    user_id BIGINT NULL,
    token_id BIGINT NULL,
    ip_hash CHAR(64) NOT NULL DEFAULT '',
    expires_at DATETIME NOT NULL,
    decided_at DATETIME NULL,
    claimed_at DATETIME NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_mcp_pairing_ip (ip_hash, created_at),
    INDEX idx_mcp_pairing_status (status, expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
