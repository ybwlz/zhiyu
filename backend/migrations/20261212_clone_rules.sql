-- 克隆三规矩 + allow_clone 入口（00 §3.4/§9.2，2026-12-12）
-- docs.allow_clone 作者可关允许克隆（默认开）；origin_* 克隆时快照
-- （署名/标题/版本），原文删/转私密后署名保留、更新只提示。
-- init_db 同步建列，生产启动自动迁移；本文件供手动核对/补跑（幂等需 MySQL 8 / MariaDB 10.3+ 的 IF NOT EXISTS）。
ALTER TABLE docs ADD COLUMN IF NOT EXISTS allow_clone TINYINT(1) NOT NULL DEFAULT 1 COMMENT '允许克隆：0=作者关闭，读者不能复制到书房（作者自己不受限）';
ALTER TABLE docs ADD COLUMN IF NOT EXISTS origin_version INT DEFAULT NULL COMMENT '克隆时原文版本号（原文更新只提示比对）';
ALTER TABLE docs ADD COLUMN IF NOT EXISTS origin_title VARCHAR(255) DEFAULT NULL COMMENT '克隆时原文标题快照（署名）';
ALTER TABLE docs ADD COLUMN IF NOT EXISTS origin_author VARCHAR(128) DEFAULT NULL COMMENT '克隆时原作者名快照（署名）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS origin_version INT DEFAULT NULL COMMENT '克隆时原文版本号';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS origin_title VARCHAR(255) DEFAULT NULL COMMENT '克隆时原文标题快照';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS origin_author VARCHAR(128) DEFAULT NULL COMMENT '克隆时原作者名快照';
