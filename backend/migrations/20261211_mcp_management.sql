-- 2026-12-11 MCP 管理面：权限逐项开关 + 调用审计。
-- db.py init_db 同步带这些列/表，生产启动自动迁移；本文件供手工核对/补跑。
-- 注意：下面两条回填 UPDATE 只应在补列后跑一次（init_db 只在补列成功时跑），
-- 之后开关与 scopes 同步写，重复回填会把用户关掉的权限复活。
ALTER TABLE mcp_tokens ADD COLUMN IF NOT EXISTS perm_read TINYINT NOT NULL DEFAULT 1;
ALTER TABLE mcp_tokens ADD COLUMN IF NOT EXISTS perm_draft TINYINT NOT NULL DEFAULT 0;
ALTER TABLE mcp_tokens ADD COLUMN IF NOT EXISTS perm_publish TINYINT NOT NULL DEFAULT 0;
UPDATE mcp_tokens SET perm_draft=1 WHERE scopes LIKE '%notes:write%';
UPDATE mcp_tokens SET perm_read=0 WHERE scopes NOT LIKE '%notes:read%';
CREATE TABLE IF NOT EXISTS mcp_audit_logs (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    token_id BIGINT NULL,
    client_name VARCHAR(64) NOT NULL DEFAULT '',
    tool_name VARCHAR(64) NOT NULL,
    success TINYINT NOT NULL DEFAULT 1,
    duration_ms INT NOT NULL DEFAULT 0,
    args_summary VARCHAR(255) NOT NULL DEFAULT '',
    error_summary VARCHAR(255) NOT NULL DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_mcp_audit_user (user_id, created_at),
    INDEX idx_mcp_audit_token (token_id, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
