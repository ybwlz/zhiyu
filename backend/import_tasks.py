# -*- coding: utf-8 -*-
"""导入任务记录（2026-12-30）：导入不再是纯同步干等——建任务、
记阶段进度、完成/失败发通知，客户端轮询状态，切走回来（甚至
换设备）在任务中心能看到结果。

表 import_tasks 自建（ensure 兜底 + db.init_db 同口径 + 迁移
文件三处一致）。状态 pending/running/done/failed，stage 给用户
看的人话阶段，progress 0-100。
"""
import json

from db import get_conn

_TABLE_READY = False

STAGE_LABELS = {
    'queued': '排队中',
    'classifying': '正在识别文件',
    'parsing': '正在解析文件',
    'strokes': '正在提取手写笔画',
    'extracting': '正在提取文字',
    'ocr': '正在识别文字（用来搜索）',
    'creating': '正在生成笔记',
    'done': '导入完成',
    'failed': '导入失败',
}
STAGE_LABELS_EN = {
    'queued': 'Queued',
    'classifying': 'Identifying the file',
    'parsing': 'Parsing the file',
    'strokes': 'Extracting handwriting strokes',
    'extracting': 'Extracting text',
    'ocr': 'Recognizing text (for search)',
    'creating': 'Creating the note',
    'done': 'Import complete',
    'failed': 'Import failed',
}


def ensure_import_tasks_table(cur):
    global _TABLE_READY
    if _TABLE_READY:
        return
    cur.execute("""
        CREATE TABLE IF NOT EXISTS import_tasks (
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
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
                ON UPDATE CURRENT_TIMESTAMP,
            finished_at DATETIME NULL,
            INDEX idx_import_tasks_user (user_id, id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)
    _TABLE_READY = True


def create_task(user_id, filename, title='', mode='auto'):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_import_tasks_table(cur)
            cur.execute(
                "INSERT INTO import_tasks (user_id, filename, title, mode, "
                "status, stage, progress) VALUES (%s,%s,%s,%s,'pending',"
                "'queued',0)",
                (user_id, (filename or '')[:255], (title or '')[:255], mode))
            task_id = cur.lastrowid
        conn.commit()
        return task_id
    finally:
        conn.close()


def update_task(task_id, stage=None, progress=None, status=None, kind=None):
    sets, args = [], []
    if stage is not None:
        sets.append('stage=%s')
        args.append(stage)
    if progress is not None:
        sets.append('progress=%s')
        args.append(max(0, min(100, int(progress))))
    if status is not None:
        sets.append('status=%s')
        args.append(status)
    if kind is not None:
        sets.append('kind=%s')
        args.append(kind)
    if not sets:
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_import_tasks_table(cur)
            cur.execute(
                "UPDATE import_tasks SET %s WHERE id=%%s" % ', '.join(sets),
                (*args, task_id))
        conn.commit()
    finally:
        conn.close()


def _notify(user_id, ntype, doc_id, extra):
    """完成/失败通知（系统发，actor=0，与 digest 同口径）。"""
    try:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO notifications (user_id, actor_id, type, "
                    "doc_id, extra) VALUES (%s, 0, %s, %s, %s)",
                    (user_id, ntype, doc_id,
                     json.dumps(extra, ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()
    except Exception as e:
        print('[import-task] 通知失败：', e, flush=True)


def normalize_result(result):
    """导入结果统一口径（2026-12-31）：不管哪个入口（单文件/批量/
    整包/合集/聊天存为笔记/手写文件/转换），result 都带 chars
    （提取字数，手写为识别字数，不知道是 0）、truncated（是否
    截断：正文超限/笔画超限/识别页数超限）、resultTitle（服务端
    定的标题，App 成功提示认它）。旧结果只有 ocr_chars/
    vector_truncated/ocr_truncated_pages 的，读时在这里归一。"""
    out = dict(result or {})
    chars = out.get('chars')
    if not isinstance(chars, (int, float)) or isinstance(chars, bool):
        chars = out.get('ocr_chars')
    try:
        chars = max(0, int(chars or 0))
    except (TypeError, ValueError):
        chars = 0
    truncated = out.get('truncated')
    if not isinstance(truncated, bool):
        truncated = bool(out.get('vector_truncated')
                         or out.get('ocr_truncated_pages'))
    title = out.get('title') or out.get('resultTitle') or ''
    out['chars'] = chars
    out['truncated'] = truncated
    out['title'] = title
    out['resultTitle'] = title
    return out


def finish_task(task_id, user_id, result):
    result = normalize_result(result)
    doc_id = result.get('id')
    kind = result.get('kind') or 'text'
    title = result.get('title') or ''
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_import_tasks_table(cur)
            cur.execute(
                "UPDATE import_tasks SET status='done', stage='done', "
                "progress=100, kind=%s, doc_id=%s, title=%s, result=%s, "
                "finished_at=NOW() WHERE id=%s",
                (kind, doc_id, title[:255],
                 json.dumps(result, ensure_ascii=False, default=str),
                 task_id))
        conn.commit()
    finally:
        conn.close()
    _notify(user_id, 'import_done', doc_id,
            {'task_id': task_id, 'title': title, 'kind': kind,
             'chars': result['chars'],
             'truncated': result['truncated']})


def fail_task(task_id, user_id, message, title=''):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_import_tasks_table(cur)
            cur.execute(
                "UPDATE import_tasks SET status='failed', stage='failed', "
                "error=%s, finished_at=NOW() WHERE id=%s",
                (message, task_id))
        conn.commit()
    finally:
        conn.close()
    _notify(user_id, 'import_failed', None,
            {'task_id': task_id, 'title': title, 'error': message})


def _row_to_task(row):
    result = row.get('result')
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except Exception:
            result = None
    result = normalize_result(result) if result else None
    return {
        'id': row['id'],
        'filename': row.get('filename') or '',
        'title': row.get('title') or '',
        'mode': row.get('mode') or 'auto',
        'kind': row.get('kind') or '',
        'status': row.get('status') or 'pending',
        'stage': row.get('stage') or 'queued',
        'stage_label': STAGE_LABELS.get(row.get('stage') or 'queued', ''),
        'stage_label_en': STAGE_LABELS_EN.get(row.get('stage') or 'queued', ''),
        'progress': row.get('progress') or 0,
        'doc_id': row.get('doc_id'),
        'error': row.get('error'),
        # 顶层也回字数/截断/结果标题，客户端不用钻 result
        'chars': (result or {}).get('chars', 0),
        'truncated': (result or {}).get('truncated', False),
        'result_title': (result or {}).get('resultTitle')
        or row.get('title') or '',
        'result': result,
        'created_at': str(row.get('created_at') or ''),
        'finished_at': str(row.get('finished_at') or ''),
    }


def get_task(task_id, user_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_import_tasks_table(cur)
            cur.execute(
                "SELECT * FROM import_tasks WHERE id=%s AND user_id=%s",
                (task_id, user_id))
            row = cur.fetchone()
            return _row_to_task(row) if row else None
    finally:
        conn.close()


def list_tasks(user_id, limit=50):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            ensure_import_tasks_table(cur)
            cur.execute(
                "SELECT * FROM import_tasks WHERE user_id=%s "
                "ORDER BY id DESC LIMIT %s", (user_id, int(limit)))
            return [_row_to_task(r) for r in cur.fetchall()]
    finally:
        conn.close()
