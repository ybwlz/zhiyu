-- 宠物六只改版（2026-12-11 yao 定案，推翻光晕版）：种类/名字/亲密度/已解锁。
-- init_db 同步幂等补列，本文件供生产手动迁移留痕。
ALTER TABLE pet_state ADD COLUMN species VARCHAR(32) NOT NULL DEFAULT '';
ALTER TABLE pet_state ADD COLUMN pet_name VARCHAR(32) NOT NULL DEFAULT '';
ALTER TABLE pet_state ADD COLUMN intimacy INT NOT NULL DEFAULT 0;
ALTER TABLE pet_state ADD COLUMN unlocked VARCHAR(255) NOT NULL DEFAULT '';
