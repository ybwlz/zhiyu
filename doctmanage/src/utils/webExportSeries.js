// 网页导出队列 / 合集分页的纯逻辑（2026-12-26 走查）：
// 文件名清洗与 App export_note.dart、后端 _export_filename 同口径。

export const EXPORT_FORMATS = [
  { value: 'docx', label: 'Word' },
  { value: 'pdf', label: 'PDF' },
  { value: 'pptx', label: 'PPT' },
  { value: 'md', label: 'Markdown' },
]
export const EXPORT_MODES = [
  { value: 'article', label: '仅文章' },
  { value: 'split', label: '文章+手写' },
  { value: 'ink', label: '仅手写' },
]
// PPT 与 Markdown 只能导文章本身（后端 mode!=article 且 pptx 直接 400）
export function exportModeAllowed(fmt, mode) {
  if (mode === 'article') return true
  return fmt === 'docx' || fmt === 'pdf'
}
export function exportFilename(title, fmt, mode = 'article') {
  let clean = String(title || '')
    .replace(/[\\/:*?"<>|\x00-\x1f：？＂＊／＼＜＞｜]/g, '')
    .trim()
  if (clean.length > 50) clean = clean.slice(0, 50).trim()
  clean = clean.replace(/[. ]+$/, '')
  if (!clean) clean = '未命名笔记'
  const suffix = mode === 'split' ? '（文章+手写）' : mode === 'ink' ? '（仅手写）' : ''
  return `${clean}${suffix}.${fmt}`
}
export function exportTaskTitle(title, fmt, mode = 'article') {
  const f = EXPORT_FORMATS.find(x => x.value === fmt)?.label || fmt.toUpperCase()
  const m = mode !== 'article' ? ' · ' + (EXPORT_MODES.find(x => x.value === mode)?.label || '') : ''
  return `导出《${title || '未命名'}》${f}${m}`
}

// 本机任务记录安全解析：坏数据回空表不白屏；上次关页面时还在
// 排队/导出中的，这次回来标失败并说明可重试，不许永远「导出中」。
export function parseLocalTasks(raw) {
  let rows
  try { rows = JSON.parse(raw || '[]') } catch { return [] }
  if (!Array.isArray(rows)) return []
  return rows.filter(r => r && typeof r === 'object').map(r => {
    const row = { ...r }
    if (row.status === 'queued' || row.status === 'running') {
      row.status = 'failed'
      row.note = row.kind === 'import' ? '上次没导入完，重新选文件再试' : '上次没导完，点重试接着导'
    }
    return row
  })
}

// 导出接口 responseType=blob，失败时后端人话也包在 blob 里，要读出来。
export function parseExportErrorText(text) {
  try {
    const d = JSON.parse(text)
    const e = d?.error
    if (typeof e === 'string') return e
    if (e && typeof e.message === 'string') return e.message
    if (typeof d?.message === 'string') return d.message
  } catch { /* 不是 JSON 就没话可读 */ }
  return ''
}

export function mergeSeriesPage(existing, next) {
  const seen = new Set((existing || []).map(x => x.id))
  return [...(existing || []), ...(next || []).filter(x => !seen.has(x.id))]
}

export function collectToast(added, total) {
  if (!added) return `整本 ${total} 篇已经在阅览室了，并已自动追更`
  if (added < total) return `整本已加入阅览室（新增 ${added} 篇，共 ${total} 篇），并自动追更`
  return `整本 ${total} 篇已加入阅览室，并自动追更`
}
