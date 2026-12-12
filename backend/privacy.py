# -*- coding: utf-8 -*-
"""隐私真拦截辅助（batch-next2 打捞 feat/privacy-switches 独有拦截）。

列口径以 main 隐私全面化为准（profile_visible/following_public/
annotations_public/dm_permission，见 migrations/20261211_privacy_settings.sql），
不另建分支那套 msg_permission 等重复列。读不到行/列异常回全开默认。
"""

def _flag(cur, uid, col):
    try:
        cur.execute(f"SELECT {col} FROM users WHERE id=%s", (uid,))
        row = cur.fetchone()
    except Exception:
        return True
    if not row or row.get(col) is None:
        return True
    return bool(row[col])

def annotations_public(cur, uid):
    return _flag(cur, uid, 'annotations_public')

def can_view_profile(cur, viewer_id, uid):
    if viewer_id and viewer_id == uid:
        return True
    return _flag(cur, uid, 'profile_visible')

def can_view_follow_list(cur, viewer_id, uid):
    if viewer_id and viewer_id == uid:
        return True
    return _flag(cur, uid, 'following_public')
