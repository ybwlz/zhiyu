-- 崩溃报告入库（2026-12-28 可见性核真）：旧 /api/crash-report 落盘
-- backend/crash/*.txt 管理员看不到；改入库、仅站长在后台看/删。
-- init_db 同步建表，本文件供生产手动迁移留档，幂等。
CREATE TABLE IF NOT EXISTS crash_reports (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT DEFAULT NULL,
    title VARCHAR(255) NOT NULL DEFAULT '',
    body MEDIUMTEXT NOT NULL,
    ip VARCHAR(64) NOT NULL DEFAULT '',
    user_agent VARCHAR(255) NOT NULL DEFAULT '',
    byte_size INT NOT NULL DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    KEY idx_ip_created (ip, created_at),
    KEY idx_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
