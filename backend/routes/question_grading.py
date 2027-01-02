# -*- coding: utf-8 -*-
"""主观题 AI 按要点批改（2026-12-29 build89 题型扩展）。

简答/论述/计算/证明/材料分析/翻译/作文提纲共用一份批改：
给题干（+材料）+参考答案+评分要点+学生作答，模型按要点逐项
判命中/缺失并给分。分数以本题满分为准（没设满分按 100）。
AI 批改只是参考：响应一律带 disclaimer，AI 不可用时如实返回
失败、绝不编分（调用方 correct 保持 null）。
"""
import json
import math

from routes import ai_routes as _ai_routes

AI_GRADING_DISCLAIMER = 'AI 批改仅供参考，不代替老师判分'

# 题型中文名（批改提示与 App 枚举共用一份，见 question_routes.QTYPE_META）
QTYPE_LABELS = {
    'single': '单项选择题', 'multiple': '多项选择题', 'blank': '填空题',
    'judge': '判断题', 'essay': '简答题', 'discussion': '论述题',
    'calculation': '计算题', 'proof': '证明题', 'material': '材料分析题',
    'translation': '翻译题', 'outline': '作文提纲题',
}
SUBJECTIVE_QTYPES = ('essay', 'discussion', 'calculation', 'proof',
                     'material', 'translation', 'outline')
OBJECTIVE_QTYPES = ('single', 'multiple', 'blank', 'judge')

_GRADE_SYSTEM = (
    '你是「知屿」题库的主观题批改助手。按评分要点逐项核对学生作答：'
    '答到要点给分，没答到不给，答错扣该要点分；计算/证明题看步骤，'
    '步骤对、结果错给步骤分；翻译题看准确与通顺；作文提纲看结构与'
    '论点是否齐全，不要求写成全文。'
    '只输出一个 JSON 对象，不要输出其他文字，不要用 Markdown 代码块包裹。'
    '格式：{"score": 得分数字, "comment": "点评（先说答对了什么，'
    '再说缺什么、错在哪，给一句改进建议）", '
    '"points_hit": ["答到的要点原文"], "points_missed": ["没答到的要点原文"]}。'
    'score 不得超过满分、不得为负；没有评分要点时按参考答案的完整程度给分；'
    '学生作答与题目无关或空白给 0 分并在点评里明说。'
)


def _loads(v):
    if v is None or isinstance(v, (list, dict)):
        return v
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return v


def grade_subjective(question, given_text, user_id=None, call_fn=None):
    """批改一道主观题。question 是题目行 dict（stem/qtype/material/
    answer/grading_points/score）；返回 (result, err)：
    result={earned_score, full_score, percent, comment,
            points_hit, points_missed, disclaimer}；
    AI 不可用/返回不可解析时 result=None、err 是人话。"""
    call_fn = call_fn or _ai_routes._call_deepseek_text
    full = question.get('score')
    try:
        full = float(full) if full is not None else 100.0
    except (TypeError, ValueError):
        full = 100.0
    if not math.isfinite(full) or full <= 0:
        full = 100.0
    points = _loads(question.get('grading_points'))
    points = [p for p in points if isinstance(p, str) and p.strip()] \
        if isinstance(points, list) else []
    reference = _loads(question.get('answer'))
    reference = reference if isinstance(reference, str) else ''
    parts = ['题型：%s' % QTYPE_LABELS.get(question.get('qtype'), '主观题'),
             '满分：%s 分' % (int(full) if full == int(full) else full)]
    if question.get('material'):
        parts.append('材料：\n%s' % str(question['material'])[:4000])
    parts.append('题干：\n%s' % (question.get('stem') or '')[:2000])
    if reference.strip():
        parts.append('参考答案：\n%s' % reference[:4000])
    if points:
        parts.append('评分要点（逐项核对）：\n' + '\n'.join(
            '%d. %s' % (i + 1, p) for i, p in enumerate(points)))
    parts.append('学生作答：\n%s' % (given_text or '')[:6000])
    text, err = call_fn(_GRADE_SYSTEM, '\n\n'.join(parts),
                        temperature=0.2, user_id=user_id)
    if err or not text:
        return None, err or 'AI 未返回批改结果'
    s = text.strip()
    start, end = s.find('{'), s.rfind('}')
    if start >= 0 and end > start:
        s = s[start:end + 1]
    try:
        data = json.loads(s)
    except (TypeError, ValueError):
        data = _ai_routes.parse_tool_args(s)
    if not isinstance(data, dict) or not isinstance(
            data.get('score'), (int, float)) or isinstance(data.get('score'), bool) \
            or not math.isfinite(float(data['score'])):
        # NaN/Infinity 不是分数：此前 min/max 钳制会把 NaN 钳成满分
        return None, 'AI 批改结果看不懂，请重试'
    earned = max(0.0, min(full, float(data['score'])))
    if earned == int(earned):
        earned = int(earned)
    comment = data.get('comment')
    comment = comment.strip()[:1000] if isinstance(comment, str) else ''
    def _str_list(v):
        return [x for x in v if isinstance(x, str)][:20] if isinstance(v, list) else []
    return {
        'earned_score': earned,
        'full_score': int(full) if full == int(full) else full,
        'percent': int(round(earned / full * 100)),
        'comment': comment,
        'points_hit': _str_list(data.get('points_hit')),
        'points_missed': _str_list(data.get('points_missed')),
        'disclaimer': AI_GRADING_DISCLAIMER,
    }, ''


# ── 评分标准（rubric）：构建 / 解析 / 逐点打分 ───────────────────
# 没确认过的标准不许黑箱打分（2026-12-29）：打分入口先查已确认
# 标准，没有就生成草稿待用户确认（可改每点分值），确认后才逐点
# 给分：每点得分 + 依据答卷哪句话 + 缺什么。

_RUBRIC_SYSTEM = (
    '你是「知屿」题库的评分标准构建助手。根据题目与参考答案，拆出'
    '可逐项核对的评分要点并分配分值，要点分值之和必须等于满分。'
    '只输出一个 JSON 对象，不要输出其他文字，不要用 Markdown 代码块'
    '包裹。格式：{"points": [{"text": "评分要点", "score": 分值, '
    '"criteria": "答到什么程度给满/给一半/不给"}]}。'
    '要点 2-8 条，每条是一个能对着答卷核对的得分点；计算/证明题'
    '按步骤拆（列式/关键步/结果）；翻译按准确/通顺/关键译法拆；'
    '作文提纲按论点/结构/素材拆。不要编造参考答案里没有的要求。'
)

_RUBRIC_GRADE_SYSTEM = (
    '你是「知屿」题库的主观题批改助手。严格按给定的评分标准逐点'
    '打分：每点只能在 0 到该点分值之间给分，答到给分、部分答到'
    '按 criteria 给部分分、没答到给 0。只输出一个 JSON 对象，'
    '不要输出其他文字，不要用 Markdown 代码块包裹。格式：'
    '{"points": [{"text": "评分要点原文", "earned_score": 该点得分, '
    '"evidence": "依据的答卷原句（照抄学生作答里的话；没答到填空字符串）", '
    '"missing": "缺什么/错在哪（满分时填空字符串）"}], '
    '"comment": "总评：先说答对了什么，再说主要缺失，给一句改进建议"}。'
    'points 必须与评分标准逐条对应、顺序一致、条数一致；'
    'evidence 必须是学生作答里的原话，不许改写或编造；'
    '作答与题目无关或空白，每点 0 分并在 missing 里明说。'
)


def _norm_points(raw_points, full):
    """校验/归一评分要点：[{text, score, criteria}]，分值和校准到满分。
    不合法回 None。"""
    if not isinstance(raw_points, list) or not raw_points or len(raw_points) > 30:
        return None
    points = []
    for p in raw_points:
        if not isinstance(p, dict):
            return None
        text = p.get('text')
        score = p.get('score')
        if not isinstance(text, str) or not text.strip():
            return None
        if (not isinstance(score, (int, float)) or isinstance(score, bool)
                or not math.isfinite(float(score)) or score <= 0):
            return None
        criteria = p.get('criteria')
        points.append({'text': text.strip()[:200], 'score': float(score),
                       'criteria': criteria.strip()[:300]
                       if isinstance(criteria, str) and criteria.strip()
                       else None})
    total = sum(p['score'] for p in points)
    if full and abs(total - full) > 0.01:
        # 按比例缩放并把舍入差补到最大一点，保证逐点和=满分
        for p in points:
            p['score'] = round(p['score'] * full / total, 1)
        diff = round(full - sum(p['score'] for p in points), 1)
        biggest = max(points, key=lambda p: p['score'])
        biggest['score'] = round(biggest['score'] + diff, 1)
        if any(p['score'] <= 0 for p in points):
            return None
    for p in points:
        if p['score'] == int(p['score']):
            p['score'] = int(p['score'])
    return points


def _question_full_score(question):
    full = question.get('score')
    try:
        full = float(full) if full is not None else 100.0
    except (TypeError, ValueError):
        full = 100.0
    return full if math.isfinite(full) and full > 0 else 100.0


def generate_rubric_points(question, user_id=None, call_fn=None):
    """AI 按题目+参考答案构建评分标准要点，返回 (points, err)。"""
    call_fn = call_fn or _ai_routes._call_deepseek_text
    full = _question_full_score(question)
    reference = _loads(question.get('answer'))
    reference = reference if isinstance(reference, str) else ''
    seed = _loads(question.get('grading_points'))
    parts = ['题型：%s' % QTYPE_LABELS.get(question.get('qtype'), '主观题'),
             '满分：%s 分' % (int(full) if full == int(full) else full)]
    if question.get('material'):
        parts.append('材料：\n%s' % str(question['material'])[:4000])
    parts.append('题干：\n%s' % (question.get('stem') or '')[:2000])
    if reference.strip():
        parts.append('参考答案：\n%s' % reference[:4000])
    if isinstance(seed, list) and seed:
        parts.append('已有评分要点（在此基础上分配分值）：\n'
                     + '\n'.join('- %s' % x for x in seed if isinstance(x, str)))
    text, err = call_fn(_RUBRIC_SYSTEM, '\n\n'.join(parts),
                        temperature=0.2, user_id=user_id)
    if err or not text:
        return None, err or 'AI 未返回评分标准'
    s = text.strip()
    start, end = s.find('{'), s.rfind('}')
    data = None
    if start >= 0 and end > start:
        try:
            data = json.loads(s[start:end + 1])
        except (TypeError, ValueError):
            data = _ai_routes.parse_tool_args(s[start:end + 1])
    points = _norm_points((data or {}).get('points'), full) \
        if isinstance(data, dict) else None
    if points is None:
        return None, 'AI 生成的评分标准看不懂，请重试或手动编辑'
    return points, ''


import re as _re

_RUBRIC_LINE_RE = _re.compile(
    r'^(?:\d+\s*[.、．)]|[-*•])?\s*(?:要点[一二三四五六七八九十\d]*\s*[:：])?\s*'
    r'(.+?)\s*[（(]?\s*(\d+(?:\.\d+)?)\s*分\s*[）)]?\s*$')


def parse_rubric_text(text, full):
    """上传/粘贴的评分标准文本 → 要点（规则解析带分值行；
    解析不出回 None，调用方走 AI 结构识别）。"""
    points = []
    for line in (text or '').splitlines():
        line = line.strip().lstrip('#').strip()
        if not line or line in ('评分标准', '评分标准：', '评分标准:'):
            continue
        m = _RUBRIC_LINE_RE.match(line)
        if not m:
            continue
        body = m.group(1).strip(' ：:，,')
        if len(body) < 2:
            continue
        points.append({'text': body[:200], 'score': float(m.group(2)),
                       'criteria': None})
    if not points:
        return None
    return _norm_points(points, full)


def ai_parse_rubric_text(text, question, user_id=None, call_fn=None):
    """规则解析不出的标准文本，AI 识别成要点（不改分值口径：
    文本里有分值照用，没有按满分拆）。"""
    call_fn = call_fn or _ai_routes._call_deepseek_text
    full = _question_full_score(question)
    system = ('你是「知屿」的评分标准识别助手。把用户给的评分标准文本'
              '识别成逐条要点。只输出一个 JSON 对象：{"points": '
              '[{"text": "要点", "score": 分值, "criteria": "给分说明或null"}]}，'
              '不要输出其他文字。文本里写了分值的照用；没写分值的按满分'
              '%s 分合理拆分，要点分值之和等于满分。不要编造文本里没有的要点。'
              % (int(full) if full == int(full) else full))
    out, err = call_fn(system, (text or '')[:12000], temperature=0.1,
                       user_id=user_id)
    if err or not out:
        return None, err or 'AI 未返回内容'
    s = out.strip()
    start, end = s.find('{'), s.rfind('}')
    data = None
    if start >= 0 and end > start:
        try:
            data = json.loads(s[start:end + 1])
        except (TypeError, ValueError):
            data = _ai_routes.parse_tool_args(s[start:end + 1])
    points = _norm_points((data or {}).get('points'), full) \
        if isinstance(data, dict) else None
    if points is None:
        return None, '没能从这份标准里识别出评分要点，请检查内容或手动编辑'
    return points, ''


def grade_with_rubric(question, given_text, rubric_points,
                      user_id=None, call_fn=None):
    """按已确认评分标准逐点打分。返回 (result, err)，result 含
    points:[{text, full_score, earned_score, evidence, missing}]、
    earned_score/full_score/percent/comment/disclaimer。"""
    call_fn = call_fn or _ai_routes._call_deepseek_text
    points = _norm_points(rubric_points, None)
    if points is None:
        return None, '评分标准不完整，请先确认评分标准'
    full = sum(p['score'] for p in points)
    reference = _loads(question.get('answer'))
    reference = reference if isinstance(reference, str) else ''
    parts = ['题型：%s' % QTYPE_LABELS.get(question.get('qtype'), '主观题'),
             '满分：%s 分' % (int(full) if full == int(full) else full)]
    if question.get('material'):
        parts.append('材料：\n%s' % str(question['material'])[:4000])
    parts.append('题干：\n%s' % (question.get('stem') or '')[:2000])
    if reference.strip():
        parts.append('参考答案：\n%s' % reference[:4000])
    rubric_lines = []
    for i, p in enumerate(points):
        line = '%d. %s（%s 分）' % (i + 1, p['text'], p['score'])
        if p.get('criteria'):
            line += '给分说明：%s' % p['criteria']
        rubric_lines.append(line)
    parts.append('评分标准（逐点打分）：\n' + '\n'.join(rubric_lines))
    parts.append('学生作答：\n%s' % (given_text or '')[:6000])
    text, err = call_fn(_RUBRIC_GRADE_SYSTEM, '\n\n'.join(parts),
                        temperature=0.2, user_id=user_id)
    if err or not text:
        return None, err or 'AI 未返回批改结果'
    s = text.strip()
    start, end = s.find('{'), s.rfind('}')
    data = None
    if start >= 0 and end > start:
        try:
            data = json.loads(s[start:end + 1])
        except (TypeError, ValueError):
            data = _ai_routes.parse_tool_args(s[start:end + 1])
    raw = (data or {}).get('points') if isinstance(data, dict) else None
    if not isinstance(raw, list) or len(raw) != len(points):
        return None, 'AI 逐点批改结果对不上评分标准，请重试'
    graded_points = []
    earned = 0.0
    for p, g in zip(points, raw):
        if not isinstance(g, dict) or not isinstance(
                g.get('earned_score'), (int, float)) \
                or isinstance(g.get('earned_score'), bool) \
                or not math.isfinite(float(g['earned_score'])):
            return None, 'AI 逐点批改结果看不懂，请重试'
        got = max(0.0, min(float(p['score']), float(g['earned_score'])))
        if got == int(got):
            got = int(got)
        earned += got
        evidence = g['evidence'].strip()[:500] \
            if isinstance(g.get('evidence'), str) else ''
        # evidence 声称是答卷原句就必须真在答卷里（去空白比对）；
        # 编的原句剥掉不展示，不冒充依据
        if evidence and ''.join(evidence.split()) not in \
                ''.join((given_text or '').split()):
            evidence = ''
        graded_points.append({
            'text': p['text'],
            'full_score': p['score'],
            'earned_score': got,
            'evidence': evidence,
            'missing': g['missing'].strip()[:500]
            if isinstance(g.get('missing'), str) else '',
        })
    if earned == int(earned):
        earned = int(earned)
    comment = data.get('comment')
    comment = comment.strip()[:1000] if isinstance(comment, str) else ''
    return {
        'earned_score': earned,
        'full_score': int(full) if full == int(full) else full,
        'percent': int(round(earned / full * 100)) if full else 0,
        # 总评不能空：前端把空评语的判题结果判为读不出来
        'comment': comment or '已按评分标准逐点打分，逐点得分见明细。',
        'points': graded_points,
        'points_hit': [p['text'] for p in graded_points
                       if p['earned_score'] >= p['full_score']],
        'points_missed': [p['text'] for p in graded_points
                          if p['earned_score'] < p['full_score']],
        'disclaimer': AI_GRADING_DISCLAIMER,
    }, ''
