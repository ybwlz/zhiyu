-- docs.type 老表补列（2026-12-28 本地测试库重建核真）：
-- init_db 的 CREATE TABLE docs 带 type，但补列清单漏了它，docs 表若
-- 先于 type 列存在（如旧本地库）永远补不上，test_series 因此 1 红。
-- db.init_db() 已同步补列，本文件供手工核对/补跑（幂等，MariaDB
-- 支持 ADD COLUMN IF NOT EXISTS）。生产库只读核对 type 已存在，
-- 本迁移在生产重复执行无副作用。
ALTER TABLE docs ADD COLUMN IF NOT EXISTS type VARCHAR(100) NOT NULL DEFAULT '';
