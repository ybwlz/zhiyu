# -*- coding: utf-8 -*-
"""导入题库文件解析（2026-12-29 追加）：抽取链给出的文本 → 结构化题目草稿。

两层识别：
1. 规则层：表格（Excel/Word 表格抽成 markdown 表或「|」分隔行，
   按表头认题干/选项/答案/解析列）+ 编号题文本（一、单选题 分节、
   1. 题干、A. 选项（逐行或一行多选项）、答案：X、解析：…、
   文末参考答案表回填）。
2. AI 层：规则层一道都没认出来时，调用方注入 call_fn 让模型
   结构化；AI 认的题一律标低置信、逐题确认，不冒充规则识别。

识别不准不整包失败：残缺题照样返回，confidence='low' +
needs_review=True + issues 人话说明 + raw_text 原文留底，前端
逐题确认页补齐后走现有 POST /api/questions 入库。
官方真题库只预留 origin='official' 标记位，本模块不内置任何内容。
"""
import csv
import io
import json
import re

MAX_IMPORT_QUESTIONS = 200
AI_PARSE_MAX_CHARS = 12000

_QTYPE_WORDS = (
    ('multiple', ('多选', '多项选择')),
    ('blank', ('填空',)),
    ('essay', ('简答', '论述', '问答', '案例分析')),
    ('single', ('单选', '单项选择', '判断')),
)
_HEADER_ALIASES = {
    'stem': ('题干', '题目', '问题', '试题', 'stem', 'question'),
    'answer': ('答案', '正确答案', '参考答案', 'answer'),
    'explanation': ('解析', '说明', '答案解析', 'explanation'),
    'qtype': ('题型', '类型', 'qtype', 'type'),
    'knowledge_tag': ('知识点', '考点', 'knowledge_tag'),
    'difficulty': ('难度', 'difficulty'),
    'options': ('选项', 'options'),
}
_SECTION_RE = re.compile(
    r'^\s*(?:[一二三四五六七八九十百]+|[0-9]+)\s*[、.．]\s*'
    r'(单项选择题?|单选题?|多项选择题?|多选题?|填空题?|判断题?|'
    r'简答题?|论述题?|问答题?)\s*(?:[（(].*[）)])?\s*$')
_QUESTION_RE = re.compile(
    r'^\s*(?:第\s*)?(\d{1,4})\s*(?:题\s*)?[.、．)）:：]\s*(.*)$')
_OPTION_LINE_RE = re.compile(r'^\s*([A-H])\s*[.、．)）:：]\s*(.+)$')
_OPTION_INLINE_RE = re.compile(r'(?<![A-Za-z0-9])([A-H])\s*[.、．)）]\s*')
_ANSWER_RE = re.compile(
    r'^\s*(?:【|\[)?\s*(?:(?:参考)?答案|[Aa]nswer)\s*(?:】|\])?\s*[:：]?\s*(.+?)\s*$')
_EXPLAIN_RE = re.compile(
    r'^\s*(?:【|\[)?\s*(?:(?:答案)?(?:解析|说明)|[Ee]xplanation)\s*(?:】|\])?\s*[:：]?\s*(.+?)\s*$')
_ANSWER_KEY_RE = re.compile(r'(\d{1,4})\s*[.、．)）:：]?\s*([A-H]{1,6})(?![A-Za-z])')


def _qtype_from_word(text, default=None):
    text = text or ''
    for qtype, words in _QTYPE_WORDS:
        if any(w in text for w in words):
            return qtype
    if text.strip() in ('single', 'multiple', 'blank', 'essay'):
        return text.strip()
    return default


def _clean_cell(v):
    return re.sub(r'\s+', ' ', str(v or '')).strip().strip('|').strip()


def _normalize_answer(raw, qtype, options):
    """答案归一：选择题回 key/keys，填空/简答回文本；认不出回 (None, issue)。"""
    if raw is None:
        return None, '没识别到答案，请确认时补上'
    text = str(raw).strip().strip('【】[]()（）')
    if not text:
        return None, '没识别到答案，请确认时补上'
    if qtype in ('single', 'multiple'):
        keys = re.findall(r'[A-H]', text.upper())
        # 答案写的是选项原文时，按原文匹配回 key
        if not keys or (len(text) > 8 and options):
            for opt in options or []:
                if opt['text'] and opt['text'] in text:
                    keys = [opt['key']]
                    break
        if not keys:
            return None, '答案「%s」对不上选项，请确认' % text[:20]
        keys = list(dict.fromkeys(keys))
        valid = {o['key'] for o in options or []}
        if valid and any(k not in valid for k in keys):
            return None, '答案 %s 不在选项里，请确认' % ''.join(keys)
        if qtype == 'single':
            if len(keys) > 1:
                return keys[0], '标的是单选但答案有多个字母，请确认'
            return keys[0], None
        if len(keys) < 2:
            return keys, '标的是多选但只识别到一个答案，请确认'
        return keys, None
    return text, None


def _make_item(stem, qtype, options, answer_raw, explanation, raw_text,
               knowledge_tag=None, difficulty=None, ai=False):
    issues = []
    stem = (stem or '').strip()
    options = options or []
    if not qtype:
        if options:
            qtype = 'single'
        elif re.search(r'_{2,}|＿{2,}|（\s*）|\(\s*\)', stem):
            qtype = 'blank'
        else:
            qtype = 'essay'
            issues.append('没识别出题型，先按简答题放，请确认')
    if qtype in ('single', 'multiple'):
        if len(options) < 2:
            issues.append('选项不全（只识别到 %d 个），请确认时补齐'
                          % len(options))
        texts = [o['text'] for o in options]
        if len(set(texts)) != len(texts):
            issues.append('有选项文字重复，请确认')
    answer, ans_issue = _normalize_answer(answer_raw, qtype, options)
    if ans_issue:
        issues.append(ans_issue)
    if len(stem) < 4:
        issues.append('题干太短，可能识别错了，请对照原文确认')
    if ai:
        issues.append('这道题是 AI 从文件里识别的，请逐题核对')
    low = bool(issues)
    try:
        difficulty = int(difficulty)
        if not 1 <= difficulty <= 5:
            difficulty = 3
    except (TypeError, ValueError):
        difficulty = 3
    return {
        'id': 0,
        'stem': stem,
        'stem_image': None,
        'qtype': qtype,
        'options': ([{'key': o['key'], 'text': o['text'], 'image': None}
                     for o in options]
                    if qtype in ('single', 'multiple') else None),
        'answer': answer,
        'explanation': (explanation or '').strip() or None,
        'source_quote': None,
        'knowledge_tag': (knowledge_tag or '').strip()[:50] or None,
        'difficulty': difficulty,
        'source_type': None,
        'source_id': None,
        'source_note_id': None,
        'source_note_title': None,
        'source_basis': 'file_import',
        'source_anchor': None,
        'original_image': None,
        'origin': 'user_upload',  # 官方真题库预留 origin='official'
        'confidence': 'low' if low else 'high',
        'confidence_score': 0.5 if low else 0.95,
        'needs_review': low,
        'issues': issues,
        'raw_text': (raw_text or '').strip()[:2000],
    }


# ── 表格层（Excel / Word 表格 / CSV）────────────────────────

def _split_row(line):
    line = line.strip()
    if line.startswith('|'):
        line = line[1:]
    if line.endswith('|'):
        line = line[:-1]
    return [_clean_cell(c) for c in line.split('|')]


def _header_map(cells):
    """表头行 → {字段: 列号}，选项A/B/C… 单独记 opt_<key>。认不出回 None。"""
    mapping = {}
    for i, cell in enumerate(cells):
        low = cell.lower().replace(' ', '')
        m = re.match(r'^(?:选项|option)?([a-h])$', low)
        if m and ('选项' in cell or 'option' in low or len(cell) == 1):
            mapping['opt_' + m.group(1).upper()] = i
            continue
        for field, aliases in _HEADER_ALIASES.items():
            if low in [a.lower() for a in aliases] or cell in aliases:
                mapping[field] = i
                break
    if 'stem' not in mapping:
        return None
    if 'answer' not in mapping and not any(
            k.startswith('opt_') for k in mapping):
        return None
    return mapping


def _items_from_rows(rows):
    """rows: [[cell,...], ...] 首行表头。认不出表头回 []。"""
    if len(rows) < 2:
        return []
    mapping = _header_map(rows[0])
    if not mapping:
        return []
    items = []
    for row in rows[1:]:
        if not any(_clean_cell(c) for c in row):
            continue
        def cell(field):
            i = mapping.get(field)
            return _clean_cell(row[i]) if i is not None and i < len(row) else ''
        stem = cell('stem')
        if not stem:
            continue
        options = []
        for key in 'ABCDEFGH':
            text = cell('opt_' + key)
            if text:
                options.append({'key': key, 'text': text})
        if not options and cell('options'):
            options = _parse_inline_options(cell('options'))
        qtype = _qtype_from_word(cell('qtype'))
        if not qtype and options:
            ans = cell('answer')
            qtype = 'multiple' if len(re.findall(r'[A-H]', ans.upper())) > 1 \
                else 'single'
        items.append(_make_item(
            stem, qtype, options, cell('answer') or None,
            cell('explanation'), ' | '.join(_clean_cell(c) for c in row),
            knowledge_tag=cell('knowledge_tag'),
            difficulty=cell('difficulty')))
    return items


def parse_table_text(text):
    """markdown 表 / 「|」分隔行 → 题目；没有可认的表回 []。"""
    lines = [ln for ln in (text or '').split('\n') if '|' in ln]
    # 去掉 markdown 分隔行 |---|---|
    lines = [ln for ln in lines
             if not re.match(r'^\s*\|?[\s:|-]+\|?\s*$', ln)]
    if len(lines) < 2:
        return []
    return _items_from_rows([_split_row(ln) for ln in lines])


def parse_csv_text(text):
    try:
        rows = list(csv.reader(io.StringIO(text or '')))
    except Exception:
        return []
    return _items_from_rows(rows)


# ── 编号题文本层 ────────────────────────────────────────────

def _parse_inline_options(text):
    """一行多选项「A. 甲 B. 乙 C. 丙」→ [{key,text}]；切不出回 []。"""
    marks = list(_OPTION_INLINE_RE.finditer(text or ''))
    if len(marks) < 2 or marks[0].group(1) != 'A':
        return []
    options = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        opt_text = text[m.end():end].strip().strip('；;，,')
        if opt_text:
            options.append({'key': m.group(1), 'text': opt_text})
    keys = [o['key'] for o in options]
    if keys != sorted(set(keys)):
        return []
    return options


def _parse_chunk(lines, section_qtype, raw_text):
    """一道编号题的若干行 → item 或 None（纯标题/空块）。"""
    stem_parts, options, answer_raw, explanation = [], [], None, ''
    mode = 'stem'
    for line in lines:
        s = line.strip().lstrip('-*#> ').strip()
        if not s:
            continue
        m = _ANSWER_RE.match(s)
        if m and not s.startswith('答案解析'):
            answer_raw = m.group(1)
            mode = 'answer'
            continue
        m = _EXPLAIN_RE.match(s)
        if m:
            explanation = m.group(1)
            mode = 'explanation'
            continue
        m = _OPTION_LINE_RE.match(s)
        if m and (not options or m.group(1) > options[-1]['key']):
            inline = _parse_inline_options(s)
            if len(inline) >= 2:
                options.extend(inline)
            else:
                options.append({'key': m.group(1),
                                'text': m.group(2).strip()})
            mode = 'options'
            continue
        inline = _parse_inline_options(s)
        if inline and mode in ('stem', 'options') and not stem_parts[-1:] == []:
            # 题干行尾巴带选项，或单独一行多选项
            first = _OPTION_INLINE_RE.search(s)
            head = s[:first.start()].strip()
            if head and mode == 'stem':
                stem_parts.append(head)
            options.extend(inline)
            mode = 'options'
            continue
        if mode == 'explanation':
            explanation = (explanation + s).strip()
        elif mode == 'options' and options:
            options[-1]['text'] = (options[-1]['text'] + s).strip()
        elif mode == 'answer':
            answer_raw = ((answer_raw or '') + s).strip()
        else:
            stem_parts.append(s)
    stem = ' '.join(stem_parts).strip()
    # 题干里嵌的答案：（A）/（AB）→ 抽出来，空位留 （ ）
    if answer_raw is None and options:
        m = re.search(r'[（(]\s*([A-H]{1,6})\s*[）)]', stem)
        if m:
            answer_raw = m.group(1)
            stem = stem[:m.start()] + '（ ）' + stem[m.end():]
    if not stem and not options:
        return None
    qtype = section_qtype
    m = re.search(r'[（(【\[]\s*(单选|多选|填空|判断|简答|论述)[题]?\s*[）)】\]]',
                  stem)
    if m:
        qtype = _qtype_from_word(m.group(1), qtype)
    if options and qtype in ('blank', 'essay'):
        qtype = 'single'
    if qtype == 'multiple' and answer_raw and \
            len(re.findall(r'[A-H]', str(answer_raw).upper())) < 2:
        pass  # 保持多选，_make_item 会标低置信提醒确认
    return _make_item(stem, qtype, options, answer_raw, explanation,
                      raw_text)


def parse_numbered_text(text):
    """编号题文本 → (items, answer_key)；answer_key 是文末答案表
    {题号: 答案}，调用方回填没答案的题。"""
    lines = (text or '').split('\n')
    chunks = []          # (题号, section_qtype, [行], 原文)
    section_qtype = None
    current = None
    answer_key = {}
    in_answer_key = False
    for line in lines:
        s = line.strip()
        m = _SECTION_RE.match(s)
        if m:
            section_qtype = _qtype_from_word(m.group(1))
            in_answer_key = False
            current = None
            continue
        if re.match(r'^\s*(参考答案|答案汇总|答案表)\s*[:：]?\s*$', s):
            in_answer_key = True
            current = None
            continue
        m = _QUESTION_RE.match(s)
        # 题号行：新题开始（答案表区里的是答案行，不开新题）
        if m and not in_answer_key and len(m.group(2).strip()) >= 2:
            current = (int(m.group(1)), section_qtype, [m.group(2)], [line])
            chunks.append(current)
            continue
        if in_answer_key:
            for num, ans in _ANSWER_KEY_RE.findall(s):
                answer_key[int(num)] = ans
            continue
        if current is not None:
            current[2].append(line)
            current[3].append(line)
    items = []
    for num, sec_qtype, chunk_lines, raw_lines in chunks:
        item = _parse_chunk(chunk_lines, sec_qtype, '\n'.join(raw_lines))
        if item is None:
            continue
        if item['answer'] is None and num in answer_key:
            ans, issue = _normalize_answer(
                answer_key[num], item['qtype'],
                item['options'] or [])
            if ans is not None:
                item['answer'] = ans
                item['issues'] = [i for i in item['issues']
                                  if '答案' not in i]
                if issue:
                    item['issues'].append(issue)
                item['confidence'] = 'low' if item['issues'] else 'high'
                item['confidence_score'] = 0.5 if item['issues'] else 0.95
                item['needs_review'] = bool(item['issues'])
        items.append(item)
    return items, answer_key


# ── AI 结构化层（规则认不出时）──────────────────────────────

_AI_PARSE_SYSTEM = (
    '你是题库文件结构化助手。用户给你一份题库文件的文本，请把里面的'
    '题目逐道识别出来，只输出一个 JSON 数组，不要其他文字。'
    '每项字段：{"stem": "题干", "qtype": "single/multiple/blank/essay", '
    '"options": [{"key": "A", "text": "选项"}] 或 null, '
    '"answer": "A" 或 ["A","C"] 或 "填空答案", '
    '"explanation": "解析或 null", "knowledge_tag": "知识点或 null"}。'
    '规则：原文里没有的答案/解析填 null，不要编造；选项 key 按原文'
    '字母；识别不出题目的内容不要硬凑成题，没有题目就输出 []。'
)


def parse_with_ai(text, call_fn, user_id=None):
    """call_fn(system, user_msg, temperature=, user_id=) -> (text, err)。
    返回 items（全标低置信）；失败回 []。"""
    snippet = (text or '').strip()[:AI_PARSE_MAX_CHARS]
    if not snippet or call_fn is None:
        return []
    out, err = call_fn(_AI_PARSE_SYSTEM,
                       '题库文件文本：\n' + snippet,
                       temperature=0.1, user_id=user_id)
    if err or not out:
        return []
    s = out.strip()
    start, end = s.find('['), s.rfind(']')
    if start >= 0 and end > start:
        s = s[start:end + 1]
    try:
        data = json.loads(s)
    except (TypeError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    items = []
    for raw in data:
        if not isinstance(raw, dict) or not str(raw.get('stem') or '').strip():
            continue
        options = []
        for opt in raw.get('options') or []:
            if isinstance(opt, dict) and opt.get('key') and opt.get('text'):
                options.append({'key': str(opt['key']).upper()[:1],
                                'text': str(opt['text']).strip()})
        answer = raw.get('answer')
        if isinstance(answer, list):
            answer = ''.join(str(a) for a in answer)
        items.append(_make_item(
            str(raw['stem']).strip(),
            _qtype_from_word(str(raw.get('qtype') or '')),
            options, answer, raw.get('explanation'),
            str(raw['stem']).strip(),
            knowledge_tag=raw.get('knowledge_tag'), ai=True))
    return items


def parse_question_text(text, call_fn=None, user_id=None, is_csv=False):
    """总入口：表格 → 编号题 → AI。返回 (items, warnings, method)。
    method: 'table'|'rules'|'ai'|'none'。不整包失败：认不出回空
    items + 人话 warnings，由调用方照常 200 返回。"""
    warnings = []
    items, method = [], 'none'
    if is_csv:
        items = parse_csv_text(text)
        method = 'table' if items else 'none'
    if not items:
        items = parse_table_text(text)
        if items:
            method = 'table'
    if not items:
        items, _key = parse_numbered_text(text)
        if items:
            method = 'rules'
    if not items and call_fn is not None:
        if len((text or '').strip()) > AI_PARSE_MAX_CHARS:
            warnings.append('文件文字较长，AI 只识别了开头一部分，'
                            '后面的题请拆开文件再导')
        items = parse_with_ai(text, call_fn, user_id=user_id)
        if items:
            method = 'ai'
    if not items:
        warnings.append('这个文件里没识别出题目。题库文件一般是'
                        '「题号+题干+选项+答案」的排版，或 Excel 表格'
                        '带题干/选项/答案列；换个文件或整理排版后再试')
    if len(items) > MAX_IMPORT_QUESTIONS:
        warnings.append('一次最多导入 %d 道题，这次先返回前 %d 道，'
                        '剩下的拆开文件再导'
                        % (MAX_IMPORT_QUESTIONS, MAX_IMPORT_QUESTIONS))
        items = items[:MAX_IMPORT_QUESTIONS]
    return items, warnings, method
