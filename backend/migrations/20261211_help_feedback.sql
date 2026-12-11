-- 帮助与反馈（2026-12-11）：意见反馈表，游客可交（user_id 可空），
-- 带设备/版本/可选崩溃日志，管理员后台可查可改状态。
CREATE TABLE IF NOT EXISTS user_feedback (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT DEFAULT NULL,
    category VARCHAR(32) NOT NULL DEFAULT 'other',
    content VARCHAR(2000) NOT NULL,
    contact VARCHAR(128) NOT NULL DEFAULT '',
    device_info VARCHAR(255) NOT NULL DEFAULT '',
    app_version VARCHAR(64) NOT NULL DEFAULT '',
    crash_log MEDIUMTEXT DEFAULT NULL,
    ip VARCHAR(64) NOT NULL DEFAULT '',
    status VARCHAR(16) NOT NULL DEFAULT 'new',
    handled_by BIGINT DEFAULT NULL,
    handled_at DATETIME DEFAULT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    KEY idx_status_created (status, created_at),
    KEY idx_user_created (user_id, created_at),
    KEY idx_ip_created (ip, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
