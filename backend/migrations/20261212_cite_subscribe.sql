-- 单篇订阅 + 引用（2026-12-12）：订阅更新通知 type=doc_update，被引通知 type=doc_cited。
CREATE TABLE IF NOT EXISTS doc_subscriptions (
  user_id BIGINT NOT NULL, doc_id BIGINT NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, doc_id), KEY idx_doc (doc_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS doc_references (
  id BIGINT PRIMARY KEY AUTO_INCREMENT,
  from_doc_id BIGINT NOT NULL, to_doc_id BIGINT NOT NULL,
  from_user_id BIGINT NOT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_ref (from_doc_id, to_doc_id), KEY idx_to (to_doc_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
