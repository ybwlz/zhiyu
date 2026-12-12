-- 2026-12-12 随手记收件箱第一片：memo_items 碎片表（inbox/archived）。
-- db.py init_db 同步带这张表，生产启动会自动迁移；本文件供手工核对/补跑，幂等。
CREATE TABLE IF NOT EXISTS memo_items (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    content TEXT NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'inbox',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_user_status_created (user_id, status, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
