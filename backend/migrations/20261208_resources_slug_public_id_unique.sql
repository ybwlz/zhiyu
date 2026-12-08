-- 2026-12-08 写重定向第三片（对账 30 步第 23 步，路线 A）：resources.slug /
-- resources.public_id 加 UNIQUE 索引
-- 背景：第一片补 18 列时 slug/public_id 故意不加 UNIQUE（存量行补列取隐含
-- 默认会撞键）；第二片回填已把存量对齐（生产已执行：75 行实改、二次
-- dry-run 待回填 0）；本片先由校验脚本 verify_resources_28cols.py 全量
-- 逐行确认 28 列对齐，再加唯一索引。slug/public_id 是对外 URL 键，
-- 唯一性是写重定向第 4 片（新建/编辑改查 resources）的地基。
-- 先决条件（部署前必做，本片不连生产库、不执行生产迁移）：由主对话先在
-- 生产跑 backend/scripts/verify_resources_28cols.py，确认未对齐 0、缺行 0
-- 且 slug/public_id 零重复，再应用本迁移。本地开发库 docs 只有 0 行，
-- 生产侧有无重复值本片无法证明——切勿跳过生产预检直接应用。
-- 写法选择理由：MariaDB 10.11 没有 ADD UNIQUE INDEX IF NOT EXISTS
-- （IF NOT EXISTS 只支持 ADD COLUMN，见 20261208_resources_full_columns.sql
-- 的既有风格）；仓库另一既有写法是 db.py 里 try/except 包 CREATE UNIQUE
-- INDEX（Python 层），纯 .sql 文件没有 try/except。故用存储过程 +
-- information_schema.STATISTICS 守卫：索引已存在则跳过、未存在才建——
-- 重跑幂等；过程在 CALL 后立即删除，不留痕。本文件用 mysql 客户端应用：
--   mysql -u root document < backend/migrations/20261208_resources_slug_public_id_unique.sql
-- 失败语义（已在开发库实测）：有重复值时 CREATE UNIQUE INDEX 报 1062
-- Duplicate entry，过程内错误直接向上传播、mysql 客户端以非零退出码
-- 中止——绝不静默成功。过程按 slug → public_id 顺序执行：slug 无重复
-- 已建成、public_id 有重复失败时，已建的 slug 索引保留；排重后重跑本
-- 文件会跳过已建索引、继续建另一个（幂等续建）。注意 public_id 列可空，
-- 多个 NULL 在唯一索引下互不冲突（与 docs 侧 uq_docs_public_id 同口径）。
-- 回滚：DROP INDEX（ALTER TABLE resources DROP INDEX uq_resources_slug /
-- uq_resources_public_id）；索引本身不改数据、不删行。

DELIMITER //
DROP PROCEDURE IF EXISTS add_resources_unique_indexes //
CREATE PROCEDURE add_resources_unique_indexes()
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'resources'
          AND INDEX_NAME = 'uq_resources_slug'
    ) THEN
        CREATE UNIQUE INDEX uq_resources_slug ON resources (slug);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.STATISTICS
        WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'resources'
          AND INDEX_NAME = 'uq_resources_public_id'
    ) THEN
        CREATE UNIQUE INDEX uq_resources_public_id ON resources (public_id);
    END IF;
END //
DELIMITER ;
CALL add_resources_unique_indexes();
DROP PROCEDURE IF EXISTS add_resources_unique_indexes;
