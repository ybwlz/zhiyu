# -*- coding: utf-8 -*-
"""成长体系接口（P2-27）：
- GET /api/achievements：惰性结算并返回全部徽章状态；newly 是本次新达成的档位
  （只含本次 INSERT 成功的行，前端据此弹一次轻提示，重复打开不再弹）。
- GET /api/stats/compare：本周 vs 上周（阅读篇数 / 阅读分钟 / 新增笔记 / 复习完成）。
"""
from flask import Blueprint, jsonify

from db import get_conn
from auth import require_login
from achievements import settle_achievements, week_compare

bp = Blueprint('achievements', __name__)


@bp.route('/api/achievements', methods=['GET'])
@require_login
def list_achievements(user):
    try:
        conn = get_conn()
        try:
            items, newly = settle_achievements(conn, user['id'])
        finally:
            conn.close()
        total_tiers = sum(len(a['tiers']) for a in items)
        earned_tiers = sum(a['tier'] for a in items)
        return jsonify({'achievements': items, 'newly': newly,
                        'earned_tiers': earned_tiers, 'total_tiers': total_tiers})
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
