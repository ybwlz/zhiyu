-- 2026-12-11 隐私开关四列：消息权限 / 主页可见范围 / 关注列表公开 / 批注默认公开
-- db.py init_db 有同样的幂等补列，本文件是生产部署时的迁移记录。
-- 应用：mysql -u root document < backend/migrations/20261211_privacy_switches.sql
-- IF NOT EXISTS：重复执行不报错（MariaDB 支持，与既有迁移同风格）。
ALTER TABLE users ADD COLUMN IF NOT EXISTS msg_permission VARCHAR(16) NOT NULL DEFAULT 'all' COMMENT '谁能给我发私信：all所有人/following我关注的人/none没人';
ALTER TABLE users ADD COLUMN IF NOT EXISTS profile_visibility VARCHAR(16) NOT NULL DEFAULT 'all' COMMENT '主页可见范围：all所有人/followers关注我的人/only_me仅自己';
ALTER TABLE users ADD COLUMN IF NOT EXISTS follow_list_public TINYINT NOT NULL DEFAULT 1 COMMENT '关注/粉丝列表公开：1公开/0仅本人';
ALTER TABLE users ADD COLUMN IF NOT EXISTS annotation_default_public TINYINT NOT NULL DEFAULT 1 COMMENT '批注默认公开：1公开笔记批注别人可见/0别人看不到';
