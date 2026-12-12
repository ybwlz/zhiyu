-- 2026-12-12 AI 学习计划吃掌握度：plans 增加 review_note（按做题记录排的
-- 重读/重做复习安排，确认建计划时落库；空=没排）。
-- db.py init_db 同步带这一列，生产启动会自动迁移；本文件供手工核对/补跑。
ALTER TABLE plans ADD COLUMN IF NOT EXISTS review_note TEXT NULL;
