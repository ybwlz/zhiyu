-- 2026-12-27 消息置顶/免打扰/撤回：db.py init_db 同步建表补列，
-- 生产启动自动迁移；本文件供手工核对/补跑（幂等）。
CREATE TABLE IF NOT EXISTS conversation_prefs (
    user_id BIGINT NOT NULL,
    scope VARCHAR(16) NOT NULL,
    target_id BIGINT NOT NULL,
    pinned TINYINT NOT NULL DEFAULT 0,
    muted TINYINT NOT NULL DEFAULT 0,
    pinned_at DATETIME NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, scope, target_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS recalled_at DATETIME NULL;
ALTER TABLE group_messages ADD COLUMN IF NOT EXISTS recalled_at DATETIME NULL;
