# -*- coding: utf-8 -*-
"""AI 助手宠物（2026-12-11 yao 拍板提前做）：抽象光晕陪伴体，
不是卡通吉祥物——前端只画光点与光晕，成长表现为亮度与光晕形态。

后端只存成长值与喂养记录，不碰任何核心数据：
- pet_state：一人一行，growth 成长值；outfit 是商城装扮预留字段
  （本版不做装扮购买，恒为空串）。
- pet_feed_log：喂养流水，(user_id, source, ref_key) 唯一，
  同一件事只喂一次（专注会话 id / 计划 id / 签到日期做 ref_key）。
- 喂养来源：专注完成、计划完成（plans_routes 里同事务调用
  feed_pet）、每日签到（POST /api/pet/checkin，一天一次）。
- 阶段阈值：成长值 <100 幼年，100-299 成长，>=300 成熟。
"""
from datetime import date

from flask import Blueprint, jsonify

from db import get_conn
from auth import require_login

bp = Blueprint('pet', __name__)

STAGE_THRESHOLDS = (100, 300)  # 幼年→成长→成熟
FEED_AMOUNTS = {'checkin': 5, 'focus': 10, 'focus_long': 15, 'plan': 15}
SOURCE_LABELS = {'checkin': '每日签到', 'focus': '完成专注', 'plan': '完成计划'}


def stage_of(growth):
    if growth >= STAGE_THRESHOLDS[1]:
        return 3
    if growth >= STAGE_THRESHOLDS[0]:
        return 2
    return 1


def _ensure_state(cur, user_id):
    cur.execute("INSERT IGNORE INTO pet_state (user_id) VALUES (%s)", (user_id,))
    cur.execute("SELECT * FROM pet_state WHERE user_id=%s", (user_id,))
    return cur.fetchone()


def feed_pet(cur, user_id, source, amount, ref_key):
    """同事务喂养：流水唯一键挡重复，喂上了才加成长值。
    返回实际喂到的成长值（重复喂返回 0）。调用方负责 commit。
    宠物表不存在等异常不许拖垮专注/计划主流程——调用方包 try。"""
    _ensure_state(cur, user_id)
    cur.execute(
        "INSERT IGNORE INTO pet_feed_log (user_id, source, amount, ref_key) "
        "VALUES (%s, %s, %s, %s)", (user_id, source, amount, str(ref_key)))
    if cur.rowcount == 0:
        return 0
    cur.execute("UPDATE pet_state SET growth=growth+%s WHERE user_id=%s",
                (amount, user_id))
    return amount


def _shape(cur, user_id):
    state = _ensure_state(cur, user_id)
    growth = int(state['growth'] or 0)
    stage = stage_of(growth)
    next_at = None
    if stage == 1:
        next_at = STAGE_THRESHOLDS[0]
    elif stage == 2:
        next_at = STAGE_THRESHOLDS[1]
    cur.execute(
        "SELECT source, amount, CAST(created_at AS CHAR) AS created_at "
        "FROM pet_feed_log WHERE user_id=%s ORDER BY id DESC LIMIT 30",
        (user_id,))
    logs = [{'source': r['source'],
             'label': SOURCE_LABELS.get(r['source'], r['source']),
             'amount': int(r['amount']),
             'created_at': r['created_at']} for r in cur.fetchall()]
    cur.execute(
        "SELECT COUNT(*) AS c FROM pet_feed_log WHERE user_id=%s "
        "AND source='checkin' AND ref_key=%s",
        (user_id, date.today().isoformat()))
    checked_today = int(cur.fetchone()['c'] or 0) > 0
    return {'growth': growth, 'stage': stage, 'next_stage_at': next_at,
            'outfit': state.get('outfit') or '',
            'checked_in_today': checked_today, 'logs': logs}


@bp.route('/api/pet', methods=['GET'])
@require_login
def pet_state(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'pet': data})


@bp.route('/api/pet/checkin', methods=['POST'])
@require_login
def pet_checkin(user=None):
    """每日签到喂养：一天一次，重复签到不重复喂。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            fed = feed_pet(cur, user['id'], 'checkin',
                           FEED_AMOUNTS['checkin'], date.today().isoformat())
            data = _shape(cur, user['id'])
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True, 'fed': fed, 'pet': data})
