-- AI 记忆自动抽取条目表（幂等）。pending 待确认不注入聊天，confirmed 才注入。
CREATE TABLE IF NOT EXISTS ai_memory_items (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    content VARCHAR(200) NOT NULL,
    category VARCHAR(16) NOT NULL DEFAULT 'fact',
    mem_key VARCHAR(64) NOT NULL DEFAULT '',
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    source VARCHAR(300) NOT NULL DEFAULT '',
    conflict_with BIGINT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_ai_mem_user_status (user_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
