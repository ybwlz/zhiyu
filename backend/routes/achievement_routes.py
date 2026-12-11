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
        finally:
            conn.close()
        total_tiers = sum(len(a['tiers']) for a in items)
        earned_tiers = sum(a['tier'] for a in items)
        return jsonify({'achievements': items, 'newly': newly,
                        'earned_tiers': earned_tiers, 'total_tiers': total_tiers,
                        'coin_balance': balance, 'claimable_total': claimable,
                        'linkage': LINKAGE})
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500


@bp.route('/api/achievements/claim', methods=['POST'])
@require_login
def claim_achievement(user):
    data = request.get_json(silent=True) or {}
    key = str(data.get('key') or '')
    try:
        tier = int(data.get('tier'))
    except (TypeError, ValueError):
        return jsonify({'ok': False, 'error': 'invalid_tier'}), 400
    conn = get_conn()
    try:
        result = claim_reward(conn, user['id'], key, tier)
    except ValueError:
        return jsonify({'ok': False, 'error': 'invalid_achievement'}), 400
    except LookupError:
        return jsonify({'ok': False, 'error': 'not_earned',
                        'already_claimed': False}), 400
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': 'server_error'}), 500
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
        return jsonify({'error': 'server_error'}), 500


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
        return jsonify({'error': 'server_error'}), 500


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
        return jsonify({'error': 'server_error'}), 500
