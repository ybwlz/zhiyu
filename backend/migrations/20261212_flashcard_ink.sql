-- 手写变闪卡（2026-12-12）：flashcards.source 枚举加 'ink'，
-- 加 source_ink_block 记住卡来自哪块手写，唯一键保证同一块
-- 手写只转一次（NULL 不参与唯一，手选/AI/错题卡不受影响）。
-- init_db 已幂等补齐，本文件供部署核对；IF NOT EXISTS 与
-- MODIFY 同值重跑都不报错，可重复执行（MariaDB）。
ALTER TABLE flashcards MODIFY COLUMN source ENUM('manual','ai','wrong','ink') NOT NULL DEFAULT 'manual';
ALTER TABLE flashcards ADD COLUMN IF NOT EXISTS source_ink_block VARCHAR(128) NULL;
ALTER TABLE flashcards ADD UNIQUE INDEX IF NOT EXISTS uq_user_note_ink (user_id, source_note_id, source_ink_block);
