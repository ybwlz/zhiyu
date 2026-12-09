-- 2026-12-09 纸第三片「扫描件 OCR 转可编辑」（00 §6.5）：paper_ocr 小表。
-- 识别结果与正文/墨迹完全隔离：不写正文 Markdown、不碰 handwriting_pages。
-- 一页一行（doc_id, page 唯一键）；text 是全文（用户校对后只改 text），
-- words 存逐行逐词框 JSON：{lines:[{text, box:[x0,y0,x1,y1], words:[{text, box, conf}]}]}，
-- 框 0–1 归一化（相对页图像素宽高）；engine 记识别引擎（如 tesseract）。
-- 本文件幂等：CREATE TABLE IF NOT EXISTS + 唯一键已在建表里。
-- 应用：mysql -u zhiyu -p document < backend/migrations/20261209_paper_ocr.sql
-- （开发库；生产部署时随部署流程跑，服务器还需 apt 装 tesseract-ocr + chi_sim）
CREATE TABLE IF NOT EXISTS paper_ocr (
    id BIGINT PRIMARY KEY AUTO_INCREMENT,
    doc_id BIGINT NOT NULL,
    page INT NOT NULL,
    text LONGTEXT NOT NULL DEFAULT '',
    words LONGTEXT NOT NULL DEFAULT '[]',
    engine VARCHAR(32) NOT NULL DEFAULT 'tesseract',
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_paper_ocr_doc_page (doc_id, page),
    INDEX idx_paper_ocr_doc (doc_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
