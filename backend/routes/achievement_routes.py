# -*- coding: utf-8 -*-
"""成长体系接口（P2-27 + 成就奖励/阅读足迹）：
- GET /api/achievements：惰性结算并返回全部徽章状态（含 category、每档
  reward_coins/reward_state）、coin_balance、claimable_total、linkage 预留；
  newly 是本次新达成的档位（带 reward_coins，前端据此弹一次轻提示）。
- POST /api/achievements/claim {key, tier}：领取知屿币，原子防重复领取。
- GET /api/achievements/rewards：本人奖励流水（pending/claimed）。
- GET /api/reading/footprint?days=182：阅读足迹（heatmap/timeline/series/summary）。
- GET /api/stats/compare：本周 vs 上周（阅读篇数 / 阅读分钟 / 新增笔记 / 复习完成）。
"""
from flask import Blueprint, jsonify, request

from db import get_conn
from auth import require_login
from utils import author_levels, level_for_score
from achievements import (LINKAGE, claim_reward, coin_state, list_rewards,
                          reading_footprint, settle_achievements, week_compare)

bp = Blueprint('achievements', __name__)


@bp.route('/api/achievements', methods=['GET'])
@require_login
def list_achievements(user):
    try:
        conn = get_conn()
        try:
            items, newly = settle_achievements(conn, user['id'])
            balance, claimable = coin_state(conn, user['id'])
            with conn.cursor() as cur:
                level = author_levels(cur, [user['id']]).get(user['id']) \
                    or level_for_score(0)
        finally:
            conn.close()
        total_tiers = sum(len(a['tiers']) for a in items)
        earned_tiers = sum(a['tier'] for a in items)
        return jsonify({'achievements': items, 'newly': newly,
                        'earned_tiers': earned_tiers, 'total_tiers': total_tiers,
                        'coin_balance': balance, 'claimable_total': claimable,
                        'level': level, 'linkage': LINKAGE})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '服务器开小差了，稍后再试'}), 500


@bp.route('/api/achievements/claim', methods=['POST'])
@require_login
def claim_achievement(user):
    data = request.get_json(silent=True) or {}
    key = data.get('key')
    if not isinstance(key, str) or not key:
        return jsonify({'ok': False, 'error': '这个成就不存在，刷新页面再试'}), 400
    raw_tier = data.get('tier')
    # 档位只认整数（数字字符串兼容）：1.9/true 此前被 int() 截成 1 档
    # 直接领了币，参数不对就明说不对
    if isinstance(raw_tier, bool) or not (
            isinstance(raw_tier, int)
            or (isinstance(raw_tier, str) and raw_tier.strip().isdigit())):
        return jsonify({'ok': False, 'error': '这一档不对，刷新页面再试'}), 400
    tier = int(raw_tier)
    conn = get_conn()
    try:
        result = claim_reward(conn, user['id'], key, tier)
    except ValueError:
        return jsonify({'ok': False, 'error': '这个成就不存在，刷新页面再试'}), 400
    except LookupError:
        return jsonify({'ok': False, 'error': '这一档还没达成，先去攒进度吧',
                        'already_claimed': False}), 400
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '服务器开小差了，稍后再试'}), 500
    finally:
        conn.close()
    return jsonify(result)


@bp.route('/api/achievements/rewards', methods=['GET'])
@require_login
def achievement_rewards(user):
    try:
        conn = get_conn()
        try:
            data = list_rewards(conn, user['id'])
        finally:
            conn.close()
        return jsonify(data)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '服务器开小差了，稍后再试'}), 500


@bp.route('/api/reading/footprint', methods=['GET'])
@require_login
def footprint(user):
    try:
        conn = get_conn()
        try:
            data = reading_footprint(conn, user['id'],
                                     request.args.get('days', 182))
        finally:
            conn.close()
        return jsonify(data)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '服务器开小差了，稍后再试'}), 500


@bp.route('/api/stats/compare', methods=['GET'])
@require_login
def stats_compare(user):
    try:
        conn = get_conn()
        try:
            data = week_compare(conn, user['id'])
        finally:
            conn.close()
        return jsonify(data)
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '服务器开小差了，稍后再试'}), 500


@bp.route('/api/reading/history/<int:doc_id>', methods=['DELETE'])
@require_login
def delete_reading_history_one(doc_id, user=None):
    """删一条浏览历史（2026-12-26 遗留组）：删本人 read_logs 里这篇的
    记录，带 ?date=YYYY-MM-DD 只删那一天（足迹时间线按天+篇展示）。
    只删自己的，阅读进度（继续阅读）不动。"""
    date = (request.args.get('date') or '').strip()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if date:
                import re as _re
                if not _re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
                    return jsonify({'error': '日期不对'}), 400
                cur.execute(
                    "DELETE FROM read_logs WHERE user_id=%s AND doc_id=%s "
                    "AND DATE(CONVERT_TZ(created_at,'+00:00','+08:00'))=%s",
                    (user['id'], doc_id, date))
            else:
                cur.execute(
                    "DELETE FROM read_logs WHERE user_id=%s AND doc_id=%s",
                    (user['id'], doc_id))
            deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return jsonify({'ok': True, 'deleted': deleted})


@bp.route('/api/reading/history', methods=['DELETE'])
@require_login
def clear_reading_history(user=None):
    """清空本人全部浏览历史（read_logs），别人的不动，阅读进度不动。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM read_logs WHERE user_id=%s",
                        (user['id'],))
            deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    return jsonify({'ok': True, 'deleted': deleted})
