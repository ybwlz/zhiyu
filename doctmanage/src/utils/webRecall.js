// 已翻旧消息撤回增量（网页端）：轮询只拉最新一页，已翻到的更早
// 消息不在最新页里，对方撤回后旧气泡一直留着原文。后端带
// recalled_since 回增量占位列表，这里原地替换：不重排、不动
// 其它消息与本地发送中/失败消息，眼睛盯着的位置不跳。

/**
 * 把增量撤回占位原地应用到已加载列表。返回真替换的条数
 * （重复应用/未知 id 返回 0，幂等）。
 */
export function applyRecalled(msgs, recalled) {
  if (!Array.isArray(msgs) || !Array.isArray(recalled) || !recalled.length) return 0
  const byId = new Map()
  for (const m of msgs) {
    if (m && !m._tmp && !m._failed && !m._local) byId.set(m.id, m)
  }
  let changed = 0
  for (const r of recalled) {
    if (!r) continue
    const m = byId.get(r.id)
    if (!m || m.kind === 'recalled') continue
    m.kind = 'recalled'
    m.content = String(r.content || '对方撤回了一条消息')
    m.attachment = null
    if (r.recalled_at) m.recalled_at = r.recalled_at
    changed += 1
  }
  return changed
}
