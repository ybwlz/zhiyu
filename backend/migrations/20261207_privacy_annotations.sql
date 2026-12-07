-- 2026-12-07 分歧 #9 隐私三道防线（00 §9.3）：公开批注读加登录/开关/审核
-- 应用：mysql -u root document < backend/migrations/20261207_privacy_annotations.sql
-- （db.py 的 init_db 里有同样的幂等 ALTER，本文件是生产部署时的迁移记录；
--  只写代码不应用到生产库，部署时由主对话复核后执行。）
-- IF NOT EXISTS：重复执行不报错（MariaDB 支持）。
ALTER TABLE docs ADD COLUMN IF NOT EXISTS hide_annotations TINYINT(1) NOT NULL DEFAULT 0 COMMENT '公开时隐藏批注：1=公开读不返回批注，作者本人不受影响';
ALTER TABLE note_annotations ADD COLUMN IF NOT EXISTS audit_status VARCHAR(16) NOT NULL DEFAULT 'pending' COMMENT '批注审核：approved/pending/blocked，blocked 公开读不返回';
