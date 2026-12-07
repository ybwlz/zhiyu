# -*- coding: utf-8 -*-
"""AI 异步任务接口（07 §3.3 目标契约，2026-12-06 第二批）。

POST /api/ai/tasks 建任务（pending），进程内守护线程轮询执行：
- kind='summary'：读笔记正文 → 复用 ai_routes._call_deepseek_text 调模型
  （与全站 AI 同一调用路径与 key，不新引配置）→ 产物存 ai_artifacts
  （绑定 source_version），任务标 done 并回填 result_ref；
- 其余 kind：照样建任务，执行器标 failed + error='unsupported_kind'；
- 异常一律捕获标 failed，执行器线程绝不拖垮 web 进程；
- 多 worker 防重复：抢任务用条件 UPDATE（status='pending' 才置 running）；
- 进程重启后 pending 任务靠轮询查表天然续跑。

任务与来源版本的绑定（resource_id + version）存在 ai_tasks.input_ref
（JSON 字符串），因为 00 §3.5 的 ai_tasks 表没有 source_version 列，
版本绑定落在 ai_artifacts.source_version 上，任务侧从 input_ref 读回。
响应一律走 §1.6 新信封 {ok, data/error} + 机器错误码 + Unix 秒。
"""
from flask import Blueprint, request, jsonify
import json
import threading
import time
from datetime import datetime

from db import get_conn
from auth import get_current_user
from resource_read import use_resources
from utils import can_view_doc
from config import DEEPSEEK_RESPONSES_MODEL
from routes.ai_routes import _call_deepseek_text

bp = Blueprint('ai_tasks', __name__)

POLL_INTERVAL = 3        # 轮询间隔（秒）
POLL_BATCH = 3           # 单轮最多认领任务数
MAX_CONTENT_CHARS = 12000  # 摘要输入正文截断（控 token）

SUMMARY_SYSTEM = ('你是知屿的学习助手。把用户给的笔记内容总结成简洁、结构化的中文摘要：'
                  '先用一句话概括主题，再列 3-6 条要点（每条一行，以「- 」开头）。'
                  '只输出摘要本身，不要寒暄、不要复述原文大段文字。')


def _ok(data, status=200):
    return jsonify({'ok': True, 'data': data}), status


def _err(code, message, status):
    return jsonify({'ok': False, 'error': {'code': code, 'message': message}}), status


def _unix(dt):
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return int(dt.timestamp())
    return dt


def _auth_user():
    user = get_current_user()
    if not user:
        return None, _err('unauthorized', '未登录或登录已过期', 401)
    if user.get('banned'):
        return None, _err('forbidden', '账号已被封禁', 403)
    return user, None


def _parse_input_ref(raw):
    """input_ref 是 JSON {resource_id, version}；解析失败回退 (None, None)。"""
    try:
        d = json.loads(raw or '')
        return d.get('resource_id'), d.get('version')
    except Exception:
        return None, None


@bp.route('/api/ai/tasks', methods=['POST'])
def ai_task_create():
    user, err = _auth_user()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    kind = str(data.get('kind') or '').strip()
    if not kind or len(kind) > 32:
        return _err('validation_error', 'kind 必填且不超过 32 字符', 400)
    try:
        resource_id = int(data.get('resource_id'))
    except (TypeError, ValueError):
        return _err('validation_error', 'resource_id 必填且必须是整数', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if use_resources():
                # 切读（纯元数据）：id/user_id/visibility/version 均在 resources。
                cur.execute("SELECT id, user_id, visibility, version FROM resources WHERE id=%s AND deleted_at IS NULL", (resource_id,))
            else:
                cur.execute("SELECT id, user_id, visibility, version FROM docs WHERE id=%s", (resource_id,))
            doc = cur.fetchone()
            if not doc:
                return _err('not_found', '笔记不存在', 404)
            if not can_view_doc(user, doc):
                return _err('forbidden', '无权对该笔记建任务', 403)
            version = data.get('version')
            if version is None:
                version = doc.get('version')
            else:
                try:
                    version = int(version)
                except (TypeError, ValueError):
                    return _err('validation_error', 'version 必须是整数', 400)
            input_ref = json.dumps({'resource_id': resource_id, 'version': version})
            cur.execute("""INSERT INTO ai_tasks (user_id, kind, input_ref, status, created_at)
                           VALUES (%s, %s, %s, 'pending', NOW())""",
                        (user['id'], kind, input_ref))
            task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return _ok({'task_id': 't_%d' % task_id, 'status': 'pending'})


@bp.route('/api/ai/tasks/<task_id>', methods=['GET'])
def ai_task_get(task_id):
    user, err = _auth_user()
    if err:
        return err
    raw = str(task_id)
    if raw.startswith('t_'):
        raw = raw[2:]
    try:
        tid = int(raw)
    except (TypeError, ValueError):
        return _err('not_found', '任务不存在', 404)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ai_tasks WHERE id=%s", (tid,))
            task = cur.fetchone()
            # 仅任务本人可见；他人的任务按不存在处理，防枚举
            if not task or task['user_id'] != user['id']:
                return _err('not_found', '任务不存在', 404)
            resource_id, source_version = _parse_input_ref(task.get('input_ref'))
            stale = False
            if resource_id is not None:
                if use_resources():
                    # 切读（纯元数据）：stale 判定用的 version 在 resources。
                    cur.execute("SELECT version FROM resources WHERE id=%s AND deleted_at IS NULL", (resource_id,))
                else:
                    cur.execute("SELECT version FROM docs WHERE id=%s", (resource_id,))
                d = cur.fetchone()
                if d and source_version is not None and d.get('version') != source_version:
                    stale = True
            result = None
            if task['status'] == 'done' and task.get('result_ref'):
                ref = task['result_ref']
                if ref.startswith('ai_artifacts:'):
                    try:
                        cur.execute("SELECT payload FROM ai_artifacts WHERE id=%s", (int(ref.split(':', 1)[1]),))
                        art = cur.fetchone()
                        if art and art.get('payload') is not None:
                            try:
                                result = json.loads(art['payload'])
                            except Exception:
                                result = art['payload']
                    except (TypeError, ValueError):
                        result = None
    finally:
        conn.close()
    return _ok({
        'task_id': 't_%d' % task['id'],
        'kind': task['kind'],
        'status': task['status'],
        'result': result,
        'source_version': source_version,
        'stale': stale,
        'error': task.get('error'),
        'created_at': _unix(task.get('created_at')),
        'finished_at': _unix(task.get('finished_at')),
    })


# ── 执行器（进程内守护线程）─────────────────────────────

def _fail_task(task_id, error):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""UPDATE ai_tasks SET status='failed', error=%s, finished_at=NOW()
                           WHERE id=%s""", (str(error)[:500], task_id))
        conn.commit()
    finally:
        conn.close()


def _run_summary(task):
    """执行 summary：读正文 → 复用全站模型调用 → 产物落 ai_artifacts。"""
    resource_id, version = _parse_input_ref(task.get('input_ref'))
    if resource_id is None:
        _fail_task(task['id'], 'bad_input_ref')
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT title, content FROM docs WHERE id=%s", (resource_id,))
            doc = cur.fetchone()
    finally:
        conn.close()
    if not doc:
        _fail_task(task['id'], 'resource_not_found')
        return
    content = (doc.get('content') or '').strip()
    if not content:
        _fail_task(task['id'], 'empty_content')
        return
    user_msg = '笔记标题：%s\n\n正文：\n%s' % (doc.get('title') or '', content[:MAX_CONTENT_CHARS])
    text, err = _call_deepseek_text(SUMMARY_SYSTEM, user_msg)
    if err or not text:
        _fail_task(task['id'], err or 'empty_result')
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO ai_artifacts (resource_id, kind, payload, source_version, stale, created_at)
                           VALUES (%s, 'summary', %s, %s, 0, NOW())""",
                        (resource_id, json.dumps({'summary': text}, ensure_ascii=False),
                         version if version is not None else 0))
            artifact_id = cur.lastrowid
            cur.execute("""UPDATE ai_tasks SET status='done', result_ref=%s, model=%s, finished_at=NOW()
                           WHERE id=%s""",
                        ('ai_artifacts:%d' % artifact_id, DEEPSEEK_RESPONSES_MODEL, task['id']))
        conn.commit()
    finally:
        conn.close()


def _run_task(task_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM ai_tasks WHERE id=%s", (task_id,))
            task = cur.fetchone()
    finally:
        conn.close()
    if not task:
        return
    try:
        if task['kind'] == 'summary':
            _run_summary(task)
        else:
            _fail_task(task_id, 'unsupported_kind')
    except Exception as e:
        try:
            _fail_task(task_id, str(e))
        except Exception:
            print('[ai-tasks] 标记失败也异常 task=%s: %s' % (task_id, e))


def _poll_once():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM ai_tasks WHERE status='pending' ORDER BY id ASC LIMIT %s", (POLL_BATCH,))
            ids = [r['id'] for r in cur.fetchall()]
    finally:
        conn.close()
    for tid in ids:
        # 条件 UPDATE 认领：多 worker 下只有一个能把 pending 置 running
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("UPDATE ai_tasks SET status='running' WHERE id=%s AND status='pending'", (tid,))
                claimed = cur.rowcount == 1
            conn.commit()
        finally:
            conn.close()
        if claimed:
            _run_task(tid)


def _executor_loop():
    while True:
        try:
            _poll_once()
        except Exception as e:
            # 表还没建（init_db 未跑完）等都会落到这里，打印后继续轮询自愈
            print('[ai-tasks] 执行器轮询异常:', e)
        time.sleep(POLL_INTERVAL)


_executor_started = False
_executor_lock = threading.Lock()


def _ensure_executor():
    global _executor_started
    with _executor_lock:
        if _executor_started:
            return
        _executor_started = True
    threading.Thread(target=_executor_loop, daemon=True, name='ai-task-executor').start()


# 模块导入即启动（gunicorn 每个 worker 一条，靠条件 UPDATE 防重复执行）
_ensure_executor()
