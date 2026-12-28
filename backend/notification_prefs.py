# -*- coding: utf-8 -*-
"""用户通知偏好：默认全开，用户可在设置里按类关掉。

口径（与 App 通知分类对齐，App 设置目前只有新版本提醒+系统权限，
分类偏好以此为准绳，App 后续接同一接口）：
- like 点赞 / favorite 收藏 / comment 评论、回复与 @提醒 / message 私信 /
  friend_request 好友请求与通过 / updates 更新动态（合集新章、订阅更新、引用）/
  digest 每日摘要。
- 系统通知（admin_notice 站长通知、admin_coins 发币、redeem 兑换成功）
  涉及账号与知屿币，不可关，永远送达。
拦截两层：生成时不生成（notify 与各直插处先问 wants），列表/未读不显
已关类别（旧通知不删，重新打开还在）。
"""
import json

# 类别 -> 该类包含的 notifications.type
CATEGORIES = {
    'like': ('like',),
    'favorite': ('favorite',),
    'comment': ('comment', 'reply', 'mention'),
    'message': ('message',),
    'friend_request': ('friend_request', 'friend_accepted'),
    'follow': ('follow',),
    'updates': ('series_update', 'doc_update', 'doc_cited'),
    'digest': ('digest',),
}
TYPE_TO_CATEGORY = {t: c for c, types in CATEGORIES.items() for t in types}
DEFAULT_PREFS = {c: True for c in CATEGORIES}


def _clean(raw):
    prefs = dict(DEFAULT_PREFS)
    if isinstance(raw, dict):
        for k in CATEGORIES:
            if isinstance(raw.get(k), bool):
                prefs[k] = raw[k]
    return prefs


def get_prefs(cur, user_id):
    """读用户偏好（无记录=默认全开）。表未建时按全开，不拖垮通知主流程。"""
    try:
        cur.execute("SELECT prefs FROM user_notification_prefs WHERE user_id=%s", (user_id,))
        row = cur.fetchone()
    except Exception:
        return dict(DEFAULT_PREFS)
    if not row:
        return dict(DEFAULT_PREFS)
    raw = row['prefs'] if isinstance(row, dict) else row[0]
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = {}
    return _clean(raw)


def wants(cur, user_id, ntype):
    """该用户是否愿意收这类通知。未分类类型（系统通知等）永远送达。"""
    cat = TYPE_TO_CATEGORY.get(ntype)
    if cat is None:
        return True
    return get_prefs(cur, user_id)[cat]


def disabled_types(prefs):
    """已关类别对应的全部 type（列表/未读过滤用）。"""
    return [t for c, types in CATEGORIES.items() if not prefs.get(c, True) for t in types]


def save_prefs(cur, user_id, prefs):
    cur.execute(
        "INSERT INTO user_notification_prefs (user_id, prefs) VALUES (%s, %s) "
        "ON DUPLICATE KEY UPDATE prefs=VALUES(prefs)",
        (user_id, json.dumps(_clean(prefs), ensure_ascii=False)))
