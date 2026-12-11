-- 宠物做复杂（2026-12-12 yao 定）：性格预设/自定义 + 心情系统。
-- init_db 同步幂等补列，本文件供生产手动迁移留痕。
ALTER TABLE pet_state ADD COLUMN IF NOT EXISTS personality_preset VARCHAR(32) NOT NULL DEFAULT '';
ALTER TABLE pet_state ADD COLUMN IF NOT EXISTS personality_custom VARCHAR(500) NOT NULL DEFAULT '';
ALTER TABLE pet_state ADD COLUMN IF NOT EXISTS mood INT NOT NULL DEFAULT 60;
ALTER TABLE pet_state ADD COLUMN IF NOT EXISTS last_interact_at DATETIME NULL;
ALTER TABLE pet_state ADD COLUMN IF NOT EXISTS last_fed_at DATETIME NULL;
