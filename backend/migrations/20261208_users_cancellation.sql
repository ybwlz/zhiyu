-- 2026-12-08 users 账号注销标记：cancelled_at
-- 背景：账号注销（软注销）入总规划（yao 2026-12-07 定）。注销只打标不删行：
-- cancelled_at 非空 = 已注销——登录被拒（密码/验证码两条路）、全部令牌失效，
-- 公开内容保留但作者展示为「已注销用户」，私密内容保留在库但接口不可达。
-- 物理清理另行定期任务，不在本迁移内。
-- 本文件幂等：已有列的库跑了是空操作（与 20261208_users_profile_columns
-- 同风格）。db.py 的 init_db 补列循环也带同一列，两边都跑不冲突。
-- 应用：mysql -u root document < backend/migrations/20261208_users_cancellation.sql
ALTER TABLE users ADD COLUMN IF NOT EXISTS cancelled_at DATETIME NULL COMMENT '账号注销时间，非空=已注销（软注销）';
