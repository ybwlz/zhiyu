-- 考试手写答题：作答行带笔画 JSON {width,height,strokes}，只存可回看、不识别不判分。
-- init_db 里有同口径条件 ALTER，部署自动补列；本文件供手动迁移留档。
ALTER TABLE question_attempts ADD COLUMN IF NOT EXISTS ink_answer LONGTEXT NULL;
