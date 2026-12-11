-- AI 助手宠物（2026-12-11）：成长值 + 喂养流水，outfit 为商城装扮预留。
-- init_db 同步幂等建表，本文件供生产手动迁移留痕。
CREATE TABLE IF NOT EXISTS pet_state (
    user_id BIGINT PRIMARY KEY,
    growth INT NOT NULL DEFAULT 0,
    outfit VARCHAR(64) NOT NULL DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS pet_feed_log (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    source VARCHAR(16) NOT NULL,
    amount INT NOT NULL DEFAULT 0,
    ref_key VARCHAR(64) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_pet_feed (user_id, source, ref_key),
    INDEX idx_pet_feed_user (user_id, id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
