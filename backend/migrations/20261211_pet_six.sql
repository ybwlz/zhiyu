-- 六宠物（2026-12-11）：user_pets 拥有的宠物 + 亲密度；
-- pet_state.active_species 当前陪伴物种（未领养 NULL，老用户 growth 保留）；
-- pet_interact_log 互动日计数（摸摸/聊天/喂食每日上限与喂食免费次数防刷，
-- 喂食计数 species='' 哨兵按用户算，换宠物不多蹭免费次数）。
-- init_db 同步幂等建表/加列，本文件供生产手动迁移留痕。
CREATE TABLE IF NOT EXISTS user_pets (
    user_id BIGINT NOT NULL,
    species VARCHAR(32) NOT NULL,
    name VARCHAR(32) NOT NULL DEFAULT '',
    intimacy INT NOT NULL DEFAULT 0,
    owned_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, species)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
CREATE TABLE IF NOT EXISTS pet_interact_log (
    user_id BIGINT NOT NULL,
    species VARCHAR(32) NOT NULL DEFAULT '',
    kind VARCHAR(16) NOT NULL,
    day DATE NOT NULL,
    cnt INT NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, species, kind, day)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
-- pet_state 加列：MariaDB 支持 IF NOT EXISTS；init_db 里走 try/except 兜底。
ALTER TABLE pet_state ADD COLUMN IF NOT EXISTS active_species VARCHAR(32) NULL;
