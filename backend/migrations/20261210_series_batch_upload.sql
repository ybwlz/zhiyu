-- 合集整套上传（2026-12-10）：单篇失败只重试该篇。
-- upload_key 是客户端为每个待传文件生成的稳定幂等键；同一系列内
-- 唯一，网络断了重发同一篇时认出已建好的章节，不重复建文章。
-- 唯一索引重跑幂等：information_schema 守卫（同
-- 20261208_resources_slug_public_id_unique.sql 的写法）。
ALTER TABLE note_series_items ADD COLUMN IF NOT EXISTS upload_key VARCHAR(80) NULL;

DELIMITER //
DROP PROCEDURE IF EXISTS add_series_upload_key_index //
CREATE PROCEDURE add_series_upload_key_index()
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'note_series_items'
          AND INDEX_NAME = 'uq_series_upload_key'
    ) THEN
        CREATE UNIQUE INDEX uq_series_upload_key
            ON note_series_items (series_id, upload_key);
    END IF;
END //
DELIMITER ;
CALL add_series_upload_key_index();
DROP PROCEDURE IF EXISTS add_series_upload_key_index;
