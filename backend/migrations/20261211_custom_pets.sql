-- 自定义宠物开放（2026-12-11 yao 定：规格+MCP 上传+审核）。
-- init_db 同步幂等建表/补列，本文件供生产手动迁移留痕。
-- revenue_share_rate 分成留口子恒 0，不实现分成。
CREATE TABLE IF NOT EXISTS custom_pets (
    pet_id VARCHAR(32) PRIMARY KEY,
    author_id BIGINT NOT NULL,
    author_display VARCHAR(64) NOT NULL DEFAULT '',
    default_name VARCHAR(32) NOT NULL DEFAULT '',
    kind VARCHAR(32) NOT NULL DEFAULT '',
    description VARCHAR(255) NOT NULL DEFAULT '',
    manifest LONGTEXT NOT NULL,
    version VARCHAR(16) NOT NULL DEFAULT '1.0.0',
    status VARCHAR(16) NOT NULL DEFAULT 'pending_review',
    reject_reason VARCHAR(500) NULL,
    suggested_price INT NOT NULL DEFAULT 600,
    final_price INT NULL,
    revenue_share_rate DECIMAL(5,4) NOT NULL DEFAULT 0,
    sprites_dir VARCHAR(255) NULL,
    pending_manifest LONGTEXT NULL,
    pending_version VARCHAR(16) NULL,
    pending_sprites_dir VARCHAR(255) NULL,
    reviewed_by BIGINT NULL,
    reviewed_at DATETIME NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_cp_author_status (author_id, status),
    INDEX idx_cp_status (status, updated_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
ALTER TABLE mcp_tokens ADD COLUMN IF NOT EXISTS perm_pets_submit TINYINT NOT NULL DEFAULT 0;
