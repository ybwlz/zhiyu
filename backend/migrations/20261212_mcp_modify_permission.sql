-- 2026-12-12 MCP 权限两档化（yao 定）：只读 / 可修改，可修改默认开
-- （新接入），存量接入保留原选择。db.py init_db 同步带此列，
-- 生产启动自动迁移；本文件供手工核对/补跑。
-- 注意：回填 UPDATE 只应在补列后跑一次，重复跑会复活用户关掉的权限。
ALTER TABLE mcp_tokens ADD COLUMN IF NOT EXISTS perm_modify TINYINT NOT NULL DEFAULT 0;
UPDATE mcp_tokens SET perm_modify=1 WHERE perm_draft=1 OR perm_publish=1;
