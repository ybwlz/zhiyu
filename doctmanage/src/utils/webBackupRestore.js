// 整库备份与恢复（2026-12-27）：预览/策略/结果的人话口径集中在这里，
// 页面只管状态。默认策略最安全：同名冲突跳过，不动现有笔记。
import { t as tr } from '../i18n/index.js'
export const RESTORE_STRATEGIES = [
  { value: 'skip', label: '跳过冲突（推荐）',
    desc: '同名但内容不同的笔记不动它，只恢复新增的。现有笔记零风险。' },
  { value: 'copy', label: '另存为恢复副本',
    desc: '冲突的笔记另存一篇「标题（恢复副本）」，两边都留着，之后自己挑。' },
  { value: 'overwrite', label: '用备份覆盖现有',
    desc: '冲突的笔记用备份内容覆盖（可见性不变）；被覆盖的旧版会进版本历史，能找回。' },
]

export function backupFileCheck(file) {
  if (!file) return tr('请先选择备份 zip 文件')
  if (!/\.zip$/i.test(file.name || '')) return tr('整库恢复要选导出的备份 zip')
  if (file.size > 50 * 1024 * 1024) return tr('备份包不能超过 50MB')
  if (!file.size) return tr('备份包是空的，换一个试试')
  return ''
}

export function previewSummary(p) {
  if (!p) return ''
  const c = p.counts || {}
  const parts = [tr('备份里共 {n} 篇', { n: p.total ?? 0 })]
  if (c.new) parts.push(tr('新增 {n} 篇', { n: c.new }))
  if (c.identical) parts.push(tr('已有相同 {n} 篇（不动）', { n: c.identical }))
  if (c.conflict) parts.push(tr('同名冲突 {n} 篇（下面选怎么处理）', { n: c.conflict }))
  if (c.failed) parts.push(tr('恢复不了 {n} 篇', { n: c.failed }))
  if (p.new_folders?.length) parts.push(tr('新建文件夹 {n} 个', { n: p.new_folders.length }))
  if (p.new_tags?.length) parts.push(tr('新建标签 {n} 个', { n: p.new_tags.length }))
  if (p.new_series?.length) parts.push(tr('新建合集 {n} 本', { n: p.new_series.length }))
  if (p.image_count) parts.push(tr('图片 {n} 张跟随', { n: p.image_count }))
  return parts.join(' · ')
}

export function resultSummary(r) {
  if (!r) return ''
  const c = r.counts || {}
  const parts = []
  if (c.created) parts.push(tr('新增 {n} 篇', { n: c.created }))
  if (c.copied) parts.push(tr('另存副本 {n} 篇', { n: c.copied }))
  if (c.overwritten) parts.push(tr('覆盖 {n} 篇', { n: c.overwritten }))
  if (c.skipped) parts.push(tr('跳过 {n} 篇', { n: c.skipped }))
  if (c.failed) parts.push(tr('失败 {n} 篇', { n: c.failed }))
  return parts.length ? parts.join(' · ') : tr('没有需要恢复的笔记')
}

export const ACTION_LABEL = {
  new: '新增', identical: '已有相同', conflict: '同名冲突', failed: '恢复不了',
}
export const RESULT_LABEL = {
  created: '已新增', copied: '已另存副本', overwritten: '已覆盖',
  skipped: '已跳过', failed: '失败',
}
