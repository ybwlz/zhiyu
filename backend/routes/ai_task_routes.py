# -*- coding: utf-8 -*-
"""AI 异步任务接口（07 §3.3 目标契约，2026-12-06 第二批）。

POST /api/ai/tasks 建任务（pending），进程内守护线程轮询执行：
- kind='summary'：读笔记正文 → 复用 ai_routes._call_deepseek_text 调模型
  （与全站 AI 同一调用路径与 key，不新引配置）→ 产物存 ai_artifacts
  （绑定 source_version），任务标 done 并回填 result_ref；
- kind='paper_note'（AI 流水线第一片，2026-12-12）：input_ref 是
  {resource_id, version}（纸 doc）→ 逐页取字（文字层/OCR 缓存/现
  识别，见 paper_routes.collect_paper_text）→ 调模型整理成结构化
  Markdown → 落 note_drafts 草稿箱（原纸不动），result_ref=
  'draft:<id>'；只认纸的作者本人，没字/超硬上限 300 页/AI 失败
  标 failed 明说，不建空草稿；超 50 页或超 6 万字分段整理合并
  （第三片，段失败 error='segment_failed:<i>/<n>'）；
- kind='grade'（题库第九片 AI 判题，2026-12-10；2026-12-29 对齐
  评分标准两步口径）：input_ref 是 {attempt_id, question_id}
  （不是笔记 resource_id）→ 与同步打分共用
  rubric_routes.subjective_grade_or_rubric：有已确认评分标准才
  逐点打分（result.grading 带 points 逐点明细+总分点评，旧字段
  score/comment/correct/mastery/due_at 保留），没有标准不黑箱
  给分，任务 done 且 result.grading.status='rubric_required' 附
  草稿标准待确认（作答保持未判，确认后重新建任务补打分）；
  grading 落 question_attempts.ai_grading，轮询从作答行组装；
  掌握度按题库既有口径回写（步长 0.34，≥60% 算答对），任务标
  done 并回填 result_ref='attempt:<id>'；判题结果不进
  ai_artifacts（其 kind 是 ENUM，无 'grade'）；
- kind='pipeline'（AI 流水线第二片，2026-12-12；2026-12-27 补
  按主题出题）：input_ref 是 {target:'questions'|'flashcards',
  draft_id XOR resource_id XOR topic, count, qtypes?, difficulty?}
  （topic 只限 questions），用户明确点才建；从自己的草稿（别人的
  404）、可见笔记（别人私密 403）或主题文字生成待确认题目/闪卡
  草稿，产物落
  ai_artifacts（kind quiz/flashcards，payload 带 source 回溯+items），
  不自动进题库/牌组，确认入库走既有逐条 POST；失败 failed 明说；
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
from routes.question_routes import (
    MASTERY_STEP, _clean_description, _clean_topic,
    _fetch_note_for_generate, _fetch_notes_for_generate,
    _generate_drafts_from_source, _next_due, _parse_generated_items,
    _parse_generate_options, _parse_note_ids, _parse_scope_options,
    _retrieve_notes_for_topic,
)
from routes.flashcard_routes import (
    BACK_MAX, FRONT_MAX, _GEN_CARDS_SYSTEM, _clean_text, _draft_card,
)
from routes.paper_routes import (DIRECT_EXT, CONVERTIBLE_EXT,
                                 collect_paper_text, paper_attachment_ext)
from routes.question_grading import AI_GRADING_DISCLAIMER

bp = Blueprint('ai_tasks', __name__)

POLL_INTERVAL = 3        # 轮询间隔（秒）
POLL_BATCH = 3           # 单轮最多认领任务数
MAX_CONTENT_CHARS = 12000  # 摘要输入正文截断（控 token）

# 判题：≥60% 算答对（回写掌握度与错题本共用该口径，见 _run_grade）。
GRADE_PASS_SCORE = 60

SUMMARY_SYSTEM = ('你是知屿的学习助手。把用户给的笔记内容总结成简洁、结构化的中文摘要：'
                  '先用一句话概括主题，再列 3-6 条要点（每条一行，以「- 」开头）。'
                  '只输出摘要本身，不要寒暄、不要复述原文大段文字。')

# 纸→AI 笔记（AI 流水线第三片：超长分段整理合并，2026-12-12）：
# ≤50 页且正文 ≤6 万字走单段原路径；更长按段切分（每段 ≤40 页
# 且 ≤45000 字，单页超长自成一段）逐段整理、按序合并成一份草稿。
# 硬上限 300 页防失控（collect_paper_text 传 max_pages=300），超
# 硬上限仍 failed 明说，不静默截断后假装整份整理完。
# 错误码（稳定、前端可映射，勿改格式）：
# - 'too_many_pages'：总页数超硬上限 300 页；
# - 'segment_failed:<i>/<n>'：第 i 段（共 n 段）模型失败或空
#   结果，整任务 failed、不建草稿；前端按前缀映射文案、段号
#   可解析展示；
# - 'too_much_text' 已退役：超 6 万字改分段，不再产出此码。
MAX_PAPER_NOTE_CHARS = 60000
MAX_PAPER_NOTE_HARD_PAGES = 300
PAPER_NOTE_SEGMENT_MAX_PAGES = 40
PAPER_NOTE_SEGMENT_MAX_CHARS = 45000

PAPER_NOTE_SYSTEM = (
    '你是知屿的学习助手。用户给你一份纸质资料/PDF 逐页识别出的文字'
    '（每页以【第N页】开头，识别可能有错字）。把它整理成一篇结构化'
    '中文笔记：用 Markdown 二级标题分节、要点用列表、公式/定义/例题'
    '保留原样，明显识别错字按上下文订正；不要编造原文没有的内容，'
    '读不通的地方如实保留并标注（原文不清）；不要寒暄、不要复述'
    '任务说明，只输出笔记正文本身，不要用代码块包裹全文。')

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


def _parse_grading(raw):
    """作答行 ai_grading（JSON 列，驱动回字符串）→ grading dict；
    空/坏数据回 None。"""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return None
    try:
        v = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return v if isinstance(v, dict) else None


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


def _create_paper_note_task(user, data):
    """建纸→AI 笔记任务：只认纸的作者本人（别人的纸按不存在，
    防枚举）；普通笔记（无导入原文件）400 not_paper；未完的同纸
    任务直接返回（幂等，不重复烧模型）。"""
    try:
        resource_id = int(data.get('resource_id'))
    except (TypeError, ValueError):
        return _err('validation_error', 'resource_id 必填且必须是整数', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id, version, attachment FROM docs "
                        "WHERE id=%s", (resource_id,))
            doc = cur.fetchone()
            if not doc or doc['user_id'] != user['id']:
                return _err('not_found', '纸不存在', 404)
            ext = paper_attachment_ext(doc)
            if ext not in DIRECT_EXT and ext not in CONVERTIBLE_EXT:
                return _err('not_paper', '这不是一份纸，没法这样整理', 400)
            cur.execute("""SELECT id, status FROM ai_tasks
                           WHERE user_id=%s AND kind='paper_note'
                           AND input_ref LIKE %s
                           AND status IN ('pending', 'running')
                           ORDER BY id DESC LIMIT 1""",
                        (user['id'],
                         '%%"resource_id": %d,%%' % resource_id))
            existing = cur.fetchone()
            if existing:
                return _ok({'task_id': 't_%d' % existing['id'],
                            'status': existing['status']})
            input_ref = json.dumps({'resource_id': resource_id,
                                    'version': doc.get('version')})
            cur.execute("""INSERT INTO ai_tasks (user_id, kind, input_ref, status, created_at)
                           VALUES (%s, 'paper_note', %s, 'pending', NOW())""",
                        (user['id'], input_ref))
            task_id = cur.lastrowid
        conn.commit()
    finally:
        conn.close()
    return _ok({'task_id': 't_%d' % task_id, 'status': 'pending'})


PIPELINE_TARGETS = ('questions', 'flashcards')
PIPELINE_MAX_COUNT = 20
PIPELINE_CONTENT_LIMIT = 12000


def _pipeline_int(data, key):
    v = data.get(key)
    if v is None:
        return None, True
    if not isinstance(v, int) or isinstance(v, bool):
        return None, False
    return v, True


def _create_pipeline_task(user, data):
    """建流水线第二片任务：target + 来源三选一。

    来源：自己的草稿 draft_id（别人的按不存在 404，防枚举）、
    可见笔记 resource_id / 多选 note_ids（resource_ids 别名，
    2026-12-29 与同步 generate 同口径：最多 10 篇、总字数上限、
    只许本人或公开）、或按主题出题 topic（只限 target='questions'；
    可带 description 出题描述与 scope 搜索范围 unlimited/my_notes/
    folder(+folder_id)/series(+series_id)，范围没命中建任务时就
    400 no_notes_in_scope 明说，不建了任务才失败、更不冒充依据）。
    count/qtypes/difficulty/description/scope 校验与同步接口共用。
    未完的同参数任务直接返回（幂等，不重复烧模型）。"""
    target = str(data.get('target') or '').strip()
    if target not in PIPELINE_TARGETS:
        return _err('validation_error',
                    'target 只能是 questions 或 flashcards', 400)
    draft_id, ok_d = _pipeline_int(data, 'draft_id')
    resource_id, ok_r = _pipeline_int(data, 'resource_id')
    if not ok_d or not ok_r:
        return _err('validation_error', 'draft_id/resource_id 必须是整数', 400)
    note_ids, err = _parse_note_ids({
        'note_id': resource_id,
        'note_ids': data.get('note_ids', data.get('resource_ids'))})
    if err:
        return err
    topic = None
    if data.get('topic') is not None:
        topic, topic_err = _clean_topic(data.get('topic'))
        if topic_err:
            return _err('validation_error', topic_err, 400)
    description, desc_err = _clean_description(data.get('description'))
    if desc_err:
        return _err('validation_error', desc_err, 400)
    scope, folder_id, series_id, err = _parse_scope_options(data)
    if err:
        return err
    sources = [x is not None for x in (draft_id, note_ids, topic)]
    if sum(sources) != 1:
        return _err('validation_error',
                    '草稿、笔记、主题只能选一个：选几篇笔记，'
                    '或者写一个主题', 400)
    if topic is not None and target != 'questions':
        return _err('validation_error',
                    '按主题只能出题，闪卡请选一篇笔记或草稿', 400)
    if target != 'questions' and (
            (note_ids and len(note_ids) > 1) or description
            or scope != 'unlimited'):
        return _err('validation_error',
                    '多选笔记、出题描述、搜索范围只用于出题，'
                    '闪卡请选一篇笔记或草稿', 400)
    if scope != 'unlimited' and topic is None:
        return _err('validation_error',
                    '已经选了笔记就不用再选搜索范围，直接按选的笔记出题',
                    400)
    count, qtypes, difficulty, err = _parse_generate_options(
        data, default_count=5 if target == 'questions' else 10)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if draft_id is not None:
                cur.execute("SELECT id FROM note_drafts "
                            "WHERE id=%s AND user_id=%s",
                            (draft_id, user['id']))
                if not cur.fetchone():
                    return _err('not_found', '草稿不存在', 404)
            elif note_ids is not None:
                enforce_total = (data.get('note_ids') is not None
                                 or data.get('resource_ids') is not None
                                 or len(note_ids) > 1)
                _notes, nerr = _fetch_notes_for_generate(
                    cur, note_ids, user, enforce_total=enforce_total)
                if nerr:
                    return nerr
            elif scope != 'unlimited':
                _notes, nerr = _retrieve_notes_for_topic(
                    cur, user, topic, scope, folder_id, series_id)
                if nerr:
                    return nerr
            ref = {'target': target, 'count': count}
            if draft_id is not None:
                ref['draft_id'] = draft_id
            elif note_ids is not None:
                if len(note_ids) == 1 and data.get('note_ids') is None \
                        and data.get('resource_ids') is None:
                    ref['resource_id'] = note_ids[0]
                else:
                    ref['note_ids'] = note_ids
            else:
                ref['topic'] = topic
            if target == 'questions':
                ref['qtypes'] = qtypes
                if difficulty is not None:
                    ref['difficulty'] = difficulty
                if description:
                    ref['description'] = description
                if scope != 'unlimited':
                    ref['scope'] = scope
                    if folder_id is not None:
                        ref['folder_id'] = folder_id
                    if series_id is not None:
                        ref['series_id'] = series_id
            input_ref = json.dumps(ref, sort_keys=True, ensure_ascii=False)
            cur.execute("""SELECT id, status FROM ai_tasks
                           WHERE user_id=%s AND kind='pipeline'
                           AND input_ref=%s
                           AND status IN ('pending', 'running')
                           ORDER BY id DESC LIMIT 1""",
                        (user['id'], input_ref))
            existing = cur.fetchone()
            if existing:
                return _ok({'task_id': 't_%d' % existing['id'],
                            'status': existing['status']})
            cur.execute("""INSERT INTO ai_tasks (user_id, kind, input_ref, status, created_at)
                           VALUES (%s, 'pipeline', %s, 'pending', NOW())""",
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
    if kind == 'paper_note':
        return _create_paper_note_task(user, data)
    if kind == 'pipeline':
        return _create_pipeline_task(user, data)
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
                elif ref.startswith('draft:'):
                    # 纸→AI 笔记结果：草稿 id/标题 + 原纸 id（回溯）
                    try:
                        did = int(ref.split(':', 1)[1])
                        cur.execute("SELECT id, title FROM note_drafts "
                                    "WHERE id=%s AND user_id=%s",
                                    (did, task['user_id']))
                        draft = cur.fetchone()
                        if draft:
                            result = {
                                'draft_id': draft['id'],
                                'draft_title': draft['title'] or '',
                                'source_doc_id': resource_id,
                            }
                    except (TypeError, ValueError):
                        result = None
                elif ref.startswith('attempt:'):
                    # 判题结果：读作答行（分数/评语/对错/grading 逐点
                    # 明细或 rubric_required 草稿）+ 掌握度行。旧字段
                    # score/comment/correct/mastery/due_at 保留兼容，
                    # grading 与顶层 points/earned_score/full_score
                    # 镜像供前端解析逐点明细与待确认标准。
                    try:
                        aid = int(ref.split(':', 1)[1])
                        cur.execute("""SELECT a.correct AS correct,
                                              a.ai_score AS ai_score,
                                              a.ai_comment AS ai_comment,
                                              a.ai_grading AS ai_grading,
                                              a.question_id AS question_id
                                       FROM question_attempts a WHERE a.id=%s""",
                                    (aid,))
                        att = cur.fetchone()
                        if att:
                            cur.execute("""SELECT mastery, due_at FROM question_mastery
                                           WHERE user_id=%s AND question_id=%s""",
                                        (task['user_id'], att['question_id']))
                            m = cur.fetchone() or {}
                            grading = _parse_grading(att.get('ai_grading'))
                            if grading is None and att.get('correct') is not None:
                                # 改版前黑箱判完的旧作答没有逐点明细：
                                # 标 graded、points 为空，不编明细。
                                grading = {
                                    'method': 'ai', 'status': 'graded',
                                    'earned_score': None,
                                    'full_score': None, 'points': [],
                                    'comment': att.get('ai_comment'),
                                    'disclaimer': AI_GRADING_DISCLAIMER,
                                }
                            points = grading.get('points') if grading else None
                            result = {
                                'score': att.get('ai_score'),
                                'comment': att.get('ai_comment'),
                                'correct': (None if att.get('correct') is None
                                            else bool(att['correct'])),
                                'mastery': m.get('mastery', 0.0),
                                'due_at': _unix(m.get('due_at')),
                                'earned_score': (grading.get('earned_score')
                                                 if grading else None),
                                'full_score': (grading.get('full_score')
                                               if grading else None),
                                'points': points if isinstance(points, list)
                                else [],
                                'grading': grading,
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


def _paper_page_block(pg):
    return '【第%d页】\n%s' % (pg['page'], pg['text'])


def _split_paper_segments(pages):
    """按页切段：每段 ≤40 页且正文 ≤45000 字；单页本身超长时
    自成一段（不截断、不丢字）。返回 [[page, ...], ...]，段内
    段间都保持原页序。"""
    segments = []
    cur = []
    cur_chars = 0
    for pg in pages:
        block_chars = len(_paper_page_block(pg))
        # 段内页间有 '\n\n' 分隔，计入字数与单段正文口径一致
        added = block_chars if not cur else block_chars + 2
        if cur and (len(cur) >= PAPER_NOTE_SEGMENT_MAX_PAGES
                    or cur_chars + added > PAPER_NOTE_SEGMENT_MAX_CHARS):
            segments.append(cur)
            cur = []
            cur_chars = 0
            added = block_chars
        cur.append(pg)
        cur_chars += added
    if cur:
        segments.append(cur)
    return segments


def _strip_code_fence(text):
    if text.startswith('```') and text.endswith('```'):
        text = text.strip('`').strip()
        if text.startswith('markdown'):
            text = text[len('markdown'):].strip()
    return text


def _run_paper_note(task):
    """执行 paper_note：逐页取字 → 模型整理 → 落草稿箱。

    原纸全程不动；失败（没字/超硬上限/识别或模型失败）一律
    failed + 机器码/原文，不建空草稿。超长（>50 页或正文
    >6 万字）分段逐段整理、按序合并成一份草稿，任一段失败整
    任务 failed（segment_failed:<i>/<n>）。草稿正文尾注来源
    （原纸名+页数+取字来源+分段数），用户能回溯核对。"""
    resource_id, _version = _parse_input_ref(task.get('input_ref'))
    if resource_id is None:
        _fail_task(task['id'], 'bad_input_ref')
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, user_id, title, attachment FROM docs "
                        "WHERE id=%s", (resource_id,))
            doc = cur.fetchone()
    finally:
        conn.close()
    if not doc or doc['user_id'] != task['user_id']:
        _fail_task(task['id'], 'resource_not_found')
        return
    pages, err_code, total = collect_paper_text(
        doc, max_pages=MAX_PAPER_NOTE_HARD_PAGES)
    if err_code:
        _fail_task(task['id'], err_code)
        return
    if not pages:
        _fail_task(task['id'], 'no_text_found')
        return
    title = (doc.get('title') or '纸').strip() or '纸'
    body = '\n\n'.join(_paper_page_block(pg) for pg in pages)
    # ≤50 页且 ≤6 万字走原单段路径，行为不变；超了才切段。切完
    # 只剩一段（如单页超长、或总页数多但有字页少）也走单段，
    # 不给一段的草稿硬挂「分 1 段」。
    if total <= 50 and len(body) <= MAX_PAPER_NOTE_CHARS:
        segments = [pages]
    else:
        segments = _split_paper_segments(pages)
    if len(segments) == 1:
        user_msg = '资料名：《%s》（共 %d 页）\n\n%s' % (title, total, body)
        text, err = _call_deepseek_text(PAPER_NOTE_SYSTEM, user_msg,
                                        temperature=0.3, timeout=300,
                                        user_id=task.get('user_id'))
        text = (text or '').strip()
        if err or not text:
            _fail_task(task['id'], err or 'empty_result')
            return
        text = _strip_code_fence(text)
    else:
        parts = []
        for i, seg in enumerate(segments, 1):
            seg_body = '\n\n'.join(_paper_page_block(pg) for pg in seg)
            user_msg = (
                '资料名：《%s》（共 %d 页）\n'
                '这是全文的第%d/%d段（第 %d–%d 页），只整理本段'
                '内容，不要补写其他段的内容，也不要写全文的开头'
                '或结尾总结；标题层级与全文保持一致，用 Markdown '
                '二级标题分节。\n\n%s'
                % (title, total, i, len(segments),
                   seg[0]['page'], seg[-1]['page'], seg_body))
            seg_text, err = _call_deepseek_text(
                PAPER_NOTE_SYSTEM, user_msg,
                temperature=0.3, timeout=300,
                user_id=task.get('user_id'))
            seg_text = (seg_text or '').strip()
            if err or not seg_text:
                # 任一段失败整任务失败、不建半成品草稿；错误码
                # 带段号（格式见文件头常量注释，前端可映射）
                _fail_task(task['id'],
                           'segment_failed:%d/%d' % (i, len(segments)))
                return
            parts.append(_strip_code_fence(seg_text))
        text = '\n\n---\n\n'.join(parts)
    embedded = sum(1 for pg in pages if pg['source'] == 'embedded')
    ocr = len(pages) - embedded
    source_note = []
    if embedded:
        source_note.append('文字层 %d 页' % embedded)
    if ocr:
        source_note.append('识别 %d 页' % ocr)
    if len(segments) > 1:
        source_note.append('分 %d 段整理' % len(segments))
    content = (text + '\n\n---\n\n> 由《%s》AI 整理成草稿，原纸还在'
               '书房里没动（共 %d 页，%s）。核对无误后点「完成」转正。'
               % (title, total, '、'.join(source_note) or '无文字页'))
    draft_title = ('%s · AI整理' % title)[:255]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO note_drafts (user_id, title, content, type)
                           VALUES (%s, %s, %s, '笔记')""",
                        (task['user_id'], draft_title, content))
            draft_id = cur.lastrowid
            cur.execute("""UPDATE ai_tasks SET status='done', result_ref=%s, model=%s,
                           finished_at=NOW() WHERE id=%s""",
                        ('draft:%d' % draft_id, DEEPSEEK_RESPONSES_MODEL,
                         task['id']))
        conn.commit()
    finally:
        conn.close()


def _run_pipeline(task):
    """执行 pipeline：读来源正文（或按主题/范围检索）→ 模型生成 →
    待确认草稿落产物。

    来源在执行时再核一遍归属/可见性（建任务后转私密/删草稿不漏）；
    题目生成与同步 generate 接口共用 _generate_drafts_from_source，
    坏的丢弃、一个有效都没有就 failed 明说，不建空产物、不自动入库。
    多选笔记/范围检索每道题标注 source_note_id 出自哪篇；按主题
    不限范围没有来源行：source 标 topic、每题来源全 null，产物
    resource_id 落 0（该列 NOT NULL，0 不是任何真资源）。产物
    payload 带 basis/scope/retrieval/sources 与同步接口同口径，
    前端能区分依据是笔记还是模型知识。"""
    try:
        ref = json.loads(task.get('input_ref') or '')
    except Exception:
        ref = {}
    target = ref.get('target')
    draft_id = ref.get('draft_id')
    resource_id = ref.get('resource_id')
    note_ids = ref.get('note_ids')
    topic = ref.get('topic')
    description = ref.get('description')
    scope = ref.get('scope') or 'unlimited'
    count = ref.get('count') or (5 if target == 'questions' else 10)
    if note_ids is not None and (
            not isinstance(note_ids, list) or not note_ids
            or any(not isinstance(x, int) or isinstance(x, bool)
                   for x in note_ids)):
        _fail_task(task['id'], 'bad_input_ref')
        return
    if resource_id is not None and note_ids is None:
        note_ids = [resource_id]
    sources = [x is not None for x in (draft_id, note_ids, topic)]
    if target not in PIPELINE_TARGETS or sum(sources) != 1:
        _fail_task(task['id'], 'bad_input_ref')
        return
    if topic is not None:
        topic, topic_err = _clean_topic(topic)
        if topic_err or target != 'questions':
            _fail_task(task['id'], 'bad_input_ref')
            return
    if description is not None:
        description, desc_err = _clean_description(description)
        if desc_err:
            _fail_task(task['id'], 'bad_input_ref')
            return
    scope, folder_id, series_id, serr = _parse_scope_options({
        'scope': scope, 'folder_id': ref.get('folder_id'),
        'series_id': ref.get('series_id')})
    if serr or (scope != 'unlimited' and topic is None):
        _fail_task(task['id'], 'bad_input_ref')
        return
    user = {'id': task['user_id']}
    src = None
    notes = []
    basis, retrieval = 'model_knowledge', None
    if topic is not None and scope == 'unlimited':
        source = {'type': 'topic', 'id': None, 'title': topic,
                  'topic': topic}
    else:
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                if draft_id is not None:
                    cur.execute("SELECT id, title, content FROM note_drafts "
                                "WHERE id=%s AND user_id=%s",
                                (draft_id, task['user_id']))
                    src = cur.fetchone()
                    source = {'type': 'draft', 'id': draft_id,
                              'title': (src or {}).get('title') or ''}
                    basis = 'draft'
                elif topic is not None:
                    notes, nerr = _retrieve_notes_for_topic(
                        cur, user, topic, scope, folder_id, series_id)
                    if nerr:
                        # 建任务时验过、执行时没了（笔记删了/改了）：
                        # 人话失败，不退回模型知识冒充
                        _fail_task(task['id'],
                                   nerr[0].get_json()['error']['message'])
                        return
                    basis, retrieval = 'notes', 'keyword'
                    source = {'type': 'topic', 'id': None, 'title': topic,
                              'topic': topic, 'scope': scope}
                else:
                    enforce_total = ref.get('note_ids') is not None \
                        or len(note_ids) > 1
                    notes, nerr = _fetch_notes_for_generate(
                        cur, note_ids, user, enforce_total=enforce_total)
                    if nerr:
                        notes = []
                    else:
                        src = notes[0]
                    basis = 'notes'
                    source = {
                        'type': 'notes' if len(note_ids) > 1 else 'note',
                        'id': note_ids[0] if len(note_ids) == 1 else None,
                        'title': (notes[0].get('title') or '') if notes else '',
                    }
        finally:
            conn.close()
        if draft_id is not None:
            if not src:
                _fail_task(task['id'], 'resource_not_found')
                return
            if not (src.get('content') or '').strip():
                _fail_task(task['id'], 'empty_pipeline_content')
                return
        elif topic is None and not notes:
            _fail_task(task['id'], 'resource_not_found')
            return
    source_list = [{'note_id': n.get('id'), 'title': n.get('title') or ''}
                   for n in notes]
    if source_list:
        source['notes'] = source_list
    if target == 'questions':
        _count, qtypes, difficulty, err = _parse_generate_options(
            {'count': count, 'qtypes': ref.get('qtypes'),
             'difficulty': ref.get('difficulty')}, default_count=5)
        if err:
            _fail_task(task['id'], 'bad_input_ref')
            return
        if draft_id is not None:
            # 草稿来源没有正式笔记 id：source_id 留空，来源靠 payload
            # 的 source + 每题 source_quote 回溯，不冒充某篇笔记。
            items, ai_err = _generate_drafts_from_source(
                _call_deepseek_text, task['user_id'], count, qtypes,
                difficulty=difficulty, note=src, note_id=None,
                description=description, basis='draft')
        elif topic is not None and scope == 'unlimited':
            items, ai_err = _generate_drafts_from_source(
                _call_deepseek_text, task['user_id'], count, qtypes,
                difficulty=difficulty, topic=topic,
                description=description)
        else:
            items, ai_err = _generate_drafts_from_source(
                _call_deepseek_text, task['user_id'], count, qtypes,
                difficulty=difficulty, topic=topic, notes=notes,
                description=description, basis='notes')
        if ai_err:
            _fail_task(task['id'], ai_err)
            return
    else:
        title = source['title']
        content = (src.get('content') or '').strip()
        user_msg = ("笔记标题：%s\n请抽 %d 张闪卡。\n笔记内容：\n%s"
                    % (title, count, content[:PIPELINE_CONTENT_LIMIT]))
        text, err = _call_deepseek_text(_GEN_CARDS_SYSTEM, user_msg,
                                        temperature=0.4,
                                        user_id=task.get('user_id'))
        if err or not text:
            _fail_task(task['id'], err or 'empty_result')
            return
        items = []
        for raw in _parse_generated_items(text):
            if not isinstance(raw, dict):
                continue
            front = _clean_text(raw.get('front'), FRONT_MAX)
            back = _clean_text(raw.get('back'), BACK_MAX)
            if front is None or back is None:
                continue
            quote = raw.get('source_quote')
            if not isinstance(quote, str) or not quote.strip():
                quote = None
            items.append(_draft_card(
                front, back, quote,
                resource_id if source['type'] == 'note' else None))
            if len(items) >= count:
                break
    if not items:
        _fail_task(task['id'], 'empty_pipeline_result')
        return
    payload = {'target': target, 'source': source, 'items': items,
               'basis': basis,
               'scope': scope if topic is not None else (
                   'selected_notes' if basis == 'notes' else basis),
               'retrieval': retrieval, 'sources': source_list}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO ai_artifacts (resource_id, kind, payload, source_version, stale, created_at)
                           VALUES (%s, %s, %s, 0, 0, NOW())""",
                        (source['id'] if source['id'] is not None else 0,
                         'quiz' if target == 'questions' else 'flashcards',
                         json.dumps(payload, ensure_ascii=False)))
            artifact_id = cur.lastrowid
            cur.execute("""UPDATE ai_tasks SET status='done', result_ref=%s, model=%s,
                           finished_at=NOW() WHERE id=%s""",
                        ('ai_artifacts:%d' % artifact_id,
                         DEEPSEEK_RESPONSES_MODEL, task['id']))
        conn.commit()
    finally:
        conn.close()


def _run_grade(task):
    """执行 grade：与同步打分同一两步口径（subjective_grade_or_rubric）。

    有已确认评分标准 → 逐点打分，分数/评语/grading 明细写回作答行
    并回写掌握度（整卷作答另加场次总分，与 attempts/ai-grade 一致）；
    没标准 → 不给分，grading（rubric_required + 草稿标准）落作答行，
    任务 done，轮询 result 带草稿待用户确认，确认后重新建任务补打分；
    AI 不可用 → 任务 failed 明说，作答保持未判可重试。"""
    attempt_id, question_id = _parse_grade_ref(task.get('input_ref'))
    if attempt_id is None or question_id is None:
        _fail_task(task['id'], 'bad_input_ref')
        return
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.user_id AS user_id,
                                  a.given_answer AS given_answer,
                                  a.correct AS correct,
                                  a.exam_session_id AS exam_session_id,
                                  q.qtype AS qtype, q.stem AS stem,
                                  q.material AS material, q.answer AS answer,
                                  q.score AS score,
                                  q.grading_points AS grading_points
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
    from routes.rubric_routes import subjective_grade_or_rubric
    question = {'id': question_id, 'qtype': row['qtype'],
                'stem': row['stem'], 'material': row['material'],
                'answer': row['answer'], 'score': row['score'],
                'grading_points': row['grading_points']}
    result, grading = subjective_grade_or_rubric(
        task['user_id'], question, given)
    if result is None:
        if grading.get('status') != 'rubric_required':
            _fail_task(task['id'],
                       grading.get('message') or 'ai_unavailable')
            return
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("""UPDATE question_attempts SET ai_grading=%s
                               WHERE id=%s AND correct IS NULL""",
                            (json.dumps(grading, ensure_ascii=False),
                             attempt_id))
                cur.execute("""UPDATE ai_tasks SET status='done',
                               result_ref=%s, model=%s, finished_at=NOW()
                               WHERE id=%s""",
                            ('attempt:%d' % attempt_id,
                             DEEPSEEK_RESPONSES_MODEL, task['id']))
            conn.commit()
        finally:
            conn.close()
        return
    correct = result['percent'] >= GRADE_PASS_SCORE
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""UPDATE question_attempts
                           SET correct=%s, ai_score=%s, ai_comment=%s,
                               ai_grading=%s
                           WHERE id=%s AND correct IS NULL""",
                        (1 if correct else 0, result['percent'],
                         result['comment'],
                         json.dumps(grading, ensure_ascii=False),
                         attempt_id))
            if cur.rowcount:
                # 掌握度回写复用题库既有口径：步长 0.34，到期按更新后掌握度落档
                cur.execute("SELECT mastery FROM question_mastery "
                            "WHERE user_id=%s AND question_id=%s",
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
                if row.get('exam_session_id'):
                    cur.execute("""UPDATE exam_sessions
                                   SET score=COALESCE(score, 0) + %s
                                   WHERE id=%s""",
                                (result['earned_score'],
                                 row['exam_session_id']))
            cur.execute("""UPDATE ai_tasks SET status='done', result_ref=%s,
                           model=%s, finished_at=NOW() WHERE id=%s""",
                        ('attempt:%d' % attempt_id,
                         DEEPSEEK_RESPONSES_MODEL, task['id']))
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
        elif task['kind'] == 'paper_note':
            _run_paper_note(task)
        elif task['kind'] == 'pipeline':
            _run_pipeline(task)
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
