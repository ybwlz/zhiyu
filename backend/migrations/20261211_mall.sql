-- 商城第一版：商品 sku、拥有表、订单表、头像框列（init_db 同步幂等建）
ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_frame VARCHAR(32) DEFAULT NULL;
ALTER TABLE mall_goods ADD COLUMN IF NOT EXISTS sku VARCHAR(64) NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS user_items (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, user_id BIGINT NOT NULL,
  goods_id INT NOT NULL, sku VARCHAR(64) NOT NULL,
  expires_at DATETIME DEFAULT NULL, reclaimed TINYINT NOT NULL DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP, KEY idx_user (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS mall_orders (
  id BIGINT PRIMARY KEY AUTO_INCREMENT, user_id BIGINT NOT NULL,
  goods_id INT NOT NULL, sku VARCHAR(64) NOT NULL DEFAULT '',
  cost INT NOT NULL, idempotency_key VARCHAR(64) DEFAULT NULL,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uk_idem (user_id, idempotency_key)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT IGNORE INTO mall_goods (id,name,`desc`,cost,type,value,icon,image,sort_order,active,sku) VALUES
 (4,'头像框 · 铜棕','头像外圈一圈铜棕细线',300,'avatar_frame',0,'frame',NULL,3,1,'avatar_frame:bronze'),
 (6,'主题 · 墨绿','深绿底、米白字，夜里看书不刺眼',500,'theme',0,'palette',NULL,5,1,'theme:forest'),
 (5,'头像框 · 鎏金','头像外圈双层金线',800,'avatar_frame',0,'frame',NULL,6,1,'avatar_frame:gold'),
 (7,'主题 · 晚霞','暖橙底、深棕字',800,'theme',0,'palette',NULL,7,1,'theme:sunset'),
 (8,'主题 · 深海','深蓝底、浅蓝字',1000,'theme',0,'palette',NULL,8,1,'theme:deepsea'),
 (9,'存储扩容 1GB · 30 天','文件空间多 1GB，一个月',1000,'storage',0,'storage',NULL,9,1,'storage_1gb');
UPDATE mall_goods SET sku='ai_quota_5' WHERE id=1 AND sku='';
UPDATE mall_goods SET sku='pin_24h' WHERE id=2 AND sku='';
UPDATE mall_goods SET sku='badge:scholar' WHERE id=3 AND sku='';
