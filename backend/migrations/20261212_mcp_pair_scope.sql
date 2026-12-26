-- MCP 配对确认时选的文件夹范围：folder_ids JSON 列表，NULL=不限（存量不变）
ALTER TABLE mcp_pairings ADD COLUMN IF NOT EXISTS folder_ids TEXT NULL;
