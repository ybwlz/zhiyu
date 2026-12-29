# -*- coding: utf-8 -*-
"""题库数据层（00 学习闭环，2026-12-06 定案：题目独立数据结构，不塞笔记）。

本模块只做数据层 + 接口，不含刷题 UI：
- questions：题目本体。stem 为题干文本（可含 Markdown），stem_image 是题干图；
  options 是 [{key, text, image}]（image 可为 null）；answer 按题型存 JSON：
    single   -> "A"（选项 key 字符串）
    multiple -> ["A", "C"]
    blank    -> "答案" 或 ["答案1", "答案2"]（任一命中即对）
    essay    -> 参考答案文本（不自动判分）
  source_type/source_id/source_anchor 只是回链来源（note/file/paper），
  删来源不删题；original_image 是整题原图（纸层兜底，结构化抽取失败时看原图）。
- question_attempts：每次作答一行，correct 为 1/0，主观题为 NULL（只记录）。
- question_mastery：(user_id, question_id) 一行，掌握度 0..1 + 下次到期 due_at。

掌握度规则（改规则先改这里 + 契约 §2.25）：
- 步长 STEP=0.34：答对 +STEP（封顶 1.0），答错 -STEP（保底 0）。
  即连续答对 3 次到 1.0（已掌握），答错一次掉一档。
- 到期排程按「更新后的掌握度」定间隔：
    mastery <= 0.34 -> 1 天；<= 0.68 -> 3 天；< 1.0 -> 7 天；= 1.0 -> 30 天；
  答错直接覆盖为 10 分钟后（短间隔重练，不等间隔表）。
- 主观题（essay）作答只记录，不判分、不动掌握度（mastery/due_at 原样返回）。

响应一律走 07 §1.6 新信封 {ok, data/error} + 机器错误码 + Unix 秒 + null 不省略。
题目只对作者可见可写：非作者访问一律 404（防泄露，与 tags/plans 惯例一致）。
"""
from flask import Blueprint, Response, request, jsonify
import json
import re
import time
from datetime import datetime, timedelta

from db import get_conn
from auth import get_current_user
from resource_read import use_resources
from utils import can_view_doc, descendant_folder_ids
from routes import ai_routes as _ai_routes
from question_file_parse import parse_question_text
from routes.question_grading import (
    AI_GRADING_DISCLAIMER, OBJECTIVE_QTYPES, QTYPE_LABELS,
    SUBJECTIVE_QTYPES, grade_subjective)

bp = Blueprint('questions', __name__)

# 题型枚举只留真支持的（2026-12-29 build89 扩展）：客观题自动判分，
# 主观题 AI 按要点批改（ai_grade=true 同步批，或整卷交卷时批）。
# App 的题型选项以 GET /api/questions/qtypes 为准，别写死旧四种。
QTYPES = OBJECTIVE_QTYPES + SUBJECTIVE_QTYPES
SOURCE_TYPES = ('note', 'file', 'paper', 'exam')
# 来源种类细分：AI 生成的笔记作来源时依据必须标注，不能冒充人工笔记
SOURCE_KINDS = ('user_note', 'ai_note', 'topic', 'exam_paper', 'file', 'paper')
_SOURCE_KIND_LABELS = {
    'user_note': '依据：你的笔记原文',
    'ai_note': '依据：AI 生成的笔记（未经人工核对，仅供参考）',
    'topic': '按主题出题，无原文依据',
    'exam_paper': '来源：导入的试卷',
    'file': '来源：导入的文件',
    'paper': '来源：纸质材料',
}
MASTERY_STEP = 0.34
WRONG_RETRY = timedelta(minutes=10)


def _ok(data, status=200):
    return jsonify({'ok': True, 'data': data}), status


def _err(code, message, status):
    # 不用 jsonify：任务中心执行器线程没有 app context，出题校验/
    # 检索的错误路径在线程里也要能组装（旧代码在线程里走 _err 会炸）
    body = json.dumps({'ok': False,
                       'error': {'code': code, 'message': message}},
                      ensure_ascii=False)
    return Response(body, status=status,
                    mimetype='application/json'), status


def _unix(dt):
    if dt is None:
        return None
    if isinstance(dt, datetime):
        return int(dt.timestamp())
    return dt


def _auth_user():
    """新接口手动鉴权（不用 require_login，它的 401 是旧式 {error} 形态）。"""
    user = get_current_user()
    if not user:
        return None, _err('unauthorized', '未登录或登录已过期', 401)
    if user.get('banned'):
        return None, _err('forbidden', '账号已被封禁', 403)
    return user, None


def _loads(v):
    if v is None or isinstance(v, (list, dict)):
        return v
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return v


def _question_data(r, mastery_row=None):
    data = {
        'id': r['id'],
        'owner_id': r['owner_id'],
        'stem': r['stem'],
        'stem_image': r.get('stem_image'),
        'qtype': r['qtype'],
        'options': _loads(r.get('options')),
        'answer': _loads(r.get('answer')),
        'explanation': r.get('explanation'),
        'source_quote': r.get('source_quote'),
        'knowledge_tag': r.get('knowledge_tag'),
        'difficulty': r['difficulty'],
        'source_type': r.get('source_type'),
        'source_id': r.get('source_id'),
        'source_anchor': r.get('source_anchor'),
        'original_image': r.get('original_image'),
        'material': r.get('material'),
        'grading_points': _loads(r.get('grading_points')),
        'score': r.get('score'),
        'source_kind': r.get('source_kind'),
        'corrected_at': _unix(r.get('corrected_at')),
        'correction_note': r.get('correction_note'),
        'flagged': r.get('flagged_at') is not None,
        'flag_reason': r.get('flag_reason'),
        # 依据标注：来源种类 + 原文句，App 直接展示 label
        'basis': {
            'source_type': r.get('source_type'),
            'source_kind': r.get('source_kind'),
            'source_quote': r.get('source_quote'),
            'label': _SOURCE_KIND_LABELS.get(r.get('source_kind')),
        },
        'created_at': _unix(r.get('created_at')),
        'updated_at': _unix(r.get('updated_at')),
    }
    if mastery_row is not None:
        data['mastery'] = mastery_row['mastery']
        data['due_at'] = _unix(mastery_row.get('due_at'))
    return data


def _fetch_own(cur, qid, user_id):
    cur.execute("SELECT * FROM questions WHERE id=%s AND owner_id=%s", (qid, user_id))
    return cur.fetchone()


def _validate_payload(body, partial):
    """校验题目入参，返回 (fields, error_resp)。partial=True 时只校验出现的字段。"""
    out = {}
    if not partial or 'stem' in body:
        stem = body.get('stem')
        if not isinstance(stem, str) or not stem.strip():
            return None, _err('validation_error', 'stem 不能为空', 400)
        out['stem'] = stem
    if not partial or 'qtype' in body:
        qtype = body.get('qtype')
        if qtype not in QTYPES:
            return None, _err('validation_error', 'qtype 不合法', 400)
        out['qtype'] = qtype
    if 'stem_image' in body:
        v = body['stem_image']
        if v is not None and (not isinstance(v, str) or len(v) > 512):
            return None, _err('validation_error', 'stem_image 不合法', 400)
        out['stem_image'] = v
    if 'options' in body:
        v = body['options']
        if v is not None:
            if not isinstance(v, list):
                return None, _err('validation_error', 'options 必须是数组', 400)
            for opt in v:
                if not isinstance(opt, dict) or 'key' not in opt or 'text' not in opt:
                    return None, _err('validation_error', 'options 每项须含 key 与 text', 400)
                if not isinstance(opt['key'], str) or not opt['key'].strip() \
                        or not isinstance(opt['text'], str):
                    return None, _err('validation_error',
                                      'options 的 key 与 text 必须是文字', 400)
                opt.setdefault('image', None)
        out['options'] = v
    if 'answer' in body:
        out['answer'] = body['answer']
    if 'explanation' in body:
        v = body['explanation']
        if v is not None and not isinstance(v, str):
            return None, _err('validation_error', 'explanation 必须是字符串', 400)
        out['explanation'] = v
    if 'source_quote' in body:
        # 原文依据（00 §8.4）：支撑这道题的笔记原文句子，原样抄，不改写；
        # 模型没给 / 用户没填时为 null，不挡入库。
        v = body['source_quote']
        if v is not None and not isinstance(v, str):
            return None, _err('validation_error', 'source_quote 必须是字符串', 400)
        out['source_quote'] = v
    if 'knowledge_tag' in body:
        # 知识点（掌握度地图维度）：短标签，如「细胞呼吸」；空/纯空白
        # 归一为 None（未分类），不冒充已分类；太长不收。
        v = body['knowledge_tag']
        if v is not None and not isinstance(v, str):
            return None, _err('validation_error', '知识点必须是文字', 400)
        if isinstance(v, str):
            v = ' '.join(v.split()) or None
            if v is not None and len(v) > 50:
                return None, _err('validation_error',
                                  '知识点太长了，写短一点（50 字以内）', 400)
        out['knowledge_tag'] = v
    if 'difficulty' in body:
        v = body['difficulty']
        if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= 5:
            return None, _err('validation_error', 'difficulty 须为 1-5 的整数', 400)
        out['difficulty'] = v
    if 'source_type' in body:
        v = body['source_type']
        if v is not None and v not in SOURCE_TYPES:
            return None, _err('validation_error', 'source_type 不合法', 400)
        out['source_type'] = v
    if 'source_id' in body:
        v = body['source_id']
        if v is not None and (not isinstance(v, int) or isinstance(v, bool)):
            return None, _err('validation_error', 'source_id 必须是整数', 400)
        out['source_id'] = v
    if 'source_anchor' in body:
        v = body['source_anchor']
        if v is not None and (not isinstance(v, str) or len(v) > 255):
            return None, _err('validation_error', 'source_anchor 不合法', 400)
        out['source_anchor'] = v
    if 'original_image' in body:
        v = body['original_image']
        if v is not None and (not isinstance(v, str) or len(v) > 512):
            return None, _err('validation_error', 'original_image 不合法', 400)
        out['original_image'] = v
    if 'material' in body:
        v = body['material']
        if v is not None and not isinstance(v, str):
            return None, _err('validation_error', 'material 必须是字符串', 400)
        out['material'] = v
    if 'grading_points' in body:
        v = body['grading_points']
        if v is not None:
            if (not isinstance(v, list) or len(v) > 30
                    or any(not isinstance(x, str) or not x.strip() for x in v)):
                return None, _err('validation_error',
                                  'grading_points 必须是评分要点字符串数组', 400)
            v = [x.strip() for x in v]
        out['grading_points'] = v
    if 'score' in body:
        v = body['score']
        if v is not None and (not isinstance(v, (int, float))
                              or isinstance(v, bool) or not 0 < v <= 1000):
            return None, _err('validation_error', 'score 须为大于 0 的分值', 400)
        out['score'] = v
    if 'source_kind' in body:
        v = body['source_kind']
        if v is not None and v not in SOURCE_KINDS:
            return None, _err('validation_error', 'source_kind 不合法', 400)
        out['source_kind'] = v
    # 客观题必须有答案与选项（以合并后的题型为准，partial 时调用方补查）
    return out, None


def _check_objective(fields, base=None):
    """客观题完整性校验：fields 是本次入参，base 是已存题目（更新时兜底）。"""
    qtype = fields.get('qtype', (base or {}).get('qtype'))
    if qtype in ('single', 'multiple'):
        options = fields.get('options', _loads((base or {}).get('options')))
        answer = fields.get('answer', _loads((base or {}).get('answer')))
        if not options:
            return _err('validation_error', '选择题必须有 options', 400)
        keys = {o.get('key') for o in options if isinstance(o, dict)}
        if qtype == 'single':
            if not isinstance(answer, str) or answer not in keys:
                return _err('validation_error', 'single 的 answer 必须是某个选项 key', 400)
        else:
            if (not isinstance(answer, list) or not answer
                    or any(a not in keys for a in answer)):
                return _err('validation_error', 'multiple 的 answer 必须是非空的选项 key 数组', 400)
    elif qtype == 'blank':
        answer = fields.get('answer', _loads((base or {}).get('answer')))
        ok = (isinstance(answer, str) and answer.strip()) or (
            isinstance(answer, list) and answer
            and all(isinstance(a, str) and a.strip() for a in answer))
        if not ok:
            return _err('validation_error', 'blank 的 answer 必须是非空字符串或字符串数组', 400)
    elif qtype == 'judge':
        answer = fields.get('answer', _loads((base or {}).get('answer')))
        if not isinstance(answer, bool):
            return _err('validation_error', 'judge 的 answer 必须是 true/false', 400)
    elif qtype in SUBJECTIVE_QTYPES:
        answer = fields.get('answer', _loads((base or {}).get('answer')))
        if answer is not None and not isinstance(answer, str):
            return _err('validation_error', '主观题的 answer 必须是参考答案文本', 400)
        if qtype == 'material':
            material = fields.get('material', (base or {}).get('material'))
            if not (isinstance(material, str) and material.strip()):
                return _err('validation_error', '材料分析题必须带 material 材料', 400)
    return None


# 填空空位标记：____ / ＿＿ / （ ） / ( ) / 【 】 / [ ]
_BLANK_MARK = re.compile(r'_{2,}|＿{2,}|（\s*）|\(\s*\)|【\s*】|\[\s*\]')


def _question_quality_ok(qtype, stem, options, answer):
    """一眼能判坏的题返回 False（2026-12-10 yao 真机实测：每日一问的
    「填空题」题干是完整陈述句、没有空，答案「有穷性」就留在题干里，
    用户按判断题答「对」被判错——出题坏了，不是用户错）。

    只拦明显坏题，不做语义判断：
    - blank：题干必须有空位标记；答案原文（2 字及以上）不得出现在题干里
      （单字答案如「对」在题干里出现太常见，不拦）。
    - single/multiple：选项至少 2 个、选项文字非空且不重复；
      multiple 的 answer 至少 2 个 key 且不重复。
    essay 不判（不自动出题、人工题不拦）。
    生成草稿不合格直接丢弃（与 invalid 同口径）；抽题时跳过不下发、不删库。
    """
    stem = stem if isinstance(stem, str) else ''
    if qtype == 'blank':
        if not _BLANK_MARK.search(stem):
            return False
        candidates = answer if isinstance(answer, list) else [answer]
        compact_stem = re.sub(r'\s+', '', stem)
        for c in candidates:
            if isinstance(c, str):
                word = re.sub(r'\s+', '', c)
                if len(word) >= 2 and word in compact_stem:
                    return False
        return True
    if qtype in ('single', 'multiple'):
        if not isinstance(options, list) or len(options) < 2:
            return False
        texts = []
        for opt in options:
            text = opt.get('text') if isinstance(opt, dict) else None
            if not isinstance(text, str) or not text.strip():
                return False
            texts.append(re.sub(r'\s+', '', text).lower())
        if len(set(texts)) != len(texts):
            return False
        if qtype == 'multiple':
            if (not isinstance(answer, list) or len(answer) < 2
                    or len(set(map(str, answer))) != len(answer)):
                return False
        return True
    return True


# 解析里的来源话术（2026-12-10 yao 当面定：解析是讲知识点的，直接讲
# 为什么对、为什么错，不许说「笔记里列出…」「原文中…」这类提来源的话）。
# 句首来源前缀：须带「里/中」或「列出/提到」等动词才剥，
# 免得把「笔记的定义是…」这类正文句子剥坏。
_EXPL_SOURCE_PREFIX = re.compile(
    r'^\s*(?:(?:笔记|原文|材料|资料)(?:里|中)'
    r'(?:列出|提到|指出|说明|写道|记载|介绍|说|讲)?'
    r'|(?:笔记|原文|文中|本文)'
    r'(?:列出|提到|指出|说明|写道|记载|介绍))'
    r'[了：:，,]?\s*')
_EXPL_SOURCE_WORDS = ('笔记里', '笔记中', '原文里', '原文中', '文中',
                      '本文中', '材料里', '资料里', '笔记列出', '原文列出')


def _clean_explanation(text):
    """剥掉解析里的来源话术，返回干净解析；剥完没内容返回 None（丢题）。

    先剥句首「笔记列出/原文中提到…」这类前缀（yao 原题解析
    「笔记列出算法特性为有穷性…」剥完是「算法特性为有穷性…」，可留）；
    再逐句丢掉仍含「笔记里/原文中/文中」等来源字样的句子。
    """
    if not isinstance(text, str) or not text.strip():
        return None
    kept = []
    for part in re.split(r'(?<=[。！？])', text.strip()):
        if not part.strip():
            continue
        if any(w in part for w in _EXPL_SOURCE_WORDS) \
                or _EXPL_SOURCE_PREFIX.match(part):
            stripped = _EXPL_SOURCE_PREFIX.sub('', part, count=1)
            stripped = stripped.lstrip('：:，,、；; ')
            # 剥完还剩一整句知识点才留；只剩「相关内容」这类残句整句丢
            if len(stripped.strip()) >= 10 and not any(
                    w in stripped for w in _EXPL_SOURCE_WORDS):
                kept.append(stripped)
            continue
        kept.append(part)
    result = ''.join(kept).strip()
    return result if len(result) >= 4 else None


@bp.route('/api/questions', methods=['POST'])
def questions_create():
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    fields, err = _validate_payload(body, partial=False)
    if err:
        return err
    err = _check_objective(fields)
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO questions
                (owner_id, stem, stem_image, qtype, options, answer, explanation,
                 source_quote, knowledge_tag, difficulty, source_type,
                 source_id, source_anchor, original_image, material,
                 grading_points, score, source_kind, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, NOW(), NOW())""",
                (user['id'], fields['stem'], fields.get('stem_image'), fields['qtype'],
                 json.dumps(fields['options'], ensure_ascii=False) if fields.get('options') is not None else None,
                 json.dumps(fields['answer'], ensure_ascii=False) if fields.get('answer') is not None else None,
                 fields.get('explanation'), fields.get('source_quote'),
                 fields.get('knowledge_tag'), fields.get('difficulty', 3),
                 fields.get('source_type'), fields.get('source_id'),
                 fields.get('source_anchor'), fields.get('original_image'),
                 fields.get('material'),
                 json.dumps(fields['grading_points'], ensure_ascii=False)
                 if fields.get('grading_points') is not None else None,
                 fields.get('score'), fields.get('source_kind')))
            qid = cur.lastrowid
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    return _ok(_question_data(row), status=201)


@bp.route('/api/questions/<int:qid>', methods=['GET'])
def questions_get(qid):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
            if not row:
                return _err('not_found', '题目不存在', 404)
            cur.execute("SELECT mastery, due_at FROM question_mastery WHERE user_id=%s AND question_id=%s",
                        (user['id'], qid))
            m = cur.fetchone() or {'mastery': 0.0, 'due_at': None}
    finally:
        conn.close()
    return _ok(_question_data(row, m))


@bp.route('/api/questions/<int:qid>', methods=['PUT'])
def questions_update(qid):
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    fields, err = _validate_payload(body, partial=True)
    if err:
        return err
    if not fields:
        return _err('validation_error', '没有要更新的内容', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
            if not row:
                return _err('not_found', '题目不存在', 404)
            err = _check_objective(fields, base=row)
            if err:
                return err
            sets, vals = [], []
            for col in ('stem', 'stem_image', 'qtype', 'explanation', 'source_quote',
                        'knowledge_tag',
                        'difficulty', 'source_type', 'source_id', 'source_anchor',
                        'original_image', 'material', 'score', 'source_kind'):
                if col in fields:
                    sets.append(col + '=%s')
                    vals.append(fields[col])
            for col in ('options', 'answer', 'grading_points'):
                if col in fields:
                    sets.append(col + '=%s')
                    vals.append(json.dumps(fields[col], ensure_ascii=False)
                                if fields[col] is not None else None)
            sets.append('updated_at=NOW()')
            vals.append(qid)
            cur.execute("UPDATE questions SET " + ', '.join(sets) + " WHERE id=%s", vals)
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    return _ok(_question_data(row))


@bp.route('/api/questions/<int:qid>', methods=['DELETE'])
def questions_delete(qid):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
            if not row:
                return _err('not_found', '题目不存在', 404)
            cur.execute("DELETE FROM question_attempts WHERE question_id=%s", (qid,))
            cur.execute("DELETE FROM question_mastery WHERE question_id=%s", (qid,))
            cur.execute("DELETE FROM questions WHERE id=%s", (qid,))
        conn.commit()
    finally:
        conn.close()
    return _ok({'deleted': True})


@bp.route('/api/questions', methods=['GET'])
def questions_list():
    """按来源列自己的题：?source_type=note&source_id=123；不传来源则列全部（分页）。"""
    user, err = _auth_user()
    if err:
        return err
    source_type = request.args.get('source_type')
    source_id = request.args.get('source_id')
    if source_type is not None and source_type not in SOURCE_TYPES:
        return _err('validation_error', 'source_type 不合法', 400)
    where = ['owner_id=%s']
    vals = [user['id']]
    if source_type is not None:
        where.append('source_type=%s')
        vals.append(source_type)
    if source_id is not None:
        try:
            source_id = int(source_id)
        except (TypeError, ValueError):
            return _err('validation_error', 'source_id 必须是整数', 400)
        where.append('source_id=%s')
        vals.append(source_id)
    knowledge_tag = request.args.get('knowledge_tag')
    if knowledge_tag:
        where.append('knowledge_tag=%s')
        vals.append(knowledge_tag)
    elif request.args.get('untagged') == '1':
        where.append('knowledge_tag IS NULL')
    try:
        page = max(1, int(request.args.get('page', 1)))
        limit = min(100, max(1, int(request.args.get('limit', 20))))
    except (TypeError, ValueError):
        return _err('validation_error', 'page/limit 必须是整数', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM questions WHERE " + ' AND '.join(where), vals)
            total = cur.fetchone()['c']
            cur.execute("SELECT * FROM questions WHERE " + ' AND '.join(where) +
                        " ORDER BY id DESC LIMIT %s OFFSET %s",
                        vals + [limit, (page - 1) * limit])
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [_question_data(r) for r in rows],
                'total': total, 'page': page, 'limit': limit,
                'has_more': page * limit < total})


@bp.route('/api/questions/qtypes', methods=['GET'])
def questions_qtypes():
    """真支持的题型枚举（App 选项以此为准）：客观题自动判分，
    主观题 AI 按要点批改（响应带「AI 批改仅供参考」）。"""
    user, err = _auth_user()
    if err:
        return err
    return _ok({'items': [
        {'qtype': t, 'label': QTYPE_LABELS[t],
         'subjective': t in SUBJECTIVE_QTYPES,
         'needs_options': t in ('single', 'multiple'),
         'needs_material': t == 'material'}
        for t in QTYPES],
        'ai_grading_disclaimer': AI_GRADING_DISCLAIMER})


@bp.route('/api/questions/draw', methods=['GET'])
def questions_draw():
    """抽题（每日一问预留）：到期未掌握优先，其次从未练过，再次未到期随机补齐。
    ?count=1..50（默认 10）。只抽自己的题。
    可选 ?source_type=note&source_id=123 只抽该来源的题（与列表接口同口径）；
    不传来源即全量抽。"""
    user, err = _auth_user()
    if err:
        return err
    try:
        count = min(50, max(1, int(request.args.get('count', 10))))
    except (TypeError, ValueError):
        return _err('validation_error', 'count 必须是整数', 400)
    source_type = request.args.get('source_type')
    source_id = request.args.get('source_id')
    if source_type is not None and source_type not in SOURCE_TYPES:
        return _err('validation_error', 'source_type 不合法', 400)
    if source_id is not None:
        try:
            source_id = int(source_id)
        except (TypeError, ValueError):
            return _err('validation_error', 'source_id 必须是整数', 400)
    # 「题目有问题」标记过的题不再推送（抽题/练习过滤，2026-12-29）
    where = ['q.owner_id=%s', 'q.flagged_at IS NULL']
    vals = [user['id']]
    if source_type is not None:
        where.append('q.source_type=%s')
        vals.append(source_type)
    if source_id is not None:
        where.append('q.source_id=%s')
        vals.append(source_id)
    knowledge_tag = request.args.get('knowledge_tag')
    if knowledge_tag:
        where.append('q.knowledge_tag=%s')
        vals.append(knowledge_tag)
    elif request.args.get('untagged') == '1':
        where.append('q.knowledge_tag IS NULL')
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 多取一些再过质量校验：存量坏题（填空没挖空等）跳过不下发、
            # 不删库，名额由后面的好题补齐（2026-12-10 yao 真机实测）。
            fetch = min(200, count * 4 + 20)
            cur.execute("""SELECT q.*, m.mastery AS m_mastery, m.due_at AS m_due_at
                           FROM questions q
                           LEFT JOIN question_mastery m
                             ON m.question_id=q.id AND m.user_id=%s
                           WHERE """ + ' AND '.join(where) + """
                           ORDER BY
                             CASE
                               WHEN m.due_at IS NOT NULL AND m.due_at <= NOW()
                                    AND m.mastery < 1 THEN 0
                               WHEN m.question_id IS NULL THEN 1
                               ELSE 2
                             END,
                             m.due_at ASC, RAND()
                           LIMIT %s""", [user['id']] + vals + [fetch])
            rows = cur.fetchall()
    finally:
        conn.close()
    rows = [r for r in rows
            if _question_quality_ok(r['qtype'], r['stem'],
                                    _loads(r.get('options')),
                                    _loads(r.get('answer')))][:count]
    items = []
    for r in rows:
        m = {'mastery': r['m_mastery'] if r['m_mastery'] is not None else 0.0,
             'due_at': r['m_due_at']}
        item = _question_data(r, m)
        # 存量解析里的来源话术下发前剥干净（只改展示，不动库里原文）
        if item.get('explanation'):
            item['explanation'] = _clean_explanation(item['explanation'])
        items.append(item)
    return _ok({'items': items, 'count': len(items)})


@bp.route('/api/questions/wrong-book', methods=['GET'])
def questions_wrong_book():
    """错题本：最近一次作答答错、且尚未掌握（mastery < 1）的题，分页。"""
    user, err = _auth_user()
    if err:
        return err
    try:
        page = max(1, int(request.args.get('page', 1)))
        limit = min(100, max(1, int(request.args.get('limit', 20))))
    except (TypeError, ValueError):
        return _err('validation_error', 'page/limit 必须是整数', 400)
    qtype = request.args.get('qtype')
    if qtype is not None and qtype not in QTYPES:
        return _err('validation_error', 'qtype 不合法', 400)
    status = request.args.get('status') or 'all'
    if status not in ('all', 'due', 'upcoming'):
        return _err('validation_error', 'status 只能是 all/due/upcoming', 400)
    cond = """q.owner_id=%s
              AND m.mastery < 1
              AND (SELECT a.correct FROM question_attempts a
                   WHERE a.user_id=%s AND a.question_id=q.id
                   ORDER BY a.id DESC LIMIT 1) = 0"""
    extra, extra_vals = '', []
    if qtype:
        extra += ' AND q.qtype=%s'
        extra_vals.append(qtype)
    if status == 'due':
        extra += ' AND m.due_at IS NOT NULL AND m.due_at <= NOW()'
    elif status == 'upcoming':
        extra += ' AND (m.due_at IS NULL OR m.due_at > NOW())'
    cond += extra
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT COUNT(*) AS c FROM questions q
                           JOIN question_mastery m
                             ON m.question_id=q.id AND m.user_id=%s
                           WHERE """ + cond,
                        (user['id'], user['id'], user['id'], *extra_vals))
            total = cur.fetchone()['c']
            cur.execute("""SELECT q.*, m.mastery AS m_mastery, m.due_at AS m_due_at
                           FROM questions q
                           JOIN question_mastery m
                             ON m.question_id=q.id AND m.user_id=%s
                           WHERE """ + cond + """
                           ORDER BY m.due_at ASC LIMIT %s OFFSET %s""",
                        (user['id'], user['id'], user['id'], *extra_vals,
                         limit, (page - 1) * limit))
            rows = cur.fetchall()
    finally:
        conn.close()
    items = []
    for r in rows:
        m = {'mastery': r['m_mastery'], 'due_at': r['m_due_at']}
        items.append(_question_data(r, m))
    return _ok({'items': items, 'total': total, 'page': page, 'limit': limit,
                'has_more': page * limit < total})


@bp.route('/api/questions/<int:qid>/wrong-book/action', methods=['POST'])
def questions_wrong_book_action(qid):
    """错题本管理（2026-12-12 yao：错题本要能管理）。

    action=mastered 标记掌握（mastery=1、清到期，题还在题库）；
    action=remove 移出错题本（删掌握度记录，题还在题库，下次答错
    会重新进来）；action=delete 手动删掉这道错题（题、作答、掌握度
    一起删，找不回来，与 DELETE /api/questions/<id> 同口径）。
    """
    user, err = _auth_user()
    if err:
        return err
    action = (request.get_json(silent=True) or {}).get('action')
    if action not in ('mastered', 'remove', 'delete'):
        return _err('validation_error', 'action 只能是 mastered/remove/delete', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_own(cur, qid, user['id']):
                return _err('not_found', '题目不存在', 404)
            if action == 'mastered':
                cur.execute("""INSERT INTO question_mastery
                    (user_id, question_id, mastery, due_at, updated_at)
                    VALUES (%s, %s, 1, NULL, NOW())
                    ON DUPLICATE KEY UPDATE mastery=1, due_at=NULL,
                        updated_at=NOW()""", (user['id'], qid))
            elif action == 'remove':
                cur.execute("""DELETE FROM question_mastery
                    WHERE user_id=%s AND question_id=%s""",
                            (user['id'], qid))
            else:  # delete：手动删错题，题与记录一起走
                cur.execute("DELETE FROM question_attempts WHERE question_id=%s", (qid,))
                cur.execute("DELETE FROM question_mastery WHERE question_id=%s", (qid,))
                cur.execute("DELETE FROM questions WHERE id=%s", (qid,))
        conn.commit()
    finally:
        conn.close()
    return _ok({'id': qid, 'action': action})


@bp.route('/api/questions/mastery-summary', methods=['GET'])
def questions_mastery_summary():
    """掌握度地图：按来源分组汇总掌握度（只读，供掌握度地图页用）。

    每组：{source_type, source_id, title, total, practiced, mastery, weak}。
    - title：来源是笔记/文件/纸时取 resources.title；来源已删或未关联时 null。
    - total：组内题数；practiced：有掌握度记录（练过客观题/自评过）的题数。
    - mastery：组内全部题目的掌握度均值（没练过按 0 计），0–1。
    - weak：练过且 mastery < 0.5 的组（待加强）。
    排序：练过的组在前、按 mastery 升序（最弱置顶）；没练过的组在后。
    """
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT q.source_type AS source_type,
                                  q.source_id AS source_id,
                                  r.title AS title,
                                  COUNT(*) AS total,
                                  COUNT(m.question_id) AS practiced,
                                  COALESCE(SUM(COALESCE(m.mastery, 0)), 0) AS mastery_sum
                           FROM questions q
                           LEFT JOIN question_mastery m
                             ON m.question_id=q.id AND m.user_id=%s
                           LEFT JOIN resources r
                             ON r.id=q.source_id AND r.kind=q.source_type
                                AND r.deleted_at IS NULL
                           WHERE q.owner_id=%s
                           GROUP BY q.source_type, q.source_id, r.title""",
                        (user['id'], user['id']))
            rows = cur.fetchall()
            # 知识点维度：同一批题再按 knowledge_tag 聚合（没标的
            # knowledge_tag=null 一组，前端明说「未分类」）。另带这个
            # 知识点下最常见的一篇来源笔记，供「出新题」回那篇笔记
            # 生成；没有来源笔记时为 null，前端不给假入口。
            cur.execute("""SELECT q.knowledge_tag AS knowledge_tag,
                                  COUNT(*) AS total,
                                  COUNT(m.question_id) AS practiced,
                                  COALESCE(SUM(COALESCE(m.mastery, 0)), 0)
                                      AS mastery_sum
                           FROM questions q
                           LEFT JOIN question_mastery m
                             ON m.question_id=q.id AND m.user_id=%s
                           WHERE q.owner_id=%s
                           GROUP BY q.knowledge_tag""",
                        (user['id'], user['id']))
            tag_rows = cur.fetchall()
            cur.execute("""SELECT q.knowledge_tag AS knowledge_tag,
                                  q.source_id AS source_id,
                                  r.title AS title,
                                  COUNT(*) AS c
                           FROM questions q
                           LEFT JOIN resources r
                             ON r.id=q.source_id AND r.kind='note'
                                AND r.deleted_at IS NULL
                           WHERE q.owner_id=%s AND q.source_type='note'
                             AND q.source_id IS NOT NULL
                           GROUP BY q.knowledge_tag, q.source_id, r.title
                           ORDER BY c DESC""", (user['id'],))
            tag_source = {}
            for r in cur.fetchall():
                tag_source.setdefault(r['knowledge_tag'], r)
    finally:
        conn.close()
    groups = []
    total_questions = 0
    total_practiced = 0
    for r in rows:
        total = r['total']
        practiced = r['practiced']
        mastery = round(float(r['mastery_sum']) / total, 4) if total else 0.0
        groups.append({
            'source_type': r['source_type'],
            'source_id': r['source_id'],
            'title': r['title'],
            'total': total,
            'practiced': practiced,
            'mastery': mastery,
            'weak': practiced > 0 and mastery < 0.5,
        })
        total_questions += total
        total_practiced += practiced
    groups.sort(key=lambda g: (0 if g['practiced'] > 0 else 1,
                               g['mastery'], -g['total']))
    knowledge_groups = []
    for r in tag_rows:
        total = r['total']
        practiced = r['practiced']
        mastery = round(float(r['mastery_sum']) / total, 4) if total else 0.0
        src = tag_source.get(r['knowledge_tag']) or {}
        knowledge_groups.append({
            'knowledge_tag': r['knowledge_tag'],
            'total': total,
            'practiced': practiced,
            'mastery': mastery,
            'weak': practiced > 0 and mastery < 0.5,
            'source_note_id': src.get('source_id'),
            'source_note_title': src.get('title'),
        })
    knowledge_groups.sort(key=lambda g: (0 if g['practiced'] > 0 else 1,
                                         g['mastery'], -g['total']))
    return _ok({'groups': groups,
                'knowledge_groups': knowledge_groups,
                'total_questions': total_questions,
                'practiced_questions': total_practiced})


def _judge_bool(v):
    """判断题作答归一：true/false/对/错/√/× 都认，认不出回 None。"""
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        t = v.strip().lower()
        if t in ('true', '对', '正确', '√', 't', 'yes'):
            return True
        if t in ('false', '错', '错误', '×', 'x', 'f', 'no'):
            return False
    return None


def _grade(qtype, answer, given):
    """客观题判分，返回 True/False；essay 返回 None（不判分）。
    single: given 须与 answer 字符串相等；multiple: 集合相等（顺序无关）；
    blank: 去首尾空白后不分大小写比对，answer 为数组时任一命中。"""
    if qtype in SUBJECTIVE_QTYPES:
        return None
    if qtype == 'judge':
        given_bool = _judge_bool(given)
        return given_bool is not None and given_bool == answer
    if qtype == 'single':
        return isinstance(given, str) and given == answer
    if qtype == 'multiple':
        if not isinstance(given, list) or not isinstance(answer, list):
            return False
        return sorted(map(str, given)) == sorted(map(str, answer))
    if qtype == 'blank':
        if not isinstance(given, str):
            return False
        g = given.strip().lower()
        candidates = answer if isinstance(answer, list) else [answer]
        return any(isinstance(c, str) and c.strip().lower() == g for c in candidates)
    return False


def _next_due(mastery, correct, now):
    """答对按更新后 mastery 落档：<=0.34 一天、<=0.68 三天、<1.0 七天、=1.0 三十天。
    答错不查表：10 分钟后重练。"""
    if not correct:
        return now + WRONG_RETRY
    if mastery <= 0.34:
        days = 1
    elif mastery <= 0.68:
        days = 3
    elif mastery < 1.0:
        days = 7
    else:
        days = 30
    return now + timedelta(days=days)


def _validate_ink_answer(raw):
    """手写答题笔画校验：{width,height,strokes:[{points:[[x,y,...]],...}]}。
    返回 (规范化 dict 或 None, 错误文案或 None)。坐标须落在画布内（容 5% 边距），
    笔画/点数设上限防塞爆；只验形状不识别内容。"""
    if raw is None:
        return None, None
    if not isinstance(raw, dict):
        return None, 'ink_answer 格式不对'
    try:
        w = float(raw.get('width')); h = float(raw.get('height'))
    except (TypeError, ValueError):
        return None, 'ink_answer 画布尺寸不对'
    if not (0 < w <= 4000 and 0 < h <= 4000):
        return None, 'ink_answer 画布尺寸不对'
    strokes = raw.get('strokes')
    if not isinstance(strokes, list) or not strokes or len(strokes) > 2000:
        return None, 'ink_answer 笔画不对'
    total = 0
    for st in strokes:
        if not isinstance(st, dict) or not isinstance(st.get('points'), list) or not st['points']:
            return None, 'ink_answer 笔画不对'
        total += len(st['points'])
        if total > 30000:
            return None, 'ink_answer 笔画太多了'
        for pt in st['points']:
            if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                return None, 'ink_answer 笔画不对'
            try:
                x = float(pt[0]); y = float(pt[1])
            except (TypeError, ValueError):
                return None, 'ink_answer 笔画不对'
            if not (-0.05 * w <= x <= 1.05 * w and -0.05 * h <= y <= 1.05 * h):
                return None, 'ink_answer 笔画超出画布'
    return {'width': w, 'height': h, 'strokes': strokes}, None


@bp.route('/api/questions/<int:qid>/attempts', methods=['POST'])
def questions_attempt(qid):
    """提交作答：客观题自动判分并更新掌握度；主观题只记录（correct=null）。
    闪卡自评（2026-12-09）：可选 `self_rated` bool——传了就以自评为准
    判分并回写掌握度（简答题也能评）；没传走旧口径。`self_rated`
    传了时 `given_answer` 可不传（记 NULL）；都没传 400。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    self_rated = body.get('self_rated')
    if self_rated is not None and not isinstance(self_rated, bool):
        return _err('validation_error', 'self_rated 必须是布尔值', 400)
    ink, ink_err = _validate_ink_answer(body.get('ink_answer'))
    if ink_err:
        return _err('validation_error', ink_err, 400)
    if 'given_answer' not in body and self_rated is None and ink is None:
        return _err('validation_error', '缺少 given_answer', 400)
    given = body.get('given_answer')
    ai_grade = body.get('ai_grade')
    if ai_grade is not None and not isinstance(ai_grade, bool):
        return _err('validation_error', 'ai_grade 必须是布尔值', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
            if not row:
                return _err('not_found', '题目不存在', 404)
            if ink is not None and row['qtype'] not in SUBJECTIVE_QTYPES + ('blank',):
                return _err('validation_error', '只有主观题/填空题能交手写答案', 400)
            grading = None
            ai_score = ai_comment = None
            if self_rated is not None:
                correct = self_rated
            elif (ai_grade and row['qtype'] in SUBJECTIVE_QTYPES
                    and isinstance(given, str) and given.strip()):
                # 主观题 AI 打分两步（2026-12-29）：有已确认评分
                # 标准才逐点给分（每点得分+依据原句+缺什么，
                # ≥60% 算对）；没有标准不黑箱给分，先生成草稿
                # 标准回 rubric_required 待用户确认，确认后走
                # attempts/<id>/ai-grade 补打分。
                from routes.rubric_routes import subjective_grade_or_rubric
                result, grading = subjective_grade_or_rubric(
                    user['id'], row, given)
                if result is None:
                    correct = None
                else:
                    correct = result['percent'] >= 60
                    ai_score = result['percent']
                    ai_comment = result['comment']
            elif ink is not None and not (isinstance(given, str) and given.strip()):
                # 纯手写：只存笔画，未识别、不判分（correct=null），
                # 填空也不当答错扣掌握度。
                correct = None
            else:
                correct = _grade(row['qtype'], _loads(row.get('answer')), given)
            cur.execute("""INSERT INTO question_attempts
                (user_id, question_id, given_answer, correct, ink_answer,
                 ai_score, ai_comment, ai_grading, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())""",
                (user['id'], qid,
                 json.dumps(given, ensure_ascii=False) if given is not None else None,
                 None if correct is None else (1 if correct else 0),
                 json.dumps(ink, ensure_ascii=False) if ink is not None else None,
                 ai_score, ai_comment,
                 json.dumps(grading, ensure_ascii=False)
                 if grading is not None else None))
            attempt_id = cur.lastrowid
            cur.execute("SELECT mastery, due_at FROM question_mastery WHERE user_id=%s AND question_id=%s",
                        (user['id'], qid))
            m = cur.fetchone()
            mastery = m['mastery'] if m else 0.0
            due_at = m['due_at'] if m else None
            if correct is not None:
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
                    (user['id'], qid, mastery, due_at))
        conn.commit()
    finally:
        conn.close()
    resp = {'attempt_id': attempt_id,
            'has_ink': ink is not None,
            'correct': correct,
            'mastery': mastery,
            'due_at': _unix(due_at),
            'answer': _loads(row.get('answer')),
            'explanation': row.get('explanation'),
            'ai_score': ai_score,
            'ai_comment': ai_comment,
            'earned_score': grading.get('earned_score') if grading else None,
            'full_score': grading.get('full_score') if grading else None,
            'grading': grading}
    return _ok(resp)


@bp.route('/api/questions/attempts/<int:attempt_id>', methods=['GET'])
def questions_attempt_get(attempt_id):
    """回看一次作答（含手写笔画）：只回本人，非本人 404 防枚举。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, user_id, question_id, given_answer, correct,
                                  ai_score, ai_comment, ink_answer, created_at
                           FROM question_attempts WHERE id=%s""", (attempt_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row or row['user_id'] != user['id']:
        return _err('not_found', '作答不存在', 404)
    ink = None
    if row.get('ink_answer'):
        try:
            ink = json.loads(row['ink_answer'])
        except Exception:
            ink = None
    return _ok({'attempt_id': row['id'], 'question_id': row['question_id'],
                'given_answer': _loads(row.get('given_answer')),
                'correct': None if row['correct'] is None else bool(row['correct']),
                'ai_score': row.get('ai_score'), 'ai_comment': row.get('ai_comment'),
                'ink_answer': ink, 'has_ink': ink is not None,
                'created_at': _unix(row.get('created_at'))})

# ── 考试历史（2026-12-12）：交卷把逐题作答攒成一场，之后能翻历史 ──

@bp.route('/api/questions/exam-sessions', methods=['POST'])
def questions_exam_session_create():
    """交卷建场次：attempt_ids 只认本人作答，混入他人/不存在的一律
    400 且整场不建（不留半成品）。total_count 是卷面总题数（含没答
    的），须 >0 且不少于作答数；duration_sec 整场用时，须 >=0。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    attempt_ids = body.get('attempt_ids')
    total_count = body.get('total_count')
    duration_sec = body.get('duration_sec')
    if (not isinstance(attempt_ids, list)
            or any(not isinstance(a, int) or isinstance(a, bool)
                   for a in attempt_ids)):
        return _err('validation_error', 'attempt_ids 必须是作答编号数组', 400)
    if (not isinstance(total_count, int) or isinstance(total_count, bool)
            or total_count <= 0 or total_count < len(attempt_ids)):
        return _err('validation_error',
                    'total_count 须大于 0 且不少于作答题数', 400)
    if (not isinstance(duration_sec, int) or isinstance(duration_sec, bool)
            or duration_sec < 0):
        return _err('validation_error', 'duration_sec 不能小于 0', 400)
    # 同一作答重复传只挂一次
    unique_ids = list(dict.fromkeys(attempt_ids))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if unique_ids:
                marks = ','.join(['%s'] * len(unique_ids))
                cur.execute(
                    "SELECT id FROM question_attempts "
                    "WHERE user_id=%s AND id IN (" + marks + ")",
                    [user['id']] + unique_ids)
                if len(cur.fetchall()) != len(unique_ids):
                    return _err('validation_error',
                                '作答里有不是你的或不存在的，这场考试没建', 400)
            cur.execute(
                "INSERT INTO exam_sessions "
                "(user_id, total_count, duration_sec, created_at) "
                "VALUES (%s, %s, %s, NOW())",
                (user['id'], total_count, duration_sec))
            session_id = cur.lastrowid
            if unique_ids:
                marks = ','.join(['%s'] * len(unique_ids))
                cur.execute(
                    "UPDATE question_attempts SET exam_session_id=%s "
                    "WHERE user_id=%s AND id IN (" + marks + ")",
                    [session_id, user['id']] + unique_ids)
        conn.commit()
    finally:
        conn.close()
    return _ok({'session_id': session_id}, status=201)


@bp.route('/api/questions/exam-sessions', methods=['GET'])
def questions_exam_session_list():
    """我的考试历史，时间倒序。answered_count=挂在这场的作答数，
    correct_count=答对数，graded_count=已判分数（主观/纯手写未判
    不算）；没答的题只在 total_count 里体现。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT s.id AS session_id, s.created_at AS created_at,
                          s.total_count AS total_count,
                          s.duration_sec AS duration_sec,
                          COUNT(a.id) AS answered_count,
                          COALESCE(SUM(a.correct = 1), 0) AS correct_count,
                          COALESCE(SUM(a.correct IS NOT NULL), 0) AS graded_count
                   FROM exam_sessions s
                   LEFT JOIN question_attempts a
                     ON a.exam_session_id = s.id AND a.user_id = s.user_id
                   WHERE s.user_id = %s
                   GROUP BY s.id, s.created_at, s.total_count, s.duration_sec
                   ORDER BY s.created_at DESC, s.id DESC""",
                (user['id'],))
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [{
        'session_id': r['session_id'],
        'created_at': _unix(r.get('created_at')),
        'total_count': r['total_count'],
        'answered_count': int(r['answered_count']),
        'correct_count': int(r['correct_count']),
        'graded_count': int(r['graded_count']),
        'duration_sec': r['duration_sec'],
    } for r in rows]})


@bp.route('/api/questions/exam-sessions/<int:session_id>', methods=['GET'])
def questions_exam_session_get(session_id):
    """一场考试的逐题回看，按作答顺序。只看本人，他人/不存在 404。
    题目已被删时题干等为 null，作答行照样保留（LEFT JOIN）。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, created_at, total_count, duration_sec "
                "FROM exam_sessions WHERE id=%s AND user_id=%s",
                (session_id, user['id']))
            session = cur.fetchone()
            if not session:
                return _err('not_found', '这场考试不存在', 404)
            cur.execute(
                """SELECT a.id AS attempt_id, a.question_id AS question_id,
                          q.stem AS stem, q.qtype AS qtype,
                          q.options AS options, q.answer AS answer,
                          q.explanation AS explanation,
                          a.given_answer AS given_answer,
                          a.correct AS correct,
                          a.ai_score AS ai_score, a.ai_comment AS ai_comment,
                          a.ink_answer AS ink_answer,
                          a.created_at AS attempt_created_at
                   FROM question_attempts a
                   LEFT JOIN questions q ON q.id = a.question_id
                   WHERE a.exam_session_id = %s AND a.user_id = %s
                   ORDER BY a.id ASC""",
                (session_id, user['id']))
            rows = cur.fetchall()
    finally:
        conn.close()
    items = []
    for r in rows:
        ink = None
        if r.get('ink_answer'):
            try:
                ink = json.loads(r['ink_answer'])
            except Exception:
                ink = None
        items.append({
            'attempt_id': r['attempt_id'],
            'question_id': r['question_id'],
            'stem': r.get('stem'),
            'qtype': r.get('qtype'),
            'options': _loads(r.get('options')),
            'answer': _loads(r.get('answer')),
            'explanation': r.get('explanation'),
            'given_answer': _loads(r.get('given_answer')),
            'correct': None if r['correct'] is None else bool(r['correct']),
            'ai_score': r.get('ai_score'),
            'ai_comment': r.get('ai_comment'),
            'ink_answer': ink,
            'has_ink': ink is not None,
            'attempt_created_at': _unix(r.get('attempt_created_at')),
        })
    return _ok({
        'session_id': session['id'],
        'created_at': _unix(session.get('created_at')),
        'total_count': session['total_count'],
        'duration_sec': session['duration_sec'],
        'items': items,
    })


# ── 掌握度标红（2026-12-12）：阅读页把没掌握的原文句标出来 ──

@bp.route('/api/docs/<int:doc_id>/mastery-marks', methods=['GET'])
def docs_mastery_marks(doc_id):
    """这篇笔记里「答过但还没掌握」的原文句清单，供阅读页标红。

    只回本人题目（owner_id=本人）里 source_type='note'、
    source_id=doc_id、带 source_quote、且本人已作答（有
    question_mastery 行）但 mastery<1 的；没答过的题不标（还没
    检验过不等于没掌握），mastery 满 1 的自动消失。同一句原文
    被多道题引用时合并成一条，取最低 mastery（标得最重的那档，
    question_id/stem 跟着最低的那道走）。笔记可见性照出题口径
    （_fetch_note_for_generate：不存在 404、不可见 403）。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _note, nerr = _fetch_note_for_generate(cur, doc_id, user)
            if nerr:
                return nerr
            cur.execute("""SELECT q.id AS question_id, q.stem AS stem,
                                  q.source_quote AS quote,
                                  m.mastery AS mastery
                           FROM questions q
                           JOIN question_mastery m
                             ON m.question_id = q.id AND m.user_id = %s
                           WHERE q.owner_id = %s
                             AND q.source_type = 'note'
                             AND q.source_id = %s
                             AND q.source_quote IS NOT NULL
                             AND TRIM(q.source_quote) <> ''
                             AND m.mastery < 1
                           ORDER BY m.mastery ASC, q.id ASC""",
                        (user['id'], user['id'], doc_id))
            rows = cur.fetchall()
    finally:
        conn.close()
    by_quote = {}
    for r in rows:
        quote = (r['quote'] or '').strip()
        if not quote:
            continue
        item = {'question_id': r['question_id'], 'quote': quote,
                'mastery': float(r['mastery']), 'stem': r['stem']}
        prev = by_quote.get(quote)
        if prev is None or item['mastery'] < prev['mastery']:
            by_quote[quote] = item
    items = sorted(by_quote.values(),
                   key=lambda i: (i['mastery'], i['question_id']))
    return _ok({'items': items})


# ── AI 出题：从笔记或按主题生成题目草稿（不入库，确认后由客户端逐条 POST /api/questions）──

GENERATE_QTYPES = QTYPES
GENERATE_MAX_COUNT = 20
GENERATE_CONTENT_LIMIT = 12000

_GEN_SYSTEM = (
    '你是「知屿」题库的出题助手。根据用户给出的笔记内容出题，'
    '只输出一个 JSON 数组，不要输出任何其他文字，不要用 Markdown 代码块包裹。'
    '数组每项是一道题，字段：'
    '{"stem": "题干", "qtype": "single", '
    '"options": [{"key": "A", "text": "选项一"}, {"key": "B", "text": "选项二"}, '
    '{"key": "C", "text": "选项三"}, {"key": "D", "text": "选项四"}], '
    '"answer": "A", "explanation": "解析", "difficulty": 3, '
    '"source_quote": "支撑这道题的笔记原文句子", '
    '"knowledge_tag": "这道题考的知识点"}。'
    '规则：qtype 只能用用户指定的题型；single 的 answer 是单个选项 key；'
    'multiple 的 answer 是至少两个 key 的数组；blank 的 options 为 null、'
    'answer 是填空答案字符串；'
    'blank 必须真挖空：stem 里必须有明确空位（用 ____ 表示），把答案词从'
    '题干里挖掉，答案原文不得出现在 stem 中任何位置；不许把完整陈述句'
    '标成填空题（陈述句判断对错是 judge 判断题，用户选了 judge 才出 judge，没选不许拿 blank 冒充）；'
    'single/multiple 的选项文字不得重复；'
    '每道题必须带 explanation（说明为什么是这个答案）；'
    'explanation 是讲知识点的，直接讲为什么对、为什么错，'
    '不许提来源：禁止出现「笔记里列出」「原文中提到」「文中说」这类话；'
    '每道题必须带 source_quote：从笔记里原样抄一句能支撑这道题的原文，'
    '不要改写、不要编造；实在找不到对应原文句子时 source_quote 填 null；'
    '每道题必须带 knowledge_tag：这道题考的知识点，写成 2-12 字的短标签'
    '（如「细胞呼吸」「二次函数顶点」），不要写整句话；考同一知识点的题'
    'knowledge_tag 必须一字不差用同一个标签，方便按知识点统计掌握度；'
    '题目必须能从笔记内容中找到依据，不要编造笔记里没有的事实；'
    'judge 是判断题：options 为 null、answer 是 true 或 false；'
    '主观题（essay 简答/discussion 论述/calculation 计算/proof 证明/'
    'material 材料分析/translation 翻译/outline 作文提纲）：options 为 null，'
    'answer 是参考答案文本，必须带 grading_points 评分要点数组（3-6 条，'
    '每条一个可核对的得分点）；material 还必须带 material 材料正文，'
    'stem 只写问题本身；calculation 的 answer 写完整步骤和结果，'
    'proof 的 answer 写完整证明步骤，translation 的 stem 给待译原文'
    '并写明翻译方向、answer 是参考译文，outline 的 answer 是提纲要点、'
    '不是全文；essay/discussion 的 answer 按要点分条写；'
    'difficulty 是 1-5 的整数。'
)


GENERATE_TOPIC_MAX = 200

# 按主题/自由输入出题（2026-12-27 yao 真机反馈：AI 出题不能只能
# 根据笔记）。没有原文，source_quote 必须 null，不许编造引用；
# 解析直接讲知识点，knowledge_tag 照常带短标签。
_GEN_TOPIC_SYSTEM = (
    '你是「知屿」题库的出题助手。根据用户给出的主题或知识点出题，'
    '只输出一个 JSON 数组，不要输出任何其他文字，不要用 Markdown 代码块包裹。'
    '数组每项是一道题，字段：'
    '{"stem": "题干", "qtype": "single", '
    '"options": [{"key": "A", "text": "选项一"}, {"key": "B", "text": "选项二"}, '
    '{"key": "C", "text": "选项三"}, {"key": "D", "text": "选项四"}], '
    '"answer": "A", "explanation": "解析", "difficulty": 3, '
    '"source_quote": null, '
    '"knowledge_tag": "这道题考的知识点"}。'
    '规则：qtype 只能用用户指定的题型；single 的 answer 是单个选项 key；'
    'multiple 的 answer 是至少两个 key 的数组；blank 的 options 为 null、'
    'answer 是填空答案字符串；'
    'blank 必须真挖空：stem 里必须有明确空位（用 ____ 表示），把答案词从'
    '题干里挖掉，答案原文不得出现在 stem 中任何位置；不许把完整陈述句'
    '标成填空题（陈述句判断对错是 judge 判断题，用户选了 judge 才出 judge，没选不许拿 blank 冒充）；'
    'single/multiple 的选项文字不得重复；'
    '每道题必须带 explanation：直接讲这个知识点为什么是这个答案、'
    '其他选项为什么错，不许提来源，不许出现「笔记里」「原文中」这类话；'
    'source_quote 必须填 null：这次没有原文材料，不要编造任何引用；'
    '每道题必须带 knowledge_tag：这道题考的知识点，写成 2-12 字的短标签'
    '（如「细胞呼吸」「二次函数顶点」），不要写整句话；考同一知识点的题'
    'knowledge_tag 必须一字不差用同一个标签，方便按知识点统计掌握度；'
    '题目要紧扣用户给的主题，事实要准确，不要编造不存在的概念或数据；'
    'judge 是判断题：options 为 null、answer 是 true 或 false；'
    '主观题（essay 简答/discussion 论述/calculation 计算/proof 证明/'
    'material 材料分析/translation 翻译/outline 作文提纲）：options 为 null，'
    'answer 是参考答案文本，必须带 grading_points 评分要点数组（3-6 条，'
    '每条一个可核对的得分点）；material 还必须带 material 材料正文，'
    'stem 只写问题本身；calculation 的 answer 写完整步骤和结果，'
    'proof 的 answer 写完整证明步骤，translation 的 stem 给待译原文'
    '并写明翻译方向、answer 是参考译文，outline 的 answer 是提纲要点、'
    '不是全文；essay/discussion 的 answer 按要点分条写；'
    'difficulty 是 1-5 的整数。'
)


def _clean_topic(v):
    """校验按主题出题的 topic，返回 (topic, 人话错误)；合法时错误为 None。"""
    if not isinstance(v, str) or not v.strip():
        return None, '写一个主题或知识点，比如「二次函数」'
    topic = v.strip()
    if len(topic) > GENERATE_TOPIC_MAX:
        return None, ('主题太长了，写短一点（%d 字以内），'
                      '比如一个知识点或一句话要求' % GENERATE_TOPIC_MAX)
    return topic, None


# ── 多选笔记 / 主题描述 / 搜索范围（2026-12-29 yao 真机追问：
# 「只能选一篇是吗，选完之后怎么办？按主题我就不能进行一些描述
# 吗？不能给他搜索范围吗？」）同步接口与任务 pipeline 同口径，
# 校验/检索只写这一份。检索走关键词（标题/正文 LIKE 打分），
# 本系统没有向量检索，响应 retrieval='keyword' 如实标注；
# 范围内没找到相关笔记明确报错，绝不偷偷退回模型知识冒充有依据。

GENERATE_MAX_NOTES = 10               # 一次最多选几篇
GENERATE_TOTAL_CONTENT_LIMIT = 36000  # 多选笔记正文总字数上限
GENERATE_DESCRIPTION_MAX = 500        # 主题描述字数上限
GENERATE_SCOPES = ('unlimited', 'my_notes', 'folder', 'series')
GENERATE_RETRIEVE_MAX_NOTES = 5       # 范围检索最多取几篇作依据
GENERATE_RETRIEVE_NOTE_CHARS = 8000   # 检索命中篇进提示词的摘录上限


def _clean_description(v):
    """校验出题描述（考什么范围/侧重/避开什么），返回 (描述或 None, 人话错误)。"""
    if v is None:
        return None, None
    if not isinstance(v, str):
        return None, '出题描述写成文字，比如「只考场所和产物，避开细节」'
    desc = v.strip()
    if not desc:
        return None, None
    if len(desc) > GENERATE_DESCRIPTION_MAX:
        return None, ('出题描述太长了，写短一点（%d 字以内）'
                      % GENERATE_DESCRIPTION_MAX)
    return desc, None


def _parse_scope_options(body):
    """搜索范围入参校验，返回 (scope, folder_id, series_id, error_resp)。
    scope 缺省 unlimited；只传 folder_id/series_id 时自动推断 scope。"""
    scope = body.get('scope')
    folder_id = body.get('folder_id')
    series_id = body.get('series_id')
    for key, val in (('folder_id', folder_id), ('series_id', series_id)):
        if val is not None and (not isinstance(val, int)
                                or isinstance(val, bool)):
            return None, None, None, _err(
                'validation_error', '%s 必须是整数' % key, 400)
    if folder_id is not None and series_id is not None:
        return None, None, None, _err(
            'validation_error', '文件夹和合集只能选一个范围', 400)
    if scope is None:
        scope = ('folder' if folder_id is not None else
                 'series' if series_id is not None else 'unlimited')
    if scope not in GENERATE_SCOPES:
        return None, None, None, _err(
            'validation_error',
            '搜索范围只能选：不限范围、我的笔记、某个文件夹、某个合集', 400)
    if scope == 'folder' and folder_id is None:
        return None, None, None, _err(
            'validation_error', '选了按文件夹出题，先挑一个文件夹', 400)
    if scope == 'series' and series_id is None:
        return None, None, None, _err(
            'validation_error', '选了按合集出题，先挑一个合集', 400)
    if scope in ('unlimited', 'my_notes') and (
            folder_id is not None or series_id is not None):
        return None, None, None, _err(
            'validation_error',
            '范围对不上：选了文件夹/合集就把范围选成对应的那项', 400)
    return scope, folder_id, series_id, None


def _parse_note_ids(body):
    """多选笔记入参：note_ids 数组（新）与单 note_id（旧）可同传合并去重。
    返回 (ids 或 None, error_resp)；都没传时 ids=None。"""
    ids = []
    single = body.get('note_id')
    if single is not None:
        if not isinstance(single, int) or isinstance(single, bool):
            return None, _err('validation_error',
                              'note_id 必须是整数', 400)
        ids.append(single)
    multi = body.get('note_ids')
    if multi is not None:
        if not isinstance(multi, list) or not multi:
            return None, _err(
                'validation_error',
                '选至少一篇笔记，或者写一个主题出题', 400)
        for v in multi:
            if not isinstance(v, int) or isinstance(v, bool):
                return None, _err('validation_error',
                                  'note_ids 里每项都必须是笔记 id（整数）', 400)
            if v not in ids:
                ids.append(v)
    if not ids:
        return None, None
    if len(ids) > GENERATE_MAX_NOTES:
        return None, _err(
            'validation_error',
            '一次最多选 %d 篇笔记出题，少选几篇再试' % GENERATE_MAX_NOTES, 400)
    return ids, None


def _fetch_notes_for_generate(cur, note_ids, user, enforce_total=True):
    """取多篇可出题笔记，返回 (notes, error_resp)。只许本人或公开
    笔记（别人私密 403）；空正文、总字数超限都人话报错，不截断装没事。"""
    notes = []
    for nid in note_ids:
        row, err = _fetch_note_for_generate(cur, nid, user)
        if err:
            return None, err
        if not (row.get('content') or '').strip():
            return None, _err(
                'validation_error',
                '《%s》内容为空，没法拿它出题，换一篇或先写点内容'
                % (row.get('title') or '未命名'), 400)
        notes.append(row)
    total = sum(len((n.get('content') or '').strip()) for n in notes)
    if enforce_total and total > GENERATE_TOTAL_CONTENT_LIMIT:
        return None, _err(
            'validation_error',
            '选的笔记加起来 %d 字，超过一次出题的上限 %d 字，'
            '少选几篇或选短一点的再试' % (total, GENERATE_TOTAL_CONTENT_LIMIT),
            400)
    return notes, None


def _like_escape(t):
    return t.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def _retrieve_notes_for_topic(cur, user, topic, scope, folder_id=None,
                              series_id=None):
    """按主题在指定范围内关键词检索相关笔记作依据。
    返回 (notes, error_resp)；notes 每行含 id/title/content（长篇按
    关键词位置摘录）。没命中明确报错，不退回模型知识。"""
    uid = user['id']
    range_sql, range_params = '', []
    if scope == 'folder':
        folder_ids = descendant_folder_ids(cur, uid, folder_id)
        if not folder_ids:
            return None, _err('folder_not_found',
                              '这个文件夹不存在，或者不是你的', 404)
        col = 'r.folder_id' if use_resources() else 'd.folder_id'
        range_sql = ' AND %s IN (%s)' % (
            col, ','.join(['%s'] * len(folder_ids)))
        range_params = list(folder_ids)
    elif scope == 'series':
        try:
            cur.execute("SELECT id, user_id, hidden FROM note_series "
                        "WHERE id=%s", (series_id,))
        except Exception:
            cur.execute("SELECT id, user_id, 0 AS hidden FROM note_series "
                        "WHERE id=%s", (series_id,))
        series = cur.fetchone()
        if not series or (series.get('hidden')
                          and series.get('user_id') != uid):
            return None, _err('series_not_found', '这个合集不存在', 404)
        range_sql = (' AND d.id IN (SELECT doc_id FROM note_series_items '
                     'WHERE series_id=%s)')
        range_params = [series_id]

    terms = []
    for t in topic.split():
        if t and t not in terms:
            terms.append(t)
    terms = terms[:5] or [topic]
    pats = ['%' + _like_escape(t) + '%' for t in terms]
    title_col = 'r.title' if use_resources() else 'd.title'
    kw_sql = ' AND (' + ' OR '.join(
        '(%s LIKE %%s OR d.content LIKE %%s)' % title_col
        for _ in pats) + ')'
    kw_params = []
    for p in pats:
        kw_params += [p, p]
    if scope == 'series':
        # 合集章节：本人或公开才进依据（别人私密章节不漏）
        owner_col = 'r.user_id' if use_resources() else 'd.user_id'
        vis_col = 'r.visibility' if use_resources() else 'd.visibility'
        vis_sql = " AND (%s=%%s OR %s='public')" % (owner_col, vis_col)
        vis_params = [uid]
    else:
        owner_col = 'r.user_id' if use_resources() else 'd.user_id'
        vis_sql = ' AND %s=%%s' % owner_col
        vis_params = [uid]
    if use_resources():
        sql = ("SELECT d.id AS id, r.title AS title, d.content AS content, "
               "r.updated_at AS updated_at "
               "FROM resources r JOIN docs d ON d.id=r.id "
               "WHERE r.deleted_at IS NULL AND d.trashed_at IS NULL"
               + vis_sql + range_sql + kw_sql
               + " ORDER BY r.updated_at DESC LIMIT 50")
    else:
        sql = ("SELECT d.id AS id, d.title AS title, d.content AS content, "
               "d.updated_at AS updated_at FROM docs d "
               "WHERE d.trashed_at IS NULL"
               + vis_sql + range_sql + kw_sql
               + " ORDER BY d.updated_at DESC LIMIT 50")
    cur.execute(sql, vis_params + range_params + kw_params)
    rows = [r for r in cur.fetchall()
            if (r.get('content') or '').strip()]

    def _score(r):
        title = (r.get('title') or '').lower()
        content = (r.get('content') or '').lower()
        return sum((10 if t.lower() in title else 0)
                   + (1 if t.lower() in content else 0) for t in terms)
    rows.sort(key=_score, reverse=True)
    if not rows:
        where = {'my_notes': '你的笔记里', 'folder': '这个文件夹里',
                 'series': '这个合集里'}.get(scope, '这个范围里')
        return None, _err(
            'no_notes_in_scope',
            '%s没找到和「%s」相关的笔记。换个主题、扩大搜索范围，'
            '或选「不限范围」按模型知识出题' % (where, topic), 400)
    notes, total = [], 0
    for r in rows[:GENERATE_RETRIEVE_MAX_NOTES]:
        content = (r.get('content') or '').strip()
        if len(content) > GENERATE_RETRIEVE_NOTE_CHARS:
            low = content.lower()
            pos = min([p for p in (low.find(t.lower()) for t in terms)
                       if p >= 0] or [0])
            start = max(0, pos - 2000)
            content = content[start:start + GENERATE_RETRIEVE_NOTE_CHARS]
        if notes and total + len(content) > GENERATE_TOTAL_CONTENT_LIMIT:
            break
        total += len(content)
        notes.append({'id': r['id'], 'title': r.get('title') or '',
                      'content': content})
    return notes, None


def _parse_generate_options(body, default_count=5):
    """出题公共入参 count/qtypes/difficulty 校验（同步接口与任务
    中心 pipeline 共用一份，别复制两套）。返回
    (count, qtypes, difficulty, error_resp)，合法时 error_resp 为 None。"""
    count = body.get('count', default_count)
    if not isinstance(count, int) or isinstance(count, bool):
        return None, None, None, _err('validation_error', 'count 必须是整数', 400)
    count = min(GENERATE_MAX_COUNT, max(1, count))
    qtypes = body.get('qtypes') or ['single', 'blank']
    if (not isinstance(qtypes, list) or not qtypes
            or any(t not in GENERATE_QTYPES for t in qtypes)):
        return None, None, None, _err(
            'validation_error',
            'qtypes 只能是 %s 的非空数组' % '/'.join(GENERATE_QTYPES), 400)
    qtypes = list(dict.fromkeys(qtypes))
    difficulty = body.get('difficulty')
    if difficulty is not None and (
            not isinstance(difficulty, int)
            or isinstance(difficulty, bool)
            or not 1 <= difficulty <= 5):
        return None, None, None, _err(
            'validation_error', '难度选 1 到 5 的整数，1 最简单、5 最难', 400)
    return count, qtypes, difficulty, None



def _note_source_text(cur, row, user):
    """出题依据文本：正文 + 导入提取/OCR 文字（extracted_md）+
    自己的手写识别（ink_ocr/paper_ocr）。手写笔记正文只有墨迹锚点，
    不接识别文字就永远出不了题（2026-12-29 转手写导入）。"""
    parts = []
    content = (row.get('content') or '').strip()
    # 纯锚点正文（手写/导入标记）不是依据，别喂给模型
    if content and not all(
            ln.strip().startswith(':::') for ln in content.splitlines()
            if ln.strip()):
        parts.append(content)
    extracted = (row.get('extracted_md') or '').strip()
    if extracted and extracted not in content:
        parts.append(extracted)
    if user and row.get('user_id') == user.get('id'):
        for sql in (
                "SELECT GROUP_CONCAT(text SEPARATOR '\n') AS t FROM "
                "ink_ocr WHERE resource_id=%s AND owner_user_id=%s",
                "SELECT GROUP_CONCAT(text SEPARATOR '\n') AS t FROM "
                "paper_ocr WHERE doc_id=%s"):
            try:
                params = (row['id'], user['id']) if 'ink_ocr' in sql \
                    else (row['id'],)
                cur.execute(sql, params)
                t = ((cur.fetchone() or {}).get('t') or '').strip()
                if t and t not in extracted:
                    parts.append(t)
            except Exception:
                pass
    return '\n\n'.join(parts)


def _fetch_note_for_generate(cur, note_id, user):
    """取一篇可用于出题的笔记行，返回 (row, error_resp)。
    不存在 404、存在但不可见 403（与 ai_task_routes 同口径）。"""
    if use_resources():
        cur.execute("""SELECT d.id AS id, r.user_id AS user_id,
                              r.visibility AS visibility, r.title AS title,
                              d.content AS content,
                              d.extracted_md AS extracted_md
                       FROM resources r JOIN docs d ON d.id = r.id
                       WHERE d.id=%s AND r.deleted_at IS NULL""", (note_id,))
    else:
        cur.execute("SELECT id, user_id, visibility, title, content, "
                    "extracted_md FROM docs WHERE id=%s", (note_id,))
    row = cur.fetchone()
    if not row:
        return None, _err('not_found', '笔记不存在', 404)
    if not can_view_doc(user, row):
        return None, _err('forbidden', '无权访问该笔记', 403)
    row = dict(row)
    row['content'] = _note_source_text(cur, row, user)
    return row, None


def _parse_generated_items(text):
    """从模型输出里抠出 JSON 数组并解析；解析不出返回 []。"""
    s = (text or '').strip()
    start, end = s.find('['), s.rfind(']')
    if start >= 0 and end > start:
        s = s[start:end + 1]
    try:
        data = json.loads(s)
    except (TypeError, ValueError):
        data = _ai_routes.parse_tool_args(s)
    return data if isinstance(data, list) else []


def _clean_generated_item(raw):
    """模型出的一道题清洗成可入库草稿 fields，不合格返回 None。

    同步生成接口、任务 pipeline、AI 对话出题共用一份口径：
    - judge 答案归一为布尔（模型写「对」/true 都认，认不出丢弃）；
    - 非选择题 options 一律 null（模型硬塞选项不带进题库）；
    - 主观题必须带非空参考答案 + 非空 grading_points 评分要点
      （进题库后走 AI 按要点批改，没要点就没法批，丢弃不凑数），
      material 还必须带材料（_check_objective 守）；
    - 过 _validate_payload + _check_objective + 质量校验，
      explanation 必须有且剥完来源话术还有内容。
    """
    if not isinstance(raw, dict):
        return None
    raw = dict(raw)
    qtype = raw.get('qtype')
    if qtype not in QTYPES:
        return None
    if qtype not in ('single', 'multiple'):
        raw['options'] = None
    if qtype == 'judge':
        answer = _judge_bool(raw.get('answer'))
        if answer is None:
            return None
        raw['answer'] = answer
    fields, verr = _validate_payload(raw, partial=False)
    if verr or _check_objective(fields):
        return None
    if qtype in SUBJECTIVE_QTYPES:
        answer = fields.get('answer')
        points = fields.get('grading_points')
        if not (isinstance(answer, str) and answer.strip()):
            return None
        if not (isinstance(points, list) and points):
            return None
    if not _question_quality_ok(fields['qtype'], fields['stem'],
                                 fields.get('options'),
                                 fields.get('answer')):
        return None
    explanation = _clean_explanation(fields.get('explanation'))
    if explanation is None:
        return None
    fields['explanation'] = explanation
    return fields


def _draft_question(fields, user_id, note_id, now, source_type='note'):
    """生成草稿的 Question 形状（id=0，不入库），字段与 _question_data 对齐。
    按主题出题没有来源：note_id=None、source_type=None。"""
    return {
        'id': 0,
        'owner_id': user_id,
        'stem': fields['stem'],
        'stem_image': None,
        'qtype': fields['qtype'],
        'options': fields.get('options'),
        'answer': fields.get('answer'),
        'explanation': fields.get('explanation'),
        # 原文依据：模型给了就带上（00 §8.4 每道题必须附上）；没给
        # 也留 key、值为 null，题照常进预览，前端按无依据展示。
        'source_quote': fields.get('source_quote'),
        # 知识点：模型给了就带上（入库随题落库）；没给为 null，
        # 掌握度地图里归「未分类」，不编造标签。
        'knowledge_tag': fields.get('knowledge_tag'),
        'difficulty': fields.get('difficulty', 3),
        'source_type': source_type,
        'source_id': note_id,
        # 依据标注（2026-12-29 多选/范围检索）：这道题出自哪篇笔记；
        # 按主题不限范围出题时为 null，source_basis='model_knowledge'
        # 明说没有原文依据，不冒充。
        'source_note_id': note_id,
        'source_note_title': None,
        'source_basis': 'note' if note_id is not None else 'model_knowledge',
        'source_anchor': None,
        'original_image': None,
        'material': fields.get('material'),
        'grading_points': fields.get('grading_points'),
        'score': fields.get('score'),
        'source_kind': fields.get('source_kind'),
        'created_at': now,
        'updated_at': now,
    }


def _generate_drafts_from_source(call_fn, user_id, count, qtypes,
                              difficulty=None, note=None, note_id=None,
                              topic=None, notes=None, description=None,
                              basis=None):
    """调模型出题并过滤成草稿（同步接口与任务中心 pipeline 共用）。

    来源三形态：
    - notes=[{id,title,content}, ...] 多篇笔记（多选或范围检索命中），
      每道题必须标注 source_note_id 出自哪篇；模型漏标时用
      source_quote 原文反查唯一归属，反查不出（多篇时）丢弃该题，
      不瞎标依据。topic 可同时给（范围检索：主题 + 检索到的笔记）。
    - note/note_id 单篇（旧口径，含 pipeline 草稿来源 basis='draft'，
      草稿没有正式笔记 id，source_id/source_note_id 留空不冒充）。
    - topic 单独给 = 不限范围按模型知识，source_quote 一律剥 null。
    description 是用户出题描述（范围/侧重/避开什么），进提示词。
    call_fn 由调用方传入（同步传 ai_routes 的、pipeline 传它自己
    模块里的 _call_deepseek_text），两边都走同一凭据/额度口径。
    返回 (items, ai_err)：AI 调用失败 items=[]、ai_err 是人话；
    调用成功但有效题为 0 时 ai_err 为空，由调用方按各自口径报错。
    每道草稿过 _validate_payload + _check_objective + 质量校验 +
    必须带解析，不合格丢弃；题数不足如实返回，不编造补数。"""
    if notes is None and note is not None:
        row = dict(note)
        row.setdefault('id', note_id)
        if note_id is not None:
            row['id'] = note_id
        notes = [row]
    notes = notes or []
    topic_only = topic is not None and not notes
    difficulty_line = ''
    if difficulty is not None:
        difficulty_line = ('目标难度 %d（1 最简单、5 最难），'
                           '每道题的 difficulty 填 %d。\n'
                           % (difficulty, difficulty))
    description_line = ''
    if description:
        description_line = ('出题描述（用户要求）：%s\n'
                            '请按这个范围和侧重出题，避开其中说不要考的'
                            '内容。\n' % description)
    if topic_only:
        system = _GEN_TOPIC_SYSTEM
        user_msg = ('主题/知识点：%s\n'
                    '请出 %d 道题，题型只能从 %s 里选。\n%s%s'
                    % (topic, count, json.dumps(qtypes), difficulty_line,
                       description_line))
    else:
        system = _GEN_SYSTEM + (
            '每道题还必须带 source_note_id：这道题依据的笔记 id，'
            '只能从用户给出的笔记 id 里选一个；source_quote 必须原样'
            '抄自那篇笔记，不要把别篇的句子安到这篇头上。')
        head = ''
        if topic is not None:
            head = ('主题/知识点：%s\n'
                    '请只根据下面检索到的笔记内容出题，笔记里没有的'
                    '不要编。\n' % topic)
        blocks = []
        for n in notes:
            content = (n.get('content') or '').strip()
            if len(notes) == 1 and basis != 'notes':
                # 单篇旧口径：超长截断沿用原行为（多选/检索已在
                # 入口按总字数上限校验，不走这里截断）
                content = content[:GENERATE_CONTENT_LIMIT]
            blocks.append('【笔记 id=%s 标题：%s】\n%s'
                          % (n.get('id'), n.get('title') or '', content))
        user_msg = ('%s请出 %d 道题，题型只能从 %s 里选。\n%s%s'
                    '笔记材料（共 %d 篇）：\n%s'
                    % (head, count, json.dumps(qtypes), difficulty_line,
                       description_line, len(notes), '\n\n'.join(blocks)))
    text, ai_err = call_fn(system, user_msg, temperature=0.5,
                           user_id=user_id)
    if ai_err or not text:
        return [], ai_err or 'AI 未返回内容'
    now = int(time.time())
    by_id = {n.get('id'): n for n in notes if n.get('id') is not None}
    items = []
    for raw in _parse_generated_items(text):
        if not isinstance(raw, dict) or raw.get('qtype') not in qtypes:
            continue
        fields = _clean_generated_item(raw)
        if fields is None:
            continue  # 不合格草稿丢弃（口径见 _clean_generated_item）
        if difficulty is not None:
            fields['difficulty'] = difficulty
        if topic_only:
            # 没有原文：模型硬凑的引用一律剥掉，不冒充有依据
            fields['source_quote'] = None
            if not fields.get('knowledge_tag'):
                tag = ' '.join(topic.split())
                if len(tag) <= 12:
                    fields['knowledge_tag'] = tag
            items.append(_draft_question(fields, user_id, None, now,
                                         source_type=None))
        elif basis == 'draft':
            draft = _draft_question(fields, user_id, None, now,
                                    source_type=None)
            draft['source_basis'] = 'draft'
            draft['source_note_title'] = notes[0].get('title') or None
            items.append(draft)
        else:
            sid = raw.get('source_note_id')
            if not isinstance(sid, int) or isinstance(sid, bool) \
                    or sid not in by_id:
                sid = None
                quote = (fields.get('source_quote') or '').strip()
                if len(quote) >= 6:
                    hits = [n['id'] for n in notes
                            if quote in (n.get('content') or '')]
                    if len(hits) == 1:
                        sid = hits[0]
                if sid is None and len(notes) == 1:
                    sid = notes[0].get('id')
            if sid is None:
                continue  # 多篇时标不出依据的题丢弃，不瞎标
            draft = _draft_question(fields, user_id, sid, now)
            draft['source_note_title'] = by_id[sid].get('title') or None
            items.append(draft)
        if len(items) >= count:
            break
    return items, ''


@bp.route('/api/questions/generate', methods=['POST'])
def questions_generate():
    """AI 出题，返回题目草稿（不入库）。来源三选一：

    - {note_ids:[...]} 多选笔记一起出题（单 note_id 旧口径兼容，
      两者可同传合并）；最多 10 篇、正文总字数上限 36000，超限
      人话报错不截断；只许本人或公开笔记。每道题 source_note_id/
      source_note_title 标注出自哪篇，source_id 同值（入库回链）。
    - {topic, description?, scope?, folder_id?, series_id?} 按主题
      出题。description=出题描述（考什么范围/侧重/避开什么，
      ≤500 字，进提示词）。scope 搜索范围：unlimited（默认，
      模型知识，草稿依据全 null）/ my_notes（在本人笔记里按主题
      关键词检索作依据）/ folder（+folder_id，含子夹）/ series
      （+series_id 合集章节）；后三者没找到相关笔记回
      400 no_notes_in_scope 明说，不偷偷用模型知识冒充。
    公共入参 count/qtypes/difficulty/description。
    响应 data: {items, basis: 'notes'|'model_knowledge',
    scope, retrieval: 'keyword'|null, sources: [{note_id, title}],
    limits: {...}}，basis/scope 让前端能区分依据来源。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _err('validation_error',
                    '选几篇笔记，或者写一个主题，再出题', 400)
    note_ids, err = _parse_note_ids(body)
    if err:
        return err
    has_notes = note_ids is not None
    has_topic = body.get('topic') is not None
    if has_notes and has_topic:
        return _err('validation_error',
                    '笔记和主题只能选一个：要么按选的笔记出题，'
                    '要么按主题出题（主题可再选搜索范围）', 400)
    if not has_notes and not has_topic:
        return _err('validation_error',
                    '选几篇笔记，或者写一个主题，比如「二次函数」', 400)
    description, desc_err = _clean_description(body.get('description'))
    if desc_err:
        return _err('validation_error', desc_err, 400)
    scope, folder_id, series_id, err = _parse_scope_options(body)
    if err:
        return err
    if has_notes and scope != 'unlimited':
        return _err('validation_error',
                    '已经选了笔记就不用再选搜索范围，直接按选的笔记出题',
                    400)
    topic = None
    if has_topic:
        topic, topic_err = _clean_topic(body.get('topic'))
        if topic_err:
            return _err('validation_error', topic_err, 400)
    count, qtypes, difficulty, err = _parse_generate_options(body)
    if err:
        return err
    notes, basis, retrieval = [], 'model_knowledge', None
    resp_scope = scope
    if has_notes:
        # 单 note_id 旧口径不按总字数拦（沿用截断）；note_ids 多选
        # 或显式数组才按上限明说
        enforce_total = body.get('note_ids') is not None or len(note_ids) > 1
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                notes, err = _fetch_notes_for_generate(
                    cur, note_ids, user, enforce_total=enforce_total)
                if err:
                    return err
        finally:
            conn.close()
        basis, resp_scope = 'notes', 'selected_notes'
    elif scope != 'unlimited':
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                notes, err = _retrieve_notes_for_topic(
                    cur, user, topic, scope, folder_id, series_id)
                if err:
                    return err
        finally:
            conn.close()
        basis, retrieval = 'notes', 'keyword'
    items, ai_err = _generate_drafts_from_source(
        _ai_routes._call_deepseek_text, user['id'], count, qtypes,
        difficulty=difficulty, topic=topic, notes=notes,
        description=description,
        basis='notes' if basis == 'notes' else None)
    if ai_err:
        return _err('ai_error', ai_err, 502)
    if not items:
        return _err('ai_error', 'AI 未生成有效题目，请重试', 502)
    # 来源种类标注（2026-12-29）：按主题出题标 topic；从笔记出题
    # 客户端可声明 source_kind=ai_note（AI 生成的笔记），草稿与
    # 入库后依据都带标注，不冒充人工笔记。
    declared = body.get('source_kind')
    for it in items:
        if topic is not None:
            it['source_kind'] = 'topic'
        elif declared in SOURCE_KINDS:
            it['source_kind'] = declared
        elif not it.get('source_kind'):
            it['source_kind'] = 'user_note'
        it['basis'] = {'source_type': it.get('source_type'),
                       'source_kind': it.get('source_kind'),
                       'source_quote': it.get('source_quote'),
                       'label': _SOURCE_KIND_LABELS.get(it.get('source_kind'))}
    return _ok({
        'items': items,
        'basis': basis,
        'scope': resp_scope,
        'retrieval': retrieval,
        'sources': [{'note_id': n.get('id'), 'title': n.get('title') or ''}
                    for n in notes],
        'limits': {'max_notes': GENERATE_MAX_NOTES,
                   'total_content_chars': GENERATE_TOTAL_CONTENT_LIMIT,
                   'description_max_chars': GENERATE_DESCRIPTION_MAX},
    })


# ── 导入题库文件（2026-12-29 追加）：上传 Word/PDF/Excel/文本题库
# → 抽取链取字 → 规则/AI 结构化 → 草稿逐题确认，确认后走现有
# POST /api/questions 逐条入库。识别不准标低置信，不整包失败。
# 官方真题库只预留 origin='official' 标记与入口，不内置内容。

QUESTION_IMPORT_EXT = {'docx', 'pdf', 'xlsx', 'txt', 'md', 'markdown',
                       'csv', 'html', 'htm'}


@bp.route('/api/questions/import-file', methods=['POST'])
def questions_import_file():
    """multipart 上传题库文件（字段名 file），返回结构化草稿。

    支持 docx/pdf/xlsx/txt/md/csv/html（≤20MB，走现有抽取链，
    扫描件 PDF 自动 OCR）。识别顺序：表格列（题干/选项A-D/答案/
    解析）→ 编号题文本规则 → AI 结构化兜底（AI 认的题全标低置信）。
    响应 data: {items, total, low_confidence, warnings, method:
    'table'|'rules'|'ai'|'none', origin: 'user_upload', filename,
    official_bank: {available: false, reserved: true}}。
    每道 item 与出题草稿同形状，另带 confidence: 'high'|'low'、
    confidence_score、needs_review、issues（人话问题清单）、
    raw_text（原文留底）、origin。低置信题可能缺答案/选项，
    前端逐题确认补齐后再 POST /api/questions 入库。
    文件里没识别出题也回 200 + items=[] + warnings 明说，
    不整包失败；文件类型不支持/读不出来回 400 人话。"""
    user, err = _auth_user()
    if err:
        return err
    upload = request.files.get('file')
    if upload is None or not (upload.filename or '').strip():
        return _err('validation_error', '先选一个题库文件再导入', 400)
    filename = upload.filename.strip()
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext in ('doc', 'xls'):
        return _err('validation_error',
                    '老格式 .%s 读不了，把文件另存为 .%sx 再导入'
                    % (ext, ext), 400)
    if ext not in QUESTION_IMPORT_EXT:
        return _err('validation_error',
                    '题库文件请用 Word（docx）、PDF、Excel（xlsx）'
                    '或文本（txt/md/csv）', 400)
    raw = upload.read()
    if not raw:
        return _err('validation_error', '这个文件是空的，换一个试试', 400)
    if ext == 'csv':
        if len(raw) > 20 * 1024 * 1024:
            return _err('validation_error', '文件不能超过 20MB', 400)
        text = None
        for encoding in ('utf-8-sig', 'gb18030'):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            return _err('validation_error',
                        '这个 CSV 文件的文字编码读不出来，另存为 UTF-8 再试',
                        400)
        items, warnings, method = parse_question_text(
            text, call_fn=_ai_routes._call_deepseek_text,
            user_id=user['id'], is_csv=True)
    else:
        from routes.import_routes import extract_file_bytes
        text, extract_err = extract_file_bytes(raw, filename)
        if extract_err:
            return _err('validation_error', extract_err, 400)
        items, warnings, method = parse_question_text(
            text, call_fn=_ai_routes._call_deepseek_text,
            user_id=user['id'])
    now = int(time.time())
    for item in items:
        item['owner_id'] = user['id']
        item['created_at'] = now
        item['updated_at'] = now
    return _ok({
        'items': items,
        'total': len(items),
        'low_confidence': sum(1 for i in items
                              if i['confidence'] == 'low'),
        'warnings': warnings,
        'method': method,
        'origin': 'user_upload',
        'filename': filename,
        'official_bank': {'available': False, 'reserved': True},
    })


@bp.route('/api/questions/official-bank', methods=['GET'])
def questions_official_bank():
    """官方真题库预留入口：数据结构/标记先留好（题目 origin=
    'official'），内容还没上架，available=false、items 空，
    前端据此置灰或隐藏入口，不许拿用户导入的题冒充官方题。"""
    user, err = _auth_user()
    if err:
        return err
    return _ok({'available': False, 'reserved': True, 'items': [],
                'message': '官方真题库还没开放，先导入自己的题库文件用'})


# ── 旧题 AI 补知识点：只补本人没标 knowledge_tag 的题 ──────────────
# 掌握度地图知识点维度上线前入库的旧题 knowledge_tag 为空，只能归
# 「未分类」。本接口由用户明确点才跑（不后台自动跑）：一次最多补
# TAG_BACKFILL_LIMIT 道，只写空标签——已标的（含手动改的）永不覆盖，
# UPDATE 带空标签条件防并发手动改被冲掉；AI 判不准 / 给不出 2-12 字
# 有效标签的如实留空，不编造；剩多少没标如实回报，用户可再点下一批。

TAG_BACKFILL_LIMIT = 20

_TAG_BACKFILL_SYSTEM = (
    '你是「知屿」题库的知识点标注助手。用户给你一批没有知识点的旧题，'
    '请逐题判断它考的知识点。只输出一个 JSON 数组，不要输出任何其他'
    '文字，不要用 Markdown 代码块包裹。数组每项：'
    '{"id": 题目id, "knowledge_tag": "知识点"}。'
    '规则：knowledge_tag 写成 2-12 字的短标签（如「细胞呼吸」'
    '「二次函数顶点」），不要写整句话；考同一知识点的题必须一字不差'
    '用同一个标签；用户已有的知识点标签如果对得上，优先原样复用；'
    '实在判断不出考什么的题，knowledge_tag 填 null，不要硬编。'
)


def _clean_backfill_tag(v):
    """AI 回的标签清洗：须是 2-12 字短标签，否则 None（不采信不编造）。"""
    if not isinstance(v, str):
        return None
    v = ' '.join(v.split())
    if not 2 <= len(v) <= 12:
        return None
    return v


@bp.route('/api/questions/tag-backfill', methods=['POST'])
def questions_tag_backfill():
    """AI 给本人没标知识点的旧题批量补标签（单批上限 20）。

    返回 {scanned, tagged, skipped, remaining_untagged, limit, items}：
    scanned=本批送 AI 的道数，tagged=真落库道数，skipped=本批没判准
    留空道数，remaining_untagged=补完后还剩多少道没标。
    没旧题要补时不调用 AI。AI 失败 502 且一道不动。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, stem, options, explanation, source_quote
                   FROM questions
                   WHERE owner_id=%s
                     AND (knowledge_tag IS NULL OR TRIM(knowledge_tag)='')
                   ORDER BY id ASC LIMIT %s""",
                (user['id'], TAG_BACKFILL_LIMIT))
            batch = cur.fetchall()
            if not batch:
                return _ok({'scanned': 0, 'tagged': 0, 'skipped': 0,
                            'remaining_untagged': 0,
                            'limit': TAG_BACKFILL_LIMIT, 'items': []})
            # 已有标签清单供模型复用同名标签，免得同一知识点标出两个名
            cur.execute(
                """SELECT DISTINCT knowledge_tag FROM questions
                   WHERE owner_id=%s AND knowledge_tag IS NOT NULL
                     AND TRIM(knowledge_tag)<>''
                   ORDER BY knowledge_tag LIMIT 50""",
                (user['id'],))
            existing = [r['knowledge_tag'] for r in cur.fetchall()]
    finally:
        conn.close()
    lines = []
    if existing:
        lines.append('我已有的知识点标签：' + '、'.join(existing))
    lines.append('请给下面 %d 道题逐题标知识点：' % len(batch))
    for q in batch:
        opts = _loads(q.get('options'))
        opt_text = ''
        if isinstance(opts, list):
            opt_text = '；'.join(
                '%s. %s' % (o.get('key'), o.get('text'))
                for o in opts if isinstance(o, dict))
        lines.append(json.dumps({
            'id': q['id'],
            'stem': (q.get('stem') or '')[:500],
            'options': opt_text[:300] or None,
            'explanation': (q.get('explanation') or '')[:300] or None,
            'source_quote': (q.get('source_quote') or '')[:300] or None,
        }, ensure_ascii=False))
    text, ai_err = _ai_routes._call_deepseek_text(
        _TAG_BACKFILL_SYSTEM, '\n'.join(lines),
        temperature=0.2, user_id=user['id'])
    if ai_err or not text:
        return _err('ai_error',
                    ai_err or 'AI 没返回内容，这批旧题一个标签都没补上',
                    502)
    batch_ids = {q['id'] for q in batch}
    wanted = {}
    for raw in _parse_generated_items(text):
        if not isinstance(raw, dict):
            continue
        qid = raw.get('id')
        if not isinstance(qid, int) or isinstance(qid, bool):
            continue
        if qid not in batch_ids or qid in wanted:
            continue  # 只认本批自己的题，批外/重复 id 不采信
        tag = _clean_backfill_tag(raw.get('knowledge_tag'))
        if tag is not None:
            wanted[qid] = tag
    items = []
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for qid, tag in wanted.items():
                # 只写空标签：并发里被手动标过的行 rowcount=0，不覆盖
                cur.execute(
                    """UPDATE questions SET knowledge_tag=%s
                       WHERE id=%s AND owner_id=%s
                         AND (knowledge_tag IS NULL
                              OR TRIM(knowledge_tag)='')""",
                    (tag, qid, user['id']))
                if cur.rowcount:
                    items.append({'id': qid, 'knowledge_tag': tag})
            conn.commit()
            cur.execute(
                """SELECT COUNT(*) AS c FROM questions
                   WHERE owner_id=%s
                     AND (knowledge_tag IS NULL OR TRIM(knowledge_tag)='')""",
                (user['id'],))
            remaining = cur.fetchone()['c']
    finally:
        conn.close()
    return _ok({'scanned': len(batch), 'tagged': len(items),
                'skipped': len(batch) - len(items),
                'remaining_untagged': remaining,
                'limit': TAG_BACKFILL_LIMIT, 'items': items})


# ── 知识点标签整组改名/合并：只动本人同名标签的题 ─────────────────
# AI 出题/补标可能把同一知识点标出两个近义名（如「细胞呼吸」与
# 「细胞呼吸作用」），掌握度地图散成两组。此前只能逐题改标签，
# 没有整组操作。本接口把本人旧标签的题整组改成新名；新名与已有
# 标签同名即自然合并成一组（merged 明说）；别人同名标签不动；
# 新名须 2-12 字（与出题/补标的标签口径一致），自己没有旧标签
# 404（与题目只对作者可见的惯例一致，不漏别人有没有）。

@bp.route('/api/questions/tag-rename', methods=['POST'])
def questions_tag_rename():
    """本人知识点标签整组改名（改成已有同名即合并）。

    入参 {old_tag, new_tag}；返回 {old_tag, new_tag,
    updated_count, merged}：updated_count=真改了几题，
    merged=新名原本已有同组、这次并成了一组。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return _err('validation_error', '请写明原来的知识点和新名字', 400)
    old_raw = body.get('old_tag')
    new_raw = body.get('new_tag')
    if not isinstance(old_raw, str) or not old_raw.strip():
        return _err('validation_error', '原来的知识点不能为空', 400)
    # 旧名按地图上的原样匹配（只去首尾空白，组内原样）
    old_tag = old_raw.strip()
    if not isinstance(new_raw, str):
        return _err('validation_error',
                    '新名字要写 2-12 个字，像「细胞呼吸」这样短一点', 400)
    new_tag = ' '.join(new_raw.split())
    if not 2 <= len(new_tag) <= 12:
        return _err('validation_error',
                    '新名字要写 2-12 个字，像「细胞呼吸」这样短一点', 400)
    if new_tag == old_tag:
        return _err('validation_error',
                    '新名字和原来一样，不用改', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT COUNT(*) AS c FROM questions
                   WHERE owner_id=%s AND knowledge_tag=%s""",
                (user['id'], old_tag))
            if not cur.fetchone()['c']:
                return _err('not_found',
                            '你没有叫「%s」的知识点，改不了' % old_tag, 404)
            cur.execute(
                """SELECT COUNT(*) AS c FROM questions
                   WHERE owner_id=%s AND knowledge_tag=%s""",
                (user['id'], new_tag))
            merged = cur.fetchone()['c'] > 0
            cur.execute(
                """UPDATE questions SET knowledge_tag=%s
                   WHERE owner_id=%s AND knowledge_tag=%s""",
                (new_tag, user['id'], old_tag))
            updated = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return _ok({'old_tag': old_tag, 'new_tag': new_tag,
                'updated_count': updated, 'merged': merged})
