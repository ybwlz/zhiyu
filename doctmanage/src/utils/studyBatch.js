// 书房批量整理纯逻辑：跳过已在目标文件夹的、失败只剩没成的、全选只选看到的。
// 接口逐篇调现有真接口，不假装有批量接口（与 App 批量整理同口径）。
export function planMove(docs, selectedIds, targetFolderId) {
  const sel = new Set(selectedIds)
  const move = [], skip = []
  for (const d of docs) {
    if (!sel.has(d.id)) continue
    if ((d.folder_id || null) === (targetFolderId || null)) skip.push(d)
    else move.push(d)
  }
  return { move, skip }
}
export function remainingSelection(selectedIds, failedIds) {
  const f = new Set(failedIds)
  return selectedIds.filter(id => f.has(id))
}
export function selectVisible(current, visibleDocs) {
  const next = new Set(current)
  for (const d of visibleDocs) next.add(d.id)
  return next
}
export function clearSelection() { return new Set() }
