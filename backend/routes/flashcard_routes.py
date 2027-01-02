# -*- coding: utf-8 -*-
"""闪卡库（2026-12-10 yao 定案：闪卡只管要记的东西，来源由用户指定）。

老路是「全库笔记按节切卡、读过/收藏过就自动塞进复习队列」，已被
否定下线（review_routes 的自动补种同步停掉）。卡只许从三条路进来：
- manual：用户在阅读页/编辑页选中文字手选制卡（选中的内容是答案面，
  问题面自己填或让 AI 拟一条再改）；
- ai：用户指定一篇笔记，AI 只抽有明确问答形态的知识点（公式、定义、
  结论、复杂度这类）出草稿卡，**草稿不入库**，用户逐张过目确认后
  才逐条 POST 建卡（与 AI 出题 generate → 确认 → 入库同一条路）；
- wrong：错题本里把错题转成卡（正面题干要点、背面答案+解析摘要）；
- ink：笔记里的手写块转成卡（2026-12-12，正背面由用户填，可带
  原文句 quote 回链；同一块手写只转一次）。

卡自带简化 SM-2 排程（字段与 review_schedule 同口径：间隔
1→3→7…、forgot 回 1 天），到期卡就是「今日闪卡」队列。
响应一律走 07 §1.6 新信封 {ok, data/error} + 机器错误码 + Unix 秒。
卡只对本人可见可写：非本人访问一律 404（与 questions 惯例一致）。
"""
import json
import time

from flask import Blueprint, request, jsonify

from db import get_conn
from utils import client_request_id, text_field
from routes import ai_routes as _ai_routes
from routes.question_routes import (
    _auth_user, _err, _fetch_note_for_generate, _fetch_own,
    _parse_generated_items, _quote_in_text,
)
from routes.review_routes import _next_hard_interval

bp = Blueprint('flashcards', __name__)

SOURCES = ('manual', 'ai', 'wrong', 'ink')
FRONT_MAX = 2000
BACK_MAX = 10000
DAILY_LIMIT = 20
GENERATE_MAX_COUNT = 20
GENERATE_CONTENT_LIMIT = 12000


def _ok(data, status=200):
    return jsonify({'ok': True, 'data': data}), status


def _unix(dt):
    if dt is None:
        return None
    from datetime import datetime
    if isinstance(dt, datetime):
        return int(dt.timestamp())
    return dt


def _card_data(r):
    return {
        'id': r['id'],
        'front': r['front'],
        'back': r['back'],
        'source': r['source'],
        'source_note_id': r.get('source_note_id'),
        'source_question_id': r.get('source_question_id'),
        'source_ink_block': r.get('source_ink_block'),
        'source_quote': r.get('source_quote'),
        'deck': r.get('deck') or '',
        'interval_days': r['interval_days'],
        'next_hard_days': _next_hard_interval(r['interval_days']),
        'reps': r['reps'],
        'lapses': r['lapses'],
        'due_at': _unix(r.get('next_review_at')),
        'last_reviewed_at': _unix(r.get('last_reviewed_at')),
        'created_at': _unix(r.get('created_at')),
        'updated_at': _unix(r.get('updated_at')),
    }


def _draft_card(front, back, source_quote, note_id):
    """AI 草稿卡（id=0，不入库），形状与 _card_data 对齐。"""
    now = int(time.time())
    return {
        'id': 0,
        'front': front,
        'back': back,
        'source': 'ai',
        'source_note_id': note_id,
        'source_question_id': None,
        'source_ink_block': None,
        'source_quote': source_quote,
        # 核验标记：True=已核到真在原文；False=没核到/没给，
        # 前端明说，不把编造句当原文依据展示（与出题同口径）
        'source_quote_verified': bool(source_quote),
        'deck': '',
        'interval_days': 1,
        'next_hard_days': 3,
        'reps': 0,
        'lapses': 0,
        'due_at': now,
        'last_reviewed_at': None,
        'created_at': now,
        'updated_at': now,
    }


def _fetch_my_card(cur, cid, user_id):
    cur.execute("SELECT * FROM flashcards WHERE id=%s AND user_id=%s",
                (cid, user_id))
    return cur.fetchone()


def _clean_text(v, limit):
    if not isinstance(v, str):
        return None
    v = v.strip()
    if not v or len(v) > limit:
        return None
    return v


def _clean_deck(v):
    """分组名：None/空串 = 未分组；非字符串或超 60 字返回 False。"""
    if v is None:
        return ''
    if not isinstance(v, str) or len(v.strip()) > 60:
        return False
    return v.strip()


# ── 建卡（三条来源共用；确认入库也走这里） ───────────────────

@bp.route('/api/flashcards', methods=['POST'])
def flashcards_create():
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    front = _clean_text(body.get('front'), FRONT_MAX)
    back = _clean_text(body.get('back'), BACK_MAX)
    if front is None or back is None:
        return _err('validation_error',
                    'front/back 必填且不能为空（front ≤ %d 字、back ≤ %d 字）'
                    % (FRONT_MAX, BACK_MAX), 400)
    source = body.get('source') or 'manual'
    if source not in SOURCES:
        return _err('validation_error', 'source 只能是 manual/ai/wrong/ink', 400)
    note_id = body.get('source_note_id')
    question_id = body.get('source_question_id')
    deck = _clean_deck(body.get('deck'))
    if deck is False:
        return _err('validation_error', '分组名最多 60 字', 400)
    quote = body.get('source_quote')
    if quote is not None and not isinstance(quote, str):
        return _err('validation_error', 'source_quote 必须是字符串', 400)

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if note_id is not None:
                if not isinstance(note_id, int) or isinstance(note_id, bool):
                    return _err('validation_error', 'source_note_id 必须是整数', 400)
                _note, nerr = _fetch_note_for_generate(cur, note_id, user)
                if nerr:
                    return nerr
                # 声称出自这篇笔记的依据句必须真在原文里，核不到剥掉
                # 不展示（与题目入库同口径）；没带来源笔记的用户自填
                # 依据原样保留
                if quote and not _quote_in_text(
                        quote, (_note or {}).get('content')):
                    quote = None
            if question_id is not None:
                if not isinstance(question_id, int) or isinstance(question_id, bool):
                    return _err('validation_error', 'source_question_id 必须是整数', 400)
                if not _fetch_own(cur, question_id, user['id']):
                    return _err('not_found', '题目不存在', 404)
            try:
                cur.execute("""INSERT INTO flashcards
                    (user_id, front, back, source, source_note_id,
                     source_question_id, source_quote, deck, next_review_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())""",
                            (user['id'], front, back, source, note_id,
                             question_id, quote, deck))
            except Exception as e:
                # 同一道题已转过卡（唯一键）：回已有卡，不 500、
                # 不重复建卡（与 from-question 去重同口径）
                if question_id is None or ('Duplicate entry' not in str(e)
                                           and 'uq_user_question' not in str(e)):
                    raise
                conn.rollback()
                cur.execute("""SELECT * FROM flashcards
                               WHERE user_id=%s AND source_question_id=%s""",
                            (user['id'], question_id))
                existing = cur.fetchone()
                if not existing:
                    raise
                return _ok(_card_data(existing))
            cid = cur.lastrowid
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_my_card(cur, cid, user['id'])
    finally:
        conn.close()
    return _ok(_card_data(row))


# ── 错题转卡 ──────────────────────────────────────────────

def _answer_full_text(q):
    """题目的正确答案全文：选择题拼「key · 选项全文」，其余给答案文本。"""
    answer = q.get('answer')
    if isinstance(answer, str):
        try:
            parsed = json.loads(answer)
            if isinstance(parsed, (list, str)):
                answer = parsed
        except (TypeError, ValueError):
            pass
    options = q.get('options')
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except (TypeError, ValueError):
            options = None
    if q['qtype'] in ('single', 'multiple') and isinstance(options, list):
        keys = answer if isinstance(answer, list) else [answer]
        texts = {o.get('key'): o.get('text') for o in options if isinstance(o, dict)}
        parts = []
        for k in keys:
            t = texts.get(k)
            parts.append('%s · %s' % (k, t) if t else str(k))
        return '、'.join(parts)
    if isinstance(answer, list):
        return '、'.join(str(a) for a in answer)
    return str(answer or '')


@bp.route('/api/flashcards/from-question', methods=['POST'])
def flashcards_from_question():
    """错题转闪卡：正面 = 题干（选择题连选项一起，翻面前先自己想），
    背面 = 正确答案全文 + 解析摘要。同一道题只转一次，重复转返回
    已有的卡（existed=true），不重复建卡。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    qid = body.get('question_id')
    if not isinstance(qid, int) or isinstance(qid, bool):
        return _err('validation_error', 'question_id 必填且必须是整数', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            q = _fetch_own(cur, qid, user['id'])
            if not q:
                return _err('not_found', '题目不存在', 404)
            cur.execute("""SELECT * FROM flashcards
                           WHERE user_id=%s AND source_question_id=%s""",
                        (user['id'], qid))
            existing = cur.fetchone()
            if existing:
                return _ok({'card': _card_data(existing), 'existed': True})

            front = (q.get('stem') or '').strip()
            options = q.get('options')
            if isinstance(options, str):
                try:
                    options = json.loads(options)
                except (TypeError, ValueError):
                    options = None
            if q['qtype'] in ('single', 'multiple') and isinstance(options, list):
                lines = ['%s. %s' % (o.get('key'), o.get('text'))
                         for o in options if isinstance(o, dict)]
                if lines:
                    front = front + '\n' + '\n'.join(lines)
            back = _answer_full_text(q)
            explanation = (q.get('explanation') or '').strip()
            if explanation:
                back = (back + '\n解析：' + explanation) if back else explanation
            note_id = q.get('source_id') if q.get('source_type') == 'note' else None
            try:
                cur.execute("""INSERT INTO flashcards
                    (user_id, front, back, source, source_note_id,
                     source_question_id, source_quote, next_review_at)
                    VALUES (%s, %s, %s, 'wrong', %s, %s, %s, NOW())""",
                            (user['id'], front[:FRONT_MAX], back[:BACK_MAX],
                             note_id, qid, q.get('source_quote')))
            except Exception as e:
                # 并发连点转卡撞唯一键：回已有卡，与预查去重同口径
                if 'Duplicate entry' not in str(e) \
                        and 'uq_user_question' not in str(e):
                    raise
                conn.rollback()
                cur.execute("""SELECT * FROM flashcards
                               WHERE user_id=%s AND source_question_id=%s""",
                            (user['id'], qid))
                existing = cur.fetchone()
                if existing:
                    return _ok({'card': _card_data(existing),
                                'existed': True})
                raise
            cid = cur.lastrowid
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_my_card(cur, cid, user['id'])
    finally:
        conn.close()
    return _ok({'card': _card_data(row), 'existed': False})


# ── 手写转卡 ──────────────────────────────────────────────

@bp.route('/api/flashcards/from-ink', methods=['POST'])
def flashcards_from_ink():
    """手写块转闪卡：{note_id, block_id, front, back, quote?}。

    笔记须可见（照出题口径：不存在 404、不可见 403）；墨迹须是
    本人的——先查新表 ink_strokes（resource_id=note_id），查不到
    再查旧表 note_inks（note_id），两边都没有一律 404（别人的
    手写也按不存在处理，不泄露）。front/back 校验同建卡；同一块
    手写只转一次，重复转返回已有的卡（existed=true）。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    note_id = body.get('note_id')
    if not isinstance(note_id, int) or isinstance(note_id, bool):
        return _err('validation_error', 'note_id 必填且必须是整数', 400)
    block_id = body.get('block_id')
    if not isinstance(block_id, str) or not block_id.strip() \
            or len(block_id.strip()) > 128:
        return _err('validation_error',
                    'block_id 必填且 ≤ 128 字', 400)
    block_id = block_id.strip()
    front = _clean_text(body.get('front'), FRONT_MAX)
    back = _clean_text(body.get('back'), BACK_MAX)
    if front is None or back is None:
        return _err('validation_error',
                    'front/back 必填且不能为空（front ≤ %d 字、back ≤ %d 字）'
                    % (FRONT_MAX, BACK_MAX), 400)
    quote = body.get('quote', body.get('source_quote'))
    if quote is not None and not isinstance(quote, str):
        return _err('validation_error', 'quote 必须是字符串', 400)
    deck = _clean_deck(body.get('deck'))
    if deck is False:
        return _err('validation_error', '分组名最多 60 字', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _note, nerr = _fetch_note_for_generate(cur, note_id, user)
            if nerr:
                return nerr
            cur.execute("""SELECT id FROM ink_strokes
                           WHERE resource_id=%s AND block_id=%s
                             AND owner_user_id=%s LIMIT 1""",
                        (note_id, block_id, user['id']))
            ink = cur.fetchone()
            if not ink:
                cur.execute("""SELECT id FROM note_inks
                               WHERE note_id=%s AND block_id=%s
                                 AND user_id=%s LIMIT 1""",
                            (note_id, block_id, user['id']))
                ink = cur.fetchone()
            if not ink:
                return _err('not_found', '墨迹不存在', 404)
            cur.execute("""SELECT * FROM flashcards
                           WHERE user_id=%s AND source_note_id=%s
                             AND source_ink_block=%s""",
                        (user['id'], note_id, block_id))
            existing = cur.fetchone()
            if existing:
                return _ok({'card': _card_data(existing), 'existed': True})
            try:
                cur.execute("""INSERT INTO flashcards
                    (user_id, front, back, source, source_note_id,
                     source_ink_block, source_quote, deck, next_review_at)
                    VALUES (%s, %s, %s, 'ink', %s, %s, %s, %s, NOW())""",
                            (user['id'], front, back, note_id, block_id,
                             quote, deck))
            except Exception as e:
                # 并发重复转撞唯一键：回已有卡，与预查去重同口径
                if 'uq_user_note_ink' not in str(e) \
                        and 'Duplicate entry' not in str(e):
                    raise
                conn.rollback()
                cur.execute("""SELECT * FROM flashcards
                               WHERE user_id=%s AND source_note_id=%s
                                 AND source_ink_block=%s""",
                            (user['id'], note_id, block_id))
                existing = cur.fetchone()
                if existing:
                    return _ok({'card': _card_data(existing),
                                'existed': True})
                raise
            cid = cur.lastrowid
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_my_card(cur, cid, user['id'])
    finally:
        conn.close()
    return _ok({'card': _card_data(row), 'existed': False})


# ── 卡库与到期队列 ────────────────────────────────────────

@bp.route('/api/flashcards', methods=['GET'])
def flashcards_list():
    user, err = _auth_user()
    if err:
        return err
    try:
        page = max(1, int(request.args.get('page', 1)))
        limit = min(100, max(1, int(request.args.get('limit', 20))))
    except (TypeError, ValueError):
        return _err('validation_error', 'page/limit 必须是整数', 400)
    source = request.args.get('source')
    if source is not None and source not in SOURCES:
        return _err('validation_error', 'source 只能是 manual/ai/wrong/ink', 400)
    deck = request.args.get('deck')
    if deck is not None and len(deck) > 60:
        return _err('validation_error', '分组名最多 60 字', 400)
    q = (request.args.get('q') or '').strip()
    if len(q) > 100:
        return _err('validation_error', '搜索词最多 100 字', 400)
    where = ['user_id=%s']
    vals = [user['id']]
    if source:
        where.append('source=%s')
        vals.append(source)
    if deck is not None:
        where.append('deck=%s')
        vals.append(deck)
    if q:
        like = '%' + q.replace('\\', '\\\\').replace('%', '\\%') \
            .replace('_', '\\_') + '%'
        where.append("(front LIKE %s ESCAPE '\\\\' OR back LIKE %s "
                     "ESCAPE '\\\\' OR deck LIKE %s ESCAPE '\\\\')")
        vals.extend([like, like, like])
    cond = ' AND '.join(where)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM flashcards WHERE " + cond, vals)
            total = cur.fetchone()['c']
            cur.execute("SELECT * FROM flashcards WHERE " + cond +
                        " ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                        (*vals, limit, (page - 1) * limit))
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [_card_data(r) for r in rows], 'total': total,
                'page': page, 'limit': limit,
                'has_more': page * limit < total})


@bp.route('/api/flashcards/decks', methods=['GET'])
def flashcards_decks():
    """分组一览：每组张数与今日到期数（空串组 = 未分组）。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT deck, COUNT(*) AS total,
                           SUM(next_review_at <= NOW()) AS due
                           FROM flashcards WHERE user_id=%s
                           GROUP BY deck ORDER BY deck""", (user['id'],))
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [
        {'deck': r['deck'] or '', 'total': int(r['total']),
         'due': int(r['due'] or 0)} for r in rows]})


@bp.route('/api/flashcards/due', methods=['GET'])
def flashcards_due():
    """今日闪卡：到期未复习的卡，按到期时间升序，最多 DAILY_LIMIT 张。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT COUNT(*) AS c FROM flashcards
                           WHERE user_id=%s AND next_review_at <= NOW()""",
                        (user['id'],))
            total = cur.fetchone()['c']
            cur.execute("""SELECT * FROM flashcards
                           WHERE user_id=%s AND next_review_at <= NOW()
                           ORDER BY next_review_at ASC LIMIT %s""",
                        (user['id'], DAILY_LIMIT))
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [_card_data(r) for r in rows], 'total': total})


# ── 改 / 删 ───────────────────────────────────────────────

@bp.route('/api/flashcards/<int:cid>', methods=['PATCH'])
def flashcards_update(cid):
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    sets, vals = [], []
    if 'front' in body:
        front = _clean_text(body.get('front'), FRONT_MAX)
        if front is None:
            return _err('validation_error', '问题面不能为空（最多 2000 字）', 400)
        sets.append('front=%s')
        vals.append(front)
    if 'back' in body:
        back = _clean_text(body.get('back'), BACK_MAX)
        if back is None:
            return _err('validation_error', '答案面不能为空（最多 10000 字）', 400)
        sets.append('back=%s')
        vals.append(back)
    if 'deck' in body:
        deck = _clean_deck(body.get('deck'))
        if deck is False:
            return _err('validation_error', '分组名最多 60 字', 400)
        sets.append('deck=%s')
        vals.append(deck)
    if not sets:
        return _err('validation_error', '没有要改的内容', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_my_card(cur, cid, user['id']):
                return _err('not_found', '闪卡不存在', 404)
            cur.execute("UPDATE flashcards SET %s WHERE id=%s AND user_id=%s"
                        % (', '.join(sets), '%s', '%s'),
                        (*vals, cid, user['id']))
        conn.commit()
        with conn.cursor() as cur:
            row = _fetch_my_card(cur, cid, user['id'])
    finally:
        conn.close()
    return _ok(_card_data(row))


@bp.route('/api/flashcards/<int:cid>', methods=['DELETE'])
def flashcards_delete(cid):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_my_card(cur, cid, user['id']):
                return _err('not_found', '闪卡不存在', 404)
            cur.execute("DELETE FROM flashcards WHERE id=%s AND user_id=%s",
                        (cid, user['id']))
        conn.commit()
    finally:
        conn.close()
    return _ok({'id': cid, 'deleted': True})


# ── 打分排程（与 /review/<doc_id>/grade 同一套简化 SM-2） ──

@bp.route('/api/flashcards/<int:cid>/grade', methods=['POST'])
def flashcards_grade(cid):
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    grade = text_field(body, 'grade').strip()
    if grade not in ('forgot', 'hard', 'good'):
        return _err('validation_error', 'grade 必须是 forgot / hard / good', 400)
    req_id, req_err = client_request_id(body)
    if req_err:
        return _err('validation_error', req_err, 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            # 锁卡行串行化打分：并发两打各推进一次排程不丢更新，
            # 同键重试在锁后重读认重不重复推进
            cur.execute("SELECT * FROM flashcards WHERE id=%s AND user_id=%s "
                        "FOR UPDATE", (cid, user['id']))
            row = cur.fetchone()
            if not row:
                return _err('not_found', '闪卡不存在', 404)
            if req_id and row.get('last_grade_request_id') == req_id:
                # 超时重试认重：同键同档回现状不重复推进排程，
                # 同键异档明说冲突（2027-01-01 学习遗留四）
                if row.get('last_grade') != grade:
                    return _err('conflict',
                                '这次打分标识已经用在另一档上了，换一个再打',
                                409)
                return _ok({'id': cid, 'grade': grade,
                            'interval_days': int(row['interval_days'] or 1),
                            'reps': int(row['reps'] or 0),
                            'idempotent_replay': True})
            interval = int(row['interval_days'] or 1)
            ease = float(row['ease'] or 2.5)
            reps = int(row['reps'] or 0)
            lapses = int(row['lapses'] or 0)
            if grade == 'forgot':
                interval = 1
                reps = 0
                lapses += 1
                ease = max(1.3, ease - 0.2)
            elif grade == 'hard':
                interval = _next_hard_interval(interval)
                reps += 1
                ease = max(1.3, ease - 0.15)
            else:  # good
                interval = 3 if interval < 3 else min(180, int(interval * ease))
                reps += 1
            cur.execute("""UPDATE flashcards
                SET next_review_at = DATE_ADD(NOW(), INTERVAL %s DAY),
                    interval_days = %s, ease = %s, reps = %s, lapses = %s,
                    last_reviewed_at = NOW(),
                    last_grade_request_id = %s, last_grade = %s
                WHERE id=%s AND user_id=%s""",
                        (interval, interval, ease, reps, lapses,
                         req_id, grade, cid, user['id']))
        conn.commit()
    finally:
        conn.close()
    return _ok({'id': cid, 'grade': grade, 'interval_days': interval,
                'reps': reps})


# ── AI 抽卡（只回草稿，确认才入库） ────────────────────────

_GEN_CARDS_SYSTEM = (
    '你是学习闪卡制作助手。根据用户给的笔记内容，只抽取有明确问答形态、'
    '值得背下来的知识点做成闪卡：公式、定义、结论、时间/空间复杂度、'
    '关键事实。不要把整段讲解、例子、过渡句做成卡；笔记里没有的事实'
    '不要编造。只返回一个 JSON 数组，不要任何解释文字。数组元素格式：'
    '{"front": "问题（简短明确，只问一个点）", '
    '"back": "答案（完整但精炼，公式用原文记法）", '
    '"source_quote": "支撑这张卡的笔记原文句子，原样抄，不要改写；'
    '找不到对应原文时填 null"}。'
)


@bp.route('/api/flashcards/generate', methods=['POST'])
def flashcards_generate():
    """AI 从一篇指定笔记抽问答卡草稿（不入库）。不合格（缺问题或
    缺答案）的草稿直接丢弃；数量不足如实返回，不编造补数。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    note_id = body.get('note_id')
    if not isinstance(note_id, int) or isinstance(note_id, bool):
        return _err('validation_error', 'note_id 必填且必须是整数', 400)
    count = body.get('count', 10)
    if not isinstance(count, int) or isinstance(count, bool):
        return _err('validation_error', 'count 必须是整数', 400)
    count = min(GENERATE_MAX_COUNT, max(1, count))
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            note, nerr = _fetch_note_for_generate(cur, note_id, user)
            if nerr:
                return nerr
    finally:
        conn.close()
    content = (note.get('content') or '').strip()
    if not content:
        return _err('validation_error', '笔记内容为空，无法抽卡', 400)
    user_msg = (
        f"笔记标题：{note.get('title') or ''}\n"
        f"请抽 {count} 张闪卡。\n"
        f"笔记内容：\n{content[:GENERATE_CONTENT_LIMIT]}"
    )
    text, ai_err = _ai_routes._call_deepseek_text(
        _GEN_CARDS_SYSTEM, user_msg, temperature=0.4, user_id=user['id'])
    if ai_err or not text:
        return _err('ai_error', ai_err or 'AI 未返回内容', 502)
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
        elif not _quote_in_text(quote, content):
            # 模型编的依据句：剥掉不展示，卡本身保留，前端按
            # source_quote_verified=False 明说没核到原文
            quote = None
        items.append(_draft_card(front, back, quote, note_id))
        if len(items) >= count:
            break
    if not items:
        return _err('ai_error', 'AI 没抽出有效的卡，请重试', 502)
    return _ok({'items': items})


# ── AI 拟问题面（手选制卡用） ─────────────────────────────

_DRAFT_FRONT_SYSTEM = (
    '你是学习闪卡制作助手。用户会给你一段他选中的笔记内容（这是闪卡的'
    '答案面），请你为它拟一个简短明确的问题（闪卡的问题面），只问这段'
    '内容里最值得记的一个点。只返回问题本身这一句话，不要解释、不要'
    '引号、不要任何多余文字。'
)


@bp.route('/api/flashcards/draft-front', methods=['POST'])
def flashcards_draft_front():
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    text_in = _clean_text(body.get('text'), BACK_MAX)
    if text_in is None:
        return _err('validation_error', 'text 必填且不能为空', 400)
    text, ai_err = _ai_routes._call_deepseek_text(
        _DRAFT_FRONT_SYSTEM, text_in, temperature=0.4, user_id=user['id'])
    if ai_err or not text:
        return _err('ai_error', ai_err or 'AI 未返回内容', 502)
    front = text.strip().strip('"').strip('「').strip('」').strip()
    if not front:
        return _err('ai_error', 'AI 没拟出问题，请重试', 502)
    return _ok({'front': front[:FRONT_MAX]})
