-- 2026-12-11 回收站：删笔记改为软删除，保留 30 天可恢复
-- 背景：DELETE /api/docs/<id> 不再真删，笔记进回收站；GET
--   /api/recycle-bin 看列表（顺带懒清理过期），POST .../restore
--   恢复，DELETE /api/recycle-bin/<id> 或 DELETE /api/recycle-bin
--   彻底删/清空。逻辑见 backend/recycle_bin.py。
-- 标记列：docs.trashed_at 与 resources.trashed_at 同写同清（两态
--   docs/resources 都要能判）。不用 resources.deleted_at 当标记：
--   那列是迁移期归档软删，老真删行 deleted_at 非空、trashed_at
--   为空，不会在回收站里复活；进回收站时 deleted_at 一并写，
--   是为了 resources 切读的可见性过滤（全看 deleted_at）自动隐藏。
-- 本文件幂等：已有列/索引的库跑了是空操作。db.py 的 init_db 也带
--   同一套补列，两边都跑不冲突（生产 MySQL 5.7 无 IF NOT EXISTS
--   时先查 information_schema 再逐句执行，或直接靠 init_db）。
-- 应用：mysql -u root document < backend/migrations/20261211_recycle_bin.sql
ALTER TABLE docs ADD COLUMN IF NOT EXISTS trashed_at DATETIME DEFAULT NULL COMMENT '回收站标记：非空=已软删进回收站（保留30天）';
ALTER TABLE resources ADD COLUMN IF NOT EXISTS trashed_at DATETIME DEFAULT NULL COMMENT '回收站标记：与 docs.trashed_at 同写同清';
CREATE INDEX IF NOT EXISTS idx_docs_trashed ON docs(user_id, trashed_at);
CREATE INDEX IF NOT EXISTS idx_resources_trashed ON resources(user_id, trashed_at);
