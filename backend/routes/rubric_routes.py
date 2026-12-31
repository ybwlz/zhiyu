# -*- coding: utf-8 -*-
"""评分标准接口（2026-12-29 追加）：三来源构建 + 两步确认打分。

来源：①AI 按题目+参考答案自动构建（generate，可看可改）；
②用户上传文件（PDF/Word/PPT/图片 OCR）或粘贴文本识别（upload）；
③手动编辑每点分值（POST 建 / PUT 改）。
AI/上传来的标准先是 draft，用户确认（confirm）后才生效；
没确认的标准不许黑箱打分——打分入口（单题 ai_grade / 整卷
交卷）查不到已确认标准时回 rubric_required 并附草稿标准，
确认后走 attempts/<id>/ai-grade 或整卷 regrade 补打分。
标准绑题目保存复用，试卷整卷生成另带 paper_id。
"""
import io
import json
from datetime import datetime

from flask import Blueprint, request

from db import get_conn
from routes.import_routes import _ocr_png, extract_file_bytes
from routes.question_grading import (
    AI_GRADING_DISCLAIMER, SUBJECTIVE_QTYPES, _norm_points,
    _question_full_score, ai_parse_rubric_text, generate_rubric_points,
    grade_with_rubric, parse_rubric_text)
from routes.question_routes import (
    MASTERY_STEP, _auth_user, _err, _fetch_own, _loads, _next_due, _ok,
    _unix)

bp = Blueprint('rubrics', __name__)

_IMAGE_EXTS = ('png', 'jpg', 'jpeg', 'webp', 'bmp')
_FILE_EXTS = ('pdf', 'docx', 'pptx', 'txt', 'md', 'markdown')


def _rubric_data(row):
    if row is None:
        return None
    return {'id': row['id'], 'owner_id': row['owner_id'],
            'question_id': row.get('question_id'),
            'paper_id': row.get('paper_id'),
            'title': row.get('title'), 'source': row['source'],
            'source_filename': row.get('source_filename'),
            'status': row['status'],
            'points': _loads(row.get('points')) or [],
            'total_score': row.get('total_score'),
            'created_at': _unix(row.get('created_at')),
            'updated_at': _unix(row.get('updated_at'))}


def _insert_rubric(cur, user_id, question_id, points, source,
                   status='draft', paper_id=None, title=None,
                   filename=None):
    cur.execute("""INSERT INTO grading_rubrics
        (owner_id, question_id, paper_id, title, source, source_filename,
         status, points, total_score)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (user_id, question_id, paper_id, title, source, filename, status,
         json.dumps(points, ensure_ascii=False),
         sum(p['score'] for p in points)))
    return cur.lastrowid


def _fetch_rubric(cur, rubric_id, user_id):
    cur.execute("SELECT * FROM grading_rubrics WHERE id=%s AND owner_id=%s",
                (rubric_id, user_id))
    return cur.fetchone()


def get_confirmed_rubric(cur, question_id):
    cur.execute("""SELECT * FROM grading_rubrics
                   WHERE question_id=%s AND status='confirmed'
                   ORDER BY id DESC LIMIT 1""", (question_id,))
    return cur.fetchone()


def _get_draft_rubric(cur, question_id):
    cur.execute("""SELECT * FROM grading_rubrics
                   WHERE question_id=%s AND status='draft'
                   ORDER BY id DESC LIMIT 1""", (question_id,))
    return cur.fetchone()


def ensure_draft_rubric(user_id, question, paper_id=None):
    """没已确认标准时备好草稿：已有草稿直接回，没有就 AI 生成。
    返回 (rubric_dict 或 None, err)。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            draft = _get_draft_rubric(cur, question['id'])
            if draft:
                return _rubric_data(draft), ''
    finally:
        conn.close()
    points, err = generate_rubric_points(question, user_id=user_id)
    if points is None:
        return None, err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rid = _insert_rubric(cur, user_id, question['id'], points,
                                 'ai', paper_id=paper_id)
            conn.commit()
            return _rubric_data(_fetch_rubric(cur, rid, user_id)), ''
    finally:
        conn.close()


def subjective_grade_or_rubric(user_id, question, given, paper_id=None):
    """主观题打分两步口径（单题作答/整卷交卷共用）：
    有已确认标准 → 逐点打分 (result, grading)；
    没有 → 不给分，生成草稿标准回 rubric_required 待确认。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rubric = get_confirmed_rubric(cur, question['id'])
    finally:
        conn.close()
    if rubric is None:
        draft, err = ensure_draft_rubric(user_id, question, paper_id)
        return None, {'method': 'ai', 'status': 'rubric_required',
                      'message': '还没有确认过的评分标准，先确认标准再打分'
                                 + ('（草稿标准生成失败：%s）' % err if err else ''),
                      'rubric': draft,
                      'disclaimer': AI_GRADING_DISCLAIMER}
    result, err = grade_with_rubric(
        question, given, _loads(rubric.get('points')) or [],
        user_id=user_id)
    if result is None:
        return None, {'method': 'ai', 'status': 'ai_unavailable',
                      'message': err, 'rubric': _rubric_data(rubric),
                      'disclaimer': AI_GRADING_DISCLAIMER}
    return result, {'method': 'ai', 'status': 'graded',
                    'earned_score': result['earned_score'],
                    'full_score': result['full_score'],
                    'points': result['points'],
                    'comment': result['comment'],
                    'rubric_id': rubric['id'],
                    'disclaimer': AI_GRADING_DISCLAIMER}


def _own_subjective_question(qid, user_id):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            row = _fetch_own(cur, qid, user_id)
    finally:
        conn.close()
    if not row:
        return None, _err('not_found', '题目不存在', 404)
    if row['qtype'] not in SUBJECTIVE_QTYPES:
        return None, _err('validation_error',
                          '只有主观题需要评分标准', 400)
    return row, None


@bp.route('/api/questions/<int:qid>/rubric', methods=['GET'])
def question_rubric_get(qid):
    """这道题的评分标准：{confirmed, draft}，没有的为 null。"""
    user, err = _auth_user()
    if err:
        return err
    row, err = _own_subjective_question(qid, user['id'])
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            confirmed = get_confirmed_rubric(cur, qid)
            draft = _get_draft_rubric(cur, qid)
    finally:
        conn.close()
    return _ok({'confirmed': _rubric_data(confirmed),
                'draft': _rubric_data(draft)})


@bp.route('/api/questions/<int:qid>/rubric/generate', methods=['POST'])
def question_rubric_generate(qid):
    """AI 按题目+参考答案构建评分标准草稿（可看可改，确认后生效）。"""
    user, err = _auth_user()
    if err:
        return err
    row, err = _own_subjective_question(qid, user['id'])
    if err:
        return err
    body = request.get_json(silent=True) or {}
    points, gerr = generate_rubric_points(row, user_id=user['id'])
    if points is None:
        return _err('ai_error', gerr, 502)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rid = _insert_rubric(cur, user['id'], qid, points, 'ai',
                                 paper_id=body.get('paper_id'))
            conn.commit()
            rubric = _fetch_rubric(cur, rid, user['id'])
    finally:
        conn.close()
    return _ok(_rubric_data(rubric), status=201)


@bp.route('/api/questions/<int:qid>/rubric', methods=['POST'])
def question_rubric_create(qid):
    """手动编辑建评分标准：{points:[{text, score, criteria?}], title?}。
    用户自写的标准直接确认生效；分值和校准到题目满分。"""
    user, err = _auth_user()
    if err:
        return err
    row, err = _own_subjective_question(qid, user['id'])
    if err:
        return err
    body = request.get_json(silent=True) or {}
    points = _norm_points(body.get('points'), _question_full_score(row))
    if points is None:
        return _err('validation_error',
                    'points 须为 [{text, score}] 且每点分值大于 0', 400)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""UPDATE grading_rubrics SET status='archived'
                           WHERE question_id=%s AND status='confirmed'""",
                        (qid,))
            rid = _insert_rubric(cur, user['id'], qid, points, 'manual',
                                 status='confirmed',
                                 title=body.get('title'))
            conn.commit()
            rubric = _fetch_rubric(cur, rid, user['id'])
    finally:
        conn.close()
    return _ok(_rubric_data(rubric), status=201)


@bp.route('/api/questions/<int:qid>/rubric/upload', methods=['POST'])
def question_rubric_upload(qid):
    """上传评分标准文件（PDF/Word/PPT/图片 OCR）或粘贴文本识别成
    标准草稿（确认后生效）。multipart file 或 JSON {text}。"""
    user, err = _auth_user()
    if err:
        return err
    row, err = _own_subjective_question(qid, user['id'])
    if err:
        return err
    source, filename, text = None, None, None
    f = request.files.get('file')
    if f is not None and f.filename:
        filename = f.filename
        ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
        raw = f.read()
        if ext in _IMAGE_EXTS:
            try:
                from PIL import Image
                buf = io.BytesIO()
                Image.open(io.BytesIO(raw)).convert('RGB').save(buf, 'PNG')
                png = buf.getvalue()
            except Exception:
                return _err('extract_failed', '这张图片读不开', 422)
            text, _engine, ocr_err = _ocr_png(png)
            if ocr_err or not (text or '').strip():
                return _err('extract_failed',
                            '图片里的评分标准没识别出来，换一张清晰的或粘贴文本',
                            422)
        elif ext in _FILE_EXTS:
            text, extract_err = extract_file_bytes(raw, filename)
            if extract_err:
                return _err('extract_failed', extract_err, 422)
        else:
            return _err('validation_error',
                        '评分标准文件只支持 PDF / Word / PPT / 图片 / txt / md',
                        400)
        source = 'file'
    else:
        body = request.get_json(silent=True) or {}
        text = body.get('text')
        if not isinstance(text, str) or not text.strip():
            return _err('validation_error',
                        '上传评分标准文件，或粘贴标准文本', 400)
        source = 'paste'
    full = _question_full_score(row)
    points = parse_rubric_text(text, full)
    if points is None:
        points, perr = ai_parse_rubric_text(text, row, user_id=user['id'])
        if points is None:
            return _err('parse_failed', perr, 422)
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rid = _insert_rubric(cur, user['id'], qid, points, source,
                                 filename=filename)
            conn.commit()
            rubric = _fetch_rubric(cur, rid, user['id'])
    finally:
        conn.close()
    return _ok(_rubric_data(rubric), status=201)


@bp.route('/api/rubrics/<int:rubric_id>', methods=['PUT'])
def rubric_update(rubric_id):
    """改评分标准：每点分值/要点/criteria 可改，分值和校准到总分
    （传 total_score 可改总分）。草稿改完仍是草稿，确认后生效。"""
    user, err = _auth_user()
    if err:
        return err
    body = request.get_json(silent=True) or {}
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rubric = _fetch_rubric(cur, rubric_id, user['id'])
            if not rubric:
                return _err('not_found', '评分标准不存在', 404)
            sets, vals = [], []
            if 'points' in body:
                full = body.get('total_score') or rubric['total_score']
                points = _norm_points(body['points'], float(full))
                if points is None:
                    return _err('validation_error',
                                'points 须为 [{text, score}] 且每点分值大于 0',
                                400)
                sets.append('points=%s')
                vals.append(json.dumps(points, ensure_ascii=False))
                sets.append('total_score=%s')
                vals.append(sum(p['score'] for p in points))
            if 'title' in body:
                sets.append('title=%s')
                vals.append(body['title'])
            if not sets:
                return _err('validation_error', '没有要更新的内容', 400)
            cur.execute("UPDATE grading_rubrics SET " + ', '.join(sets)
                        + " WHERE id=%s", vals + [rubric_id])
            conn.commit()
            rubric = _fetch_rubric(cur, rubric_id, user['id'])
    finally:
        conn.close()
    return _ok(_rubric_data(rubric))


@bp.route('/api/rubrics/<int:rubric_id>/confirm', methods=['POST'])
def rubric_confirm(rubric_id):
    """确认评分标准生效（同题旧的已确认标准归档）。确认后打分
    才按这份标准逐点给分。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            rubric = _fetch_rubric(cur, rubric_id, user['id'])
            if not rubric:
                return _err('not_found', '评分标准不存在', 404)
            cur.execute("""UPDATE grading_rubrics SET status='archived'
                           WHERE question_id=%s AND status='confirmed'
                             AND id<>%s""",
                        (rubric['question_id'], rubric_id))
            cur.execute("""UPDATE grading_rubrics SET status='confirmed'
                           WHERE id=%s""", (rubric_id,))
            conn.commit()
            rubric = _fetch_rubric(cur, rubric_id, user['id'])
    finally:
        conn.close()
    return _ok(_rubric_data(rubric))


@bp.route('/api/rubrics/<int:rubric_id>', methods=['DELETE'])
def rubric_delete(rubric_id):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if not _fetch_rubric(cur, rubric_id, user['id']):
                return _err('not_found', '评分标准不存在', 404)
            cur.execute("DELETE FROM grading_rubrics WHERE id=%s",
                        (rubric_id,))
        conn.commit()
    finally:
        conn.close()
    return _ok({'deleted': True})


def _grade_attempt_row(user_id, attempt_id):
    """给一次已交主观作答按已确认标准补打分，返回 (data, err_resp)。
    没确认标准回 rubric_required 草稿（仍不给分）。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT a.*, q.qtype AS q_qtype, q.stem AS q_stem,
                                  q.material AS q_material,
                                  q.answer AS q_answer, q.score AS q_score,
                                  q.grading_points AS q_grading_points
                           FROM question_attempts a
                           JOIN questions q ON q.id=a.question_id
                           WHERE a.id=%s AND a.user_id=%s""",
                        (attempt_id, user_id))
            row = cur.fetchone()
    finally:
        conn.close()
    if not row:
        return None, _err('not_found', '作答不存在', 404)
    if row['q_qtype'] not in SUBJECTIVE_QTYPES:
        return None, _err('validation_error', '只有主观题需要 AI 打分', 400)
    if row['correct'] is not None:
        return None, _err('already_graded', '这道题已经判过分了', 409)
    given = _loads(row.get('given_answer'))
    if not (isinstance(given, str) and given.strip()):
        return None, _err('validation_error',
                          '这次作答没有文字答案，AI 没法打分', 400)
    question = {'id': row['question_id'], 'qtype': row['q_qtype'],
                'stem': row['q_stem'], 'material': row['q_material'],
                'answer': row['q_answer'], 'score': row['q_score'],
                'grading_points': row['q_grading_points']}
    result, grading = subjective_grade_or_rubric(user_id, question, given)
    if result is None:
        # rubric_required 的草稿标准、ai_unavailable 的失败原因都
        # 落作答行，判题任务轮询/回看时能原样带出并据此重试，
        # 不靠前端记着这一次响应。
        if grading.get('status') in ('rubric_required', 'ai_unavailable'):
            conn = get_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute("""UPDATE question_attempts SET ai_grading=%s
                                   WHERE id=%s AND correct IS NULL""",
                                (json.dumps(grading, ensure_ascii=False),
                                 attempt_id))
                conn.commit()
            finally:
                conn.close()
        return {'attempt_id': attempt_id, 'correct': None,
                'earned_score': None, 'full_score': None,
                'ai_score': None, 'ai_comment': None,
                'grading': grading}, None
    correct = result['percent'] >= 60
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
                cur.execute("""SELECT mastery FROM question_mastery
                               WHERE user_id=%s AND question_id=%s""",
                            (user_id, row['question_id']))
                m = cur.fetchone()
                mastery = m['mastery'] if m else 0.0
                mastery = min(1.0, round(mastery + MASTERY_STEP, 4)) \
                    if correct else max(0.0, round(mastery - MASTERY_STEP, 4))
                due_at = _next_due(mastery, correct, datetime.now())
                cur.execute("""INSERT INTO question_mastery
                    (user_id, question_id, mastery, due_at, updated_at)
                    VALUES (%s, %s, %s, %s, NOW())
                    ON DUPLICATE KEY UPDATE mastery=VALUES(mastery),
                        due_at=VALUES(due_at), updated_at=NOW()""",
                    (user_id, row['question_id'], mastery, due_at))
                if row.get('exam_session_id'):
                    # 整卷满分口径：无分值题整卷按 1 分、标准按 100
                    # 分，补打分回写须缩放，否则总分爆表；练习场次
                    # 没有总分（total_score 为空）不回写得分。
                    exam_full = float(row['q_score']) \
                        if row.get('q_score') is not None else 1.0
                    rubric_full = result.get('full_score') or 100.0
                    cur.execute("""UPDATE exam_sessions
                                   SET score=COALESCE(score, 0) + %s
                                   WHERE id=%s AND total_score IS NOT NULL""",
                                (round(result['earned_score']
                                       * exam_full / rubric_full, 2),
                                 row['exam_session_id']))
        conn.commit()
    finally:
        conn.close()
    return {'attempt_id': attempt_id, 'question_id': row['question_id'],
            'correct': correct,
            'earned_score': result['earned_score'],
            'full_score': result['full_score'],
            'ai_score': result['percent'],
            'ai_comment': result['comment'],
            'grading': grading}, None


@bp.route('/api/questions/attempts/<int:attempt_id>/ai-grade',
          methods=['POST'])
def attempt_ai_grade(attempt_id):
    """两步打分第二步：标准确认后，给已交作答逐点打分。"""
    user, err = _auth_user()
    if err:
        return err
    data, err = _grade_attempt_row(user['id'], attempt_id)
    if err:
        return err
    return _ok(data)


@bp.route('/api/exam-papers/<int:paper_id>/rubrics/generate',
          methods=['POST'])
def paper_rubrics_generate(paper_id):
    """整卷主观题批量生成评分标准草稿（已有已确认标准的跳过），
    标准绑题目+试卷保存，逐题确认后整卷打分复用。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM exam_papers WHERE id=%s AND owner_id=%s",
                        (paper_id, user['id']))
            if not cur.fetchone():
                return _err('not_found', '试卷不存在', 404)
            cur.execute("""SELECT i.id AS item_id, i.item_no, q.*
                           FROM exam_paper_items i
                           JOIN questions q ON q.id=i.question_id
                           WHERE i.paper_id=%s AND i.confirmed=1
                           ORDER BY i.section_order, i.item_order""",
                        (paper_id,))
            rows = cur.fetchall()
    finally:
        conn.close()
    items = []
    for row in rows:
        if row['qtype'] not in SUBJECTIVE_QTYPES:
            continue
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                confirmed = get_confirmed_rubric(cur, row['id'])
        finally:
            conn.close()
        if confirmed:
            items.append({'item_id': row['item_id'],
                          'item_no': row['item_no'],
                          'question_id': row['id'],
                          'rubric': _rubric_data(confirmed)})
            continue
        draft, gerr = ensure_draft_rubric(user['id'], row, paper_id)
        items.append({'item_id': row['item_id'], 'item_no': row['item_no'],
                      'question_id': row['id'], 'rubric': draft,
                      'error': gerr or None})
    return _ok({'paper_id': paper_id, 'items': items})


@bp.route('/api/exam-papers/<int:paper_id>/rubrics', methods=['GET'])
def paper_rubrics_list(paper_id):
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM exam_papers WHERE id=%s AND owner_id=%s",
                        (paper_id, user['id']))
            if not cur.fetchone():
                return _err('not_found', '试卷不存在', 404)
            cur.execute("""SELECT r.* FROM grading_rubrics r
                           JOIN exam_paper_items i
                             ON i.question_id=r.question_id
                           WHERE i.paper_id=%s AND r.owner_id=%s
                             AND r.status IN ('draft', 'confirmed')
                           ORDER BY r.id DESC""", (paper_id, user['id']))
            rows = cur.fetchall()
    finally:
        conn.close()
    return _ok({'items': [_rubric_data(r) for r in rows]})


@bp.route('/api/exam-papers/<int:paper_id>/attempts/<int:session_id>/regrade',
          methods=['POST'])
def paper_attempt_regrade(paper_id, session_id):
    """整卷补打分：标准确认后，把这场还没判分的主观题逐点打分，
    更新场次总分与掌握度/错题本。"""
    user, err = _auth_user()
    if err:
        return err
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("""SELECT * FROM exam_sessions
                           WHERE id=%s AND user_id=%s AND paper_id=%s""",
                        (session_id, user['id'], paper_id))
            session = cur.fetchone()
            if not session:
                return _err('not_found', '这场作答不存在', 404)
            # 占位符个数随主观题型数变；别用 % 拼整串，串里其余
            # %s 会被一并当格式符吃掉（regrade 因此恒 500）。
            ph = ','.join(['%s'] * len(SUBJECTIVE_QTYPES))
            cur.execute(f"""SELECT a.id AS attempt_id FROM question_attempts a
                           JOIN questions q ON q.id=a.question_id
                           WHERE a.exam_session_id=%s AND a.user_id=%s
                             AND a.correct IS NULL
                             AND q.qtype IN ({ph})""",
                        (session_id, user['id']) + SUBJECTIVE_QTYPES)
            attempt_ids = [r['attempt_id'] for r in cur.fetchall()]
    finally:
        conn.close()
    results = []
    for aid in attempt_ids:
        data, err = _grade_attempt_row(user['id'], aid)
        if err:
            results.append({'attempt_id': aid, 'correct': None,
                            'grading': {'status': 'failed',
                                        'message': '这道题没补上分，可以再试一次'}})
        else:
            results.append(data)
    graded_count = sum(1 for r in results if r.get('correct') is not None)
    failed_count = len(results) - graded_count
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT score, total_score FROM exam_sessions "
                        "WHERE id=%s", (session_id,))
            s = cur.fetchone()
    finally:
        conn.close()
    return _ok({'session_id': session_id, 'paper_id': paper_id,
                'score': s['score'], 'total_score': s['total_score'],
                'graded_count': graded_count,
                'failed_count': failed_count,
                'grading_disclaimer': AI_GRADING_DISCLAIMER,
                'items': results})
