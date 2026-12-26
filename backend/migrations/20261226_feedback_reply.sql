-- 我的反馈（2026-12-26 后端遗留组）：管理员回复，用户在「我的反馈」可见
ALTER TABLE user_feedback ADD COLUMN IF NOT EXISTS reply VARCHAR(2000) DEFAULT NULL;
