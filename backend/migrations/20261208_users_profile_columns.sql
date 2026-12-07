-- 2026-12-08 users 个人资料三列幂等补齐：gender / birthday / region
-- 背景：三列由 routes/users_routes.py 的资料读写（GET /api/users/<uid>、
-- PUT /api/user/profile）在用，生产库已有；但 db.py 的 init_db 建表与
-- 幂等补列循环里没有这三列，只跑 init_db 的全新库会缺列、profile 接口
-- 直接报错。20261130_profile_fields.sql 是当时的迁移记录，但用的是裸
-- ADD COLUMN，重复执行报 1060 Duplicate column、不幂等（全新库实测）。
-- 本文件是幂等版补齐：已有列的库（生产）跑了是空操作；全新库按
-- init_db + migrations 顺序建完后由此兜底。与 20261130 二选一执行即可，
-- 两个都跑也不报错。列定义与 20261130 / 生产实际保持一致。
-- 应用：mysql -u root document < backend/migrations/20261208_users_profile_columns.sql
-- IF NOT EXISTS：重复执行不报错（MariaDB 支持，与 20261207 迁移同风格）。
ALTER TABLE users ADD COLUMN IF NOT EXISTS gender VARCHAR(8) NULL COMMENT '性别：男/女/保密';
ALTER TABLE users ADD COLUMN IF NOT EXISTS birthday DATE NULL COMMENT '生日';
ALTER TABLE users ADD COLUMN IF NOT EXISTS region VARCHAR(64) NULL COMMENT '地区，如：贵州 · 贵阳';
