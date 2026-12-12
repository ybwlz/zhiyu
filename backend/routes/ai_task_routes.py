# -*- coding: utf-8 -*-
"""AI 异步任务接口（07 §3.3 目标契约，2026-12-06 第二批）。

POST /api/ai/tasks 建任务（pending），进程内守护线程轮询执行：
- kind='summary'：读笔记正文 → 复用 ai_routes._call_deepseek_text 调模型
  （与全站 AI 同一调用路径与 key，不新引配置）→ 产物存 ai_artifacts
  （绑定 source_version），任务标 done 并回填 result_ref；
- kind='grade'（题库第九片 AI 判题，2026-12-10）：input_ref 是
  {attempt_id, question_id}（不是笔记 resource_id）→ 读题干+参考答案+
  学生作答调模型，给分 0-100 + 评语 → 结果写回 question_attempts
  （ai_score/ai_comment/correct），掌握度按题库既有口径回写（步长 0.34，
  ≥60 分算答对），任务标 done 并回填 result_ref='attempt:<id>'；
  判题结果不进 ai_artifacts（其 kind 是 ENUM，无 'grade'）；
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
from routes.question_routes import MASTERY_STEP, _next_due

bp = Blueprint('ai_tasks', __name__)

POLL_INTERVAL = 3        # 轮询间隔（秒）
POLL_BATCH = 3           # 单轮最多认领任务数
MAX_CONTENT_CHARS = 12000  # 摘要输入正文截断（控 token）

# 判题：≥60 分算答对（回写掌握度与错题本共用该口径，见 _run_grade）。
GRADE_PASS_SCORE = 60
MAX_GRADE_CHARS = 4000  # 判题输入：参考答案/学生作答各截断（控 token）
MAX_COMMENT_CHARS = 500  # 评语写库时截断

SUMMARY_SYSTEM = ('你是知屿的学习助手。把用户给的笔记内容总结成简洁、结构化的中文摘要：'
                  '先用一句话概括主题，再列 3-6 条要点（每条一行，以「- 」开头）。'
                  '只输出摘要本身，不要寒暄、不要复述原文大段文字。')

GRADE_SYSTEM = ('你是「知屿」题库的判题助手。根据题干、参考答案和学生的作答打分，'
                '只输出一个 JSON 对象，不要输出任何其他文字，不要用 Markdown 代码块包裹。'
                '字段：{"score": 85, "comment": "评语"}。'
                '规则：score 是 0-100 的整数，按参考答案的要点给分——要点全对 90 分以上，'
                '部分对按命中要点比例给分，完全不对或没答到点上给 0-30 分；'
                'comment 是一两句话的中文评语，先肯定对的部分，再指出缺了什么，不超过 100 字；'
                '不要编造参考答案里没有的知识点。')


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


def _parse_grade_ref(raw):
    """判题任务的 input_ref 是 JSON {attempt_id, question_id}；解析失败回退 (None, None)。"""
    try:
        d = json.loads(raw or '')
        return d.get('attempt_id'), d.get('question_id')
    except Exception:
        return None, None


def _grade_attempt_text(raw):
    """作答行的 given_answer 是 JSON（essay 存文本字符串）；解不出或空串回 None。"""
    if raw is None:
        return None
    try:
        v = json.loads(raw)
    except Exception:
        v = raw
    if not isinstance(v, str):
        return None
    v = v.strip()
    return v or None


def _create_grade_task(user, data):
    """建判题任务：只接简答题作答；未判完重复建返回同一任务（幂等），
    已判完再建回 409 already_graded（重新判题本片不做）。"""
    try:
        attempt_id = int(data.get('attempt_id'))
    except (TypeError, ValueError):
        return _err('validation_error', 'attempt_id 必填且必须是整数', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.id AS id, a.user_id AS user_id,
                                  a.question_id AS question_id,
                                  a.given_answer AS given_answer, a.ink_answer AS ink_answer,
                                  a.correct AS correct,
                                  q.qtype AS qtype
                           FROM question_attempts a
                           JOIN questions q ON q.id = a.question_id
                           WHERE a.id=%s""", (attempt_id,))
            row = cur.fetchone()
            # 非本人作答按不存在处理，防枚举他人作答
            if not row or row['user_id'] != user['id']:
                return _err('not_found', '作答不存在', 404)
            if row['qtype'] != 'essay':
                return _err('not_essay', '只有简答题需要 AI 判题', 400)
            if _grade_attempt_text(row.get('given_answer')) is None:
                if row.get('ink_answer'):
                    # 纯手写只存笔画、未识别，AI 没法判——明说，不假装判了。
                    return _err('ink_not_graded', '手写答案已保存但未识别，AI 暂不能判分', 400)
                return _err('empty_answer', '这道简答题还没写答案', 400)
            if row['correct'] is not None:
                return _err('already_graded', '这道题已经判过分了', 409)
            # 未判完的同作答任务直接返回（input_ref 是定长 JSON 文本，
            # '"attempt_id": N,' 带尾逗号，不会把 5 误匹配成 55）
            cur.execute("""SELECT id, status FROM ai_tasks
                           WHERE kind='grade' AND input_ref LIKE %s
                           AND status IN ('pending', 'running')
                           ORDER BY id DESC LIMIT 1""",
                        ('%%"attempt_id": %d,%%' % attempt_id,))
            existing = cur.fetchone()
            if existing:
                return _ok({'task_id': 't_%d' % existing['id'],
                            'status': existing['status']})
            input_ref = json.dumps({'attempt_id': attempt_id,
                                    'question_id': row['question_id']})
            cur.execute("""INSERT INTO ai_tasks (user_id, kind, input_ref, status, created_at)
                           VALUES (%s, 'grade', %s, 'pending', NOW())""",
                        (user['id'], input_ref))
            task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return _ok({'task_id': 't_%d' % task_id, 'status': 'pending'})


@bp.route('/api/ai/tasks', methods=['POST'])
def ai_task_create():
    user, err = _auth_user()
    if err:
        return err
    data = request.get_json(silent=True) or {}
    kind = str(data.get('kind') or '').strip()
    if not kind or len(kind) > 32:
        return _err('validation_error', 'kind 必填且不超过 32 字符', 400)
    if kind == 'grade':
        return _create_grade_task(user, data)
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
                elif ref.startswith('attempt:'):
                    # 判题结果：读作答行（分数/评语/对错）+ 掌握度行
                    try:
                        aid = int(ref.split(':', 1)[1])
                        cur.execute("""SELECT a.correct AS correct,
                                              a.ai_score AS ai_score,
                                              a.ai_comment AS ai_comment,
                                              a.question_id AS question_id
                                       FROM question_attempts a WHERE a.id=%s""",
                                    (aid,))
                        att = cur.fetchone()
                        if att:
                            cur.execute("""SELECT mastery, due_at FROM question_mastery
                                           WHERE user_id=%s AND question_id=%s""",
                                        (task['user_id'], att['question_id']))
                            m = cur.fetchone() or {}
                            result = {
                                'score': att.get('ai_score'),
                                'comment': att.get('ai_comment'),
                                'correct': (None if att.get('correct') is None
                                            else bool(att['correct'])),
                                'mastery': m.get('mastery', 0.0),
                                'due_at': _unix(m.get('due_at')),
                            }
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
    text, err = _call_deepseek_text(SUMMARY_SYSTEM, user_msg, user_id=task.get('user_id'))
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


def _parse_grade_result(text):
    """模型输出抠 JSON {score, comment} 并校验；不合格回 None。
    score 须是 0-100 的整数（85.0 这类整值浮点也收），comment 须是非空字符串。"""
    s = (text or '').strip()
    start, end = s.find('{'), s.rfind('}')
    if start >= 0 and end > start:
        s = s[start:end + 1]
    try:
        data = json.loads(s)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    score = data.get('score')
    comment = data.get('comment')
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return None
    score = int(score)
    if score < 0 or score > 100:
        return None
    if not isinstance(comment, str) or not comment.strip():
        return None
    return {'score': score, 'comment': comment.strip()[:MAX_COMMENT_CHARS]}


def _run_grade(task):
    """执行 grade：读作答+题目 → 调模型判分 → 回写 attempt 与掌握度。"""
    attempt_id, question_id = _parse_grade_ref(task.get('input_ref'))
    if attempt_id is None or question_id is None:
        _fail_task(task['id'], 'bad_input_ref')
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.user_id AS user_id, a.given_answer AS given_answer, a.ink_answer AS ink_answer,
                                  a.correct AS correct,
                                  q.qtype AS qtype, q.stem AS stem, q.answer AS answer
                           FROM question_attempts a
                           JOIN questions q ON q.id = a.question_id
                           WHERE a.id=%s AND a.question_id=%s""",
                        (attempt_id, question_id))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row or row['user_id'] != task['user_id']:
        _fail_task(task['id'], 'attempt_not_found')
        return
    if row['qtype'] != 'essay':
        _fail_task(task['id'], 'not_essay')
        return
    given = _grade_attempt_text(row.get('given_answer'))
    if given is None:
        _fail_task(task['id'], 'empty_answer')
        return
    if row['correct'] is not None:
        # 建任务后、执行前已被别的路径判过：直接按已判完结，不重复写掌握度
        _finish_grade_task(task['id'], attempt_id)
        return
    try:
        reference = json.loads(row.get('answer') or 'null')
    except Exception:
        reference = row.get('answer')
    reference = reference if isinstance(reference, str) else ''
    user_msg = ('题干：%s\n\n参考答案：\n%s\n\n学生作答：\n%s'
                % ((row.get('stem') or '').strip(),
                   reference.strip()[:MAX_GRADE_CHARS],
                   given[:MAX_GRADE_CHARS]))
    text, err = _call_deepseek_text(GRADE_SYSTEM, user_msg, temperature=0.3, user_id=task.get('user_id'))
    if err or not text:
        _fail_task(task['id'], err or 'empty_result')
        return
    graded = _parse_grade_result(text)
    if graded is None:
        _fail_task(task['id'], 'bad_ai_result')
        return
    correct = graded['score'] >= GRADE_PASS_SCORE
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""UPDATE question_attempts
                           SET correct=%s, ai_score=%s, ai_comment=%s
                           WHERE id=%s""",
                        (1 if correct else 0, graded['score'], graded['comment'], attempt_id))
            # 掌握度回写复用题库既有口径：步长 0.34，到期按更新后掌握度落档
            cur.execute("SELECT mastery FROM question_mastery WHERE user_id=%s AND question_id=%s",
                        (task['user_id'], question_id))
            m = cur.fetchone()
            mastery = m['mastery'] if m else 0.0
            now = datetime.now()
            if correct:
                mastery = min(1.0, round(mastery + MASTERY_STEP, 4))
            else:
                mastery = max(0.0, round(mastery - MASTERY_STEP, 4))
            due_at = _next_due(mastery, correct, now)
            cur.execute("""INSERT INTO question_mastery
                (user_id, question_id, mastery, due_at, updated_at)
                VALUES (%s, %s, %s, %s, NOW())
                ON DUPLICATE KEY UPDATE mastery=VALUES(mastery),
                    due_at=VALUES(due_at), updated_at=NOW()""",
                (task['user_id'], question_id, mastery, due_at))
            cur.execute("""UPDATE ai_tasks SET status='done', result_ref=%s, model=%s,
                           finished_at=NOW() WHERE id=%s""",
                        ('attempt:%d' % attempt_id, DEEPSEEK_RESPONSES_MODEL, task['id']))
        conn.commit()
    finally:
        conn.close()


def _finish_grade_task(task_id, attempt_id):
    """作答已被判过时直接完结任务，结果仍从作答行读（GET 的 attempt: 分支）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""UPDATE ai_tasks SET status='done', result_ref=%s, finished_at=NOW()
                           WHERE id=%s""", ('attempt:%d' % attempt_id, task_id))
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
        elif task['kind'] == 'grade':
            _run_grade(task)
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
