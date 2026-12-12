// 网站版 MCP「待确认的删除请求」纯函数（可单测）。
// 后端零改动：GET /api/mcp/confirmations（默认 pending，带 pending_count）
// + POST /api/mcp/confirmations/:id/approve|reject。批准才真删，拒绝/过期不删；
// 过期回 410、已处理回 409、非本人/不存在回 404，都要跟用户说人话。

const ACTION_LABELS = {
  delete_note: '删笔记',
  delete_flashcard: '删闪卡',
  delete_question: '删题目',
}

export function confirmActionLabel(action) {
  return ACTION_LABELS[action] || '删除请求'
}

export function confirmWho(c) {
  return String(c?.client_name || '').trim() || '未命名接入'
}

export function confirmWhat(c) {
  const summary = String(c?.summary || '').trim()
  if (summary) return summary
  return `${confirmActionLabel(c?.action)}（详情没带过来，批准前请先核对）`
}

export function confirmWhen(c) {
  const exp = String(c?.expires_at || '').slice(0, 16)
  if (!exp) return '不会自动过期，你不批就不会删'
  return `${exp} 过期，过期前你不批就不会删`
}

export function normalizeConfirmations(data) {
  const rows = Array.isArray(data?.confirmations) ? data.confirmations : []
  return rows.filter((r) => r && Number.isInteger(Number(r.id)) && Number(r.id) > 0)
}

export function pendingCountOf(data) {
  const n = Number(data?.pending_count)
  if (Number.isInteger(n) && n >= 0) return n
  return normalizeConfirmations(data).length
}

export function removeDecided(list, id) {
  return (list || []).filter((r) => Number(r?.id) !== Number(id))
}

export function decideSuccessMsg(approve, data) {
  if (approve) {
    if (data?.already) return '这条之前已经批准过，不会重复删'
    const result = String(data?.result || '').trim()
    return result ? `已批准，${result}` : '已批准，已经删了'
  }
  if (data?.already) return '这条之前已经拒绝过，不会删'
  return '已拒绝，不会删'
}

export function decideErrorMsg(status, serverError, approve) {
  const verb = approve ? '批准' : '拒绝'
  if (status === 410) return '这条请求已过期，没有删，也不用再处理了'
  if (status === 409) return '这条请求已经处理过了，没有重复执行'
  if (status === 404) return '这条请求不存在了，可能已经处理过，没有执行'
  const detail = String(serverError || '').trim()
  return detail ? `${verb}失败，没有执行：${detail}` : `${verb}失败，没有执行，请再试一次`
}
