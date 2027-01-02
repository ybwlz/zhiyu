# -*- coding: utf-8 -*-
"""试卷文件导入 + 整卷作答 + 题目纠错（2026-12-29 build89）。

试卷导入：PDF/PPT/Word 走导入管线同一条抽取链（扫描件 PDF 自动
OCR，见 import_routes.extract_file_bytes，不另造 OCR），抽出的
文本先规则识别整张试卷结构（大题/题号/题干/选项/材料/答案区
分离），识别不出或客户端要求时 AI 结构识别兜底。识别结果先进
草稿（exam_paper_items.draft，不进题库、不被抽题推送），逐题
可改可确认；确认后才建 questions 行（source_type='exam'），
整卷作答/判分/错题本/掌握度全部复用题库口径。

纠错接口挂在题目下：问 AI（追问/质疑解析/换种讲法/指出错误给
修正建议）、确认修正存回标注已修正、解析重新生成、「题目有
问题」标记后抽题不再推送（过滤在 question_routes.draw）。
"""
import json
import re
import time

import pymysql
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify

from db import get_conn
from utils import client_request_id
from routes import ai_routes as _ai_routes
from routes.import_routes import extract_file_bytes
from routes.question_grading import (
    AI_GRADING_DISCLAIMER, SUBJECTIVE_QTYPES, grade_subjective)
from routes.question_routes import (
    MASTERY_STEP, QTYPES, _auth_user, _check_objective, _check_quality,
    _err, _fetch_own,
    _grade, _judge_bool, _loads, _next_due, _ok, _question_data, _unix,
    _validate_ink_answer, _validate_payload)

bp = Blueprint('exam_papers', __name__)

PAPER_EXTS = ('pdf', 'docx', 'pptx', 'txt', 'md', 'markdown')

# ── 试卷结构识别（规则优先，AI 兜底）────────────────────────────

_SECTION_RE = re.compile(
    r'^[一二三四五六七八九十]+[、.．]\s*(.+)$')
_ITEM_RE = re.compile(r'^(\d{1,3})\s*[.、．)]\s*(.*)$')
_OPTION_LINE_RE = re.compile(r'^\(?([A-H])\s*[.、．)]\s*(.+)$')
_OPTION_INLINE_RE = re.compile(r'(?<![A-Za-z])([A-H])\s*[.、．]\s*')
_ANSWER_ZONE_RE = re.compile(
    r'^(参考答案及解析|参考答案与解析|答案与解析|参考答案|答案解析|答案)[:：]?\s*$')
_MATERIAL_RE = re.compile(r'^材料[一二三四五六七八九十\d]*\s*[:：]\s*(.*)$')
_DURATION_RE = re.compile(r'(?:考试时间|时长|限时)\s*[:：]?\s*(\d+)\s*分钟')
_TOTAL_RE = re.compile(r'满分\s*[:：]?\s*(\d+(?:\.\d+)?)\s*分')
_PER_ITEM_SCORE_RE = re.compile(r'每(?:小)?题\s*(\d+(?:\.\d+)?)\s*分')
_SECTION_SCORE_RE = re.compile(r'[（(]\s*(?:共)?\s*(\d+(?:\.\d+)?)\s*分\s*[）)]')
_ITEM_SCORE_RE = re.compile(r'[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)]\s*$')
_KEY_RE = re.compile(r'(\d{1,3})\s*[.、．]\s*([A-H]{1,6}|对|错|√|×)(?![A-Za-z])')

_SECTION_QTYPE = [
    ('多项选择', 'multiple'), ('多选', 'multiple'),
    ('单项选择', 'single'), ('单选', 'single'), ('选择', 'single'),
    ('判断', 'judge'), ('填空', 'blank'), ('简答', 'essay'),
    ('论述', 'discussion'), ('计算', 'calculation'), ('证明', 'proof'),
    ('材料分析', 'material'), ('材料', 'material'), ('翻译', 'translation'),
    ('作文提纲', 'outline'), ('提纲', 'outline'), ('作文', 'outline'),
    ('解答', 'essay'),
]


def _clean_line(line):
    line = (line or '').strip()
    line = re.sub(r'^#{1,6}\s*', '', line)
    line = re.sub(r'^\*\*(.+)\*\*$', r'\1', line)
    return line.replace('　', ' ').strip()


def _section_qtype(title):
    for kw, qt in _SECTION_QTYPE:
        if kw in title:
            return qt
    return None


def _split_inline_options(text):
    """一行内 A. x B. y C. z D. w → (题干前缀, options)；拆不出回 None。"""
    marks = list(_OPTION_INLINE_RE.finditer(text))
    keys = [m.group(1) for m in marks]
    if (len(marks) < 2 or keys != [chr(ord('A') + i)
                                   for i in range(len(keys))]) \
            and re.match(r'^A\s*[.、．]', text):
        # OCR 把选项挤成 A.XB.2XC.X2D.2：行首是 A. 就放宽拆
        marks = list(re.finditer(r'([A-H])\s*[.、．]\s*', text))
        keys = [m.group(1) for m in marks]
    if len(marks) < 2 or keys != [chr(ord('A') + i) for i in range(len(keys))]:
        return None
    options = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        options.append({'key': m.group(1),
                        'text': text[m.end():end].strip(' ；;'),
                        'image': None})
    if any(not o['text'] for o in options):
        return None
    return text[:marks[0].start()].strip(), options


def _parse_answer_zone(lines):
    """答案区 → {题号: {answer, explanation}}。
    认两种形态：紧凑答案表「1. C 2. B 3. 对」与逐题块
    「4. 参考答案文本 / 解析：…」。"""
    answers = {}
    current = None
    for line in lines:
        if not line:
            continue
        keys = _KEY_RE.findall(line)
        # 整行基本是答案表（键值对占大半）才按表解析，免得把
        # 参考答案正文里的「1. xxx」误当答案键
        if len(keys) >= 2 or (len(keys) == 1 and len(line) <= 12):
            for no, val in keys:
                answers.setdefault(int(no), {})['answer'] = val
            current = None
            continue
        m = _ITEM_RE.match(line)
        if m:
            current = int(m.group(1))
            rest = m.group(2).strip()
            entry = answers.setdefault(current, {})
            expl = re.match(r'^(?:解析|详解)[:：]\s*(.*)$', rest)
            ans = re.match(r'^(?:答案|参考答案)[:：]\s*(.*)$', rest)
            if expl:
                entry['explanation'] = expl.group(1)
            elif ans:
                entry['answer'] = ans.group(1)
            elif rest:
                # 单字母/对错是客观答案键，其余是主观参考答案
                entry['answer'] = rest
            continue
        expl = re.match(r'^(?:解析|详解)[:：]\s*(.*)$', line)
        if expl and current is not None:
            entry = answers.setdefault(current, {})
            entry['explanation'] = ((entry.get('explanation') or '')
                                    + expl.group(1)).strip()
            continue
        if current is not None:
            entry = answers.setdefault(current, {})
            if entry.get('explanation'):
                entry['explanation'] += line
            elif isinstance(entry.get('answer'), str):
                entry['answer'] += line
    return answers


def parse_paper_text(text):
    """规则识别整张试卷。返回 {title, duration_min, total_score,
    items:[{section_title, section_order, item_no, draft, confidence,
    warnings}]}；识别不出题 items 为空（调用方走 AI 兜底/明说）。"""
    raw_lines = [_clean_line(l) for l in (text or '').splitlines()]
    lines = [l for l in raw_lines]
    # 答案区分界
    zone_at = None
    for i, line in enumerate(lines):
        if _ANSWER_ZONE_RE.match(line):
            zone_at = i
            break
    q_lines = lines if zone_at is None else lines[:zone_at]
    a_lines = [] if zone_at is None else lines[zone_at + 1:]
    answers = _parse_answer_zone(a_lines)

    title = None
    duration_min = None
    total_score = None
    items = []
    section_title = None
    section_order = -1
    section_qtype = None
    section_per_score = None
    section_score = None
    material_buf = []
    current = None

    def flush_material():
        nonlocal material_buf
        text_m = '\n'.join(material_buf).strip()
        material_buf = []
        return text_m or None

    pending_material = None
    for line in q_lines:
        if not line:
            continue
        if duration_min is None:
            m = _DURATION_RE.search(line)
            if m:
                duration_min = int(m.group(1))
        if total_score is None:
            m = _TOTAL_RE.search(line)
            if m:
                total_score = float(m.group(1))
        sec = _SECTION_RE.match(line)
        if sec and (_section_qtype(sec.group(1)) or '题' in sec.group(1)):
            section_title = sec.group(1).strip()
            section_order += 1
            section_qtype = _section_qtype(section_title)
            m = _PER_ITEM_SCORE_RE.search(section_title)
            section_per_score = float(m.group(1)) if m else None
            m = _SECTION_SCORE_RE.search(section_title)
            section_score = float(m.group(1)) if m else None
            current = None
            pending_material = flush_material() or pending_material
            continue
        mat = _MATERIAL_RE.match(line)
        if mat:
            material_buf.append(mat.group(1))
            current = None
            continue
        if material_buf and not _ITEM_RE.match(line):
            material_buf.append(line)
            continue
        item_m = _ITEM_RE.match(line)
        if item_m and (section_title is not None or items or current is None):
            # 题号须大致递增，免得把正文里的编号列表当题
            no = int(item_m.group(1))
            if items and no <= items[-1]['item_no'] and section_order == items[-1]['section_order']:
                current = None
            else:
                if material_buf:
                    pending_material = flush_material()
                stem = item_m.group(2).strip()
                score = section_per_score
                sm = _ITEM_SCORE_RE.search(stem)
                if sm:
                    score = float(sm.group(1))
                    stem = stem[:sm.start()].strip()
                current = {
                    'section_title': section_title,
                    'section_order': max(section_order, 0),
                    'item_no': no,
                    'draft': {'stem': stem, 'qtype': section_qtype,
                              'options': None, 'answer': None,
                              'explanation': None, 'material': pending_material,
                              'grading_points': None, 'score': score},
                    '_section_score': section_score,
                }
                items.append(current)
                inline = _split_inline_options(stem)
                if inline:
                    current['draft']['stem'] = inline[0]
                    current['draft']['options'] = inline[1]
                continue
        if current is None:
            if title is None and not _DURATION_RE.search(line) \
                    and not _TOTAL_RE.search(line):
                title = line[:120]
            continue
        # 题内续行：选项行 / 答案解析行 / 题干续行
        opt = _OPTION_LINE_RE.match(line)
        inline = _split_inline_options(line)
        ans = re.match(r'^(?:答案|参考答案)[:：]\s*(.*)$', line)
        expl = re.match(r'^(?:解析|详解)[:：]\s*(.*)$', line)
        if inline and current['draft']['options'] is None:
            current['draft']['options'] = inline[1]
            if inline[0]:
                current['draft']['stem'] += inline[0]
        elif opt and (current['draft']['qtype'] in ('single', 'multiple', None)):
            opts = current['draft']['options'] or []
            opts.append({'key': opt.group(1), 'text': opt.group(2).strip(),
                         'image': None})
            current['draft']['options'] = opts
        elif ans:
            current['draft']['answer'] = ans.group(1).strip()
        elif expl:
            current['draft']['explanation'] = expl.group(1).strip()
        elif current['draft']['options']:
            current['draft']['options'][-1]['text'] += line
        else:
            current['draft']['stem'] = (
                current['draft']['stem'] + line).strip()

    # 大题总分摊到单题（大题只有总分、没写每题分时）
    by_section = {}
    for it in items:
        by_section.setdefault(it['section_order'], []).append(it)
    for group in by_section.values():
        sec_score = group[0].pop('_section_score', None)
        for it in group:
            it.pop('_section_score', None)
        if sec_score and len(group) == 1 and group[0]['draft']['score'] is None:
            group[0]['draft']['score'] = sec_score

    for it in items:
        draft = it['draft']
        warnings = []
        # 题型兜底推断
        if not draft['qtype']:
            if draft['options']:
                draft['qtype'] = 'single'
                warnings.append('题型是按选项猜的，请确认')
            elif draft['material']:
                draft['qtype'] = 'material'
                warnings.append('题型是按材料猜的，请确认')
            else:
                draft['qtype'] = 'essay'
                warnings.append('没认出题型，先按简答题放，请确认')
        if draft['qtype'] == 'material' and not draft['material']:
            warnings.append('材料分析题没认到材料，请补')
        # 答案区合并
        entry = answers.get(it['item_no']) or {}
        if draft['answer'] is None and entry.get('answer') is not None:
            draft['answer'] = entry['answer']
        if not draft['explanation'] and entry.get('explanation'):
            draft['explanation'] = entry['explanation']
        # 答案形态归一
        ans = draft['answer']
        if isinstance(ans, str):
            ans = ans.strip()
            if draft['qtype'] == 'single' and re.fullmatch(r'[A-H]', ans):
                draft['answer'] = ans
            elif draft['qtype'] == 'multiple' and re.fullmatch(r'[A-H]{2,}', ans):
                draft['answer'] = list(ans)
            elif draft['qtype'] == 'judge':
                b = _judge_bool(ans)
                draft['answer'] = b if b is not None else ans
            else:
                draft['answer'] = ans or None
        if draft['qtype'] in ('single', 'multiple'):
            if not draft['options'] or len(draft['options']) < 2:
                warnings.append('选项没认全，请补')
            if not draft['answer']:
                warnings.append('没认到答案，请补')
        elif draft['qtype'] in ('judge', 'blank') and draft['answer'] is None:
            warnings.append('没认到答案，请补')
        elif draft['qtype'] in SUBJECTIVE_QTYPES and not draft['answer']:
            warnings.append('没有参考答案，AI 批改只能按题干判')
        if not draft['stem']:
            warnings.append('题干是空的，请补')
        it['warnings'] = warnings
        it['confidence'] = round(max(0.3, 1.0 - 0.25 * len(warnings)), 2)
    if total_score is None:
        scores = [it['draft']['score'] for it in items
                  if it['draft']['score'] is not None]
        total_score = sum(scores) if scores and len(scores) == len(items) else None
    return {'title': title, 'duration_min': duration_min,
            'total_score': total_score, 'items': items}


_AI_PARSE_SYSTEM = (
    '你是「知屿」的试卷结构识别助手。用户给你一份试卷的文本（可能来自'
    '扫描 OCR，有错字），请识别成整张试卷结构。只输出一个 JSON 对象，'
    '不要输出其他文字，不要用 Markdown 代码块包裹。格式：'
    '{"title": "试卷名", "duration_min": 90, "total_score": 100, '
    '"items": [{"section_title": "一、单项选择题", "item_no": 1, '
    '"stem": "题干", "qtype": "single", '
    '"options": [{"key": "A", "text": "选项"}], "answer": "A", '
    '"explanation": "解析或null", "material": "材料或null", '
    '"grading_points": ["评分要点"]或null, "score": 2}]}。'
    'qtype 只能是 single/multiple/blank/judge/essay/discussion/'
    'calculation/proof/material/translation/outline。'
    '答案区（参考答案/解析）要分离出来填进对应题目的 answer/'
    'explanation，不要混进题干；材料分析题的材料填 material、'
    'stem 只写问题；认不准的字段填 null，不要编造题目和答案。'
)


def _ai_parse_paper(text, user_id):
    """AI 结构识别兜底，返回与 parse_paper_text 同形的 dict 或 None。"""
    out, err = _ai_routes._call_deepseek_text(
        _AI_PARSE_SYSTEM, (text or '')[:30000], temperature=0.1,
        user_id=user_id)
    if err or not out:
        return None
    s = out.strip()
    start, end = s.find('{'), s.rfind('}')
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(s[start:end + 1])
    except (TypeError, ValueError):
        data = _ai_routes.parse_tool_args(s[start:end + 1])
    if not isinstance(data, dict) or not isinstance(data.get('items'), list):
        return None
    items = []
    section_order = -1
    last_section = None
    for raw in data['items']:
        if not isinstance(raw, dict) or not str(raw.get('stem') or '').strip():
            continue
        if raw.get('section_title') != last_section:
            section_order += 1
            last_section = raw.get('section_title')
        qtype = raw.get('qtype') if raw.get('qtype') in QTYPES else 'essay'
        draft = {'stem': str(raw['stem']).strip(), 'qtype': qtype,
                 'options': raw.get('options'), 'answer': raw.get('answer'),
                 'explanation': raw.get('explanation'),
                 'material': raw.get('material'),
                 'grading_points': raw.get('grading_points'),
                 'score': raw.get('score')
                 if isinstance(raw.get('score'), (int, float))
                 and not isinstance(raw.get('score'), bool) else None}
        warnings = ['AI 识别的，请逐题确认']
        if qtype in ('single', 'multiple') and not draft['options']:
            warnings.append('选项没认全，请补')
        if draft['answer'] is None:
            warnings.append('没认到答案，请补')
        sec_title = raw.get('section_title')
        item_no = raw.get('item_no')
        items.append({'section_title': sec_title[:255]
                      if isinstance(sec_title, str) else None,
                      'section_order': max(section_order, 0),
                      'item_no': item_no if isinstance(item_no, int)
                      and not isinstance(item_no, bool)
                      and 0 < item_no <= 9999 else len(items) + 1,
                      'draft': draft, 'warnings': warnings,
                      'confidence': 0.6})
    if not items:
        return None
    title = data.get('title')
    duration = data.get('duration_min')
    total = data.get('total_score')
    return {'title': title[:255] if isinstance(title, str) else None,
            'duration_min': duration if isinstance(duration, int)
            and not isinstance(duration, bool) and 1 <= duration <= 1440
            else None,
            'total_score': total if isinstance(total, (int, float))
            and not isinstance(total, bool) and 0 < total <= 100000
            else None,
            'items': items}


# ── 试卷存取 ────────────────────────────────────────────────────

def _paper_data(row, items=None):
    data = {'id': row['id'], 'owner_id': row['owner_id'],
            'title': row['title'],
            'source_filename': row.get('source_filename'),
            'status': row['status'],
            'duration_min': row.get('duration_min'),
            'total_score': row.get('total_score'),
            'created_at': _unix(row.get('created_at')),
            'updated_at': _unix(row.get('updated_at'))}
    if items is not None:
        data['items'] = items
        data['item_count'] = len(items)
        data['confirmed_count'] = sum(1 for i in items if i['confirmed'])
    return data


def _item_data(row, question=None, hide_answer=False):
    draft = _loads(row.get('draft')) or {}
    data = {'id': row['id'], 'paper_id': row['paper_id'],
            'section_title': row.get('section_title'),
            'section_order': row.get('section_order'),
            'item_order': row.get('item_order'),
            'item_no': row.get('item_no'),
            'draft': draft,
            'confidence': row.get('confidence'),
            'warnings': _loads(row.get('warnings')) or [],
            'confirmed': bool(row.get('confirmed')),
            'question_id': row.get('question_id')}
    if question is not None:
        q = _question_data(question)
        if hide_answer:
            # 作答模式不下发答案/解析/评分要点，交卷后才看
            q['answer'] = None
            q['explanation'] = None
            q['grading_points'] = None
            data['draft'] = {k: v for k, v in draft.items()
                             if k not in ('answer', 'explanation',
                                          'grading_points')}
        data['question'] = q
    return data


def _fetch_paper(cur, paper_id, user_id, lock=False):
    # lock=True 锁试卷行串行化确认/改题/删题：并发连点确认不重复
    # 建题留孤儿，改题与确认不串题
    cur.execute("SELECT * FROM exam_papers WHERE id=%s AND owner_id=%s"
                + (" FOR UPDATE" if lock else ""),
                (paper_id, user_id))
    return cur.fetchone()


def _fetch_items(cur, paper_id):
    cur.execute("""SELECT * FROM exam_paper_items WHERE paper_id=%s
                   ORDER BY section_order, item_order, id""", (paper_id,))
    return cur.fetchall()


def _paper_detail(cur, paper, hide_answer=False):
    items = []
    for row in _fetch_items(cur, paper['id']):
        question = None
        if row.get('question_id'):
            cur.execute("SELECT * FROM questions WHERE id=%s",
                        (row['question_id'],))
            question = cur.fetchone()
        items.append(_item_data(row, question, hide_answer))
    return _paper_data(paper, items)


@bp.route('/api/exam-papers/import', methods=['POST'])
def exam_paper_import():
    """导入试卷文件（PDF/PPT/Word/txt/md，multipart file）识别成
    整张试卷草稿。扫描件 PDF 走导入管线 OCR；规则识别不出题时
    AI 结构识别兜底（use_ai=1 可强制）；都识别不出 422 明说、
    不建空卷。返回试卷详情（含逐题草稿/置信度/警告）。"""
    user, err = _auth_user()
    if err:
        return err
    f = request.files.get('file')
    if f is None or not f.filename:
        return _err('validation_error', '请选择试卷文件', 400)
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in PAPER_EXTS:
        return _err('validation_error',
                    '试卷文件只支持 PDF / Word / PPT / txt / md', 400)
    raw = f.read()
    text, extract_err = extract_file_bytes(raw, f.filename)
    if extract_err:
        return _err('extract_failed', extract_err, 422)
    use_ai = (request.form.get('use_ai') or '').strip() in ('1', 'true')
    parsed = None if use_ai else parse_paper_text(text)
    if not parsed or not parsed['items']:
        parsed = _ai_parse_paper(text, user['id']) or parsed
    if not parsed or not parsed['items']:
        return _err('parse_failed',
                    '没能从这个文件里识别出试卷题目，请确认文件是试卷，'
                    '或换一份更清晰的', 422)
    title = (request.form.get('title') or '').strip() \
        or parsed.get('title') or f.filename.rsplit('.', 1)[0]
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            duration = parsed.get('duration_min')
            if not isinstance(duration, int) or isinstance(duration, bool) \
                    or not 1 <= duration <= 1440:
                duration = None
            total = parsed.get('total_score')
            if not isinstance(total, (int, float)) \
                    or isinstance(total, bool) or not 0 < total <= 100000:
                total = None
            cur.execute("""INSERT INTO exam_papers
                (owner_id, title, source_filename, status, duration_min,
                 total_score) VALUES (%s, %s, %s, 'draft', %s, %s)""",
                (user['id'], str(title)[:255], f.filename[:255],
                 duration, total))
            paper_id = cur.lastrowid
            for order, it in enumerate(parsed['items']):
                cur.execute("""INSERT INTO exam_paper_items
                    (paper_id, section_title, section_order, item_order,
                     item_no, draft, confidence, warnings)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                    (paper_id, it.get('section_title'),
                     it.get('section_order', 0), order, it.get('item_no'),
                     json.dumps(it['draft'], ensure_ascii=False),
                     it.get('confidence'),
                     json.dumps(it.get('warnings') or [],
                                ensure_ascii=False)))
            conn.commit()
            paper = _fetch_paper(cur, paper_id, user['id'])
            detail = _paper_detail(cur, paper)
    finally:
        conn.close()
    return _ok(detail, status=201)


@bp.route('/api/exam-papers', methods=['GET'])
def exam_paper_list():
    """我的试卷列表（草稿+已确认），新在前。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT p.*,
                (SELECT COUNT(*) FROM exam_paper_items i
                 WHERE i.paper_id=p.id) AS item_count,
                (SELECT COUNT(*) FROM exam_paper_items i
                 WHERE i.paper_id=p.id AND i.confirmed=1) AS confirmed_count
                FROM exam_papers p WHERE p.owner_id=%s
                ORDER BY p.id DESC LIMIT 100""", (user['id'],))
            rows = cur.fetchall()
    finally:
        conn.close()
    items = []
    for r in rows:
        d = _paper_data(r)
        d['item_count'] = r['item_count']
        d['confirmed_count'] = r['confirmed_count']
        items.append(d)
    return _ok({'items': items})


@bp.route('/api/exam-papers/<int:paper_id>', methods=['GET'])
def exam_paper_get(paper_id):
    """试卷详情。?mode=answer 作答模式：不下发答案/解析/评分要点。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            paper = _fetch_paper(cur, paper_id, user['id'])
            if not paper:
                return _err('not_found', '试卷不存在', 404)
            detail = _paper_detail(
                cur, paper, hide_answer=request.args.get('mode') == 'answer')
    finally:
        conn.close()
    return _ok(detail)


@bp.route('/api/exam-papers/<int:paper_id>', methods=['PUT'])
def exam_paper_update(paper_id):
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    sets, vals = [], []
    if 'title' in body:
        if not isinstance(body['title'], str) or not body['title'].strip():
            return _err('validation_error', '试卷名不能为空', 400)
        sets.append('title=%s')
        vals.append(body['title'].strip()[:255])
    if 'duration_min' in body:
        v = body['duration_min']
        if v is not None and (not isinstance(v, int) or isinstance(v, bool)
                              or not 1 <= v <= 1440):
            return _err('validation_error', 'duration_min 须为 1-1440 分钟', 400)
        sets.append('duration_min=%s')
        vals.append(v)
    if not sets:
        return _err('validation_error', '没有要更新的内容', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_paper(cur, paper_id, user['id']):
                return _err('not_found', '试卷不存在', 404)
            cur.execute("UPDATE exam_papers SET " + ', '.join(sets)
                        + " WHERE id=%s", vals + [paper_id])
            conn.commit()
            detail = _paper_detail(cur, _fetch_paper(cur, paper_id, user['id']))
    finally:
        conn.close()
    return _ok(detail)


@bp.route('/api/exam-papers/<int:paper_id>', methods=['DELETE'])
def exam_paper_delete(paper_id):
    """删试卷（草稿与结构）；已确认进题库的题保留（错题本/掌握度
    还挂着），要删题去题库删。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_paper(cur, paper_id, user['id']):
                return _err('not_found', '试卷不存在', 404)
            cur.execute("DELETE FROM exam_paper_items WHERE paper_id=%s",
                        (paper_id,))
            cur.execute("DELETE FROM exam_papers WHERE id=%s", (paper_id,))
        conn.commit()
    finally:
        conn.close()
    return _ok({'deleted': True})


_DRAFT_FIELDS = ('stem', 'qtype', 'options', 'answer', 'explanation',
                 'material', 'grading_points', 'score', 'difficulty',
                 'knowledge_tag')


@bp.route('/api/exam-papers/<int:paper_id>/items/<int:item_id>',
          methods=['PUT'])
def exam_paper_item_update(paper_id, item_id):
    """逐题修正草稿：传要改的字段合并进 draft；已确认的题改完
    需重新确认才同步进题库（confirmed 置回 0 明说）。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_paper(cur, paper_id, user['id'], lock=True):
                return _err('not_found', '试卷不存在', 404)
            cur.execute("""SELECT * FROM exam_paper_items
                           WHERE id=%s AND paper_id=%s""", (item_id, paper_id))
            row = cur.fetchone()
            if not row:
                return _err('not_found', '这道题不存在', 404)
            # 本次传的字段形态不对直接 400（草稿期允许不完整、缺答案，
            # 但不许把非字符串/坏 options 存进草稿污染后续确认）
            provided = {k: body[k] for k in _DRAFT_FIELDS if k in body}
            _f, verr = _validate_payload(provided, partial=True)
            if verr:
                return verr
            draft = _loads(row.get('draft')) or {}
            for k in _DRAFT_FIELDS:
                if k in body:
                    draft[k] = body[k]
            if not isinstance(draft.get('stem'), str) \
                    or not draft['stem'].strip() \
                    or draft.get('qtype') not in QTYPES:
                return _err('validation_error',
                            '题干不能为空，题型要选真支持的', 400)
            cur.execute("""UPDATE exam_paper_items
                           SET draft=%s, confirmed=0, warnings=%s
                           WHERE id=%s""",
                        (json.dumps(draft, ensure_ascii=False),
                         json.dumps([], ensure_ascii=False), item_id))
            cur.execute("""UPDATE exam_papers SET status='draft'
                           WHERE id=%s""", (paper_id,))
            conn.commit()
            cur.execute("SELECT * FROM exam_paper_items WHERE id=%s",
                        (item_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    return _ok(_item_data(row))


@bp.route('/api/exam-papers/<int:paper_id>/items/<int:item_id>',
          methods=['DELETE'])
def exam_paper_item_delete(paper_id, item_id):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_paper(cur, paper_id, user['id'], lock=True):
                return _err('not_found', '试卷不存在', 404)
            cur.execute("""DELETE FROM exam_paper_items
                           WHERE id=%s AND paper_id=%s""", (item_id, paper_id))
            if not cur.rowcount:
                return _err('not_found', '这道题不存在', 404)
            _refresh_paper_status(cur, paper_id)
        conn.commit()
    finally:
        conn.close()
    return _ok({'deleted': True})


@bp.route('/api/exam-papers/<int:paper_id>/items', methods=['POST'])
def exam_paper_item_add(paper_id):
    """手动往试卷里补一道题（草稿）。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    draft = {k: body.get(k) for k in _DRAFT_FIELDS}
    if not isinstance(draft.get('stem'), str) or not draft['stem'].strip() \
            or draft.get('qtype') not in QTYPES:
        return _err('validation_error', '题干不能为空，题型要选真支持的', 400)
    _f, verr = _validate_payload(
        {k: v for k, v in draft.items() if v is not None}, partial=True)
    if verr:
        return verr
    section_title = body.get('section_title')
    if section_title is not None and (not isinstance(section_title, str)
                                      or len(section_title) > 255):
        return _err('validation_error', 'section_title 须为 255 字内文字', 400)
    item_no = body.get('item_no')
    if item_no is not None and (not isinstance(item_no, int)
                                or isinstance(item_no, bool)
                                or not 0 < item_no <= 9999):
        return _err('validation_error', 'item_no 须为正整数', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_paper(cur, paper_id, user['id'], lock=True):
                return _err('not_found', '试卷不存在', 404)
            cur.execute("""SELECT COALESCE(MAX(item_order), -1) + 1 AS nxt,
                                  COALESCE(MAX(item_no), 0) + 1 AS nxt_no
                           FROM exam_paper_items WHERE paper_id=%s""",
                        (paper_id,))
            nxt = cur.fetchone()
            cur.execute("""INSERT INTO exam_paper_items
                (paper_id, section_title, section_order, item_order,
                 item_no, draft, confidence, warnings)
                VALUES (%s, %s, %s, %s, %s, %s, 1, '[]')""",
                (paper_id, section_title, 99, nxt['nxt'],
                 item_no or nxt['nxt_no'],
                 json.dumps(draft, ensure_ascii=False)))
            item_id = cur.lastrowid
            # 加了未确认题，整卷不能还报已确认
            cur.execute("UPDATE exam_papers SET status='draft' WHERE id=%s",
                        (paper_id,))
            conn.commit()
            cur.execute("SELECT * FROM exam_paper_items WHERE id=%s",
                        (item_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    return _ok(_item_data(row), status=201)


def _confirm_item(cur, paper, row, user_id):
    """确认一道草稿进题库，返回 (question_id, error_resp)。
    已确认过则把草稿同步更新到原题（不重复建题）。"""
    draft = _loads(row.get('draft')) or {}
    payload = {k: draft.get(k) for k in _DRAFT_FIELDS
               if draft.get(k) is not None}
    payload['stem'] = draft.get('stem')
    payload['qtype'] = draft.get('qtype')
    fields, err = _validate_payload(payload, partial=False)
    if err:
        return None, err
    err = _check_objective(fields) or _check_quality(fields)
    if err:
        return None, err
    vals = (fields['stem'], fields['qtype'],
            json.dumps(fields['options'], ensure_ascii=False)
            if fields.get('options') is not None else None,
            json.dumps(fields['answer'], ensure_ascii=False)
            if fields.get('answer') is not None else None,
            fields.get('explanation'), fields.get('material'),
            json.dumps(fields['grading_points'], ensure_ascii=False)
            if fields.get('grading_points') is not None else None,
            fields.get('score'), fields.get('difficulty', 3),
            fields.get('knowledge_tag'))
    exists = False
    if row.get('question_id'):
        cur.execute("SELECT id FROM questions WHERE id=%s AND owner_id=%s",
                    (row['question_id'], user_id))
        exists = cur.fetchone() is not None
        if exists:
            cur.execute("""UPDATE questions SET stem=%s, qtype=%s, options=%s,
                answer=%s, explanation=%s, material=%s, grading_points=%s,
                score=%s, difficulty=%s, knowledge_tag=%s, updated_at=NOW()
                WHERE id=%s AND owner_id=%s""",
                vals + (row['question_id'], user_id))
            qid = row['question_id']
    if not exists:
        # 原题已被删（或不属于本人）：重建，不假成功挂着已删 id
        cur.execute("""INSERT INTO questions
            (owner_id, stem, qtype, options, answer, explanation, material,
             grading_points, score, difficulty, knowledge_tag, source_type,
             source_id, source_anchor, source_kind, created_at, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'exam',
                    %s, %s, 'exam_paper', NOW(), NOW())""",
            (user_id,) + vals + (paper['id'],
                                 '第%s题' % (row.get('item_no') or '')))
        qid = cur.lastrowid
    cur.execute("""UPDATE exam_paper_items SET confirmed=1, question_id=%s,
                   warnings='[]' WHERE id=%s""", (qid, row['id']))
    return qid, None


def _refresh_paper_status(cur, paper_id):
    cur.execute("""SELECT COUNT(*) AS total,
                   COALESCE(SUM(confirmed), 0) AS done
                   FROM exam_paper_items WHERE paper_id=%s""", (paper_id,))
    r = cur.fetchone()
    status = 'confirmed' if r['total'] and r['done'] == r['total'] else 'draft'
    cur.execute("UPDATE exam_papers SET status=%s WHERE id=%s",
                (status, paper_id))
    return status


@bp.route('/api/exam-papers/<int:paper_id>/items/<int:item_id>/confirm',
          methods=['POST'])
def exam_paper_item_confirm(paper_id, item_id):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            paper = _fetch_paper(cur, paper_id, user['id'], lock=True)
            if not paper:
                return _err('not_found', '试卷不存在', 404)
            cur.execute("""SELECT * FROM exam_paper_items
                           WHERE id=%s AND paper_id=%s""", (item_id, paper_id))
            row = cur.fetchone()
            if not row:
                return _err('not_found', '这道题不存在', 404)
            qid, err = _confirm_item(cur, paper, row, user['id'])
            if err:
                return err
            _refresh_paper_status(cur, paper_id)
            conn.commit()
            cur.execute("SELECT * FROM exam_paper_items WHERE id=%s",
                        (item_id,))
            row = cur.fetchone()
            cur.execute("SELECT * FROM questions WHERE id=%s", (qid,))
            question = cur.fetchone()
    finally:
        conn.close()
    return _ok(_item_data(row, question))


@bp.route('/api/exam-papers/<int:paper_id>/confirm', methods=['POST'])
def exam_paper_confirm(paper_id):
    """整卷确认：能确认的都确认进题库，不合格的逐题报原因留在
    草稿（不整卷卡死）；全确认后试卷 status=confirmed 可整卷作答。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            paper = _fetch_paper(cur, paper_id, user['id'], lock=True)
            if not paper:
                return _err('not_found', '试卷不存在', 404)
            errors = []
            for row in _fetch_items(cur, paper_id):
                if row.get('confirmed'):
                    continue
                qid, err = _confirm_item(cur, paper, row, user['id'])
                if err:
                    body = err[0].get_json()
                    errors.append({'item_id': row['id'],
                                   'item_no': row.get('item_no'),
                                   'message': body['error']['message']})
            _refresh_paper_status(cur, paper_id)
            # 总分按已确认题分值重算（全有分值时）
            cur.execute("""SELECT q.score AS score FROM exam_paper_items i
                           JOIN questions q ON q.id=i.question_id
                           WHERE i.paper_id=%s""", (paper_id,))
            scores = [r['score'] for r in cur.fetchall()]
            if scores and all(s is not None for s in scores):
                cur.execute("UPDATE exam_papers SET total_score=%s WHERE id=%s",
                            (sum(scores), paper_id))
            conn.commit()
            detail = _paper_detail(
                cur, _fetch_paper(cur, paper_id, user['id']))
    finally:
        conn.close()
    detail['confirm_errors'] = errors
    return _ok(detail)


# ── 整卷作答（计时/交卷判分/错题进错题本）──────────────────────

@bp.route('/api/exam-papers/<int:paper_id>/start', methods=['POST'])
def exam_paper_start(paper_id):
    """开考：回服务器时间与截止时间，App 按 duration_min 倒计时；
    没设时长的试卷 duration_min/deadline 为 null（不限时）。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            paper = _fetch_paper(cur, paper_id, user['id'])
            if not paper:
                return _err('not_found', '试卷不存在', 404)
            items = _fetch_items(cur, paper_id)
    finally:
        conn.close()
    if not any(i.get('confirmed') for i in items):
        return _err('validation_error',
                    '这张试卷还没有确认好的题，先逐题确认再开考', 400)
    now = int(time.time())
    duration = paper.get('duration_min')
    confirmed = [i for i in items if i.get('confirmed')]
    return _ok({'paper_id': paper_id, 'started_at': now,
                'duration_min': duration,
                'deadline': now + duration * 60 if duration else None,
                # 题数只算已确认题（交卷也只判这些）；未确认的明说，
                # 不许开考显示 30 题、交卷只算 29 题还不吭声
                'item_count': len(confirmed),
                'unconfirmed_count': len(items) - len(confirmed)})


@bp.route('/api/exam-papers/<int:paper_id>/attempts', methods=['POST'])
def exam_paper_attempt(paper_id):
    """整卷交卷判分：{duration_sec, answers:[{item_id, given_answer,
    ink_answer?}], ai_grade?=true}。客观题精确判分，主观题 AI 按
    要点批改（响应带「AI 批改仅供参考」；AI 不可用该题
    correct/earned_score 为 null 明说，不编分）。逐题作答落
    question_attempts 并挂 exam_session，答错自动进错题本、
    掌握度按题库口径回写。没答的题计入 total_count。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    duration_sec = body.get('duration_sec')
    if (not isinstance(duration_sec, int) or isinstance(duration_sec, bool)
            or not 0 <= duration_sec <= 7 * 24 * 3600):
        return _err('validation_error', 'duration_sec 不对', 400)
    answers = body.get('answers')
    if not isinstance(answers, list):
        return _err('validation_error', 'answers 必须是数组', 400)
    req_id, req_err = client_request_id(body)
    if req_err:
        return _err('validation_error', req_err, 400)
    ai_grade = body.get('ai_grade', True)
    if not isinstance(ai_grade, bool):
        return _err('validation_error', 'ai_grade 必须是布尔值', 400)
    if len(answers) > 1000:
        return _err('validation_error', 'answers 太多了', 400)
    by_item = {}
    for a in answers:
        if not isinstance(a, dict) or not isinstance(a.get('item_id'), int) \
                or isinstance(a.get('item_id'), bool):
            return _err('validation_error', 'answers 每项须带 item_id', 400)
        if a['item_id'] in by_item:
            return _err('validation_error', 'answers 里同一道题答了两次', 400)
        ink, ink_err = _validate_ink_answer(a.get('ink_answer'))
        if ink_err:
            return _err('validation_error', ink_err, 400)
        a['_ink'] = ink
        by_item[a['item_id']] = a
    if req_id:
        # 超时重试认重（2027-01-01 学习遗留四）：同键已交过就原样
        # 回那场的结果，不再判分、不建第二场、掌握度不重复涨；
        # 同键用在别的卷上明说冲突。
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT id, paper_id, result_json "
                            "FROM exam_sessions WHERE user_id=%s "
                            "AND client_request_id=%s",
                            (user['id'], req_id))
                prev = cur.fetchone()
        finally:
            conn.close()
        if prev:
            if prev.get('paper_id') != paper_id:
                return _err('conflict',
                            '这个交卷标识已经用在另一场考试上了，换一个再交',
                            409)
            saved = _loads(prev.get('result_json'))
            if isinstance(saved, dict):
                saved['idempotent_replay'] = True
                return _ok(saved)
            return _ok({'session_id': prev['id'], 'paper_id': paper_id,
                        'idempotent_replay': True})
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            paper = _fetch_paper(cur, paper_id, user['id'])
            if not paper:
                return _err('not_found', '试卷不存在', 404)
            rows = _fetch_items(cur, paper_id)
            confirmed = [r for r in rows if r.get('confirmed')
                         and r.get('question_id')]
            if not confirmed:
                return _err('validation_error',
                            '这张试卷还没有确认好的题，不能交卷', 400)
            unknown = set(by_item) - {r['id'] for r in confirmed}
            if unknown:
                return _err('validation_error',
                            'answers 里有不属于这张试卷的题', 400)
            questions = {}
            for r in confirmed:
                cur.execute("SELECT * FROM questions WHERE id=%s",
                            (r['question_id'],))
                qrow = cur.fetchone()
                if qrow:
                    questions[r['id']] = qrow
            confirmed = [r for r in confirmed if r['id'] in questions]
            if not confirmed:
                return _err('validation_error',
                            '这张试卷的题已不在题库里，先重新确认再交卷', 400)
            unknown = set(by_item) - {r['id'] for r in confirmed}
            if unknown:
                return _err('validation_error',
                            'answers 里有不属于这张试卷的题', 400)
    finally:
        conn.close()

    # 先判分（AI 调用不占着数据库连接），再落库
    results = []
    total_score = 0.0
    earned_total = 0.0
    for r in confirmed:
        q = questions[r['id']]
        full = q.get('score')
        full = float(full) if full is not None else 1.0
        total_score += full
        a = by_item.get(r['id'])
        given = a.get('given_answer') if a else None
        res = {'item_id': r['id'], 'item_no': r.get('item_no'),
               'question_id': q['id'], 'qtype': q['qtype'],
               'given_answer': given, 'answer': _loads(q.get('answer')),
               'explanation': q.get('explanation'),
               'correct': None, 'earned_score': None,
               'full_score': int(full) if full == int(full) else full,
               'ai_score': None, 'ai_comment': None,
               'has_ink': bool(a and a.get('_ink')),
               'grading_status': 'unanswered' if a is None else 'graded'}
        if a is not None and given is not None and given != '':
            if q['qtype'] in SUBJECTIVE_QTYPES:
                if ai_grade and isinstance(given, str) and given.strip():
                    # 两步打分：有已确认标准逐点给分；没有回
                    # rubric_required + 草稿标准，确认后整卷
                    # regrade 补打分，不黑箱给分。
                    from routes.rubric_routes import \
                        subjective_grade_or_rubric
                    graded, grading = subjective_grade_or_rubric(
                        user['id'], q, given, paper_id=paper_id)
                    res['grading'] = grading
                    if graded is None:
                        res['grading_status'] = grading['status']
                        res['grading_message'] = grading.get('message')
                    else:
                        res['correct'] = graded['percent'] >= 60
                        # 评分标准满分口径与整卷不同：无分值题标准按
                        # 100 分、整卷按 1 分，直接加会爆表（80/1）。
                        # 按整卷满分缩放后再计入。
                        rubric_full = graded.get('full_score') or 100.0
                        res['earned_score'] = round(
                            graded['earned_score'] * full / rubric_full, 2)
                        res['ai_score'] = graded['percent']
                        res['ai_comment'] = graded['comment']
                        res['points'] = graded['points']
                else:
                    res['grading_status'] = 'not_graded'
            else:
                correct = _grade(q['qtype'], _loads(q.get('answer')), given)
                res['correct'] = correct
                res['earned_score'] = res['full_score'] if correct else 0
        elif a is not None and a.get('_ink'):
            # 纯手写答案：笔画落库可回看，未识别不判分、不记 0 分
            # （旧口径把 ink_answer 整段丢弃还记 unanswered 0 分，
            # 手写答案永久丢失）。
            res['grading_status'] = 'not_graded'
            res['earned_score'] = None
        elif a is not None:
            res['grading_status'] = 'unanswered'
            res['earned_score'] = 0
        if res['earned_score'] is not None:
            earned_total += res['earned_score']
        results.append(res)

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            try:
                cur.execute("""INSERT INTO exam_sessions
                    (user_id, total_count, duration_sec, paper_id, score,
                     total_score, client_request_id, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())""",
                    (user['id'], len(confirmed), duration_sec, paper_id,
                     earned_total, total_score, req_id))
            except pymysql.err.IntegrityError:
                # 并发重试撞唯一键：原场已在，回它不重复落作答
                conn.rollback()
                if not req_id:
                    raise
                cur.execute("SELECT id, paper_id, result_json "
                            "FROM exam_sessions WHERE user_id=%s "
                            "AND client_request_id=%s",
                            (user['id'], req_id))
                prev = cur.fetchone()
                if not prev or prev.get('paper_id') != paper_id:
                    return _err('conflict',
                                '这个交卷标识已经用在另一场考试上了，'
                                '换一个再交', 409)
                saved = _loads(prev.get('result_json'))
                if isinstance(saved, dict):
                    saved['idempotent_replay'] = True
                    return _ok(saved)
                return _ok({'session_id': prev['id'],
                            'paper_id': paper_id,
                            'idempotent_replay': True})
            session_id = cur.lastrowid
            # 按 id 序锁本卷题目行：与单题作答/另一场整卷并发时
            # 掌握度各涨一档不丢更新、不死锁串题
            qids = sorted({r['question_id'] for r in results})
            if qids:
                marks = ','.join(['%s'] * len(qids))
                cur.execute("SELECT id FROM questions WHERE id IN ("
                            + marks + ") ORDER BY id FOR UPDATE", qids)
                cur.fetchall()
            for res in results:
                if res['item_id'] not in by_item:
                    continue
                ans = by_item.get(res['item_id']) or {}
                cur.execute("""INSERT INTO question_attempts
                    (user_id, question_id, given_answer, correct,
                     ai_score, ai_comment, ink_answer, ai_grading,
                     exam_session_id, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())""",
                    (user['id'], res['question_id'],
                     json.dumps(res['given_answer'], ensure_ascii=False)
                     if res['given_answer'] is not None else None,
                     None if res['correct'] is None
                     else (1 if res['correct'] else 0),
                     res['ai_score'], res['ai_comment'],
                     json.dumps(ans['_ink'], ensure_ascii=False)
                     if ans.get('_ink') else None,
                     json.dumps(res['grading'], ensure_ascii=False)
                     if res.get('grading') else None,
                     session_id))
                res['attempt_id'] = cur.lastrowid
                if res['correct'] is not None:
                    cur.execute("""SELECT mastery FROM question_mastery
                                   WHERE user_id=%s AND question_id=%s
                                   FOR UPDATE""",
                                (user['id'], res['question_id']))
                    m = cur.fetchone()
                    mastery = m['mastery'] if m else 0.0
                    if res['correct']:
                        mastery = min(1.0, round(mastery + MASTERY_STEP, 4))
                    else:
                        mastery = max(0.0, round(mastery - MASTERY_STEP, 4))
                    due_at = _next_due(mastery, res['correct'],
                                       datetime.now())
                    cur.execute("""INSERT INTO question_mastery
                        (user_id, question_id, mastery, due_at, updated_at)
                        VALUES (%s, %s, %s, %s, NOW())
                        ON DUPLICATE KEY UPDATE mastery=VALUES(mastery),
                            due_at=VALUES(due_at), updated_at=NOW()""",
                        (user['id'], res['question_id'], mastery, due_at))
            payload = {'session_id': session_id, 'paper_id': paper_id,
                       'duration_sec': duration_sec,
                       'score': int(earned_total)
                       if earned_total == int(earned_total) else earned_total,
                       'total_score': int(total_score)
                       if total_score == int(total_score) else total_score,
                       'grading_disclaimer': AI_GRADING_DISCLAIMER,
                       'items': results}
            if req_id:
                # 结果快照与场次同事务落：重试原样回这一份
                cur.execute("UPDATE exam_sessions SET result_json=%s "
                            "WHERE id=%s",
                            (json.dumps(payload, ensure_ascii=False),
                             session_id))
        conn.commit()
    finally:
        conn.close()
    return _ok(payload, status=201)


@bp.route('/api/exam-papers/<int:paper_id>/attempts', methods=['GET'])
def exam_paper_attempt_list(paper_id):
    """这张试卷的历次整卷作答（得分/用时/时间），新在前。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_paper(cur, paper_id, user['id']):
                return _err('not_found', '试卷不存在', 404)
            cur.execute("""SELECT id, total_count, duration_sec, score,
                                  total_score, created_at
                           FROM exam_sessions
                           WHERE user_id=%s AND paper_id=%s
                           ORDER BY id DESC LIMIT 50""",
                        (user['id'], paper_id))
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [{
        'session_id': r['id'], 'total_count': r['total_count'],
        'duration_sec': r['duration_sec'], 'score': r.get('score'),
        'total_score': r.get('total_score'),
        'created_at': _unix(r.get('created_at'))} for r in rows]})


# ── 题目纠错：问 AI / 修正存回 / 解析重生成 / 有问题标记 ─────────

_ASK_MODES = {
    'followup': '学生就这道题追问，请针对问题讲解，不要重复整段解析。',
    'challenge': '学生质疑这道题的解析或答案，请认真核对：解析/答案'
                 '确实有错就明说错在哪并给出正确讲法；没错就讲清为什么对。',
    'reexplain': '请换一种讲法重新讲这道题（换角度/举例子/分步拆解），'
                 '不要照抄原解析。',
}
_CORRECT_SYSTEM = (
    '你是「知屿」题库的题目纠错助手。学生指出题目可能有错误，请核对'
    '题干/选项/答案/解析。只输出一个 JSON 对象，不要输出其他文字，'
    '不要用 Markdown 代码块包裹。格式：{"changed": true或false, '
    '"reason": "错在哪/为什么没错", "stem": "修正后题干", '
    '"options": [{"key": "A", "text": "选项"}]或null, '
    '"answer": "修正后答案（选择题填选项key，判断题填true/false，'
    '主观题填参考答案文本）", "explanation": "修正后解析"}。'
    '确实有错才 changed=true 并给出完整修正版；没错 changed=false，'
    '其余字段原样回填。不要为了改而改。'
)


def _question_context(q):
    parts = ['题型：%s' % q['qtype']]
    if q.get('material'):
        parts.append('材料：\n%s' % q['material'])
    parts.append('题干：\n%s' % (q.get('stem') or ''))
    options = _loads(q.get('options'))
    if options:
        parts.append('选项：\n' + '\n'.join(
            '%s. %s' % (o.get('key'), o.get('text'))
            for o in options if isinstance(o, dict)))
    answer = _loads(q.get('answer'))
    if answer is not None:
        parts.append('答案：%s' % (answer if isinstance(answer, str)
                                   else json.dumps(answer, ensure_ascii=False)))
    if q.get('explanation'):
        parts.append('现有解析：\n%s' % q['explanation'])
    return '\n\n'.join(parts)


@bp.route('/api/questions/<int:qid>/ask', methods=['POST'])
def questions_ask(qid):
    """就这道题问 AI：mode=followup 追问 / challenge 质疑解析 /
    reexplain 换种讲法 / correct 指出错误（回修正建议 proposal，
    不自动存，用户确认后走 apply-correction）。message 是用户
    的话（reexplain 可空），history 可选 [{role, content}]。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    mode = body.get('mode') or 'followup'
    if mode not in list(_ASK_MODES) + ['correct']:
        return _err('validation_error',
                    'mode 只能是 followup/challenge/reexplain/correct', 400)
    message = body.get('message')
    if message is not None and not isinstance(message, str):
        return _err('validation_error', 'message 必须是字符串', 400)
    if message is not None and len(message) > 4000:
        return _err('validation_error', '问题太长了，写短一点', 400)
    if mode in ('followup', 'challenge', 'correct') \
            and not (message or '').strip():
        return _err('validation_error', '把你的问题写出来再问', 400)
    history = body.get('history') or []
    if not isinstance(history, list):
        return _err('validation_error', 'history 必须是数组', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    if not row:
        return _err('not_found', '题目不存在', 404)
    context = _question_context(row)
    hist_text = ''
    for h in history[-10:]:
        if isinstance(h, dict) and isinstance(h.get('content'), str):
            hist_text += '\n%s：%s' % (
                '学生' if h.get('role') == 'user' else 'AI',
                h['content'][:1000])
    if mode == 'correct':
        text, ai_err = _ai_routes._call_deepseek_text(
            _CORRECT_SYSTEM,
            '%s\n\n学生指出的问题：%s' % (context, message.strip()),
            temperature=0.2, user_id=user['id'])
        if ai_err or not text:
            return _err('ai_error', ai_err or 'AI 未返回内容', 502)
        s = text.strip()
        start, end = s.find('{'), s.rfind('}')
        proposal = None
        if start >= 0 and end > start:
            try:
                proposal = json.loads(s[start:end + 1])
            except (TypeError, ValueError):
                proposal = _ai_routes.parse_tool_args(s[start:end + 1])
        if not isinstance(proposal, dict) or 'changed' not in proposal:
            return _err('ai_error', 'AI 的修正建议看不懂，请重试', 502)
        return _ok({'mode': mode, 'proposal': proposal,
                    'disclaimer': 'AI 建议仅供参考，确认无误再存回题库'})
    system = ('你是「知屿」题库的讲题助手。' + _ASK_MODES[mode]
              + '讲知识点本身，不许提「笔记里/原文中」这类来源话术；'
                '用学生能懂的话，必要时分步。')
    user_msg = context
    if hist_text:
        user_msg += '\n\n之前的对话：' + hist_text
    if (message or '').strip():
        user_msg += '\n\n学生说：%s' % message.strip()
    text, ai_err = _ai_routes._call_deepseek_text(
        system, user_msg, temperature=0.4, user_id=user['id'])
    if ai_err or not text:
        return _err('ai_error', ai_err or 'AI 未返回内容', 502)
    return _ok({'mode': mode, 'reply': text.strip()})


@bp.route('/api/questions/<int:qid>/apply-correction', methods=['POST'])
def questions_apply_correction(qid):
    """确认修正存回题库：传修正后的字段（stem/options/answer/
    explanation/material/grading_points/qtype 任一组合）+ note
    说明；题目标注 corrected_at/correction_note（已修正），
    同时清掉「有问题」标记。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    fields, err = _validate_payload(body, partial=True)
    if err:
        return err
    fields = {k: v for k, v in fields.items()
              if k in ('stem', 'qtype', 'options', 'answer', 'explanation',
                       'material', 'grading_points')}
    if not fields:
        return _err('validation_error', '没有要修正的内容', 400)
    note = body.get('note')
    if note is not None and not isinstance(note, str):
        return _err('validation_error', 'note 必须是字符串', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
            if not row:
                return _err('not_found', '题目不存在', 404)
            err = (_check_objective(fields, base=row)
                   or _check_quality(fields, base=row))
            if err:
                return err
            sets, vals = [], []
            for col in ('stem', 'qtype', 'explanation', 'material'):
                if col in fields:
                    sets.append(col + '=%s')
                    vals.append(fields[col])
            for col in ('options', 'answer', 'grading_points'):
                if col in fields:
                    sets.append(col + '=%s')
                    vals.append(json.dumps(fields[col], ensure_ascii=False)
                                if fields[col] is not None else None)
            sets.append('corrected_at=NOW()')
            sets.append('correction_note=%s')
            vals.append((note or '已修正')[:255])
            sets.append('flagged_at=NULL')
            sets.append('flag_reason=NULL')
            sets.append('updated_at=NOW()')
            vals.append(qid)
            cur.execute("UPDATE questions SET " + ', '.join(sets)
                        + " WHERE id=%s", vals)
            conn.commit()
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    return _ok(_question_data(row))


@bp.route('/api/questions/<int:qid>/explanation/regenerate',
          methods=['POST'])
def questions_explanation_regenerate(qid):
    """解析重新生成：AI 按题干/选项/答案重写解析并存回。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    if not row:
        return _err('not_found', '题目不存在', 404)
    system = ('你是「知屿」题库的解析助手。为这道题写解析：讲清为什么'
              '是这个答案、其他选项为什么错（选择题），主观题讲答题'
              '要点与思路。直接讲知识点，不许提「笔记里/原文中」这类'
              '来源话术。只输出解析正文，不要标题。')
    text, ai_err = _ai_routes._call_deepseek_text(
        system, _question_context(row), temperature=0.4,
        user_id=user['id'])
    if ai_err or not (text or '').strip():
        return _err('ai_error', ai_err or 'AI 未返回内容', 502)
    explanation = text.strip()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""UPDATE questions SET explanation=%s,
                           updated_at=NOW() WHERE id=%s AND owner_id=%s""",
                        (explanation, qid, user['id']))
            conn.commit()
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    return _ok(_question_data(row))


@bp.route('/api/questions/<int:qid>/flag', methods=['POST'])
def questions_flag(qid):
    """「题目有问题」反馈标记：标记后抽题/练习不再推送这道题
    （题还在题库，可取消标记或修正后自动清标记）。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    reason = body.get('reason')
    if reason is not None and not isinstance(reason, str):
        return _err('validation_error', 'reason 必须是字符串', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_own(cur, qid, user['id']):
                return _err('not_found', '题目不存在', 404)
            cur.execute("""UPDATE questions SET flagged_at=NOW(),
                           flag_reason=%s WHERE id=%s""",
                        ((reason or '题目有问题')[:255], qid))
            conn.commit()
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    return _ok(_question_data(row))


@bp.route('/api/questions/<int:qid>/flag', methods=['DELETE'])
def questions_unflag(qid):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_own(cur, qid, user['id']):
                return _err('not_found', '题目不存在', 404)
            cur.execute("""UPDATE questions SET flagged_at=NULL,
                           flag_reason=NULL WHERE id=%s""", (qid,))
            conn.commit()
            row = _fetch_own(cur, qid, user['id'])
    finally:
        conn.close()
    return _ok(_question_data(row))
