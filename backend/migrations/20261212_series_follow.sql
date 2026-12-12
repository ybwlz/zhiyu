-- 合集追更（2026-12-12）：追更关系表，新章节通知走 notifications type=series_update。
CREATE TABLE IF NOT EXISTS series_follows (
  user_id BIGINT NOT NULL, series_id BIGINT NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, series_id), KEY idx_series (series_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
