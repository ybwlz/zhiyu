-- 2026-11-30 我的页编辑资料重做：users 表新增个人资料字段
-- 应用：mysql -u root document < backend/migrations/20261130_profile_fields.sql
-- （生产部署时同样执行一次；db.py 未动，本文件即迁移记录）
ALTER TABLE users ADD COLUMN IF NOT EXISTS gender VARCHAR(8) NULL COMMENT '性别：男/女/保密';
ALTER TABLE users ADD COLUMN IF NOT EXISTS birthday DATE NULL COMMENT '生日';
ALTER TABLE users ADD COLUMN IF NOT EXISTS region VARCHAR(64) NULL COMMENT '地区，如：贵州 · 贵阳';
