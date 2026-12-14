# -*- coding: utf-8 -*-
"""AI 问答引用判定：回答真依据了哪篇笔记，才在文末挂一条溯源。

与 yao 2026-12-02 AI 聊天定案的关系：工具调用细节不给用户看、
检索捞到的笔记不摊出来（旧 context_notes 前端一直不展示）；
这里只做「回答确实落到某篇笔记上时能溯源」——篇名可点回原文、
只列真用到的、没用笔记不硬挂。判定在服务端做，不靠模型自报
编号（模型会编），也不把编号/ID 写进回答正文。

判定口径（保守，宁缺毋滥）：
- 候选 = 本轮检索上下文 + 当前阅读笔记 + 工具真读过的笔记；
- 回答与笔记正文有足够多「问题里没有的」共同 distinctive 词组
  （中文二字组 / 英文词），或回答直接提到篇名且有共同词组，
  或工具真读过且回答与之有共同词组，才算用到了；
- 回答明说笔记里没有 / 没找到相关内容时，一律不挂；
- 闲聊/身份/模型类问题（你是什么模型、你是谁、打招呼等）不挂依据，
  哪怕检索恰好捞到了讲模型/身份的笔记；
- 普通检索候选还须与问题本身相关（共同词组 ≥2 或篇名被问到），
  检索捞偏了、与问题无关的笔记不挂；当前笔记/工具真读过的除外；
- 别人的私密笔记永不进引用（检索本就只捞可见的，这里再兜一层）；
- 最多 3 条，按贴合度排；每条带原文最贴合段落的摘句与所属小节，
  前端点开据此定位到相关段落。
"""
import re

_MAX_CITATIONS = 3
_QUOTE_MAX = 120

# 回答明说没依据笔记时的说法（命中即不挂引用）
_NO_GROUND_PATTERNS = (
    '笔记里没有', '笔记中没有', '没找到相关', '没有找到相关',
    '未检索到', '没有检索到', '你的笔记里没', '知识库里没有',
    '按我自己的知识', '凭我自己的知识', '用我自己的知识',
)

_STOP_BIGRAMS = {
    '的是', '了的', '一个', '可以', '什么', '怎么', '这个', '那个',
    '我们', '你们', '他们', '就是', '也是', '还有', '如果', '因为',
    '所以', '但是', '或者', '以及', '进行', '通过', '需要', '应该',
    '已经', '没有', '不是', '不会', '不能', '这样', '那样', '时候',
    '问题', '回答', '内容', '笔记', '用户', '自己', '一下', '一点',
}


def _terms(text):
    """distinctive 词组集合：中文二字组（去停用）+ 英文/数字词（≥3）。"""
    t = str(text or '')
    out = set()
    for run in re.findall(r'[一-鿿]+', t):
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in _STOP_BIGRAMS:
                out.add(bg)
    for w in re.findall(r'[A-Za-z][A-Za-z0-9_]{2,}', t):
        out.add(w.lower())
    return out


def _plain(md):
    """Markdown → 纯文本（摘句用）：去标记、压空白。"""
    t = str(md or '')
    t = re.sub(r'```.*?```', ' ', t, flags=re.S)
    t = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', t)
    t = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', t)
    t = re.sub(r'^#{1,6}\s*', '', t, flags=re.M)
    t = re.sub(r'[*_`>#|~-]+', ' ', t)
    t = re.sub(r'\s+', ' ', t)
    return t.strip()


def _best_quote(content, answer_terms, question_terms):
    """原文里与回答最贴合的段落摘句 + 所属小节标题。

    按段落切（空行分隔），标题行记为当前小节；段落得分 = 与回答
    共同词组数（问题里已有的词组半价，避免只因复述问题就选中）。
    摘句取段落里最贴合的一句，截到 _QUOTE_MAX 字。
    """
    heading = ''
    best = None  # (score, heading, paragraph)
    for block in re.split(r'\n\s*\n', str(content or '')):
        block = block.strip()
        if not block:
            continue
        lines = block.splitlines()
        # 段首标题行：更新小节，剩余行才是正文
        while lines and re.match(r'#{1,6}\s', lines[0].strip()):
            heading = re.sub(r'^#{1,6}\s*', '', lines[0].strip()).strip()
            lines = lines[1:]
        if not lines:
            continue
        para = _plain('\n'.join(lines))
        if len(para) < 6:
            continue
        p_terms = _terms(para)
        shared = p_terms & answer_terms
        score = len(shared) + 0.5 * len(shared & question_terms)
        if best is None or score > best[0]:
            best = (score, heading, para)
    if best is None:
        return '', ''
    _, heading, para = best
    sentences = [s.strip() for s in re.split(r'(?<=[。！？；])', para) if s.strip()]
    if sentences:
        para = max(sentences,
                   key=lambda s: len(_terms(s) & answer_terms))
    if len(para) > _QUOTE_MAX:
        para = para[:_QUOTE_MAX].rstrip() + '…'
    return para, heading


# 闲聊/身份/模型类问题：不检索依据、不挂引用（2026-12-15 定案）。
# 只拦「问题本身就是问这个」的短问句；带笔记指向（这篇/笔记里/根据）
# 或明显在问知识内容的，不拦。
_IDENTITY_RE = re.compile(
    r'(你是什么模型|什么模型|哪个模型|你是谁|你叫什么|你的名字|'
    r'谁开发|哪家公司|什么公司|底层模型|大模型吗|是gpt|是deepseek|'
    r'你能做什么|你有什么功能|介绍一下你自己|自我介绍)', re.I)
_GREETING_RE = re.compile(
    r'^(你好|您好|哈喽|hello|hi|嗨|早上好|上午好|下午好|晚上好|'
    r'谢谢|感谢|再见|拜拜|晚安|在吗|在么|辛苦了)[呀啊呢哦嘛哈\s!！。,.，~～]*$', re.I)
_NOTE_REF_WORDS = ('笔记', '这篇', '那篇', '原文', '根据', '文中', '书里', '资料里')


def _is_smalltalk_or_identity(question):
    q = str(question or '').strip()
    if not q or any(w in q for w in _NOTE_REF_WORDS):
        return False
    if _GREETING_RE.match(q):
        return True
    # 身份/模型问句通常很短；长问题里顺带提到模型多半在问知识内容
    return len(q) <= 30 and bool(_IDENTITY_RE.search(q))


def select_citations(user_id, question, answer, candidates,
                     current_note=None, tool_read_ids=()):
    """挑出回答真依据的笔记引用（最多 3 条）。

    candidates / current_note: dict，含 id/title/content（或 snippet）、
    public_id、user_id、visibility。返回
    [{doc_key, title, quote, heading, is_private}]，doc_key 只供
    前端打开原文，不进回答正文、不展示给用户看。
    """
    ans = str(answer or '').strip()
    if not ans:
        return []
    if _is_smalltalk_or_identity(question):
        return []
    if any(p in ans for p in _NO_GROUND_PATTERNS):
        return []
    answer_terms = _terms(ans)
    question_terms = _terms(question)
    # 回答里新出现的词组才算「落到了笔记内容上」：只复述问题不算依据
    fresh_terms = answer_terms - question_terms
    read_ids = {int(i) for i in (tool_read_ids or ()) if str(i).isdigit()}

    pool = []
    seen = set()
    for cand in list(candidates or []) + ([current_note] if current_note else []):
        if not cand:
            continue
        cid = cand.get('id')
        if cid in seen:
            continue
        seen.add(cid)
        pool.append(cand)

    scored = []
    for cand in pool:
        owner = cand.get('user_id')
        visibility = cand.get('visibility') or 'private'
        # 别人的私密笔记永不引用（分享/他人视角不漏的服务端兜底）
        if visibility != 'public' and owner is not None and owner != user_id:
            continue
        body = cand.get('content') or cand.get('snippet') or ''
        body_terms = _terms(body)
        shared_fresh = body_terms & fresh_terms
        shared_all = body_terms & answer_terms
        title = str(cand.get('title') or '').strip()
        title_hit = bool(title) and len(title) >= 3 and title in ans
        is_current = current_note is not None and cand.get('id') == current_note.get('id')
        tool_read = cand.get('id') in read_ids
        # 与问题本身的相关度：普通检索候选须与问题有共同词组（≥2）
        # 或篇名被问题提到，否则是检索捞偏了，不挂依据。当前笔记/
        # 工具真读过的放行（追问常常不带关键词）。
        q_shared = body_terms & question_terms
        title_in_q = bool(title) and len(title) >= 3 and title in str(question or '')
        if not (is_current or tool_read) and len(q_shared) < 2 and not title_in_q:
            continue
        # 门槛：普通检索候选要 ≥4 个新词组落上；当前笔记/工具真读过
        # 的放宽到 ≥2（用户正看着这篇问、或模型真打开读过）；提到
        # 篇名且有 ≥2 个共同词组也算。
        if len(shared_fresh) >= 4:
            score = len(shared_fresh)
        elif (is_current or tool_read) and len(shared_all) >= 2:
            score = 2 + len(shared_fresh)
        elif title_hit and len(shared_all) >= 2:
            score = 2 + len(shared_fresh)
        else:
            continue
        quote, heading = _best_quote(body, answer_terms, question_terms)
        if not quote:
            continue
        scored.append((score, {
            'doc_key': str(cand.get('public_id') or cand.get('id') or ''),
            'title': title or '未命名笔记',
            'quote': quote,
            'heading': heading,
            'is_private': visibility != 'public',
        }))
    scored.sort(key=lambda x: -x[0])
    return [c for _, c in scored[:_MAX_CITATIONS] if c['doc_key']]
