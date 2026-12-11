# -*- coding: utf-8 -*-
"""隐私开关（2026-12-11）：四项设置存 users 表，接口处真拦截。

- msg_permission: all 所有人 / following 我关注的人 / none 没人
  （following 指「收信人关注了发信人」才放行，与常见私信权限口径一致）
- profile_visibility: all 所有人 / followers 关注我的人 / only_me 仅自己
- follow_list_public: 1 关注/粉丝列表公开，0 只有本人能看
- annotation_default_public: 1 公开笔记上的批注别人可见，
  0 别人看不到（作者本人不受影响；与单篇 docs.hide_annotations 叠加，
  任一关着公开读都返回空）

列由 db.init_db 幂等补齐，迁移记录见
migrations/20261211_privacy_switches.sql。读不到行/列异常时回默认值
（全开 = 改动前行为），不因隐私模块故障把正常功能打挂。
"""

MSG_PERMISSIONS = ('all', 'following', 'none')
PROFILE_VISIBILITIES = ('all', 'followers', 'only_me')

DEFAULTS = {
    'msg_permission': 'all',
    'profile_visibility': 'all',
    'follow_list_public': 1,
    'annotation_default_public': 1,
}


def get_privacy(cur, uid):
    """读某人的四项隐私设置，缺行/非法值回默认值。"""
    out = dict(DEFAULTS)
    try:
        cur.execute(
            "SELECT msg_permission, profile_visibility, follow_list_public,"
            " annotation_default_public FROM users WHERE id=%s", (uid,))
        row = cur.fetchone()
    except Exception:
        return out
    if not row:
        return out
    if row.get('msg_permission') in MSG_PERMISSIONS:
        out['msg_permission'] = row['msg_permission']
    if row.get('profile_visibility') in PROFILE_VISIBILITIES:
        out['profile_visibility'] = row['profile_visibility']
    if row.get('follow_list_public') is not None:
        out['follow_list_public'] = 1 if row['follow_list_public'] else 0
    if row.get('annotation_default_public') is not None:
        out['annotation_default_public'] = \
            1 if row['annotation_default_public'] else 0
    return out


def can_message(cur, sender_id, recipient_id):
    """发信人能否给收信人发私信，返回 (ok, 拒绝文案)。"""
    if sender_id == recipient_id:
        return True, None
    perm = get_privacy(cur, recipient_id)['msg_permission']
    if perm == 'all':
        return True, None
    if perm == 'none':
        return False, '对方不接受私信'
    # following：收信人关注了发信人才放行
    cur.execute(
        "SELECT id FROM follows WHERE follower_id=%s AND followee_id=%s",
        (recipient_id, sender_id))
    if cur.fetchone():
        return True, None
    return False, '对方只接受关注的人发来的私信'


def can_view_profile(cur, viewer_id, uid):
    """viewer 能否看 uid 的主页内容（笔记/收藏/点赞/资料详情）。"""
    if viewer_id and viewer_id == uid:
        return True
    vis = get_privacy(cur, uid)['profile_visibility']
    if vis == 'all':
        return True
    if vis == 'only_me':
        return False
    # followers：关注了 TA 的人能看
    if not viewer_id:
        return False
    cur.execute(
        "SELECT id FROM follows WHERE follower_id=%s AND followee_id=%s",
        (viewer_id, uid))
    return bool(cur.fetchone())


def can_view_follow_list(cur, viewer_id, uid):
    if viewer_id and viewer_id == uid:
        return True
    return bool(get_privacy(cur, uid)['follow_list_public'])
