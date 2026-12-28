// @选人面板共享逻辑（群聊 Messages / 评论 NoteReader 共用同一口径）：
// 输入末尾 @ 后未打完的词触发面板，选中插入 @用户名 + 空格
// （后端 mentions.py 精确命中口径，昵称重名也不怕提醒错人）。

// 末尾 @ 触发串：返回 @ 后的查询词（可为空串），不触发回 null。
// @ 前紧跟字母数字/._ 的是邮箱（a@b.com），不触发。
export function mentionQueryAtEnd(text) {
  const m = /(?:^|\s)@([^\s@]*)$/.exec(text || '')
  return m ? m[1] : null
}

// 候选过滤：排除自己，按昵称/用户名包含过滤（大小写不敏感），上限 8。
export function filterMentionCandidates(list, query, meId, limit = 8) {
  const q = (query || '').trim().toLowerCase()
  return (list || []).filter(p => p.id !== meId && (!q
    || (p.nickname || '').toLowerCase().includes(q)
    || (p.username || '').toLowerCase().includes(q))).slice(0, limit)
}

// 上下键移动选中项：两端绕回；无候选回 -1。
export function moveMentionIndex(cur, delta, len) {
  if (!len) return -1
  return ((cur + delta) % len + len) % len
}

// 选中：把末尾 @已输入 换成 @用户名 + 空格。
export function applyMentionPick(text, username) {
  return (text || '').replace(/@[^\s@]*$/, '@' + username + ' ')
}
