-- 修改稿/草稿箱存分类与可见性（2026-12-31 四走）：db.py 启动时也会补列，
-- 这份供部署迁移先行；重复执行报 Duplicate column 可忽略。
ALTER TABLE doc_drafts ADD COLUMN type VARCHAR(100) NULL;
ALTER TABLE doc_drafts ADD COLUMN visibility VARCHAR(16) NULL;
ALTER TABLE note_drafts ADD COLUMN visibility VARCHAR(16) NULL;
