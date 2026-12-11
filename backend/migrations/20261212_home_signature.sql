-- 2026-12-12 主页签名：users 增加 home_signature（空=首页用默认鼓励句轮换）。
-- db.py init_db 同步带这一列，生产启动会自动迁移；本文件供手工核对/补跑。
ALTER TABLE users ADD COLUMN IF NOT EXISTS home_signature VARCHAR(120);
