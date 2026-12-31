-- 复习历史（2026-12-31 学习遗留二）：连续天数不被
-- review_schedule.last_reviewed_at 单字段覆盖；与 db.init_db 同定义。
CREATE TABLE IF NOT EXISTS review_log (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    doc_id BIGINT NOT NULL,
    grade VARCHAR(16) NOT NULL DEFAULT '',
    reviewed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_user_time (user_id, reviewed_at),
    KEY idx_user_doc (user_id, doc_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
