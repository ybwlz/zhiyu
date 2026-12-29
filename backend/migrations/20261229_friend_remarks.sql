-- 好友备注（2026-12-29 网页动态/好友复走）：单向私有备注表。
-- init_db 同步建表，本文件供生产手动迁移留档，幂等。
CREATE TABLE IF NOT EXISTS friend_remarks (
    user_id BIGINT NOT NULL,
    friend_id BIGINT NOT NULL,
    remark VARCHAR(30) NOT NULL DEFAULT '',
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, friend_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
