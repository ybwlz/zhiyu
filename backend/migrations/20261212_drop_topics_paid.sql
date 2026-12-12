-- 下线话题 + 付费文档收尾（2026-12-12，规划对账 00 簇没做项）
-- 代码侧已删：/api/topics/* 路由、/api/docs/<id>/purchase 购买接口、
-- 阅读/下载/原文件预览/MCP 的收费门禁；新建/编辑笔记 price 与
-- preview_only 恒归零。本脚本只清存量数据与旧表，合入部署后手动跑：
--   mysql document < 20261212_drop_topics_paid.sql
-- 跑之前先 mysqldump 备份（每日备份 03:30 已有，仍建议跑前手动一份）。
-- 注意：DROP 不可逆；话题帖与购买记录删掉就没了，确认无保留需求再跑。

-- 存量收费笔记转免费（docs 与 resources 两张表同步归零）
UPDATE docs SET price = 0, preview_only = 0 WHERE price <> 0 OR preview_only <> 0;
UPDATE resources SET price = 0, preview_only = 0 WHERE price <> 0 OR preview_only <> 0;

-- 旧表清理
DROP TABLE IF EXISTS topic_likes;
DROP TABLE IF EXISTS topic_comments;
DROP TABLE IF EXISTS topic_posts;
DROP TABLE IF EXISTS purchased_docs;
