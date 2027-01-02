# -*- coding: utf-8 -*-
"""数据库连接与初始化建表。"""
import secrets
import pymysql
from pymysql.cursors import DictCursor
from werkzeug.security import generate_password_hash

from config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
from utils import gen_public_id

def get_server_conn():
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        charset='utf8mb4',
        cursorclass=DictCursor
    )

def get_conn():
    return pymysql.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        database=DB_NAME,
        charset='utf8mb4',
        cursorclass=DictCursor,
        autocommit=False
    )

def init_db():
    server_conn = get_server_conn()
    with server_conn.cursor() as cur:
        cur.execute(f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
    server_conn.commit()
    server_conn.close()

    conn = get_conn()
    with conn.cursor() as cur:
        # 笔记版本历史：每次修改前自动备份旧内容，改错可回滚（AI 修改/用户编辑都有备份）
        cur.execute("""
            CREATE TABLE IF NOT EXISTS doc_versions (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                doc_id BIGINT NOT NULL,
                title VARCHAR(255),
                content LONGTEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_doc (doc_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 编辑草稿（后端版）：AI 工具 save_draft 写入，编辑器打开时检查
        cur.execute("""
            CREATE TABLE IF NOT EXISTS doc_drafts (
                doc_id BIGINT PRIMARY KEY,
                content LONGTEXT,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 编辑器草稿机制（2026-12-08 定案）：doc_drafts 扩三列，承载
        # 「改已发布笔记先进草稿」——title=草稿标题、base_version=草稿
        # 复制线上版时的版本号（NULL=AI 草稿，非用户编辑草稿）、
        # cover=草稿里改过的封面（NULL=没动过封面，''=清掉封面）。
        for col, ddl in [
            ("title", "VARCHAR(255) NULL"),
            ("base_version", "INT NULL"),
            ("cover", "VARCHAR(255) NULL"),
            # 修改稿里的分类/可见性（2026-12-31 四走）：不存的话状态报
            # 草稿已保存、离开却退回线上原样，切私密以为生效其实还公开
            ("type", "VARCHAR(100) NULL"),
            ("visibility", "VARCHAR(16) NULL"),
        ]:
            try:
                cur.execute(f"ALTER TABLE doc_drafts ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        # 草稿箱（2026-12-08 定案）：新建笔记先进这里，点「完成」才转正
        # 为 docs 正式笔记。与 docs 完全隔离：不进书房列表/搜索/计数，
        # 不走 resources 双写。cover/tags 是编辑器在草稿阶段改过的封面与
        # 标签（tags 存 JSON 数组文本），转正时由客户端按既有路径补同步。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS note_drafts (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                title VARCHAR(255),
                content LONGTEXT,
                type VARCHAR(100),
                folder_id BIGINT DEFAULT NULL,
                cover VARCHAR(255),
                tags TEXT,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_user_updated (user_id, updated_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 草稿箱可见性（2026-12-31 四走）：新建切公开存草稿离开，重开不许变回私密
        try:
            cur.execute("ALTER TABLE note_drafts ADD COLUMN visibility VARCHAR(16) NULL")
        except Exception:
            pass
        # 随手记收件箱（2026-12-12 第一片）：碎片先扔收件箱，之后归档/
        # 删除/整理成笔记。与 note_drafts 分开：草稿是没写完的笔记，
        # 随手记不起标题、不进书房不进搜索。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS memo_items (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                content TEXT NOT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'inbox',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_user_status_created (user_id, status, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS docs (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                type VARCHAR(100) NOT NULL,
                title VARCHAR(255) NOT NULL,
                slug VARCHAR(255) NOT NULL UNIQUE,
                public_id VARCHAR(16),
                content LONGTEXT NOT NULL,
                downloadable TINYINT NOT NULL DEFAULT 1,
                price INT NOT NULL DEFAULT 0,
                preview_only TINYINT NOT NULL DEFAULT 0,
                format VARCHAR(16) NOT NULL DEFAULT 'md',
                attachment VARCHAR(255),
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        try:
            cur.execute("ALTER TABLE docs ADD COLUMN slug VARCHAR(255) NOT NULL UNIQUE")
        except Exception:
            pass
        try:
            cur.execute("ALTER TABLE docs ADD COLUMN public_id VARCHAR(16) NULL")
        except Exception:
            pass
        try:
            cur.execute("CREATE UNIQUE INDEX uq_docs_public_id ON docs(public_id)")
        except Exception:
            pass
        try:
            cur.execute("ALTER TABLE docs ADD COLUMN cover VARCHAR(255) NULL")
        except Exception:
            pass
        try:
            cur.execute("ALTER TABLE docs ADD COLUMN extracted_md LONGTEXT NULL")
        except Exception:
            pass
        # 手写页（P2-25）：矢量墨迹（点列 + pressure 的 JSON）存在 handwriting_pages，
        # 不存图片；OCR 文本另存 transcribed_md（每页）并同步进 docs.extracted_md 的手写区块供检索。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS handwriting_pages (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                doc_id BIGINT NOT NULL,
                page_no INT NOT NULL,
                strokes LONGTEXT NOT NULL,
                transcribed_md LONGTEXT NULL,
                ocr_status VARCHAR(16) NOT NULL DEFAULT 'none',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_hw_doc_page (doc_id, page_no),
                INDEX idx_hw_doc (doc_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 纸 OCR（2026-12-09 第三片，00 §6.5）：扫描页识别结果，一页一行。
        # text 是全文（用户校对后只改 text），words 存逐行逐词框 JSON，
        # 框 0–1 归一化；与正文/墨迹完全隔离，不写 docs.content。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS paper_ocr (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                doc_id BIGINT NOT NULL,
                page INT NOT NULL,
                text LONGTEXT NOT NULL,
                words LONGTEXT NOT NULL,
                engine VARCHAR(32) NOT NULL DEFAULT 'tesseract',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_paper_ocr_doc_page (doc_id, page),
                INDEX idx_paper_ocr_doc (doc_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # MCP 接入（P2-26）：每用户 API token。库里只存 SHA256（token_hash），
        # 明文只在创建时返回一次；audience 预留给二期 OAuth 2.1。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS mcp_tokens (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                name VARCHAR(64) NOT NULL DEFAULT '默认',
                token_hash CHAR(64) NOT NULL UNIQUE,
                token_prefix VARCHAR(12) NOT NULL,
                scopes VARCHAR(255) NOT NULL DEFAULT 'notes:read,folders:read',
                perm_read TINYINT NOT NULL DEFAULT 1,
                perm_draft TINYINT NOT NULL DEFAULT 0,
                perm_publish TINYINT NOT NULL DEFAULT 0,
                perm_pets_submit TINYINT NOT NULL DEFAULT 0,
                folder_ids TEXT NULL,
                audience VARCHAR(64) NOT NULL DEFAULT 'zhiyu-mcp',
                expires_at DATETIME NULL,
                revoked_at DATETIME NULL,
                call_count BIGINT NOT NULL DEFAULT 0,
                last_used_at DATETIME NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_mcp_token_hash (token_hash),
                INDEX idx_mcp_user (user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # MCP 管理面（2026-12-11）：权限逐项开关列（老表补列；仅补列成功那次
        # 按旧 scopes 回填，之后开关与 scopes 同步写，不再回填以免复活已关权限）
        # + 调用审计表（只记摘要不记正文，保留 90 天，写入时顺手清理）。
        for col, ddl in [("perm_read", "TINYINT NOT NULL DEFAULT 1"),
                         ("perm_draft", "TINYINT NOT NULL DEFAULT 0"),
                         ("perm_publish", "TINYINT NOT NULL DEFAULT 0"),
                         ("perm_pets_submit", "TINYINT NOT NULL DEFAULT 0"),
                         ("folder_ids", "TEXT NULL")]:
            try:
                cur.execute(f"ALTER TABLE mcp_tokens ADD COLUMN {col} {ddl}")
                if col == "perm_draft":
                    cur.execute("UPDATE mcp_tokens SET perm_draft=1 "
                                "WHERE scopes LIKE '%notes:write%'")
                if col == "perm_read":
                    cur.execute("UPDATE mcp_tokens SET perm_read=0 "
                                "WHERE scopes NOT LIKE '%notes:read%'")
            except Exception:
                pass
        cur.execute("""
            CREATE TABLE IF NOT EXISTS mcp_audit_logs (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                token_id BIGINT NULL,
                client_name VARCHAR(64) NOT NULL DEFAULT '',
                tool_name VARCHAR(64) NOT NULL,
                success TINYINT NOT NULL DEFAULT 1,
                duration_ms INT NOT NULL DEFAULT 0,
                args_summary VARCHAR(255) NOT NULL DEFAULT '',
                error_summary VARCHAR(255) NOT NULL DEFAULT '',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_mcp_audit_user (user_id, created_at),
                INDEX idx_mcp_audit_token (token_id, created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # MCP 扫码配对（2026-12-12）：agent 发起、用户确认、agent 领钥匙。
        # device_secret 只存哈希；令牌在领取时现场发，不落明文。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS mcp_pairings (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_code VARCHAR(16) NOT NULL UNIQUE,
                device_secret_hash CHAR(64) NOT NULL UNIQUE,
                client_name VARCHAR(64) NOT NULL DEFAULT '未命名助手',
                perm_read TINYINT NOT NULL DEFAULT 1,
                perm_draft TINYINT NOT NULL DEFAULT 0,
                perm_publish TINYINT NOT NULL DEFAULT 0,
                perm_pets_submit TINYINT NOT NULL DEFAULT 0,
                folder_ids TEXT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'pending',
                user_id BIGINT NULL,
                token_id BIGINT NULL,
                ip_hash CHAR(64) NOT NULL DEFAULT '',
                expires_at DATETIME NOT NULL,
                decided_at DATETIME NULL,
                claimed_at DATETIME NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_mcp_pairing_ip (ip_hash, created_at),
                INDEX idx_mcp_pairing_status (status, expires_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 配对确认时选的文件夹范围（老表补列，空=全部）
        try:
            cur.execute("ALTER TABLE mcp_pairings ADD COLUMN folder_ids TEXT NULL")
        except Exception:
            pass
        # MCP 破坏性确认记录（P2-26 骨架，2026-12-12 接调用方）：
        # 删除类工具先建 pending 记录、等用户在 App 里批准才真执行；
        # 拒绝/过期（7 天）不执行。user_id 是批准权归属（非本人看不到
        # 也批不了），summary 是给用户看的「谁要删什么」快照。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS mcp_confirmations (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                token_id BIGINT NULL,
                user_id BIGINT NULL,
                client_name VARCHAR(64) NOT NULL DEFAULT '',
                action VARCHAR(32) NOT NULL,
                payload LONGTEXT NOT NULL,
                summary VARCHAR(255) NOT NULL DEFAULT '',
                status VARCHAR(16) NOT NULL DEFAULT 'pending',
                expires_at DATETIME NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                decided_at DATETIME NULL,
                INDEX idx_mcp_conf_token (token_id),
                INDEX idx_mcp_conf_status (status),
                INDEX idx_mcp_conf_user (user_id, status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        for col, ddl in [("user_id", "BIGINT NULL"),
                         ("client_name", "VARCHAR(64) NOT NULL DEFAULT ''"),
                         ("summary", "VARCHAR(255) NOT NULL DEFAULT ''"),
                         ("expires_at", "DATETIME NULL")]:
            try:
                cur.execute(
                    f"ALTER TABLE mcp_confirmations ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        try:
            cur.execute("ALTER TABLE mcp_confirmations "
                        "MODIFY token_id BIGINT NULL")
            cur.execute("CREATE INDEX idx_mcp_conf_user "
                        "ON mcp_confirmations (user_id, status)")
        except Exception:
            pass
        # AI 破坏性工具挂起确认（2026-12-02）：模型调 delete_note / write_note / save_draft 时
        # 不立即执行，先写一条 pending 记录、给前端发 confirm_required 事件；用户在客户端确认后
        # 调 POST /api/ai/tool-confirm 才真正执行。必须落库（gunicorn 多 worker 跑，内存 dict
        # 会让确认请求落到另一个 worker 上找不到记录）。TTL 10 分钟：读到过期记录拒绝并删除，
        # 每次新建/确认时顺手清理过期记录。flags_json 为历史字段（旧意图门禁已删，
        # 2026-12-29 意图交模型、确认框即安全底线）；args_json 里的 note_ref 已在挂起时解析成真实 note_id。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS ai_tool_confirmations (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                tool_call_id VARCHAR(64) NOT NULL UNIQUE,
                user_id BIGINT NOT NULL,
                session_id VARCHAR(64) NULL,
                tool VARCHAR(32) NOT NULL,
                args_json LONGTEXT NOT NULL,
                flags_json LONGTEXT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                decided_at DATETIME NULL,
                INDEX idx_atc_user (user_id),
                INDEX idx_atc_created (created_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 标签（2026-12-02）：用户自定义标签，一篇笔记可贴多个；与 type（分类/文件夹）
        # 逻辑无关，是叠加的维度。tags 按用户隔离（同用户下 name 唯一）；
        # note_tags 只做关联，不加外键（项目里别的关联表也没加，照旧）。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS tags (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                name VARCHAR(20) NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_tag_user_name (user_id, name),
                INDEX idx_tag_user (user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS note_tags (
                note_id BIGINT NOT NULL,
                tag_id BIGINT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_note_tag (note_id, tag_id),
                INDEX idx_nt_tag (tag_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 计划 / 番茄钟（2026-12-02，v2.2 计划功能）：plans 是学习目标，
        # focus_sessions 是一次专注记录；统计接口直接按这两张表聚合，不另建统计表。
        # target_type：minutes=累计专注分钟 / read=读完（current_value 是关联笔记的
        # 阅读进度 pct，target_value 一般为 100）/ review=复习篇数（一次完成番茄计 1 篇）。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS plans (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                title VARCHAR(100) NOT NULL,
                doc_id BIGINT NULL,
                folder VARCHAR(64) NULL,
                target_type VARCHAR(16) NOT NULL DEFAULT 'minutes',
                target_value INT NOT NULL DEFAULT 0,
                current_value INT NOT NULL DEFAULT 0,
                deadline DATE NULL,
                remind_time DATETIME NULL,
                daily_tomatoes INT NOT NULL DEFAULT 0,
                status VARCHAR(16) NOT NULL DEFAULT 'active',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_plan_user (user_id, status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 计划自设提醒时间（2026-12-12）：remind_time 空=沿用截止日默认
        # 提醒（前一天 20 点/当天 9 点/逾期次日 9 点，客户端 reminders.dart
        # 单套排期）；设了则到点单独提醒。已存在的 plans 补列，幂等。
        try:
            cur.execute("ALTER TABLE plans ADD COLUMN remind_time DATETIME NULL")
        except Exception:
            pass
        # AI 计划复习安排（2026-12-12）：按掌握度排的重读/重做随计划
        # 落库，计划页能看回来；空=没排。已存在的 plans 补列，幂等。
        try:
            cur.execute("ALTER TABLE plans ADD COLUMN review_note TEXT NULL")
        except Exception:
            pass
        cur.execute("""
            CREATE TABLE IF NOT EXISTS focus_sessions (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                plan_id BIGINT NULL,
                doc_id BIGINT NULL,
                duration_min INT NOT NULL DEFAULT 25,
                actual_min INT NULL,
                status VARCHAR(16) NULL,
                started_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                ended_at DATETIME NULL,
                interrupt_reason VARCHAR(64) NULL,
                INDEX idx_fs_user (user_id, started_at),
                INDEX idx_fs_plan (plan_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # AI 助手宠物（2026-12-11 六只改版）：后端只存种类/名字/成长/
        # 亲密度/解锁与喂养流水，不碰核心数据。outfit 是商城装扮预留。
        # pet_feed_log 唯一键 (user_id, source, ref_key) 保证同一件事
        # 只喂一次（专注会话/计划/签到日期做 ref_key）。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS pet_state (
                user_id BIGINT PRIMARY KEY,
                growth INT NOT NULL DEFAULT 0,
                species VARCHAR(32) NOT NULL DEFAULT '',
                pet_name VARCHAR(32) NOT NULL DEFAULT '',
                pet_names TEXT NULL,
                intimacy INT NOT NULL DEFAULT 0,
                unlocked VARCHAR(255) NOT NULL DEFAULT '',
                outfit VARCHAR(64) NOT NULL DEFAULT '',
                personality_preset VARCHAR(32) NOT NULL DEFAULT '',
                personality_custom VARCHAR(500) NOT NULL DEFAULT '',
                mood INT NOT NULL DEFAULT 60,
                last_interact_at DATETIME NULL,
                last_fed_at DATETIME NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 六只改版给已存在的 pet_state 补列（幂等，列在就跳过）。
        for col, ddl in [
            ("species", "VARCHAR(32) NOT NULL DEFAULT ''"),
            ("pet_name", "VARCHAR(32) NOT NULL DEFAULT ''"),
            ("pet_names", "TEXT NULL"),
            ("intimacy", "INT NOT NULL DEFAULT 0"),
            ("unlocked", "VARCHAR(255) NOT NULL DEFAULT ''"),
            ("personality_preset", "VARCHAR(32) NOT NULL DEFAULT ''"),
            ("personality_custom", "VARCHAR(500) NOT NULL DEFAULT ''"),
            ("mood", "INT NOT NULL DEFAULT 60"),
            ("last_interact_at", "DATETIME NULL"),
            ("last_fed_at", "DATETIME NULL"),
        ]:
            try:
                cur.execute(f"ALTER TABLE pet_state ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        cur.execute("""
            CREATE TABLE IF NOT EXISTS pet_feed_log (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                source VARCHAR(16) NOT NULL,
                amount INT NOT NULL DEFAULT 0,
                ref_key VARCHAR(64) NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_pet_feed (user_id, source, ref_key),
                INDEX idx_pet_feed_user (user_id, id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 自定义宠物开放（2026-12-11）：宠物包+审核状态机，pending_* 为
        # 已上架新版本待审（旧版照常上架）；revenue_share_rate 分成留
        # 口子恒 0。规格 docs/custom-pet-spec.md，迁移同名 SQL 留痕。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS custom_pets (
                pet_id VARCHAR(32) PRIMARY KEY,
                author_id BIGINT NOT NULL,
                author_display VARCHAR(64) NOT NULL DEFAULT '',
                default_name VARCHAR(32) NOT NULL DEFAULT '',
                kind VARCHAR(32) NOT NULL DEFAULT '',
                description VARCHAR(255) NOT NULL DEFAULT '',
                manifest LONGTEXT NOT NULL,
                version VARCHAR(16) NOT NULL DEFAULT '1.0.0',
                status VARCHAR(16) NOT NULL DEFAULT 'pending_review',
                reject_reason VARCHAR(500) NULL,
                suggested_price INT NOT NULL DEFAULT 600,
                final_price INT NULL,
                revenue_share_rate DECIMAL(5,4) NOT NULL DEFAULT 0,
                sprites_dir VARCHAR(255) NULL,
                pending_manifest LONGTEXT NULL,
                pending_version VARCHAR(16) NULL,
                pending_sprites_dir VARCHAR(255) NULL,
                reviewed_by BIGINT NULL,
                reviewed_at DATETIME NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_cp_author_status (author_id, status),
                INDEX idx_cp_status (status, updated_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 专注分类（2026-12-10 专注重做）：专注与笔记脱钩——背单词、看网课、
        # 看纸质书都不发生在笔记里，专注先选分类再计时，计划/笔记只做可选
        # 关联。focus_categories 是每人一份的分类表（首次读取时由接口种下
        # 预置五类：背单词/网课/刷题/看书/写作业，可自建/改名/删）。
        # focus_sessions 加 category_id + category_name 快照：快照保证删分类
        # 不丢历史统计，改名时接口同步刷快照。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS focus_categories (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                name VARCHAR(32) NOT NULL,
                sort_order INT NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY uq_fc_user_name (user_id, name),
                INDEX idx_fc_user (user_id, sort_order)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        for col, ddl in [
            ("category_id", "BIGINT NULL"),
            ("category_name", "VARCHAR(32) NULL"),
            # 专注暂停/恢复（2026-12-27）：paused_at 非空=暂停中（剩余冻结），
            # paused_total_sec=历次暂停累计秒，剩余/实际分钟都扣掉它。
            ("paused_at", "DATETIME NULL"),
            ("paused_total_sec", "INT NOT NULL DEFAULT 0"),
        ]:
            try:
                cur.execute(f"ALTER TABLE focus_sessions ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        # 计划关联多篇笔记（2026-12-02，build 52）：plan_docs 是 plans 与 docs
        # 的关联表，一个计划可挂多篇笔记；plans.doc_id 仍保留，恒等于关联的
        # 第一篇（主笔记），老客户端与 focus/read 进度逻辑继续走它。
        # 复合主键即去重；回填把已有单篇 doc_id 的计划迁进来（INSERT IGNORE，
        # 包 try/except，可重跑——P2-24 全文索引的教训：多条 DDL 各自包，
        # 别让一条失败拖住后面）。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS plan_docs (
                plan_id BIGINT NOT NULL,
                doc_id BIGINT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (plan_id, doc_id),
                INDEX idx_pd_doc (doc_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        try:
            cur.execute("""
                INSERT IGNORE INTO plan_docs (plan_id, doc_id)
                SELECT id, doc_id FROM plans WHERE doc_id IS NOT NULL
            """)
        except Exception:
            pass
        # AI 总结缓存（2026-12-02，阅读器批遗留第 7 项）：一文一人一行，
        # 阅读器打开时先读缓存、有旧的直接显示，点“重新生成”才调模型
        # 并覆盖；总结按 user_id + doc_id 存取，不随笔记公开。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS note_summaries (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                doc_id BIGINT NOT NULL,
                user_id BIGINT NOT NULL,
                summary TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_note_summary (doc_id, user_id),
                INDEX idx_ns_user (user_id, updated_at)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 成就徽章（P2-27）：achievements 是目录（事实来源在 achievements.py，
        # 这里是入库镜像）；user_achievements 一行一档位（铜/银/金各一行），
        # 结算时 INSERT IGNORE 保证同一档位只发一次。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS achievements (
                `key` VARCHAR(32) PRIMARY KEY,
                name VARCHAR(32) NOT NULL,
                description VARCHAR(128) NOT NULL,
                icon VARCHAR(32) NOT NULL DEFAULT 'award',
                unit VARCHAR(8) NOT NULL DEFAULT '',
                tiers VARCHAR(64) NOT NULL DEFAULT '7,30,100',
                sort_order INT NOT NULL DEFAULT 0
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS user_achievements (
                user_id BIGINT NOT NULL,
                achievement_key VARCHAR(32) NOT NULL,
                tier TINYINT NOT NULL,
                achieved_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, achievement_key, tier),
                INDEX idx_ua_user (user_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        # 成就奖励账本（2026-12-11）：达成建 pending、领取原子转 claimed
        # 并走 point_logs 发币；迁移文件 20261211_achievement_rewards.sql 同定义。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS achievement_rewards (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                user_id BIGINT NOT NULL,
                achievement_key VARCHAR(32) NOT NULL,
                tier TINYINT NOT NULL,
                coins INT NOT NULL,
                status VARCHAR(16) NOT NULL DEFAULT 'pending',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                claimed_at DATETIME NULL,
                UNIQUE KEY uq_ach_reward (user_id, achievement_key, tier),
                INDEX idx_ar_user (user_id, status)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        try:
            from achievements import ACHIEVEMENTS as _ACH_DEFS
            for _i, _a in enumerate(_ACH_DEFS):
                cur.execute("""INSERT INTO achievements (`key`, name, description, icon, unit, tiers, sort_order)
                               VALUES (%s, %s, %s, %s, %s, %s, %s)
                               ON DUPLICATE KEY UPDATE name=VALUES(name), description=VALUES(description),
                               icon=VALUES(icon), unit=VALUES(unit), tiers=VALUES(tiers), sort_order=VALUES(sort_order)""",
                            (_a['key'], _a['name'], _a['description'], _a['icon'], _a['unit'],
                             ','.join(str(t) for t in _a['tiers']), _i))
        except Exception:
            pass
        # 全文检索（P2-24）：生产 MySQL 建 ngram 全文索引（标题单列 + 标题/正文/提取文本/科目）；
        # 本地 MariaDB 不支持 ngram 解析器，跳过建索引（运行时自动走 LIKE 兜底）。
        # 注意：索引名要与 search.py 的 has_fulltext() 检查一致；69 篇小表，建索引极快。
        try:
            cur.execute("SELECT VERSION() AS v")
            _ver = (cur.fetchone() or {}).get('v', '')
            if 'MariaDB' not in _ver:
                try:
                    cur.execute("CREATE FULLTEXT INDEX ft_docs_title ON docs(title) WITH PARSER ngram")
                except Exception:
                    pass
                try:
                    cur.execute("CREATE FULLTEXT INDEX ft_docs_body ON docs(title, content, extracted_md, type) WITH PARSER ngram")
                except Exception:
                    pass
        except Exception:
            pass
        # 用户表
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                username VARCHAR(64) NOT NULL UNIQUE,
                password_hash VARCHAR(255) NOT NULL,
                role VARCHAR(16) NOT NULL DEFAULT 'user',
                nickname VARCHAR(64),
                public_id VARCHAR(16),
                email VARCHAR(128),
                email_verified TINYINT NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        try:
            cur.execute("ALTER TABLE users ADD COLUMN public_id VARCHAR(16) NULL")
        except Exception:
            pass
        try:
            cur.execute("ALTER TABLE users ADD COLUMN email VARCHAR(128)")
            cur.execute("ALTER TABLE users ADD COLUMN email_verified TINYINT NOT NULL DEFAULT 0")
        except Exception:
            pass
        try:
            cur.execute("CREATE UNIQUE INDEX uq_users_public_id ON users(public_id)")
        except Exception:
            pass
        try:
            cur.execute("CREATE UNIQUE INDEX uq_users_email ON users(email)")
        except Exception:
            pass
        # ── 用户资料扩展：头像/简介/喜好/知屿币/阅读时长 ──
        for col, ddl in [
            ("avatar", "VARCHAR(255)"),
            # 选中的默认头像插画下标（0-5）：NULL 表示用系统按 id 哈希分配的那个；
            # 用户在注册完善页里选了别的插画才写这里（新用户昵称 + 完善页，2026-12-02）
            ("avatar_index", "INT DEFAULT NULL"),
            ("bio", "VARCHAR(255)"),
            # 主页签名（2026-12-12 yao 定）：首页顶部胶囊显示，空=用默认鼓励句轮换
            ("home_signature", "VARCHAR(120)"),
            ("interests", "VARCHAR(255)"),
            ("points", "INT NOT NULL DEFAULT 0"),
            ("read_seconds", "INT NOT NULL DEFAULT 0"),
            ("ai_used", "INT NOT NULL DEFAULT 0"),
            ("ai_quota_bonus", "INT NOT NULL DEFAULT 0"),
            ("badge", "VARCHAR(32) DEFAULT NULL"),
            ("avatar_frame", "VARCHAR(32) DEFAULT NULL"),
            ("cover", "VARCHAR(255) DEFAULT NULL"),
            ("likes_public", "TINYINT NOT NULL DEFAULT 1"),
            ("favorites_public", "TINYINT NOT NULL DEFAULT 1"),
            # 隐私全面化（2026-12-11 设置定案）：默认全公开，老用户行为不变
            ("search_visible", "TINYINT NOT NULL DEFAULT 1"),
            ("online_visible", "TINYINT NOT NULL DEFAULT 1"),
            ("read_receipts", "TINYINT NOT NULL DEFAULT 1"),
            ("annotations_public", "TINYINT NOT NULL DEFAULT 1"),
            ("profile_visible", "TINYINT NOT NULL DEFAULT 1"),
            ("following_public", "TINYINT NOT NULL DEFAULT 1"),
            ("dm_permission", "VARCHAR(16) NOT NULL DEFAULT 'all'"),
            ("username_changed_at", "DATETIME DEFAULT NULL"),
            ("banned", "TINYINT NOT NULL DEFAULT 0"),
            ("admin_perms", "TEXT NULL"),
            # 账号注销（软注销）：非空=已注销，登录被拒、令牌失效、作者名展示「已注销用户」
            ("cancelled_at", "DATETIME DEFAULT NULL"),
            # 专注预置分类只种一次：删空后不复活（无标记时删到最后一个
            # 会整批回来，看起来像删除没生效）
            ("focus_cats_seeded", "TINYINT NOT NULL DEFAULT 0"),
        ]:
            try:
                cur.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        # ── 持久化登录会话（token 存库，服务重启不失效） ──
        cur.execute("""CREATE TABLE IF NOT EXISTS tokens (
            token CHAR(48) PRIMARY KEY,
            session_id CHAR(36) NULL,
            user_id BIGINT NOT NULL,
            device_name VARCHAR(80) NULL,
            platform VARCHAR(32) NULL,
            user_agent VARCHAR(255) NULL,
            ip_address VARCHAR(64) NULL,
            last_seen_at DATETIME NULL,
            expires_at DATETIME NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 登录设备管理：老 token 补公开 session_id（不暴露 token 本身）
        # 与设备元数据。init_db 幂等，生产启动自动迁移。
        for col, ddl in [
            ("session_id", "CHAR(36) NULL"),
            ("device_name", "VARCHAR(80) NULL"),
            ("platform", "VARCHAR(32) NULL"),
            ("user_agent", "VARCHAR(255) NULL"),
            ("ip_address", "VARCHAR(64) NULL"),
            ("last_seen_at", "DATETIME NULL"),
            # 设备席位（2026-12-11）：四类各一，网页靠 browser_id 认同一浏览器
            ("device_category", "VARCHAR(16) NULL"),
            ("browser_id", "VARCHAR(64) NULL"),
        ]:
            try:
                cur.execute(f"ALTER TABLE tokens ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        try:
            cur.execute("UPDATE tokens SET session_id=UUID() WHERE session_id IS NULL OR session_id=''")
            cur.execute("CREATE UNIQUE INDEX uq_tokens_session_id ON tokens(session_id)")
        except Exception:
            pass
        # 被同类新登录踢下线的墓碑：旧设备收到明确提醒（只存 token 哈希）
        cur.execute("""CREATE TABLE IF NOT EXISTS revoked_tokens (
            token_hash CHAR(64) PRIMARY KEY,
            user_id BIGINT NOT NULL,
            reason VARCHAR(255) NOT NULL,
            expires_at DATETIME NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── AI 设置与自带密钥（模型选择/联网开关/BYOK 加密密钥，只存密文+尾号） ──
        cur.execute("""CREATE TABLE IF NOT EXISTS user_ai_settings (
            user_id BIGINT PRIMARY KEY,
            model_id VARCHAR(64) NOT NULL DEFAULT 'deepseek-v4-flash',
            web_search_enabled TINYINT NOT NULL DEFAULT 1,
            byok_key_enc TEXT NULL,
            byok_key_tail VARCHAR(8) NULL,
            byok_enabled TINYINT NOT NULL DEFAULT 0,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 主页背景历史（QQ 风格，可回看历史背景） ──
        cur.execute("""CREATE TABLE IF NOT EXISTS user_covers (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            cover VARCHAR(255) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_uid (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 头像历史（编辑资料「更换头像」弹层：用过的头像可换回） ──
        # kind='url' 自定义上传图（value=/uploads/... 路径）/
        # kind='preset' 预置插画（value=下标字符串）；同一条目只存一行，
        # 重新使用时删旧行重插（id 最大 = 最近使用，列表按 id DESC）。
        cur.execute("""CREATE TABLE IF NOT EXISTS user_avatars (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            kind VARCHAR(8) NOT NULL,
            value VARCHAR(255) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_uid (user_id),
            UNIQUE KEY uq_user_avatar (user_id, kind, value)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── docs 多用户化：user_id / 可见性 / 互动计数 ──
        for col, ddl in [
            # type 在 CREATE TABLE 里有，但老表（先于 type 列建的）靠这里
            # 补；漏了它 test_series 在老本地库上红（2026-12-28 核真）。
            ("type", "VARCHAR(100) NOT NULL DEFAULT ''"),
            ("user_id", "BIGINT DEFAULT NULL"),
            ("visibility", "VARCHAR(16) NOT NULL DEFAULT 'private'"),
            ("likes_count", "INT NOT NULL DEFAULT 0"),
            ("favorites_count", "INT NOT NULL DEFAULT 0"),
            ("comments_count", "INT NOT NULL DEFAULT 0"),
            ("downloads_count", "INT NOT NULL DEFAULT 0"),
            ("pinned_until", "DATETIME DEFAULT NULL"),
            ("origin_id", "BIGINT DEFAULT NULL"),
            ("audit_status", "VARCHAR(16) NOT NULL DEFAULT ''"),
            ("audit_reason", "VARCHAR(255) DEFAULT NULL"),
            ("folder_id", "BIGINT DEFAULT NULL"),
            ("version", "INT NOT NULL DEFAULT 1"),
            # 分歧 #9 防线 2（00 §9.3）：公开时隐藏批注，默认关 = 公开时批注可见。
            ("hide_annotations", "TINYINT(1) NOT NULL DEFAULT 0"),
            # 克隆三规矩（00 §3.4/§9.2，2026-12-12）：作者可关允许克隆
            # （默认开）；origin_* 是克隆时快照——署名不随原文删/转私密
            # 消失，origin_version 供「原文已更新只提示」比对。
            ("allow_clone", "TINYINT(1) NOT NULL DEFAULT 1"),
            ("origin_version", "INT DEFAULT NULL"),
            ("origin_title", "VARCHAR(255) DEFAULT NULL"),
            ("origin_author", "VARCHAR(128) DEFAULT NULL"),
            # 回收站（2026-12-11）：删笔记软删标记，非空=在回收站
            # （保留 30 天可恢复）；与 resources.trashed_at 同写同清，
            # 逻辑见 recycle_bin.py，迁移 20261211_recycle_bin.sql。
            ("trashed_at", "DATETIME DEFAULT NULL"),
        ]:
            try:
                cur.execute(f"ALTER TABLE docs ADD COLUMN {col} {ddl}")
            except Exception:
                pass
        try:
            cur.execute("CREATE INDEX idx_docs_folder ON docs(folder_id)")
        except Exception:
            pass
        try:
            cur.execute("CREATE INDEX idx_docs_trashed ON docs(user_id, trashed_at)")
        except Exception:
            pass
        # ── 文件注册表 + 用户配额（00 §3.5）：本批只建表，上传逻辑未接 ──
        # limit_bytes 默认 5GB=5368709120（00 原稿 5242880 是笔误，实为 5MB）
        cur.execute("""CREATE TABLE IF NOT EXISTS files (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            sha256 CHAR(64) UNIQUE NOT NULL,
            size_bytes BIGINT NOT NULL,
            mime VARCHAR(64),
            owner_user_id BIGINT NOT NULL,
            ref_count INT DEFAULT 1,
            storage_path VARCHAR(255) NOT NULL,
            created_at DATETIME,
            INDEX idx_owner (owner_user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS user_quota (
            user_id BIGINT PRIMARY KEY,
            used_bytes BIGINT DEFAULT 0,
            limit_bytes BIGINT DEFAULT 5368709120,
            plan VARCHAR(16) DEFAULT 'free'
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 文件真上传者（2026-12-28 全量核真）：files 按 sha256 全局
        # 去重、owner 只记首传者，后传同一份字节的人复用路径却过不了
        # 归属校验（封面链死循环）。逐个记录真上传者，校验认它；
        # 字节本就在上传者手里，不泄密。存量按 owner 回填。 ──
        cur.execute("""CREATE TABLE IF NOT EXISTS file_uploaders (
            file_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            created_at DATETIME,
            PRIMARY KEY (file_id, user_id),
            INDEX idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""INSERT IGNORE INTO file_uploaders
            (file_id, user_id, created_at)
            SELECT id, owner_user_id, created_at FROM files
            WHERE owner_user_id > 0""")
        # ── 统一手写 + AI 异步任务（00 §3.5 / 07 §3.2 §3.3，第二批）：只建表 ──
        # ink_strokes：块/图层/批注手写统一存储，笔画二进制存 LONGBLOB 本体。
        # AUTO_INCREMENT 抬到 1e9：与旧 note_inks 的小 id 空间错开，
        # 使 /api/inks/<id> 的新旧分发可按「哪张表有这行」无歧义判定。
        cur.execute("""CREATE TABLE IF NOT EXISTS ink_strokes (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            resource_id BIGINT NOT NULL,
            kind ENUM('block','layer','annotation') NOT NULL,
            block_id VARCHAR(64) NULL,
            page_id BIGINT NULL,
            owner_user_id BIGINT NOT NULL,
            strokes LONGBLOB NOT NULL,
            bbox_x DOUBLE, bbox_y DOUBLE,
            bbox_w DOUBLE, bbox_h DOUBLE,
            canvas_w INT, canvas_h INT,
            source_version INT,
            created_at DATETIME,
            updated_at DATETIME,
            INDEX idx_res_kind (resource_id, kind)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        try:
            cur.execute("ALTER TABLE ink_strokes AUTO_INCREMENT = 1000000000")
        except Exception:
            pass
        # 手写 OCR 索引（2026-12-12 第一片）：笔画渲染识别出的文本，一块一行，
        # 只供搜索匹配自己的手写（search.py），不写正文。见 ink_ocr.py。
        cur.execute("""CREATE TABLE IF NOT EXISTS ink_ocr (
            ink_id BIGINT PRIMARY KEY,
            resource_id BIGINT NOT NULL,
            owner_user_id BIGINT NOT NULL,
            text LONGTEXT NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'done',
            engine VARCHAR(32) NOT NULL DEFAULT 'tesseract',
            strokes_hash CHAR(64) NOT NULL DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_ink_ocr_res (resource_id),
            INDEX idx_ink_ocr_owner (owner_user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS ai_tasks (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            kind VARCHAR(32) NOT NULL,
            input_ref VARCHAR(255),
            model VARCHAR(64),
            prompt_version INT,
            status ENUM('pending','running','done','failed'),
            tokens_in INT, tokens_out INT,
            cost_cents INT,
            result_ref VARCHAR(255),
            error TEXT,
            created_at DATETIME, finished_at DATETIME
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS import_tasks (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            filename VARCHAR(255) NOT NULL DEFAULT '',
            title VARCHAR(255) NOT NULL DEFAULT '',
            mode VARCHAR(16) NOT NULL DEFAULT 'auto',
            kind VARCHAR(16) NOT NULL DEFAULT '',
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            stage VARCHAR(32) NOT NULL DEFAULT 'queued',
            progress INT NOT NULL DEFAULT 0,
            doc_id BIGINT NULL,
            error TEXT NULL,
            result JSON NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            finished_at DATETIME NULL,
            INDEX idx_import_tasks_user (user_id, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS ai_artifacts (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            resource_id BIGINT NOT NULL,
            kind ENUM('summary','outline','flashcards','quiz') NOT NULL,
            payload LONGTEXT,
            source_version INT NOT NULL,
            stale TINYINT(1) DEFAULT 0,
            created_at DATETIME,
            INDEX idx_res_kind (resource_id, kind, stale)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 统一资源表（00 §3.5，第三批）：只建表 + docs 双写，读路径不切 ──
        # resources.id == docs.id（第二批 ink_strokes/ai_tasks 的 resource_id
        # 已按此约定存 docs.id）；双写逻辑见 resource_sync.py。
        cur.execute("""CREATE TABLE IF NOT EXISTS resources (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            kind ENUM('note','paper','file') NOT NULL,
            title VARCHAR(255) NOT NULL,
            visibility ENUM('private','unlisted','public') DEFAULT 'private',
            allow_clone TINYINT(1) DEFAULT 1,
            folder_id BIGINT NULL,
            cover_file_id BIGINT NULL,
            version INT NOT NULL DEFAULT 1,
            content_size INT DEFAULT 0,
            audit_status VARCHAR(16) DEFAULT 'pass',
            origin_resource_id BIGINT NULL,
            created_at DATETIME,
            updated_at DATETIME,
            deleted_at DATETIME NULL,
            INDEX idx_user_kind (user_id, kind, deleted_at),
            INDEX idx_sync (user_id, updated_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 回收站标记（2026-12-11）：与 docs.trashed_at 同写同清；
        # deleted_at 是迁移期归档软删、trashed_at 才是回收站，
        # 老归档行 trashed_at 为空不会在回收站复活。见 recycle_bin.py。
        try:
            cur.execute("ALTER TABLE resources ADD COLUMN trashed_at DATETIME DEFAULT NULL")
        except Exception:
            pass
        # 克隆来源快照（docs 同名列双写同步；allow_clone 建表已有）
        for _col, _ddl in [("origin_version", "INT DEFAULT NULL"),
                           ("origin_title", "VARCHAR(255) DEFAULT NULL"),
                           ("origin_author", "VARCHAR(128) DEFAULT NULL")]:
            try:
                cur.execute(f"ALTER TABLE resources ADD COLUMN {_col} {_ddl}")
            except Exception:
                pass
        try:
            cur.execute("CREATE INDEX idx_resources_trashed ON resources(user_id, trashed_at)")
        except Exception:
            pass
        # resources 补齐 18 列（2026-12-29 核真）：此前只有迁移
        # 20261208_resources_full_columns.sql 有这 18 列（含
        # comments_count），init_db 没同步，本地库重建后缺列、
        # rankings/resource_sync 直接炸。生产已跑迁移不受影响；
        # 这里与迁移同定义幂等补齐，列在就跳过，迁移文件保留留痕。
        for _col, _ddl in [
            ("type", "VARCHAR(100) NOT NULL"),
            ("slug", "VARCHAR(255) NOT NULL"),
            ("public_id", "VARCHAR(16) NULL"),
            ("content", "LONGTEXT NOT NULL"),
            ("extracted_md", "LONGTEXT NULL"),
            ("cover", "VARCHAR(255) NULL"),
            ("hide_annotations", "TINYINT(1) NOT NULL DEFAULT 0"),
            ("likes_count", "INT NOT NULL DEFAULT 0"),
            ("favorites_count", "INT NOT NULL DEFAULT 0"),
            ("comments_count", "INT NOT NULL DEFAULT 0"),
            ("downloads_count", "INT NOT NULL DEFAULT 0"),
            ("pinned_until", "DATETIME NULL"),
            ("downloadable", "TINYINT NOT NULL DEFAULT 1"),
            ("price", "INT NOT NULL DEFAULT 0"),
            ("preview_only", "TINYINT NOT NULL DEFAULT 0"),
            ("format", "VARCHAR(16) NOT NULL DEFAULT 'md'"),
            ("attachment", "VARCHAR(255) NULL"),
            ("audit_reason", "VARCHAR(255) NULL"),
        ]:
            try:
                cur.execute(f"ALTER TABLE resources ADD COLUMN {_col} {_ddl}")
            except Exception:
                pass
        # 写重定向 A1（第 23 步片 4）：正文落点在 resources，配套全文索引与
        # docs 同机制——生产 MySQL 用 ngram 在此建；本地 MariaDB 无 ngram，
        # 由 ai_routes.ensure_fulltext_indexes 惰性建普通 FULLTEXT 兜底
        # （search.has_fulltext_res 只在 MySQL 且索引齐备时才走 MATCH，
        # 索引未就绪自动回落 LIKE，不出现索引真空）。
        try:
            cur.execute("SELECT VERSION() AS v")
            _dbv = (cur.fetchone() or {}).get('v', '')
        except Exception:
            _dbv = ''
        if 'MariaDB' not in _dbv:
            for _ft_sql in (
                "CREATE FULLTEXT INDEX ft_resources_title ON resources(title) WITH PARSER ngram",
                "CREATE FULLTEXT INDEX ft_resources_body ON resources(title, content, extracted_md, type) WITH PARSER ngram",
            ):
                try:
                    cur.execute(_ft_sql)
                except Exception:
                    pass
        # ── 题库（00 学习闭环，2026-12-06 题库数据层批）：只建表 ──
        # 题目独立于笔记：来源（source_type/source_id/source_anchor）只是回链，
        # 删来源不删题。作答与掌握度按 (user_id, question_id) 挂，与题目作者解耦。
        cur.execute("""CREATE TABLE IF NOT EXISTS questions (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            owner_id BIGINT NOT NULL,
            stem TEXT NOT NULL,
            stem_image VARCHAR(512) NULL,
            qtype ENUM('single','multiple','blank','essay') NOT NULL,
            options JSON NULL,
            answer JSON NULL,
            explanation TEXT NULL,
            difficulty TINYINT NOT NULL DEFAULT 3,
            source_type ENUM('note','file','paper') NULL,
            source_id BIGINT NULL,
            source_anchor VARCHAR(255) NULL,
            original_image VARCHAR(512) NULL,
            created_at DATETIME,
            updated_at DATETIME,
            INDEX idx_owner_source (owner_id, source_type, source_id),
            INDEX idx_owner_created (owner_id, created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 题库第六片（出题区完整形态）：原文依据 source_quote（00 §8.4
        # 每道题必须附上它来自笔记的哪一句；generate 草稿与入库都透传）。
        # 旧库补列（新库建表时列不存在，条件 ALTER 只跑一次）。
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='questions' AND COLUMN_NAME='source_quote'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE questions ADD COLUMN source_quote TEXT DEFAULT NULL")
        # 掌握度地图知识点维度：题目带 knowledge_tag 短标签（AI 出题
        # 产出/手动填改）；旧题为 NULL，地图里明说「未分类」。
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='questions' AND COLUMN_NAME='knowledge_tag'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE questions ADD COLUMN knowledge_tag VARCHAR(100) DEFAULT NULL")
            cur.execute("ALTER TABLE questions ADD INDEX idx_owner_knowledge (owner_id, knowledge_tag)")
        cur.execute("""CREATE TABLE IF NOT EXISTS question_attempts (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            question_id BIGINT NOT NULL,
            given_answer JSON NULL,
            correct TINYINT(1) NULL,
            created_at DATETIME,
            INDEX idx_user_q (user_id, question_id, created_at),
            INDEX idx_user_correct (user_id, correct, created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 题库第九片 AI 判题（2026-12-10）：判题结果落作答行本身——
        # ai_score 0-100 分、ai_comment 评语（≤500 字，执行器写时截断）；
        # correct 由执行器按「≥60 分算对」回填，掌握度与错题本共用该口径。
        # ai_artifacts.kind 是 ENUM 无 'grade'，判题结果不进产物表。
        for col, ddl in [
            ("ai_score", "INT NULL"),
            ("ai_comment", "TEXT NULL"),
            # 考试手写答题（2026-12-12）：笔画 JSON {width,height,strokes}，
            # 只存不识别，纯手写不参与 AI 判分（明说，不假装判了）。
            ("ink_answer", "LONGTEXT NULL"),
            # 考试历史（2026-12-12）：作答归到哪一场考试，NULL=平时练习。
            ("exam_session_id", "BIGINT NULL"),
            # 评分标准逐点明细（2026-12-29）：grading 对象 JSON
            # （status/points 逐点得分依据/草稿标准），判题任务轮询
            # 与同步打分共用一份落盘，旧作答为 NULL。
            ("ai_grading", "JSON NULL"),
        ]:
            cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS "
                        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='question_attempts' "
                        "AND COLUMN_NAME=%s", (col,))
            if (cur.fetchone() or {}).get('c', 0) == 0:
                cur.execute(f"ALTER TABLE question_attempts ADD COLUMN {col} {ddl}")
        # 学习AI六走（2027-01-02）：作答幂等键，连点/重试认回原作答
        # 不双记错题次数与掌握度；路由内也有兜底补列。
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='question_attempts' "
                    "AND COLUMN_NAME='client_request_id'")
        if (cur.fetchone() or {}).get('c', 0) == 0:
            cur.execute("ALTER TABLE question_attempts ADD COLUMN "
                        "client_request_id VARCHAR(64) NULL")
            cur.execute("ALTER TABLE question_attempts ADD UNIQUE KEY "
                        "uq_attempt_client_req (user_id, client_request_id)")
        # 考试历史（2026-12-12）：一场考试一行，逐题作答仍在
        # question_attempts、靠 exam_session_id 挂回来；total_count 是
        # 卷面总题数（没答的也算），duration_sec 是整场用时。
        cur.execute("""CREATE TABLE IF NOT EXISTS exam_sessions (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            total_count INT NOT NULL,
            duration_sec INT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            INDEX idx_exam_user_created (user_id, created_at, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        try:
            cur.execute("CREATE INDEX idx_attempt_exam_session "
                        "ON question_attempts (exam_session_id)")
        except Exception:
            pass
        cur.execute("""CREATE TABLE IF NOT EXISTS question_mastery (
            user_id BIGINT NOT NULL,
            question_id BIGINT NOT NULL,
            mastery DOUBLE NOT NULL DEFAULT 0,
            due_at DATETIME NULL,
            updated_at DATETIME,
            PRIMARY KEY (user_id, question_id),
            INDEX idx_user_due (user_id, due_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 题库三件（2026-12-29 build89）：题型扩展 / 试卷导入 / 纠错 ──
        # qtype/source_type 原是 ENUM，新题型/新来源进不去；改 VARCHAR
        # 由应用层枚举校验（QTYPES/SOURCE_TYPES），以后加题型不用改表。
        # MODIFY 幂等：已是 VARCHAR 时重复执行无副作用。
        try:
            cur.execute("ALTER TABLE questions MODIFY COLUMN qtype VARCHAR(32) NOT NULL")
            cur.execute("ALTER TABLE questions MODIFY COLUMN source_type VARCHAR(32) NULL")
        except Exception:
            pass
        for col, ddl in [
            # 材料分析题的材料正文（与题干分开存，作答时先看材料）
            ("material", "TEXT NULL"),
            # 主观题评分要点 JSON 数组，AI 按要点批改
            ("grading_points", "JSON NULL"),
            # 本题满分（试卷导入/手动设；NULL 时批改按百分制）
            ("score", "DOUBLE NULL"),
            # 来源种类细分：user_note/ai_note/topic/exam_paper/file/paper
            # （AI 生成的笔记作来源时依据须标注，不能冒充人工笔记）
            ("source_kind", "VARCHAR(32) NULL"),
            # 纠错：修正存回时间与说明（题目展示「已修正」）
            ("corrected_at", "DATETIME NULL"),
            ("correction_note", "VARCHAR(255) NULL"),
            # 「题目有问题」标记：标记后抽题/练习不再推送
            ("flagged_at", "DATETIME NULL"),
            ("flag_reason", "VARCHAR(255) NULL"),
        ]:
            cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS "
                        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='questions' "
                        "AND COLUMN_NAME=%s", (col,))
            if (cur.fetchone() or {}).get('c', 0) == 0:
                cur.execute(f"ALTER TABLE questions ADD COLUMN {col} {ddl}")
        # 我的试卷：文件导入识别出的整张试卷。草稿期题目只存在
        # exam_paper_items.draft（不进题库、不被抽题）；确认后逐题
        # 建 questions 行并回链 question_id，整卷作答/错题本复用题库。
        cur.execute("""CREATE TABLE IF NOT EXISTS exam_papers (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            owner_id BIGINT NOT NULL,
            title VARCHAR(255) NOT NULL,
            source_filename VARCHAR(255) NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'draft',
            duration_min INT NULL,
            total_score DOUBLE NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_paper_owner (owner_id, created_at, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS exam_paper_items (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            paper_id BIGINT NOT NULL,
            section_title VARCHAR(255) NULL,
            section_order INT NOT NULL DEFAULT 0,
            item_order INT NOT NULL DEFAULT 0,
            item_no INT NULL,
            draft JSON NULL,
            confidence DOUBLE NULL,
            warnings JSON NULL,
            confirmed TINYINT(1) NOT NULL DEFAULT 0,
            question_id BIGINT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_paper_items (paper_id, section_order, item_order, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 整卷作答场次挂试卷 + 得分（exam_sessions 原只有题数/用时）
        for col, ddl in [("paper_id", "BIGINT NULL"),
                         ("score", "DOUBLE NULL"),
                         ("total_score", "DOUBLE NULL")]:
            cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS "
                        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='exam_sessions' "
                        "AND COLUMN_NAME=%s", (col,))
            if (cur.fetchone() or {}).get('c', 0) == 0:
                cur.execute(f"ALTER TABLE exam_sessions ADD COLUMN {col} {ddl}")
        # 交卷幂等（2027-01-01 学习遗留四）：client_request_id 是
        # 客户端为一次交卷生成的键，超时重试复用同一个，后端认重
        # 回原场次、不建第二场、掌握度不重复涨（唯一键 NULL 不参
        # 与）；result_json 存整卷判分结果快照，重试原样回。整卷
        # 交卷与交卷建场次共用这一列。
        for col, ddl in [("client_request_id", "VARCHAR(64) NULL"),
                         ("result_json", "LONGTEXT NULL")]:
            cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS "
                        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='exam_sessions' "
                        "AND COLUMN_NAME=%s", (col,))
            if (cur.fetchone() or {}).get('c', 0) == 0:
                cur.execute(f"ALTER TABLE exam_sessions ADD COLUMN {col} {ddl}")
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.STATISTICS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='exam_sessions' "
                    "AND INDEX_NAME='uq_exam_client_req'")
        if (cur.fetchone() or {}).get('c', 0) == 0:
            cur.execute("ALTER TABLE exam_sessions ADD UNIQUE KEY "
                        "uq_exam_client_req (user_id, client_request_id)")
        # 评分标准（2026-12-29 追加）：主观题逐点打分的依据。
        # 三来源 ai（按题目+参考答案生成）/ file·paste（上传或粘贴
        # 识别）/ manual（手动编辑）；draft 须用户确认才生效——
        # 没确认的标准不许黑箱打分。绑定题目（question_id）复用，
        # 试卷整卷生成的另带 paper_id 方便整卷查看。
        cur.execute("""CREATE TABLE IF NOT EXISTS grading_rubrics (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            owner_id BIGINT NOT NULL,
            question_id BIGINT NULL,
            paper_id BIGINT NULL,
            title VARCHAR(255) NULL,
            source VARCHAR(16) NOT NULL DEFAULT 'ai',
            source_filename VARCHAR(255) NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'draft',
            points JSON NOT NULL,
            total_score DOUBLE NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            INDEX idx_rubric_question (question_id, status, id),
            INDEX idx_rubric_paper (paper_id, id),
            INDEX idx_rubric_owner (owner_id, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 文件夹树（P1）：parent_id 为 NULL 表示顶层；同用户同父级下 name 唯一
        #   由 API 层保证（MySQL 唯一索引把 NULL 视为互不相同，无法直接约束顶层重名）
        cur.execute("""CREATE TABLE IF NOT EXISTS folders (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            parent_id BIGINT DEFAULT NULL,
            name VARCHAR(100) NOT NULL,
            sort_order INT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            KEY idx_user_parent (user_id, parent_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 广场系列（2026-12-10，yao 点名：文章按套系成书）：系列 = 一本书，
        # 作者把自己已公开的文章编成带顺序的目录；note_series_items 只存
        # 归属与顺序，章节的可见性实时按文章当前 visibility 判（文章转私密
        # 后游客侧自动消失，取严）。文件夹是私人整理，不复用。
        cur.execute("""CREATE TABLE IF NOT EXISTS note_series (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            title VARCHAR(120) NOT NULL,
            cover VARCHAR(255) NULL,
            description TEXT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            KEY idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 文件夹与合集打通（2026-12-11，yao 质疑文件夹为何不能直接当合集）：
        # note_series.source_folder_id 记住合集来自哪个文件夹（NULL=手动建/
        # 整套上传）。文件夹仍是私人整理、合集仍是公开成书，只加来源关联，
        # 不合并两张表。加列幂等包 try，迁移文件同步一份。
        try:
            cur.execute("ALTER TABLE note_series ADD COLUMN source_folder_id BIGINT NULL")
        except Exception:
            pass
        try:
            cur.execute("CREATE INDEX idx_series_source_folder ON note_series (source_folder_id)")
        except Exception:
            pass
        # 管理员隐藏合集（2026-12-26 后台第六刀）：hidden=1 广场不展示、
        # 非作者详情 404，章节笔记不动；加列幂等包 try，迁移同步一份。
        try:
            cur.execute("ALTER TABLE note_series ADD COLUMN hidden TINYINT NOT NULL DEFAULT 0")
        except Exception:
            pass
        cur.execute("""CREATE TABLE IF NOT EXISTS note_series_items (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            series_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            sort_order INT NOT NULL DEFAULT 0,
            upload_key VARCHAR(80) NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_series_doc (series_id, doc_id),
            UNIQUE KEY uq_series_upload_key (series_id, upload_key),
            KEY idx_series (series_id, sort_order)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS doc_subscriptions (
            user_id BIGINT NOT NULL, doc_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, doc_id), KEY idx_doc (doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS doc_references (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            from_doc_id BIGINT NOT NULL, to_doc_id BIGINT NOT NULL,
            from_user_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_ref (from_doc_id, to_doc_id), KEY idx_to (to_doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS series_follows (
            user_id BIGINT NOT NULL, series_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, series_id), KEY idx_series (series_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 整套上传幂等键：单篇失败重试时靠它认出已传好的章节，
        # 不重复建文章。旧库补列/补唯一索引（已存在就跳过）。
        try:
            cur.execute("ALTER TABLE note_series_items ADD COLUMN upload_key VARCHAR(80) NULL")
        except Exception:
            pass
        try:
            cur.execute("CREATE UNIQUE INDEX uq_series_upload_key ON note_series_items(series_id, upload_key)")
        except Exception:
            pass
        # 旧笔记归属：迁移给第一个 admin（若无主则保持 NULL=系统笔记）
        cur.execute("SELECT id FROM users WHERE role='admin' ORDER BY id LIMIT 1")
        first_admin = cur.fetchone()
        if first_admin:
            cur.execute("UPDATE docs SET user_id=%s, visibility='private' WHERE user_id IS NULL", (first_admin['id'],))

        # AI 官方账号（username='ai'）：默认关注所有用户，可在私信里直接与它聊天
        cur.execute("SELECT id FROM users WHERE username='ai'")
        ai_row = cur.fetchone()
        ai_id = ai_row['id'] if ai_row else None
        if ai_id is None:
            cur.execute("INSERT INTO users (username, password_hash, role, nickname, email, email_verified) VALUES (%s, %s, 'ai', %s, NULL, 1)",
                        ('ai', generate_password_hash(secrets.token_hex(24)), 'AI 助手'))
            ai_id = cur.lastrowid
        # ── 互动新表 ──
        cur.execute("""CREATE TABLE IF NOT EXISTS note_likes (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_like (user_id, doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS note_favorites (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_fav (user_id, doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 句子收藏：书房「收藏的句子」用，同一用户同一篇笔记的同一句话只存一条
        cur.execute("""CREATE TABLE IF NOT EXISTS sentence_favorites (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            sentence TEXT NOT NULL,
            sentence_hash CHAR(64) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_sentence (user_id, doc_id, sentence_hash),
            KEY idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS note_shares (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_share (user_id, doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS note_comments (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            doc_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            content TEXT NOT NULL,
            parent_id BIGINT DEFAULT NULL,
            anchor VARCHAR(128),
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_doc (doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 评论点赞：一个用户对一条评论只记一条（点赞数用 COUNT 子查询算，不另存列）
        cur.execute("""CREATE TABLE IF NOT EXISTS comment_likes (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            comment_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_comment_like (user_id, comment_id),
            KEY idx_comment (comment_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        try:
            cur.execute("ALTER TABLE note_comments ADD COLUMN anchor VARCHAR(128)")
        except Exception:
            pass
        # ── 主题评分表 ──
        cur.execute("""CREATE TABLE IF NOT EXISTS note_ratings (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            doc_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            professional TINYINT NOT NULL DEFAULT 0,
            practical TINYINT NOT NULL DEFAULT 0,
            readable TINYINT NOT NULL DEFAULT 0,
            insight TINYINT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uq_rating (doc_id, user_id),
            KEY idx_doc (doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS note_rating_tags (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            doc_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            tag VARCHAR(20) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_tag (doc_id, user_id, tag),
            KEY idx_doc (doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        for col in ("downloadable TINYINT NOT NULL DEFAULT 1", "price INT NOT NULL DEFAULT 0", "preview_only TINYINT NOT NULL DEFAULT 0",
                    "format VARCHAR(16) NOT NULL DEFAULT 'md'", "attachment VARCHAR(255)"):
            try:
                cur.execute("ALTER TABLE docs ADD COLUMN " + col)
            except Exception:
                pass
        cur.execute("""CREATE TABLE IF NOT EXISTS reading_list (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            source VARCHAR(16) NOT NULL DEFAULT 'square',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_rl (user_id, doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS reading_progress (
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            pct TINYINT NOT NULL DEFAULT 0,
            heading VARCHAR(255) NULL,
            finished TINYINT NOT NULL DEFAULT 0,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS friendships (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            friend_id BIGINT NOT NULL,
            status VARCHAR(16) NOT NULL DEFAULT 'pending',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_friend (user_id, friend_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 好友备注（2026-12-29）：单向私有——我给好友起的名字只我自己看，
        # 对方列表里不出现；删好友时两边备注一并清（social_routes）。
        cur.execute("""CREATE TABLE IF NOT EXISTS friend_remarks (
            user_id BIGINT NOT NULL,
            friend_id BIGINT NOT NULL,
            remark VARCHAR(30) NOT NULL DEFAULT '',
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, friend_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS follows (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            follower_id BIGINT NOT NULL,
            followee_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_follow (follower_id, followee_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # AI 官方账号默认关注所有用户（follows 表创建后再建立关系，避免建表顺序问题）
        if ai_id:
            cur.execute("INSERT IGNORE INTO follows (follower_id, followee_id) SELECT %s, id FROM users WHERE id<>%s", (ai_id, ai_id))
        cur.execute("""CREATE TABLE IF NOT EXISTS messages (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            sender_id BIGINT NOT NULL,
            receiver_id BIGINT NOT NULL,
            content TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            read_at DATETIME NULL,
            KEY idx_msg_pair (sender_id, receiver_id),
            KEY idx_msg_recv (receiver_id, read_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 群聊 ──
        cur.execute("""CREATE TABLE IF NOT EXISTS chat_groups (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            name VARCHAR(64) NOT NULL,
            owner_id BIGINT NOT NULL,
            avatar VARCHAR(255) NULL,
            announcement TEXT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS chat_group_members (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            group_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_member (group_id, user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS group_messages (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            group_id BIGINT NOT NULL,
            sender_id BIGINT NOT NULL,
            content TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_group (group_id, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 消息升级（P2-28）：文件消息 kind/attachment + 群已读回执 message_reads
        try:
            cur.execute("ALTER TABLE messages ADD COLUMN kind VARCHAR(16) NOT NULL DEFAULT 'text'")
        except Exception:
            pass
        try:
            cur.execute("ALTER TABLE messages ADD COLUMN attachment TEXT NULL")
        except Exception:
            pass
        try:
            cur.execute("ALTER TABLE group_messages ADD COLUMN kind VARCHAR(16) NOT NULL DEFAULT 'text'")
        except Exception:
            pass
        try:
            cur.execute("ALTER TABLE group_messages ADD COLUMN attachment TEXT NULL")
        except Exception:
            pass
        # 群头像（build 50）：老表补 avatar 列。
        try:
            cur.execute("ALTER TABLE chat_groups ADD COLUMN avatar VARCHAR(255) NULL")
        except Exception:
            pass
        # 群公告（2026-12-27 网页群聊走查）：老表补 announcement 列。
        try:
            cur.execute("ALTER TABLE chat_groups ADD COLUMN announcement TEXT NULL")
        except Exception:
            pass
        cur.execute("""CREATE TABLE IF NOT EXISTS message_reads (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            message_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            read_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_msg_user (message_id, user_id),
            KEY idx_msg (message_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 会话置顶/免打扰（2026-12-27）：按用户维度存，单聊 target=对方
        # user id、群聊 target=群 id；无行=不置顶不静音。静音只不生成
        # 私信通知，未读数照常计数（不假装没消息）。
        cur.execute("""CREATE TABLE IF NOT EXISTS conversation_prefs (
            user_id BIGINT NOT NULL,
            scope VARCHAR(16) NOT NULL,
            target_id BIGINT NOT NULL,
            pinned TINYINT NOT NULL DEFAULT 0,
            muted TINYINT NOT NULL DEFAULT 0,
            pinned_at DATETIME NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, scope, target_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 消息撤回（2026-12-27）：只标 recalled_at 不删行，分页游标与
        # 已读状态不回退；展示层按占位文案遮蔽原文/附件。
        for _tbl in ('messages', 'group_messages'):
            try:
                cur.execute("ALTER TABLE %s ADD COLUMN recalled_at DATETIME NULL" % _tbl)
            except Exception:
                pass
        # 发送幂等（2027-01-01 五走）：客户端给每条消息带
        # client_msg_id，弱网重发复用同一个，后端认重不落第二行、
        # 不重复通知。唯一键 (sender_id, client_msg_id)，NULL 不
        # 参与唯一（老客户端没带照常发多条）。
        for _tbl in ('messages', 'group_messages'):
            try:
                cur.execute("ALTER TABLE %s ADD COLUMN client_msg_id "
                            "VARCHAR(64) NULL" % _tbl)
            except Exception:
                pass
            try:
                cur.execute("ALTER TABLE %s ADD UNIQUE KEY "
                            "uq_client_msg (sender_id, client_msg_id)" % _tbl)
            except Exception:
                pass
        cur.execute("""CREATE TABLE IF NOT EXISTS point_logs (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            delta INT NOT NULL,
            reason VARCHAR(64) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS ai_chat_logs (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT,
            page VARCHAR(32) DEFAULT '',
            note_id BIGINT,
            question TEXT,
            system_prompt MEDIUMTEXT,
            answer MEDIUMTEXT,
            reasoning MEDIUMTEXT,
            tool_names VARCHAR(255) DEFAULT '',
            changed TINYINT(1) DEFAULT 0,
            err VARCHAR(500) DEFAULT '',
            delta_count INT DEFAULT 0,
            elapsed_ms INT DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_ai_logs_created (created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── AI 长期记忆（第 3 项）：每用户一行，memory 存 JSON
        #   {preferences: {}, style: '', progress: {}, facts: []}；
        #   内容由对话侧逐步积累，ai_memory.py 只提供存取入口。
        cur.execute("""CREATE TABLE IF NOT EXISTS user_ai_memory (
            user_id BIGINT PRIMARY KEY,
            memory LONGTEXT NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── AI 记忆自动抽取条目：自动抽取直接 confirmed 生效注入聊天
        #   （2026-12-15 定案，不再逐条待确认；旧 pending 首次读取自动
        #   去重转正）；rejected/superseded 不注入。开关存 user_ai_memory
        #   JSON 的 _auto_extract。
        cur.execute("""CREATE TABLE IF NOT EXISTS ai_memory_items (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            content VARCHAR(200) NOT NULL,
            category VARCHAR(16) NOT NULL DEFAULT 'fact',
            mem_key VARCHAR(64) NOT NULL DEFAULT '',
            status VARCHAR(16) NOT NULL DEFAULT 'confirmed',
            source VARCHAR(300) NOT NULL DEFAULT '',
            conflict_with BIGINT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            KEY idx_ai_mem_user_status (user_id, status)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── AI 历史会话（第 6 项，后端）：服务端存会话 + 消息，
        #   替代前端 localStorage（zhiyu_ai_sessions_v1），各端互通。
        cur.execute("""CREATE TABLE IF NOT EXISTS ai_sessions (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            title VARCHAR(255) NOT NULL DEFAULT '新会话',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            KEY idx_ai_sess_user (user_id, updated_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS ai_session_messages (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            session_id BIGINT NOT NULL,
            role VARCHAR(16) NOT NULL,
            content LONGTEXT NOT NULL,
            reasoning LONGTEXT NULL,
            citations TEXT NULL,
            draft LONGTEXT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_ai_msg_sess (session_id, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        try:
            # AI 回答「依据」引用随会话持久化（JSON 数组，旧消息为 NULL
            # 如实不挂、不回填）；存量表补列。
            cur.execute("ALTER TABLE ai_session_messages ADD COLUMN citations TEXT NULL")
        except Exception:
            pass
        try:
            # AI 草稿卡（propose_note_draft 的标题+正文 JSON）随会话持久化，
            # 重开旧会话文件卡与「存为笔记」还在；旧消息为 NULL 如实不挂。
            cur.execute("ALTER TABLE ai_session_messages ADD COLUMN draft LONGTEXT NULL")
        except Exception:
            pass
        cur.execute("""CREATE TABLE IF NOT EXISTS notifications (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            actor_id BIGINT NOT NULL,
            type VARCHAR(32) NOT NULL,
            doc_id BIGINT DEFAULT NULL,
            extra TEXT NULL,
            is_read TINYINT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_user (user_id, is_read)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS user_notification_prefs (
            user_id BIGINT PRIMARY KEY,
            prefs TEXT NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        try:
            cur.execute("ALTER TABLE notifications ADD COLUMN extra TEXT NULL")
        except Exception:
            pass
        cur.execute("""CREATE TABLE IF NOT EXISTS daily_digests (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            digest_date DATE NOT NULL UNIQUE,
            summary TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS note_annotations (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            doc_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            strokes LONGTEXT NOT NULL,
            canvas_w INT NOT NULL DEFAULT 0,
            canvas_h INT NOT NULL DEFAULT 0,
            kind VARCHAR(12) NOT NULL DEFAULT 'doodle',
            para_idx INT NULL,
            sel_text TEXT NULL,
            note_text TEXT NULL,
            img_path VARCHAR(255) NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_doc_user (doc_id, user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        for acol in ("kind VARCHAR(12) NOT NULL DEFAULT 'doodle'", "para_idx INT NULL", "sel_text TEXT NULL", "note_text TEXT NULL", "img_path VARCHAR(255) NULL"):
            try:
                cur.execute("ALTER TABLE note_annotations ADD COLUMN " + acol)
            except Exception:
                pass
        # v2.4 编辑器 + 手写：批注锚定到内容块（块 id + 文字范围）+ 类型/扩展数据。
        # 旧列一个不动，网站版批注流程不受影响；新字段不传时为 NULL。
        for acol in ("anchor_block_id VARCHAR(64) NULL", "anchor_start INT NULL", "anchor_end INT NULL",
                     "ann_type VARCHAR(32) NULL", "ann_data LONGTEXT NULL",
                     # 分歧 #9 防线 3（00 §9.3）：批注级审核状态。approved=过审可公开；
                     # pending=未跑 AI 二审（与 docs 的先上架+待审同一口径，公开读仍返回）；
                     # blocked=敏感词命中，公开读不返回、作者侧可见可改。
                     "audit_status VARCHAR(16) NOT NULL DEFAULT 'pending'"):
            try:
                cur.execute("ALTER TABLE note_annotations ADD COLUMN " + acol)
            except Exception:
                pass
        # v2.4 墨迹块（内容）：编辑器正文流里的手写块，矢量点 JSON 存 strokes，
        # 不污染 docs.content（Markdown 仍是文字的唯一事实来源）。
        # block_id 是 Flutter 端墨迹块 id，同一笔记内唯一。
        cur.execute("""
            CREATE TABLE IF NOT EXISTS note_inks (
                id BIGINT PRIMARY KEY AUTO_INCREMENT,
                note_id BIGINT NOT NULL,
                user_id BIGINT NOT NULL,
                block_id VARCHAR(64) NOT NULL,
                strokes LONGTEXT NOT NULL,
                color VARCHAR(16) NULL,
                width FLOAT NULL,
                order_idx INT NOT NULL DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_inks_note (note_id),
                UNIQUE KEY uq_inks_block (note_id, block_id)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
        """)
        cur.execute("""CREATE TABLE IF NOT EXISTS read_logs (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            seconds INT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # ── 复习队列（间隔重复）：与现有表无外键耦合，纯新增 ──
        cur.execute("""CREATE TABLE IF NOT EXISTS review_schedule (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            next_review_at DATETIME NOT NULL,
            interval_days INT NOT NULL DEFAULT 1,
            ease FLOAT NOT NULL DEFAULT 2.5,
            reps INT NOT NULL DEFAULT 0,
            lapses INT NOT NULL DEFAULT 0,
            last_reviewed_at DATETIME NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uq_user_doc (user_id, doc_id),
            KEY idx_due (user_id, next_review_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 复习队列来源标记（2026-12-10 闪卡收口）：存量行默认 'auto'
        # （历史上从阅读/收藏/批注自动补种来的，进度照旧保留）；自动
        # 补种已停，之后只有手动 /add 进来的行标 'manual'。
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='review_schedule' AND COLUMN_NAME='origin'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE review_schedule ADD COLUMN origin VARCHAR(16) NOT NULL DEFAULT 'auto'")
        # 复习历史（2026-12-31 学习遗留二）：连续天数/今日已复习此前
        # 只看 review_schedule.last_reviewed_at 单字段，同一篇今天再
        # 复习就把昨天的记录覆盖掉，连续天数永远算不准。每次打分
        # 往 review_log 记一行，统计以日志为准（存量单字段作兜底）。
        cur.execute("""CREATE TABLE IF NOT EXISTS review_log (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            doc_id BIGINT NOT NULL,
            grade VARCHAR(16) NOT NULL DEFAULT '',
            reviewed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            KEY idx_user_time (user_id, reviewed_at),
            KEY idx_user_doc (user_id, doc_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 复习打分幂等（2027-01-01 学习遗留四）：client_request_id
        # 唯一，超时重试认重不重复推进排程、不重复记日志。
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='review_log' AND COLUMN_NAME='client_request_id'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE review_log ADD COLUMN client_request_id VARCHAR(64) NULL")
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='review_log' AND INDEX_NAME='uq_review_client_req'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE review_log ADD UNIQUE KEY uq_review_client_req (user_id, client_request_id)")
        # ── 闪卡库（2026-12-10 定案）：卡只来自用户指定的来源 ──
        # manual 手选 / ai 抽取确认 / wrong 错题转卡 / ink 手写转卡
        # （2026-12-12）；排程字段与 review_schedule 同一套简化 SM-2
        # 口径，卡自带排程不挂笔记。uq_user_question 保证同一道错题
        # 只转一次、uq_user_note_ink 保证同一块手写只转一次
        # （NULL 不参与唯一）。
        cur.execute("""CREATE TABLE IF NOT EXISTS flashcards (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            front TEXT NOT NULL,
            back TEXT NOT NULL,
            source ENUM('manual','ai','wrong','ink') NOT NULL DEFAULT 'manual',
            source_note_id BIGINT NULL,
            source_question_id BIGINT NULL,
            source_ink_block VARCHAR(128) NULL,
            source_quote TEXT NULL,
            deck VARCHAR(60) NOT NULL DEFAULT '',
            next_review_at DATETIME NULL,
            interval_days INT NOT NULL DEFAULT 1,
            ease FLOAT NOT NULL DEFAULT 2.5,
            reps INT NOT NULL DEFAULT 0,
            lapses INT NOT NULL DEFAULT 0,
            last_reviewed_at DATETIME NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            UNIQUE KEY uq_user_question (user_id, source_question_id),
            UNIQUE KEY uq_user_note_ink (user_id, source_note_id, source_ink_block),
            KEY idx_user_due (user_id, next_review_at),
            KEY idx_user_created (user_id, created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # 闪卡分组（2026-12-12 yao：闪卡要能分组管理）：deck 是用户
        # 自己起的组名，空串=未分组；存量表幂等补列。
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='flashcards' AND COLUMN_NAME='deck'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE flashcards ADD COLUMN deck VARCHAR(60) NOT NULL DEFAULT ''")
        # 手写变闪卡（2026-12-12）：source 枚举加 'ink'、补
        # source_ink_block 列与 (user_id, source_note_id,
        # source_ink_block) 唯一键；存量表逐项查了再补，幂等。
        cur.execute("SELECT COLUMN_TYPE AS t FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='flashcards' AND COLUMN_NAME='source'")
        _src_type = (cur.fetchone() or {}).get('t') or ''
        if "'ink'" not in _src_type:
            cur.execute("ALTER TABLE flashcards MODIFY COLUMN source ENUM('manual','ai','wrong','ink') NOT NULL DEFAULT 'manual'")
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='flashcards' AND COLUMN_NAME='source_ink_block'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE flashcards ADD COLUMN source_ink_block VARCHAR(128) NULL")
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.STATISTICS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='flashcards' AND INDEX_NAME='uq_user_note_ink'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE flashcards ADD UNIQUE KEY uq_user_note_ink (user_id, source_note_id, source_ink_block)")
        # 闪卡打分幂等（2027-01-01 学习遗留四）：记最近一次打分的
        # client_request_id 与档位，超时重试同键同档认重不重复推进
        # 排程，同键异档明说冲突。
        for col, ddl in [("last_grade_request_id", "VARCHAR(64) NULL"),
                         ("last_grade", "VARCHAR(16) NULL")]:
            cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS "
                        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='flashcards' "
                        "AND COLUMN_NAME=%s", (col,))
            if (cur.fetchone() or {}).get('c', 0) == 0:
                cur.execute(f"ALTER TABLE flashcards ADD COLUMN {col} {ddl}")
    # 为已有文档回填 public_id（对外 URL 用不可猜测的随机短串，不暴露数字 id 或明文 slug）
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM docs WHERE public_id IS NULL")
            for row in cur.fetchall():
                cur.execute("UPDATE docs SET public_id=%s WHERE id=%s", (gen_public_id(), row['id']))
    except Exception:
        pass
    # 为已有用户回填 public_id（/user/{public_id} 对外 URL，不暴露数字 id）
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE public_id IS NULL")
            for row in cur.fetchall():
                cur.execute("UPDATE users SET public_id=%s WHERE id=%s", (gen_public_id(), row['id']))
    except Exception:
        pass

    # ── 管理后台：知屿币兑换码 ──
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS redeem_codes (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            code VARCHAR(32) NOT NULL UNIQUE,
            amount INT NOT NULL,
            created_by BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            expires_at DATETIME DEFAULT NULL,
            used_by BIGINT DEFAULT NULL,
            used_at DATETIME DEFAULT NULL,
            KEY idx_used (used_by)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
    # ── 商城：商品走后端配置（P1-17）──
    # id/cost/type/value 必须与 misc_routes.py 的 MALL_GOODS 对上（兑换接口仍读
    # 那份字典）；INSERT IGNORE 保证管理员在库里改过的商品不会被部署覆盖。
    # image 为空时前端用暖纸纯色底 + 衬线首字兜底；虚拟权益不限量，不设库存字段。
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS mall_goods (
            id INT PRIMARY KEY,
            name VARCHAR(64) NOT NULL,
            `desc` VARCHAR(255) NOT NULL DEFAULT '',
            cost INT NOT NULL,
            type VARCHAR(32) NOT NULL,
            value INT NOT NULL DEFAULT 0,
            icon VARCHAR(32) NOT NULL DEFAULT '',
            image VARCHAR(255) DEFAULT NULL,
            sort_order INT NOT NULL DEFAULT 0,
            active TINYINT NOT NULL DEFAULT 1
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        try:
            cur.execute("ALTER TABLE mall_goods ADD COLUMN sku VARCHAR(64) NOT NULL DEFAULT ''")
        except Exception:
            pass
        cur.execute("""INSERT IGNORE INTO mall_goods
            (id, name, `desc`, cost, type, value, icon, image, sort_order, active, sku) VALUES
            (1, 'AI 助手额度 ×5', '额外 5 次智能问答额度', 100, 'ai_quota', 5, 'bot', NULL, 1, 1, 'ai_quota_5'),
            (2, '笔记置顶 24 小时', '选一篇公开笔记，在广场顶部展示一天', 200, 'pin', 1, 'pin', NULL, 2, 1, 'pin_24h'),
            (4, '头像框 · 铜棕', '头像外圈一圈铜棕细线', 300, 'avatar_frame', 0, 'frame', NULL, 3, 1, 'avatar_frame:bronze'),
            (3, '专属徽章 · 学霸', '个人主页展示「学霸」徽章', 500, 'badge', 1, 'award', NULL, 4, 1, 'badge:scholar'),
            (6, '主题 · 墨绿', '深绿底、米白字，夜里看书不刺眼', 500, 'theme', 0, 'palette', NULL, 5, 1, 'theme:forest'),
            (5, '头像框 · 鎏金', '头像外圈双层金线', 800, 'avatar_frame', 0, 'frame', NULL, 6, 1, 'avatar_frame:gold'),
            (7, '主题 · 晚霞', '暖橙底、深棕字', 800, 'theme', 0, 'palette', NULL, 7, 1, 'theme:sunset'),
            (8, '主题 · 深海', '深蓝底、浅蓝字', 1000, 'theme', 0, 'palette', NULL, 8, 1, 'theme:deepsea'),
            (9, '存储扩容 1GB · 30 天', '文件空间多 1GB，一个月', 1000, 'storage', 0, 'storage', NULL, 9, 1, 'storage_1gb'),
            (10, '导航栏 · 浮岛', '底栏浮成一座小岛，选中项带名字', 500, 'nav_style', 0, 'nav', NULL, 10, 1, 'nav_style:floating_island'),
            (11, '导航栏 · 墨滴相连', '一滴墨在五个入口间流动相连', 800, 'nav_style', 0, 'nav', NULL, 11, 1, 'nav_style:ink_link'),
            (12, '导航栏 · 伸缩标签', '选中项伸展开露出名字，其余只留图标', 800, 'nav_style', 0, 'nav', NULL, 12, 1, 'nav_style:stretch_label'),
            (13, '导航栏 · 聚光追踪', '深墨底栏，一束光追着选中项走', 1000, 'nav_style', 0, 'nav', NULL, 13, 1, 'nav_style:spotlight')""")
        # 存量三件补 sku（INSERT IGNORE 不会更新旧行）
        cur.execute("UPDATE mall_goods SET sku='ai_quota_5' WHERE id=1 AND sku=''")
        cur.execute("UPDATE mall_goods SET sku='pin_24h' WHERE id=2 AND sku=''")
        cur.execute("UPDATE mall_goods SET sku='badge:scholar' WHERE id=3 AND sku=''")
        cur.execute("""CREATE TABLE IF NOT EXISTS user_items (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            goods_id INT NOT NULL,
            sku VARCHAR(64) NOT NULL,
            expires_at DATETIME DEFAULT NULL,
            reclaimed TINYINT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
        cur.execute("""CREATE TABLE IF NOT EXISTS mall_orders (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT NOT NULL,
            goods_id INT NOT NULL,
            sku VARCHAR(64) NOT NULL DEFAULT '',
            cost INT NOT NULL,
            idempotency_key VARCHAR(64) DEFAULT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uk_idem (user_id, idempotency_key)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
    # ── 管理后台：操作审计（谁删了评论/发了币/改了权限，可追溯） ──
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS admin_logs (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            admin_id BIGINT NOT NULL,
            action VARCHAR(32) NOT NULL,
            target_type VARCHAR(32) DEFAULT '',
            target_id VARCHAR(64) DEFAULT '',
            detail VARCHAR(255) DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_admin (admin_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
    # ── 帮助与反馈（2026-12-11）：意见反馈，游客可交 ──
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS user_feedback (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT DEFAULT NULL,
            category VARCHAR(32) NOT NULL DEFAULT 'other',
            content VARCHAR(2000) NOT NULL,
            contact VARCHAR(128) NOT NULL DEFAULT '',
            device_info VARCHAR(255) NOT NULL DEFAULT '',
            app_version VARCHAR(64) NOT NULL DEFAULT '',
            crash_log MEDIUMTEXT DEFAULT NULL,
            ip VARCHAR(64) NOT NULL DEFAULT '',
            status VARCHAR(16) NOT NULL DEFAULT 'new',
            handled_by BIGINT DEFAULT NULL,
            handled_at DATETIME DEFAULT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_status_created (status, created_at),
            KEY idx_user_created (user_id, created_at),
            KEY idx_ip_created (ip, created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
    # 管理员回复（2026-12-26 遗留组）：我的反馈里可见；加列幂等包 try。
    with conn.cursor() as cur:
        try:
            cur.execute("ALTER TABLE user_feedback ADD COLUMN reply VARCHAR(2000) DEFAULT NULL")
        except Exception:
            pass
    # ── 崩溃报告（2026-12-28 可见性核真：旧实现落盘 backend/crash/*.txt
    # 管理员看不到，改入库仅站长可见，见 routes/crash_routes.py） ──
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS crash_reports (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            user_id BIGINT DEFAULT NULL,
            title VARCHAR(255) NOT NULL DEFAULT '',
            body MEDIUMTEXT NOT NULL,
            ip VARCHAR(64) NOT NULL DEFAULT '',
            user_agent VARCHAR(255) NOT NULL DEFAULT '',
            byte_size INT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_ip_created (ip, created_at),
            KEY idx_created (created_at)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
    # ── 站点配置（ICP/公安备案号等，主页页脚展示） ──
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS site_config (
            k VARCHAR(64) PRIMARY KEY,
            v TEXT
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")

    # ── 每日一问 ──
    with conn.cursor() as cur:
        cur.execute("""CREATE TABLE IF NOT EXISTS daily_questions (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            qdate DATE NOT NULL UNIQUE,
            title VARCHAR(255) NOT NULL,
            body TEXT,
            created_by BIGINT DEFAULT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_qdate (qdate)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # P1-13：参考答案/解析（管理员可填；开放题无标准对错，空着前端就诚实显示“暂无参考答案”）
        cur.execute("SELECT COUNT(*) AS c FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='daily_questions' AND COLUMN_NAME='reference_answer'")
        if cur.fetchone()['c'] == 0:
            cur.execute("ALTER TABLE daily_questions ADD COLUMN reference_answer TEXT DEFAULT NULL")
        cur.execute("""CREATE TABLE IF NOT EXISTS question_answers (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            question_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            content TEXT NOT NULL,
            likes_count INT NOT NULL DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
            KEY idx_q (question_id),
            KEY idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        cur.execute("""CREATE TABLE IF NOT EXISTS question_answer_likes (
            answer_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (answer_id, user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
        # P2-29：回答的回复（thread；一层，不嵌套）
        cur.execute("""CREATE TABLE IF NOT EXISTS question_replies (
            id BIGINT PRIMARY KEY AUTO_INCREMENT,
            answer_id BIGINT NOT NULL,
            user_id BIGINT NOT NULL,
            content TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_answer (answer_id),
            KEY idx_user (user_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")


    conn.commit()
    conn.close()
