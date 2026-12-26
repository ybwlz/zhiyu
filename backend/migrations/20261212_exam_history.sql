-- 考试历史（2026-12-12）：一场考试一行 exam_sessions，逐题作答靠
-- question_attempts.exam_session_id 挂回来（NULL=平时练习，存量不变）。
-- init_db 里有同口径建表/条件加列，部署自动补；本文件供手动迁移留档。
CREATE TABLE IF NOT EXISTS exam_sessions (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    total_count INT NOT NULL,
    duration_sec INT NOT NULL DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_exam_user_created (user_id, created_at, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
ALTER TABLE question_attempts ADD COLUMN IF NOT EXISTS exam_session_id BIGINT NULL;
CREATE INDEX IF NOT EXISTS idx_attempt_exam_session ON question_attempts (exam_session_id);
