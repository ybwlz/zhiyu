# -*- coding: utf-8 -*-
"""知屿币商城补充接口（P1-17）：商品走后端配置、兑换记录。
- GET /api/mall/goods：上架中的商品（mall_goods 表；表为空时回退到与旧版
  MALL_GOODS 完全一致的 3 件硬编码商品，保证页面永不挂）。
- GET /api/mall/exchanges：当前登录用户的兑换记录。兑换流水一直写在
  point_logs 里（reason=exchange_ai_quota/exchange_badge/exchange_pin），
  这里按 reason 映射回商品（3 件商品 type 各不相同，不会串）。
  注意：point_logs 没记 doc_id，置顶类记录不显示具体是哪篇笔记，只显示
  “笔记置顶 24h”；要精确到商品 id/笔记 id，需另建 mall_exchanges 表并
  在 exchange 流程里多写一行（后续小改动，不在本轮范围）。
商品没有库存概念（AI 额度/置顶/徽章都是虚拟权益，不限量），所以不编库存数；
image 为空时前端用暖纸纯色底 + 衬线首字兜底，不用假图。
"""
from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login

bp = Blueprint('mall', __name__)

# 与旧版 MALL_GOODS（misc_routes.py）完全一致的 3 件商品，仅作表为空时的回退。
# id/cost/type/value 必须与 MALL_GOODS 对上，否则 /api/mall/exchange 认不到。
FALLBACK_GOODS = [
    {'id': 1, 'name': 'AI 助手额度 ×5', 'desc': '额外 5 次 DeepSeek 智能问答额度',
     'cost': 100, 'type': 'ai_quota', 'value': 5, 'icon': 'bot', 'image': None},
    {'id': 2, 'name': '笔记广场置顶 24h', 'desc': '让你的公开笔记在广场顶部展示一天',
     'cost': 200, 'type': 'pin', 'value': 1, 'icon': 'pin', 'image': None},
    {'id': 3, 'name': '专属徽章·学霸', 'desc': '个人主页永久展示「学霸」徽章',
     'cost': 500, 'type': 'badge', 'value': 1, 'icon': 'award', 'image': None},
]

# reason -> (type, 兜底商品名, 兜底 icon, 兜底 goods_id, 到账状态文案)
EXCHANGE_REASONS = {
    'exchange_ai_quota': ('ai_quota', 'AI 助手额度 ×5', 'bot', 1, '已到账'),
    'exchange_badge': ('badge', '专属徽章·学霸', 'award', 3, '已佩戴'),
    'exchange_pin': ('pin', '笔记广场置顶 24h', 'pin', 2, '已置顶 24h'),
}


def _goods_from_db(cur):
    """读 mall_goods 表；表空返回 None（调用方回退硬编码）。"""
    try:
        cur.execute(
            """SELECT id, name, `desc`, cost, type, value, icon, image
               FROM mall_goods WHERE active=1 ORDER BY sort_order, id""")
        rows = cur.fetchall()
    except Exception:
        return None
    if not rows:
        return None
    return [{
        'id': r['id'], 'name': r['name'], 'desc': r['desc'] or '',
        'cost': r['cost'], 'type': r['type'], 'value': r['value'] or 0,
        'icon': r['icon'] or '', 'image': r['image'] or None,
    } for r in rows]


@bp.route('/api/mall/goods', methods=['GET'])
def mall_goods():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            goods = _goods_from_db(cur)
        return jsonify(goods if goods is not None else FALLBACK_GOODS)
    finally:
        conn.close()


@bp.route('/api/mall/exchanges', methods=['GET'])
@require_login
def mall_exchanges(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            goods = _goods_from_db(cur)
            by_type = {}
            if goods:
                for g in goods:
                    by_type[g['type']] = g
            cur.execute(
                """SELECT id, delta, reason, CAST(created_at AS CHAR) AS created_at
                   FROM point_logs
                   WHERE user_id=%s AND reason IN ('exchange_ai_quota','exchange_badge','exchange_pin')
                   ORDER BY created_at DESC, id DESC LIMIT 50""",
                (user['id'],))
            rows = cur.fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        gtype, fb_name, fb_icon, fb_id, status = EXCHANGE_REASONS.get(
            r['reason'], ('', r['reason'], '', 0, '已完成'))
        g = by_type.get(gtype) if gtype else None
        out.append({
            'id': r['id'],
            'goods_id': g['id'] if g else fb_id,
            'goods_name': g['name'] if g else fb_name,
            'goods_icon': g['icon'] if g else fb_icon,
            'goods_type': gtype,
            'cost': -r['delta'],
            'status': status,
            'created_at': r['created_at'],
        })
    return jsonify(out)
