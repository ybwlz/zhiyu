-- 掌握度地图知识点维度：题目带 knowledge_tag 短标签
-- （AI 出题产出、手动可填改；旧题为 NULL，地图里归「未分类」）。
-- init_db 里有同口径条件 ALTER，部署自动补列；本文件供手动迁移留档。
ALTER TABLE questions ADD COLUMN IF NOT EXISTS knowledge_tag VARCHAR(100) DEFAULT NULL;
ALTER TABLE questions ADD INDEX IF NOT EXISTS idx_owner_knowledge (owner_id, knowledge_tag);
