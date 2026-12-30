import { t as tr } from '../i18n/index.js'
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
  if (!clean) clean = tr('未命名笔记')
  const suffix = mode === 'split' ? tr('（文章+手写）') : mode === 'ink' ? tr('（仅手写）') : ''
  return `${clean}${suffix}.${fmt}`
}
export function exportTaskTitle(title, fmt, mode = 'article') {
  const f = EXPORT_FORMATS.find(x => x.value === fmt)?.label || fmt.toUpperCase()
  const m = mode !== 'article' ? ' · ' + (EXPORT_MODES.find(x => x.value === mode)?.label || '') : ''
  return tr('导出《{a}》{b}{c}', { a: title || tr('未命名'), b: f, c: m })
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
      row.note = row.kind === 'import' ? tr('上次没导入完，重新选文件再试') : tr('上次没导完，点重试接着导')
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
  if (!added) return tr('整本 {a} 篇已经在阅览室了，并已自动追更', { a: total })
  if (added < total) return tr('整本已加入阅览室（新增 {a} 篇，共 {b} 篇），并自动追更', { a: added, b: total })
  return tr('整本 {a} 篇已加入阅览室，并自动追更', { a: total })
}

// ── 导入/上传选文件当场校验（与后端真实口径一致，不等传完才报错）──
export const IMPORT_EXTS = ['docx', 'pptx', 'xlsx', 'pdf', 'md', 'markdown', 'txt', 'html', 'htm']
export const ATTACH_EXTS = ['pdf', 'doc', 'docx', 'xls', 'xlsx', 'ppt', 'pptx', 'zip', 'rar', '7z',
  'png', 'jpg', 'jpeg', 'gif', 'webp', 'mp3', 'mp4', 'csv', 'txt']
const extOf = name => (String(name || '').includes('.') ? String(name).split('.').pop() : '').toLowerCase()
export function importFileCheck(file) {
  if (!file || !file.size) return tr('文件为空，换一个试试')
  if (extOf(file.name) === 'zip') return tr('这是 zip 压缩包，走整包导入（一次导入包里全部篇目）')
  if (!IMPORT_EXTS.includes(extOf(file.name))) return tr('不支持这个格式：仅支持 Word / PPT / Excel / PDF / Markdown / 文本 / 网页 / zip 压缩包')
  if (file.size > 20 * 1024 * 1024) return tr('文件超过 20MB')
  return ''
}
export function uploadFileCheck(file) {
  if (!file || !file.size) return tr('文件为空，换一个试试')
  const ext = extOf(file.name)
  if (['png', 'jpg', 'jpeg', 'gif', 'webp'].includes(ext)) {
    return file.size > 2 * 1024 * 1024 ? tr('图片超过 2MB') : ''
  }
  if (['md', 'markdown', 'txt'].includes(ext)) return ''
  if (!ATTACH_EXTS.includes(ext)) return tr('不支持这个格式：附件仅支持 pdf / Word / Excel / PPT / zip / 图片 / 音视频 / csv / txt')
  if (file.size > 5 * 1024 * 1024) return tr('附件超过 5MB')
  return ''
}
// 新选的文件并入已有列表：同名同大小同修改时间算同一份，不重复加；
// 已成/失败的旧项保留（失败的还能只重试没成的，不被冲掉）。
export function mergePickedFiles(existing, files) {
  const key = f => [f.name, f.size, f.lastModified || 0].join('|')
  const seen = new Set((existing || []).map(i => key(i.file)))
  const added = []
  let dup = 0
  for (const file of files || []) {
    if (seen.has(key(file))) { dup++; continue }
    seen.add(key(file))
    added.push({ key: key(file), file, state: 'pending', error: '', note: '', docId: null })
  }
  return { items: [...(existing || []), ...added], added, dup }
}
// 同名导出加序号（讲义.docx → 讲义（2）.docx），不互相覆盖
export function uniqueExportFilename(filename, taken) {
  const set = new Set(taken || [])
  if (!set.has(filename)) return filename
  const dot = filename.lastIndexOf('.')
  const base = dot > 0 ? filename.slice(0, dot) : filename
  const ext = dot > 0 ? filename.slice(dot) : ''
  for (let n = 2; ; n++) {
    const cand = `${base}（${n}）${ext}`
    if (!set.has(cand)) return cand
  }
}

// ── 合集整本导出 / 整库备份入队（与单篇导出同一条队列）──
export function seriesExportTaskTitle(title) {
  return tr('整本导出《{a}》', { a: title || tr('未命名合集') })
}
function makeExportTask(patch) {
  return {
    id: Date.now() + '-' + Math.random().toString(36).slice(2, 7),
    status: 'queued', note: '', kind: 'export',
    at: new Date().toLocaleString('zh-CN', { hour12: false }),
    ...patch,
  }
}
// 防连点：同一本合集已在排队/导出中就不重复入队
export function enqueueSeriesExport(tasks, series) {
  const dup = (tasks || []).some(t => t.kind === 'export' && t.seriesId === series.id
    && (t.status === 'queued' || t.status === 'running'))
  if (dup) return { added: false, task: null }
  return {
    added: true,
    task: makeExportTask({
      title: seriesExportTaskTitle(series.title),
      seriesId: series.id, seriesTitle: series.title || tr('未命名合集'), fmt: 'zip',
    }),
  }
}
export function enqueueBackupExport(tasks) {
  const dup = (tasks || []).some(t => t.kind === 'export' && t.backup
    && (t.status === 'queued' || t.status === 'running'))
  if (dup) return { added: false, task: null }
  return { added: true, task: makeExportTask({ title: tr('整库备份（我的全部笔记）'), backup: true, fmt: 'zip' }) }
}
export function parseLocalTasksSafe(raw) { return parseLocalTasks(raw) }

// ── zip 整包导入当场校验（与后端真实限额一致）──
export const ARCHIVE_LIMITS = { zipMB: 50, entries: 200, totalMB: 100, imageMB: 2, fileMB: 20 }
export function archiveFileCheck(file) {
  if (!file || !file.size) return tr('压缩包是空的，换一个试试')
  if (!/\.zip$/i.test(file.name || '')) return tr('整包导入只支持 .zip 压缩包')
  if (file.size > ARCHIVE_LIMITS.zipMB * 1024 * 1024) return tr('压缩包超过 50MB')
  return ''
}
