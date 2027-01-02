# -*- coding: utf-8 -*-
"""知屿币商城（第一版，2026-12-11 yao 拍板提前做）。

规则数字全是下面配置常量，yao 后改只动这里：
- 赚币：每日签到 10；专注满 25 分钟 20（每日封顶 60，防刷）；
  发布公开笔记 30（每日封顶 90）；笔记被收藏 5/篇（每日封顶 50）。
  专注/发布/被收藏钩子在 plans_routes/docs_routes/notes_routes，
  数字从这里 import，不各写一份。
- 花币：AI 额度 100、置顶 24h 200、徽章 500（旧三件，权益真生效）；
  头像框 300/800、主题皮肤 500/800/1000、存储扩容 1GB·30天 1000；
  导航栏样式 500/800/800/1000（2026-12-30 yao：墨滴相连等四款
  原创样式进商城，兑换后装备、底部导航真换形态，设置里可切换）。
  纯虚拟，无真钱充值。
权益真生效口径：头像框写 users.avatar_frame 并在资料接口回；
主题皮肤购买后在设置里解锁（前端按 my-items 判锁，equip 接口校验拥有）；
导航栏样式同理（sku nav_style:<样式id>，equip 校验拥有，经典款免费
不占拥有记录，equip nav_style:classic 直接放行）；
扩容真加 user_quota.limit_bytes，到期懒回收（home/buy 时查过期行扣回）；
置顶走既有 pinned_until。做不到真生效的不上架。
购买幂等：mall_orders(user_id, idempotency_key) 唯一，重复请求回原结果不重扣。
"""
from datetime import datetime, timedelta

from flask import Blueprint, request, jsonify

from db import get_conn
from auth import require_login
from quota import ensure_quota_row
from resource_read import use_resources
from resource_write import use_resources_write
from utils import grant_points

bp = Blueprint('mall', __name__)

# ── 规则配置（yao 后改数字只动这里）──
EARN_CHECKIN = 10
EARN_FOCUS_25MIN = 20
EARN_FOCUS_DAILY_CAP = 60
EARN_PUBLISH = 30
EARN_PUBLISH_DAILY_CAP = 90
EARN_FAVORITED = 5
EARN_FAVORITED_DAILY_CAP = 50
STORAGE_EXPAND_BYTES = 1024 * 1024 * 1024  # 1GB
STORAGE_EXPAND_DAYS = 30

# 商品目录：id 与旧 MALL_GOODS 对齐（1/2/3 不动），新品 4 起。
# sku 是权益标识：avatar_frame:<名> / theme:<主题id> / nav_style:<样式id> / storage_1gb。
CATALOG = [
    {'id': 1, 'sku': 'ai_quota_5', 'name': 'AI 助手额度 ×5', 'name_en': 'AI assistant credits ×5',
     'desc': '额外 5 次智能问答额度', 'desc_en': '5 extra AI Q&A credits',
     'cost': 100, 'type': 'ai_quota', 'value': 5, 'icon': 'bot', 'sort_order': 1},
    {'id': 2, 'sku': 'pin_24h', 'name': '笔记置顶 24 小时', 'name_en': 'Pin a note for 24 hours',
     'desc': '选一篇公开笔记，在广场顶部展示一天',
     'desc_en': 'Pick a public note to feature at the top of the Square for a day',
     'cost': 200, 'type': 'pin', 'value': 1, 'icon': 'pin', 'sort_order': 2},
    {'id': 4, 'sku': 'avatar_frame:bronze', 'name': '头像框 · 铜棕', 'name_en': 'Avatar frame · Bronze',
     'desc': '头像外圈一圈铜棕细线', 'desc_en': 'A thin bronze ring around your avatar',
     'cost': 300, 'type': 'avatar_frame', 'value': 0, 'icon': 'frame', 'sort_order': 3},
    {'id': 3, 'sku': 'badge:scholar', 'name': '专属徽章 · 学霸', 'name_en': 'Exclusive badge · Top Scholar',
     'desc': '个人主页展示「学霸」徽章', 'desc_en': 'Show the "Top Scholar" badge on your profile',
     'cost': 500, 'type': 'badge', 'value': 1, 'icon': 'award', 'sort_order': 4},
    {'id': 6, 'sku': 'theme:forest', 'name': '主题 · 墨绿', 'name_en': 'Theme · Ink Green',
     'desc': '深绿底、米白字，夜里看书不刺眼',
     'desc_en': 'Deep green with cream text — easy on the eyes at night',
     'cost': 500, 'type': 'theme', 'value': 0, 'icon': 'palette', 'sort_order': 5},
    {'id': 5, 'sku': 'avatar_frame:gold', 'name': '头像框 · 鎏金', 'name_en': 'Avatar frame · Gilded',
     'desc': '头像外圈双层金线', 'desc_en': 'Double gold rings around your avatar',
     'cost': 800, 'type': 'avatar_frame', 'value': 0, 'icon': 'frame', 'sort_order': 6},
    {'id': 7, 'sku': 'theme:sunset', 'name': '主题 · 晚霞', 'name_en': 'Theme · Sunset Glow',
     'desc': '暖橙底、深棕字', 'desc_en': 'Warm orange with deep brown text',
     'cost': 800, 'type': 'theme', 'value': 0, 'icon': 'palette', 'sort_order': 7},
    {'id': 8, 'sku': 'theme:deepsea', 'name': '主题 · 深海', 'name_en': 'Theme · Deep Sea',
     'desc': '深蓝底、浅蓝字', 'desc_en': 'Deep blue with pale blue text',
     'cost': 1000, 'type': 'theme', 'value': 0, 'icon': 'palette', 'sort_order': 8},
    {'id': 9, 'sku': 'storage_1gb', 'name': '存储扩容 1GB · 30 天', 'name_en': 'Storage +1GB · 30 days',
     'desc': '文件空间多 1GB，一个月', 'desc_en': '1GB more file space for a month',
     'cost': 1000, 'type': 'storage', 'value': 0, 'icon': 'storage', 'sort_order': 9},
    # 导航栏样式（2026-12-30）：定价对齐现有权益档（主题 500/800/1000、
    # 头像框 300/800）——浮岛 500 入门、墨滴相连/伸缩标签 800、聚光追踪 1000。
    {'id': 10, 'sku': 'nav_style:floating_island', 'name': '导航栏 · 浮岛',
     'name_en': 'Nav bar · Floating Island',
     'desc': '底栏浮成一座小岛，选中项带名字',
     'desc_en': 'The bottom bar floats like an island, with the selected item named',
     'cost': 500, 'type': 'nav_style', 'value': 0, 'icon': 'nav', 'sort_order': 10},
    {'id': 11, 'sku': 'nav_style:ink_link', 'name': '导航栏 · 墨滴相连',
     'name_en': 'Nav bar · Ink Link',
     'desc': '一滴墨在五个入口间流动相连',
     'desc_en': 'A drop of ink flows between the five entries, linking them',
     'cost': 800, 'type': 'nav_style', 'value': 0, 'icon': 'nav', 'sort_order': 11},
    {'id': 12, 'sku': 'nav_style:stretch_label', 'name': '导航栏 · 伸缩标签',
     'name_en': 'Nav bar · Stretch Label',
     'desc': '选中项伸展开露出名字，其余只留图标',
     'desc_en': 'The selected item stretches to show its name; the rest stay as icons',
     'cost': 800, 'type': 'nav_style', 'value': 0, 'icon': 'nav', 'sort_order': 12},
    {'id': 13, 'sku': 'nav_style:spotlight', 'name': '导航栏 · 聚光追踪',
     'name_en': 'Nav bar · Spotlight',
     'desc': '深墨底栏，一束光追着选中项走',
     'desc_en': 'A deep-ink bar with a beam of light following the selected item',
     'cost': 1000, 'type': 'nav_style', 'value': 0, 'icon': 'nav', 'sort_order': 13},
]
CATALOG_BY_ID = {g['id']: g for g in CATALOG}
CATALOG_BY_SKU = {g['sku']: g for g in CATALOG}
# 可重复买的类型（其余买过即拥有、不可重复扣）
REPEATABLE_TYPES = {'ai_quota', 'pin', 'storage'}

REASON_LABELS = {
    'checkin': '每日签到', 'focus_done': '专注奖励', 'note_published': '发布笔记',
    'note_favorited': '笔记被收藏', 'note_liked': '笔记被点赞',
    'note_commented': '发表评论', 'note_received_comment': '收到评论',
    'note_rating': '笔记评分', 'note_shared': '笔记被分享', 'read': '阅读奖励',
    'first_comment': '首次评论', 'redeem_code': '兑换码', 'admin_grant': '管理员发放',
    'admin_deduct': '管理员扣除',
    'note_buy': '购买笔记', 'note_sold': '笔记售出',
    'achievement': '成就奖励', 'exchange_ai_quota': '买 AI 额度', 'exchange_pin': '买置顶',
    'exchange_badge': '买徽章', 'mall_buy': '商城购买',
}
_PET_NAMES = {'pixel_cat': ('团团', 'Tuantuan'), 'pixel_moss': ('青青', 'Qingqing'),
              'cartoon_moss': ('茸茸', 'Rongrong'), 'ink_drop': ('阿玄', 'Axuan'),
              'book_page': ('小卷', 'Xiaojuan'), 'night_lamp': ('耀', 'Yao')}


def reason_label(reason):
    """流水原因说人话：宠物解锁存 pet_unlock:<species> 带后缀，
    精确查表查不到、以前显泛称「知屿币变动」；六走带上宠物名，
    与商城购买带商品名同一口径。"""
    if str(reason or '').startswith('pet_unlock:'):
        name = _PET_NAMES.get(str(reason)[len('pet_unlock:'):], ('', ''))[0]
        return f'解锁宠物 · {name}' if name else '解锁宠物'
    if str(reason or '').startswith('mall_buy:'):
        # 流水带 sku（五走）：账单说清买的哪件，不再三条「商城购买」
        g = CATALOG_BY_SKU.get(str(reason)[len('mall_buy:'):])
        return f"买{g['name']}" if g else '商城购买'
    return REASON_LABELS.get(reason, '知屿币变动')


def reason_label_en(reason):
    if str(reason or '').startswith('pet_unlock:'):
        name = _PET_NAMES.get(str(reason)[len('pet_unlock:'):], ('', ''))[1]
        return f'Unlocking {name}' if name else 'Unlocking a pet'
    if str(reason or '').startswith('mall_buy:'):
        g = CATALOG_BY_SKU.get(str(reason)[len('mall_buy:'):])
        return f"Buying {g['name_en']}" if g else 'Shop purchase'
    return REASON_LABELS_EN.get(reason, 'Zhiyu coin change')


# 英文账单标签（2026-12-31 双语下发；与 REASON_LABELS 同键，新增字段
# label_en 向后兼容，App 不读不受影响）
REASON_LABELS_EN = {
    'checkin': 'Daily check-in', 'focus_done': 'Focus reward',
    'note_published': 'Publishing a note',
    'note_favorited': 'Your note gets saved',
    'note_liked': 'Your note gets liked',
    'note_commented': 'Posting a comment',
    'note_received_comment': 'Comment received',
    'note_rating': 'Note rating', 'note_shared': 'Your note gets shared',
    'read': 'Reading reward', 'first_comment': 'First comment',
    'redeem_code': 'Redeem code', 'admin_grant': 'Granted by an admin',
    'admin_deduct': 'Deducted by an admin',
    'note_buy': 'Buying a note', 'note_sold': 'Note sold',
    'achievement': 'Achievement reward',
    'exchange_ai_quota': 'Buying AI credits', 'exchange_pin': 'Buying a pin',
    'exchange_badge': 'Buying a badge', 'mall_buy': 'Shop purchase',
}


def _goods_from_db(cur):
    try:
        cur.execute(
            """SELECT id, name, `desc`, cost, type, value, icon, image, sku
               FROM mall_goods WHERE active=1 ORDER BY sort_order, id""")
        rows = cur.fetchall()
        if not rows:
            # 表里有商品但全被管理员下架：真空架，不回退内置目录
            cur.execute("SELECT COUNT(*) AS c FROM mall_goods")
            if (cur.fetchone() or {}).get('c'):
                return []
    except Exception:
        return None
    if not rows:
        return None
    out = []
    for r in rows:
        g = dict(CATALOG_BY_ID.get(r['id'], {}))
        # 管理员改过的名字/描述是用户内容，不译：与内置目录不一致就清掉
        # 对应 *_en，前端回退原文，不张冠李戴（2026-12-31）
        if r['name'] != g.get('name'):
            g['name_en'] = ''
        if (r['desc'] or '') != g.get('desc'):
            g['desc_en'] = ''
        g.update({'id': r['id'], 'name': r['name'], 'desc': r['desc'] or '',
                  'cost': r['cost'], 'type': r['type'], 'value': r['value'] or 0,
                  'icon': r['icon'] or '', 'image': r['image'] or None,
                  'sku': r.get('sku') or g.get('sku', '')})
        out.append(g)
    return out


def _catalog(cur):
    goods = _goods_from_db(cur)
    # None=表不可用才回退内置目录；[]=管理员把商品全下架，真空架
    return goods if goods is not None else [dict(g, image=None) for g in CATALOG]


def _owned_skus(cur, user_id):
    try:
        cur.execute(
            """SELECT sku FROM user_items
               WHERE user_id=%s AND (expires_at IS NULL OR expires_at > NOW())""",
            (user_id,))
        return {r['sku'] for r in cur.fetchall()}
    except Exception:
        return set()


def _reclaim_expired_storage(cur, user_id):
    """扩容到期懒回收：过期未回收行扣回 limit_bytes 并标记。"""
    try:
        cur.execute(
            """SELECT id FROM user_items WHERE user_id=%s AND sku='storage_1gb'
               AND expires_at IS NOT NULL AND expires_at <= NOW() AND reclaimed=0""",
            (user_id,))
        rows = cur.fetchall()
    except Exception:
        return
    for r in rows:
        ensure_quota_row(cur, user_id)
        cur.execute(
            "UPDATE user_quota SET limit_bytes = GREATEST(limit_bytes - %s, 0) WHERE user_id=%s",
            (STORAGE_EXPAND_BYTES, user_id))
        cur.execute("UPDATE user_items SET reclaimed=1 WHERE id=%s", (r['id'],))


def _balance(cur, user_id):
    cur.execute("SELECT points FROM users WHERE id=%s", (user_id,))
    row = cur.fetchone()
    return int(row['points'] or 0) if row else 0


@bp.route('/api/mall/goods', methods=['GET'])
def mall_goods():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            return jsonify(_catalog(cur))
    finally:
        conn.close()


@bp.route('/api/mall/home', methods=['GET'])
@require_login
def mall_home(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _reclaim_expired_storage(cur, user['id'])
            conn.commit()
            goods = _catalog(cur)
            owned = _owned_skus(cur, user['id'])
            cur.execute(
                """SELECT COUNT(*) AS c FROM point_logs
                   WHERE user_id=%s AND reason='checkin' AND DATE(created_at)=CURDATE()""",
                (user['id'],))
            checked = cur.fetchone()['c'] > 0
            cur.execute("SELECT avatar_frame, badge FROM users WHERE id=%s", (user['id'],))
            me = cur.fetchone() or {}
            balance = _balance(cur, user['id'])
        for g in goods:
            g['owned'] = g['sku'] in owned or (
                g['type'] == 'badge' and me.get('badge')
                and g['sku'].split(':', 1)[-1] == me.get('badge')) or (
                g['type'] == 'avatar_frame' and me.get('avatar_frame')
                and g['sku'].split(':', 1)[-1] == me.get('avatar_frame'))
            g['equipped'] = (
                (g['type'] == 'avatar_frame' and me.get('avatar_frame') == g['sku'].split(':', 1)[-1])
                or (g['type'] == 'badge' and bool(me.get('badge'))
                    and g['sku'].split(':', 1)[-1] == me.get('badge')))
        return jsonify({
            'balance': balance, 'checked_in_today': checked,
            'checkin_reward': EARN_CHECKIN, 'goods': goods,
            'avatar_frame': me.get('avatar_frame'), 'badge': me.get('badge'),
            'earn_rules': [
                {'name': '每日签到', 'name_en': 'Daily check-in',
                 'amount': EARN_CHECKIN, 'cap': EARN_CHECKIN},
                {'name': '专注满 25 分钟', 'name_en': 'Focus for 25 minutes',
                 'amount': EARN_FOCUS_25MIN, 'cap': EARN_FOCUS_DAILY_CAP},
                {'name': '发布公开笔记', 'name_en': 'Publish a public note',
                 'amount': EARN_PUBLISH, 'cap': EARN_PUBLISH_DAILY_CAP},
                {'name': '笔记被收藏', 'name_en': 'Your note gets saved',
                 'amount': EARN_FAVORITED, 'cap': EARN_FAVORITED_DAILY_CAP},
            ]})
    finally:
        conn.close()


@bp.route('/api/mall/checkin', methods=['POST'])
@require_login
def mall_checkin(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE id=%s FOR UPDATE", (user['id'],))
            cur.fetchone()
            cur.execute(
                """SELECT COUNT(*) AS c FROM point_logs
                   WHERE user_id=%s AND reason='checkin' AND DATE(created_at)=CURDATE()
                   """, (user['id'],))
            if cur.fetchone()['c'] > 0:
                return jsonify({'error': '今天已经签过了'}), 400
            grant_points(conn, user['id'], EARN_CHECKIN, 'checkin')
            balance = _balance(cur, user['id'])
        conn.commit()
        return jsonify({'success': True, 'amount': EARN_CHECKIN, 'balance': balance})
    finally:
        conn.close()


@bp.route('/api/mall/buy', methods=['POST'])
@require_login
def mall_buy(user=None):
    data = request.get_json(silent=True) or {}
    try:
        goods_id = int(data.get('goods_id') or 0)
    except (TypeError, ValueError):
        goods_id = 0
    idem = str(data.get('idempotency_key') or '').strip()[:64] or None
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            goods = {g['id']: g for g in _catalog(cur)}.get(goods_id)
            if not goods:
                return jsonify({'error': '商品不存在'}), 404
            cur.execute("SELECT points, badge, avatar_frame FROM users WHERE id=%s FOR UPDATE", (user['id'],))
            me = cur.fetchone()
            if idem:
                cur.execute(
                    "SELECT goods_id, cost FROM mall_orders WHERE user_id=%s AND idempotency_key=%s",
                    (user['id'], idem))
                prev = cur.fetchone()
                if prev:
                    if prev['goods_id'] != goods_id:
                        # 同一幂等键买了另一件（五走实测）：回 duplicate
                        # 成功是假成功——东西没到账。明说冲突、不扣币。
                        return jsonify({'error': '这笔兑换和上一笔对不上，'
                                        '没有扣币，刷新商城再试一次'}), 409
                    if goods['type'] == 'pin':
                        # 同键换一篇笔记：那篇没置顶，回成功是假成功。
                        # 请求的这篇正在置顶中才算原单的重复重试。
                        try:
                            doc_id = int(data.get('doc_id') or 0)
                        except (TypeError, ValueError):
                            doc_id = 0
                        tbl = 'resources' if use_resources() else 'docs'
                        extra = ' AND deleted_at IS NULL' if tbl == 'resources' else ''
                        cur.execute(f"SELECT pinned_until FROM {tbl} WHERE id=%s{extra}", (doc_id,))
                        doc = cur.fetchone()
                        pinned = bool(doc and doc.get('pinned_until')
                                      and str(doc['pinned_until'])[:19] > datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
                        if not pinned:
                            return jsonify({'error': '这笔置顶和上一笔对不上，'
                                            '没有扣币，刷新商城再试一次'}), 409
                    return jsonify({'success': True, 'duplicate': True,
                                    'balance': _balance(cur, user['id'])})
            _reclaim_expired_storage(cur, user['id'])
            if goods['type'] not in REPEATABLE_TYPES and goods['sku'] in _owned_skus(cur, user['id']):
                return jsonify({'error': '已经拥有了，不用重复买'}), 400
            if goods['type'] == 'badge' and me.get('badge'):
                return jsonify({'error': '已经拥有了，不用重复买'}), 400
            # 老数据戴着的头像框可能没有拥有记录（home 显示已拥有），
            # 不挡的话同一只框能再花一遍币（六走实测）
            if (goods['type'] == 'avatar_frame' and me.get('avatar_frame')
                    and goods['sku'].split(':', 1)[-1] == me.get('avatar_frame')):
                return jsonify({'error': '已经拥有了，不用重复买'}), 400
            if int(me['points'] or 0) < goods['cost']:
                return jsonify({'error': f"知屿币不够，还差 {goods['cost'] - int(me['points'] or 0)}，签到/专注/发布笔记都能赚"}), 400
            expires = None
            if goods['type'] == 'pin':
                try:
                    doc_id = int(data.get('doc_id') or 0)
                except (TypeError, ValueError):
                    doc_id = 0
                if not doc_id:
                    return jsonify({'error': '请选择要置顶的笔记'}), 400
                tbl = 'resources' if use_resources() else 'docs'
                extra = ' AND deleted_at IS NULL' if tbl == 'resources' else ''
                cur.execute(f"SELECT user_id, visibility, pinned_until FROM {tbl} WHERE id=%s{extra}", (doc_id,))
                doc = cur.fetchone()
                if not doc:
                    return jsonify({'error': '笔记不存在'}), 404
                if doc['user_id'] != user['id']:
                    return jsonify({'error': '只能置顶自己的笔记'}), 403
                if doc['visibility'] != 'public':
                    return jsonify({'error': '只能置顶公开笔记'}), 400
                if doc.get('pinned_until') and str(doc['pinned_until'])[:19] > datetime.now().strftime('%Y-%m-%d %H:%M:%S'):
                    return jsonify({'error': '该笔记已在置顶中'}), 400
                wtbl = 'resources' if use_resources_write() else 'docs'
                wextra = ' AND deleted_at IS NULL' if wtbl == 'resources' else ''
                cur.execute(f"UPDATE {wtbl} SET pinned_until = NOW() + INTERVAL 24 HOUR WHERE id=%s{wextra}", (doc_id,))
            elif goods['type'] == 'ai_quota':
                cur.execute("UPDATE users SET ai_quota_bonus = ai_quota_bonus + %s WHERE id=%s",
                            (goods['value'], user['id']))
            elif goods['type'] == 'badge':
                cur.execute("UPDATE users SET badge=%s WHERE id=%s",
                            (goods['sku'].split(':', 1)[-1], user['id']))
            elif goods['type'] == 'storage':
                ensure_quota_row(cur, user['id'])
                cur.execute("UPDATE user_quota SET limit_bytes = limit_bytes + %s WHERE user_id=%s",
                            (STORAGE_EXPAND_BYTES, user['id']))
                expires = datetime.now() + timedelta(days=STORAGE_EXPAND_DAYS)
            # 扣币 + 记账 + 拥有记录 + 订单（幂等）
            reason = {'ai_quota': 'exchange_ai_quota', 'pin': 'exchange_pin',
                      'badge': 'exchange_badge'}.get(
                          goods['type'], f"mall_buy:{goods['sku']}")
            grant_points(conn, user['id'], -goods['cost'], reason)
            if goods['type'] not in ('ai_quota', 'pin'):
                cur.execute(
                    """INSERT INTO user_items (user_id, goods_id, sku, expires_at)
                       VALUES (%s, %s, %s, %s)""",
                    (user['id'], goods['id'], goods['sku'], expires))
            if goods['type'] == 'avatar_frame':
                cur.execute("UPDATE users SET avatar_frame=%s WHERE id=%s",
                            (goods['sku'].split(':', 1)[-1], user['id']))
            cur.execute(
                """INSERT INTO mall_orders (user_id, goods_id, sku, cost, idempotency_key)
                   VALUES (%s, %s, %s, %s, %s)""",
                (user['id'], goods['id'], goods['sku'], goods['cost'], idem))
            balance = _balance(cur, user['id'])
        conn.commit()
        return jsonify({'success': True, 'balance': balance, 'sku': goods['sku'],
                        'expires_at': expires.strftime('%Y-%m-%d %H:%M:%S') if expires else None})
    finally:
        conn.close()


@bp.route('/api/mall/equip', methods=['POST'])
@require_login
def mall_equip(user=None):
    """佩戴/使用已拥有的头像框、主题或导航栏样式。sku 传空字符串 = 摘下头像框。"""
    data = request.get_json(silent=True) or {}
    sku = str(data.get('sku') or '').strip()
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            if sku == '':
                cur.execute("UPDATE users SET avatar_frame=NULL WHERE id=%s", (user['id'],))
                conn.commit()
                return jsonify({'success': True, 'avatar_frame': None})
            if sku == 'nav_style:classic':
                # 经典导航免费：换回经典不查拥有记录。
                return jsonify({'success': True, 'nav_style': 'classic'})
            if sku not in _owned_skus(cur, user['id']):
                # 老数据正在戴的徽章/头像框可能没有拥有记录：戴着的
                # 本身就是拥有证明，再点装备不该报还没有（四走实测）
                cur.execute("SELECT avatar_frame, badge FROM users WHERE id=%s",
                            (user['id'],))
                me = cur.fetchone() or {}
                worn = (sku == f"badge:{me.get('badge')}"
                        or sku == f"avatar_frame:{me.get('avatar_frame')}")
                if not worn:
                    return jsonify({'error': '还没有这个物品'}), 403
            if sku.startswith('avatar_frame:'):
                frame = sku.split(':', 1)[-1]
                cur.execute("UPDATE users SET avatar_frame=%s WHERE id=%s", (frame, user['id']))
                conn.commit()
                return jsonify({'success': True, 'avatar_frame': frame})
            if sku.startswith('theme:'):
                return jsonify({'success': True, 'theme': sku.split(':', 1)[-1]})
            if sku.startswith('nav_style:'):
                return jsonify({'success': True, 'nav_style': sku.split(':', 1)[-1]})
            if sku.startswith('badge:'):
                # 卸下后重戴：拥有记录还在，不重复花钱
                badge = sku.split(':', 1)[-1]
                cur.execute("UPDATE users SET badge=%s WHERE id=%s", (badge, user['id']))
                conn.commit()
                return jsonify({'success': True, 'badge': badge})
            return jsonify({'error': '这个物品不用佩戴'}), 400
    finally:
        conn.close()


@bp.route('/api/mall/badge/unequip', methods=['POST'])
@require_login
def mall_badge_unequip(user=None):
    """卸下徽章：只卸自己的、幂等（没戴也成功），拥有记录保留可重戴不花钱。
    主页/商城展示都读 users.badge，置空即同步消失。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT badge FROM users WHERE id=%s FOR UPDATE", (user['id'],))
            row = cur.fetchone() or {}
            was = row.get('badge')
            if was:
                # 老数据可能只有 users.badge 没有拥有记录：卸下前补记，
                # 不然卸完 owned 变假、重戴要再花 500
                sku = f'badge:{was}'
                if sku not in _owned_skus(cur, user['id']):
                    cur.execute(
                        "INSERT INTO user_items (user_id, goods_id, sku) VALUES (%s, 3, %s)",
                        (user['id'], sku))
                cur.execute("UPDATE users SET badge=NULL WHERE id=%s", (user['id'],))
            conn.commit()
        return jsonify({'success': True, 'badge': None, 'was_equipped': bool(was)})
    finally:
        conn.close()


@bp.route('/api/mall/my-items', methods=['GET'])
@require_login
def mall_my_items(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            _reclaim_expired_storage(cur, user['id'])
            conn.commit()
            cur.execute(
                """SELECT id, goods_id, sku, CAST(expires_at AS CHAR) AS expires_at,
                          CAST(created_at AS CHAR) AS created_at
                   FROM user_items WHERE user_id=%s
                     AND (expires_at IS NULL OR expires_at > NOW())
                   ORDER BY created_at DESC""", (user['id'],))
            items = list(cur.fetchall())
            cur.execute("SELECT avatar_frame, badge FROM users WHERE id=%s", (user['id'],))
            me = cur.fetchone() or {}
            catalog = _catalog(cur)
            names = {g['sku']: g['name'] for g in catalog}
            names_en = {g['sku']: g.get('name_en') or '' for g in catalog}
        # 老数据只有 users.badge/avatar_frame 没有拥有记录时，
        # 我的物品也要看得见、能卸下（四走实测：戴着却不在物品里）
        have = {i['sku'] for i in items}
        for sku in (f"badge:{me.get('badge')}" if me.get('badge') else None,
                    f"avatar_frame:{me.get('avatar_frame')}"
                    if me.get('avatar_frame') else None):
            if sku and sku not in have:
                items.append({'id': 'legacy-' + sku, 'goods_id': 0,
                              'sku': sku, 'expires_at': None,
                              'created_at': None})
        for it in items:
            it['name'] = names.get(it['sku'], it['sku'])
            it['name_en'] = names_en.get(it['sku'], '')
            it['equipped'] = (it['sku'] == f"avatar_frame:{me.get('avatar_frame')}"
                              or it['sku'] == f"badge:{me.get('badge')}")
        return jsonify({'items': items, 'avatar_frame': me.get('avatar_frame'),
                        'badge': me.get('badge')})
    finally:
        conn.close()


@bp.route('/api/mall/bills', methods=['GET'])
@require_login
def mall_bills(user=None):
    # 分页：limit/offset（默认一页 100 兼容旧端，上限 100），has_more 明说还有没有
    try:
        limit = min(max(int(request.args.get('limit') or 100), 1), 100)
    except (TypeError, ValueError):
        limit = 100
    try:
        offset = max(int(request.args.get('offset') or 0), 0)
    except (TypeError, ValueError):
        offset = 0
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, delta, reason, CAST(created_at AS CHAR) AS created_at
                   FROM point_logs WHERE user_id=%s
                   ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s""",
                (user['id'], limit + 1, offset))
            rows = cur.fetchall()
            balance = _balance(cur, user['id'])
        has_more = len(rows) > limit
        rows = rows[:limit]
        for r in rows:
            r['label'] = reason_label(r['reason'])
            r['label_en'] = reason_label_en(r['reason'])
        return jsonify({'balance': balance, 'bills': rows, 'has_more': has_more})
    finally:
        conn.close()

EXCHANGE_REASONS = {
    'exchange_ai_quota': ('ai_quota', 'AI 助手额度 ×5', 'bot', 1, '已到账'),
    'exchange_badge': ('badge', '专属徽章·学霸', 'award', 3, '已佩戴'),
    'exchange_pin': ('pin', '笔记置顶 24 小时', 'pin', 2, '已置顶 24 小时'),
}
EXCHANGE_REASONS_EN = {
    'exchange_ai_quota': ('AI assistant credits ×5', 'Credited'),
    'exchange_badge': ('Exclusive badge · Top Scholar', 'Equipped'),
    'exchange_pin': ('Pin a note for 24 hours', 'Pinned for 24 hours'),
}


@bp.route('/api/mall/exchanges', methods=['GET'])
@require_login
def mall_exchanges(user=None):
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, delta, reason, CAST(created_at AS CHAR) AS created_at
                   FROM point_logs
                   WHERE user_id=%s AND (reason IN ('exchange_ai_quota','exchange_badge','exchange_pin','mall_buy')
                                          OR reason LIKE 'mall_buy:%%')
                   ORDER BY created_at DESC, id DESC LIMIT 50""",
                (user['id'],))
            rows = cur.fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        gtype, fb_name, fb_icon, fb_id, status = EXCHANGE_REASONS.get(
            r['reason'], ('', '商城购买', '', 0, '已完成'))
        name_en, status_en = EXCHANGE_REASONS_EN.get(
            r['reason'], ('Shop purchase', 'Completed'))
        if str(r['reason'] or '').startswith('mall_buy:'):
            g = CATALOG_BY_SKU.get(str(r['reason'])[len('mall_buy:'):])
            if g:
                gtype, fb_name, fb_icon, fb_id = (g['type'], g['name'],
                                                  g['icon'], g['id'])
                name_en, status, status_en = g['name_en'], '已完成', 'Completed'
        out.append({'id': r['id'], 'goods_id': fb_id, 'goods_name': fb_name,
                    'goods_name_en': name_en,
                    'goods_icon': fb_icon, 'goods_type': gtype,
                    'cost': -r['delta'], 'status': status,
                    'status_en': status_en,
                    'created_at': r['created_at']})
    return jsonify(out)
