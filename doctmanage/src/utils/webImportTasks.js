import { t as tr, serverText as st } from '../i18n/index.js'
// 导入任务人话与分流（2026-12-30）：后端 classify/async/tasks/convert
// 的网页侧口径一处维护，书房导入页与任务中心共用，不各写一套。
export const IMPORT_MODES = [
  { value: 'auto', label: '自动识别' },
  { value: 'handwriting', label: '手写笔记' },
  { value: 'text', label: '文字笔记' },
]
export function isImportImage(name) {
  return /\.(png|jpe?g|gif|webp|heic|heif)$/i.test(name || '')
}
export function classifyDefaultMode(info) {
  if (!info) return 'auto'
  if (info.default_mode === 'handwriting' || info.default_mode === 'text') return info.default_mode
  return info.kind === 'handwriting' ? 'handwriting' : 'text'
}
export function classifyKindLabel(info) {
  if (!info) return ''
  const kind = { handwriting: tr('手写 PDF'), scan: tr('扫描件'), document: tr('普通文档') }[info.kind] || tr('普通文档')
  return info.reason ? `${kind}：${info.reason}` : kind
}
export function importTaskDone(task) {
  return !!task && (task.status === 'done' || task.status === 'failed')
}
// 字数/截断后缀（2026-12-31）：后端任务顶层与 result 都回
// chars/truncated；chars=0 是「不知道」不是提取了 0 字，不报假 0。
export function importCharsSuffix(obj, handwriting = false) {
  if (!obj) return ''
  const r = obj.result || obj.data?.data || obj.data || {}
  const chars = Number(obj.chars ?? r.chars ?? r.ocr_chars ?? obj.ocr_chars ?? 0)
  const truncated = !!(obj.truncated ?? r.truncated)
  let suffix = ''
  if (chars > 0) suffix += handwriting
    ? tr('，识别 {n} 字可搜索', { n: chars })
    : tr('，提取 {n} 字', { n: chars })
  if (truncated) suffix += tr('（内容过长已截断）')
  return suffix
}
export function importTaskLabel(task) {
  if (!task) return ''
  if (task.status === 'failed') return tr('没成：') + (task.error || tr('导入失败，请重试'))
  if (task.status === 'done') {
    const base = task.kind === 'handwriting'
      ? tr('已导入成手写笔记，进书房了')
      : task.kind === 'archive'
        ? tr('整包导入完成，进书房了')
        : tr('已导入成文字笔记，进书房了')
    return base + importCharsSuffix(task, task.kind === 'handwriting')
  }
  const stage = task.stage_label ? st(task, 'stage_label') : tr('排队中')
  return task.progress ? `${stage}（${task.progress}%）` : stage
}
export function convertEndpoint(docId, kind) {
  return `/import/${docId}/convert-to-${kind === 'handwriting' ? 'handwriting' : 'text'}`
}
// 轮询导入任务到终态；fetchTask(id) 返回任务对象。轮询失败不判死，
// 连续失败多次才抛错（切走回来任务中心还能对账）。
export async function pollImportTask(fetchTask, taskId, onTick, opts = {}) {
  const interval = opts.interval ?? 2000
  const maxRounds = opts.maxRounds ?? 300
  const sleep = opts.sleep || (ms => new Promise(r => setTimeout(r, ms)))
  let fails = 0
  for (let i = 0; i < maxRounds; i++) {
    let task = null
    try { task = await fetchTask(taskId); fails = 0 } catch (e) {
      if (++fails >= 5) throw e
    }
    if (task) {
      if (onTick) onTick(task)
      if (importTaskDone(task)) return task
    }
    await sleep(interval)
  }
  throw new Error(tr('导入还在后台跑，去任务中心看进度'))
}
