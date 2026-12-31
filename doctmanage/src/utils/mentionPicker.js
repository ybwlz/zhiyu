// @选人面板共享逻辑（群聊 Messages / 评论 NoteReader 共用同一口径）：
// 光标前 @ 后未打完的词触发面板，选中插入 @用户名 + 空格
// （后端 mentions.py 精确命中口径，昵称重名也不怕提醒错人）。
// 光标在中间打 @ 也要能选（2026-12-30 二走）：cursor 缺省按
// 草稿末尾算，旧调用方（评论区）行为不变。

// 光标前 @ 触发串：返回 @ 后的查询词（可为空串），不触发回 null。
// @ 前紧跟字母数字/._ 的是邮箱（a@b.com），不触发。
export function mentionQueryAtEnd(text, cursor) {
  const s = String(text || '')
  const head = cursor == null ? s : s.slice(0, cursor)
  const m = /(?:^|\s)@([^\s@]*)$/.exec(head)
  return m ? m[1] : null
}

// 候选过滤：排除自己，按备注/昵称/用户名包含过滤（大小写与
// 全角不敏感，备注了「同桌」打 @同桌 也能选到），上限 8。
export function filterMentionCandidates(list, query, meId, limit = 8) {
  const norm = s => String(s || '').normalize('NFKC').toLowerCase()
  const q = norm((query || '').trim())
  return (list || []).filter(p => p.id !== meId && (!q
    || norm(p.remark).includes(q)
    || norm(p.nickname).includes(q)
    || norm(p.username).includes(q))).slice(0, limit)
}

// 上下键移动选中项：两端绕回；无候选回 -1。
export function moveMentionIndex(cur, delta, len) {
  if (!len) return -1
  return ((cur + delta) % len + len) % len
}

// 选中：把光标前 @已输入 换成 @用户名 + 空格，光标后的字原样
// 留着（只吃掉紧跟的一个空格，免得插入后双空格）；回新文本与
// 新光标位置，调用方把光标放回插入处继续打。
export function applyMentionPickAt(text, username, cursor) {
  const s = String(text || '')
  const at = cursor == null ? s.length : Math.max(0, Math.min(cursor, s.length))
  const head = s.slice(0, at).replace(/@[^\s@]*$/, '@' + username + ' ')
  const tail = s.slice(at).replace(/^ /, '')
  return { text: head + tail, cursor: head.length }
}

// 选中（旧口径）：只回新文本。
export function applyMentionPick(text, username, cursor) {
  return applyMentionPickAt(text, username, cursor).text
}
