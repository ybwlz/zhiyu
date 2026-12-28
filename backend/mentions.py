# -*- coding: utf-8 -*-
"""@提醒生成侧（2026-12-28 补齐，此前全仓从不生成 mention 通知）。

网页/App 都没有 @ 选人入口，文本里 @昵称/@用户名 原样存；这里按文本解析：
- @用户名：username 全站唯一，精确命中才认；
- @昵称：昵称全站唯一才认，重名不乱发（宁可不提醒，不提醒错人）；
- 不给自己发；同一条内容重复 @ 同一人只一条；单条最多通知 5 人；
- 防刷：同一发送者 1 小时内 mention 通知上限 30 条，超了静默不发
  （内容本身照常发表，不拿提醒失败挡用户发评论/消息）；
- extra 只带定位字段（comment_id / group_id+message_id），绝不带
  内容片段——被提醒者点开去原文看，通知本身不外泄正文；
- 偏好归「评论与回复」类（notification_prefs），关掉不生成。
调用方负责可见性：私密笔记评论不调、群聊传 allowed_ids=群成员、
私信不调（私密会话 @ 第三人不外泄）。
全站无拉黑系统（核真：无 block 表/接口），故无拉黑拦截可做；
已注销/被封账号不通知。
"""
import re

from utils import notify

# @ 后跟非空白、非标点的连续串；中文昵称后常直接跟汉字正文，
# 无法靠标点断词——解析时对每个候选串做最长前缀匹配真实用户。
_TOKEN_RE = re.compile(r'@([^\s@，。！？、；：,.!?;:()（）【】\[\]<>《》"“”\'‘’/\\|#]+)')
MAX_PER_CONTENT = 5
HOURLY_LIMIT = 30


def _candidates(text):
    seen, out = set(), []
    for m in _TOKEN_RE.finditer(text or ''):
        # 邮箱 a@b.com 不是 @人：@ 前紧跟字母数字/._ 时跳过
        if m.start() > 0 and text[m.start() - 1].isascii() and (
                text[m.start() - 1].isalnum()
                or text[m.start() - 1] in '._'):
            continue
        tok = m.group(1)[:64]
        if tok and tok not in seen:
            seen.add(tok)
            out.append(tok)
            # 长文本塞几百个 @：只认前 200 个不同候选，后面多半是刷屏，
            # 也免得前缀集合把 SQL 的 IN 撑爆拖慢发评论/发消息。
            if len(out) >= 200:
                break
    return out


def _resolve(cur, tokens):
    """候选串 → user_id 列表（保序去重）。每个候选串试所有前缀
    （长→短），第一个能唯一命中的前缀算数：先 username 精确，
    再昵称唯一。重名昵称前缀不算命中，继续试更短前缀。"""
    if not tokens:
        return []
    prefixes = set()
    for tok in tokens:
        # 昵称/用户名最长 32 字，前缀试到 40 足够，长串尾巴不用进 SQL
        for i in range(1, min(len(tok), 40) + 1):
            prefixes.add(tok[:i])
    prefixes = list(prefixes)
    ph = ','.join(['%s'] * len(prefixes))
    cur.execute(
        f"SELECT id, username, nickname FROM users "
        f"WHERE (username IN ({ph}) OR nickname IN ({ph})) "
        f"AND cancelled_at IS NULL AND banned=0",
        prefixes + prefixes)
    by_username, by_nickname = {}, {}
    for r in cur.fetchall():
        by_username[r['username']] = r['id']
        by_nickname.setdefault(r['nickname'], []).append(r['id'])
    out = []
    for tok in tokens:
        uid = None
        for i in range(min(len(tok), 40), 0, -1):
            pre = tok[:i]
            # 用户名是 ASCII 串：后面还连着用户名可用字符就不算命中
            # （@alicebob 不能提醒 alice）；昵称中文无词界，允许前缀
            # 命中但至少 2 字（单字昵称须整串相等，防 @不… 误伤）。
            if pre in by_username and (i == len(tok) or not (
                    tok[i].isascii()
                    and (tok[i].isalnum() or tok[i] in '_-'))):
                uid = by_username[pre]
                break
            ids = by_nickname.get(pre) or []
            if len(ids) == 1 and (i == len(tok) or len(pre) >= 2):
                uid = ids[0]
                break
        if uid and uid not in out:
            out.append(uid)
    return out


def notify_mentions(conn, actor_id, text, doc_id=None, extra=None,
                    allowed_ids=None, exclude_ids=()):
    """解析 text 里的 @ 并发 mention 通知，返回实际发送条数。
    allowed_ids 非 None 时只通知集合内的人（群聊=群成员）；
    exclude_ids 里的人已有别的通知（作者 comment/被回复者 reply），不叠。"""
    tokens = _candidates(text)
    if not tokens:
        return 0
    exclude = set(exclude_ids or ()) | {actor_id}
    with conn.cursor() as cur:
        uids = _resolve(cur, tokens)
        uids = [u for u in uids if u not in exclude
                and (allowed_ids is None or u in allowed_ids)]
        if not uids:
            return 0
        cur.execute(
            "SELECT COUNT(*) AS c FROM notifications WHERE actor_id=%s "
            "AND type='mention' AND created_at >= NOW() - INTERVAL 1 HOUR",
            (actor_id,))
        sent_last_hour = (cur.fetchone() or {}).get('c', 0)
    budget = min(MAX_PER_CONTENT, HOURLY_LIMIT - sent_last_hour)
    if budget <= 0:
        return 0
    n = 0
    for uid in uids[:budget]:
        notify(conn, uid, actor_id, 'mention', doc_id, extra=extra)
        n += 1
    return n
