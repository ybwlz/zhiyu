-- 专注重做（2026-12-10）：专注与笔记脱钩 + 分类 + 全年统计。
-- focus_categories：每人一份的专注分类（接口首次读取时种预置五类：
-- 背单词 / 网课 / 刷题 / 看书 / 写作业，可自建、改名、删）。
-- focus_sessions 加 category_id + category_name 快照：删分类不丢历史，
-- 改名时接口同步刷快照。db.init_db() 里有等价的幂等建表/加列，两边对齐。

CREATE TABLE IF NOT EXISTS focus_categories (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    name VARCHAR(32) NOT NULL,
    sort_order INT NOT NULL DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_fc_user_name (user_id, name),
    INDEX idx_fc_user (user_id, sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS category_id BIGINT NULL;
ALTER TABLE focus_sessions ADD COLUMN IF NOT EXISTS category_name VARCHAR(32) NULL;
