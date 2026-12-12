-- 手写 OCR 可搜第一片（2026-12-12）：笔画识别文本索引，一块手写一行。
-- init_db 同口径建表，此文件供手动迁移/核对；幂等可重跑。
CREATE TABLE IF NOT EXISTS ink_ocr (
    ink_id BIGINT PRIMARY KEY,
    resource_id BIGINT NOT NULL,
    owner_user_id BIGINT NOT NULL,
    text LONGTEXT NOT NULL,
    status VARCHAR(16) NOT NULL DEFAULT 'done',
    engine VARCHAR(32) NOT NULL DEFAULT 'tesseract',
    strokes_hash CHAR(64) NOT NULL DEFAULT '',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_ink_ocr_res (resource_id),
    INDEX idx_ink_ocr_owner (owner_user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
