-- MCP 破坏性确认接调用方（2026-12-12）：删除类工具先建 pending 记录、
-- 用户在 App 批准才执行。init_db 同口径补列，此文件供手动迁移/核对。
-- MySQL 无 ADD COLUMN IF NOT EXISTS，重复跑会报错，属正常（init_db 幂等）。
ALTER TABLE mcp_confirmations ADD COLUMN user_id BIGINT NULL;
ALTER TABLE mcp_confirmations ADD COLUMN client_name VARCHAR(64) NOT NULL DEFAULT '';
ALTER TABLE mcp_confirmations ADD COLUMN summary VARCHAR(255) NOT NULL DEFAULT '';
ALTER TABLE mcp_confirmations ADD COLUMN expires_at DATETIME NULL;
ALTER TABLE mcp_confirmations MODIFY token_id BIGINT NULL;
CREATE INDEX idx_mcp_conf_user ON mcp_confirmations (user_id, status);
