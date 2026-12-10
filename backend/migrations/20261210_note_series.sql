-- 广场系列（2026-12-10）：文章按套系成书。
-- 只加新表，不改旧表。系列 = 一本书：作者把自己已公开的文章编成带顺序的
-- 目录（note_series_items 只存归属与顺序）；章节可见性实时按文章当前
-- visibility 判，文章转私密后游客侧自动消失。
CREATE TABLE IF NOT EXISTS note_series (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    user_id BIGINT NOT NULL,
    title VARCHAR(120) NOT NULL,
    cover VARCHAR(255) NULL,
    description TEXT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS note_series_items (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    series_id BIGINT NOT NULL,
    doc_id BIGINT NOT NULL,
    sort_order INT NOT NULL DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_series_doc (series_id, doc_id),
    KEY idx_series (series_id, sort_order)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
