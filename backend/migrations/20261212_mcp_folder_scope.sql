-- MCP 令牌文件夹作用域：folder_ids JSON 列表，NULL=不限（存量不变）
ALTER TABLE mcp_tokens ADD COLUMN IF NOT EXISTS folder_ids TEXT NULL;
