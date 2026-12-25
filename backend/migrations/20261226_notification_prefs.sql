-- 2026-12-26 通知偏好：每用户一行 JSON（类别开关，默认全开、无行=全开）。
-- db.py init_db 同步建表，生产启动自动迁移；本文件供手工核对/补跑（幂等）。
CREATE TABLE IF NOT EXISTS user_notification_prefs (
    user_id BIGINT PRIMARY KEY,
    prefs TEXT NOT NULL,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
