-- 成就奖励账本（2026-12-11）：达成一档建一行 pending，领取时原子
-- pending->claimed 并走 point_logs(reason='achievement') 发知屿币；
-- UNIQUE(user_id, achievement_key, tier) 防重复建行/重复领取。
-- db.init_db() 里有等价 CREATE TABLE IF NOT EXISTS，两边对齐；本文件可重跑。
CREATE TABLE IF NOT EXISTS achievement_rewards (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    achievement_key VARCHAR(32) NOT NULL,
    tier TINYINT NOT NULL,
    coins INT NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'pending',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    claimed_at DATETIME NULL,
    UNIQUE KEY uq_ach_reward (user_id, achievement_key, tier),
    INDEX idx_ar_user (user_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
