-- 每只伙伴自己的名字各自保留（网页商城/宠物四走 2026-12-31）
ALTER TABLE pet_state ADD COLUMN IF NOT EXISTS pet_names TEXT NULL;
