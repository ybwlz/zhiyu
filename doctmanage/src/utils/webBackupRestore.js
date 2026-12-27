// 整库备份与恢复（2026-12-27）：预览/策略/结果的人话口径集中在这里，
// 页面只管状态。默认策略最安全：同名冲突跳过，不动现有笔记。
export const RESTORE_STRATEGIES = [
  { value: 'skip', label: '跳过冲突（推荐）',
    desc: '同名但内容不同的笔记不动它，只恢复新增的。现有笔记零风险。' },
  { value: 'copy', label: '另存为恢复副本',
    desc: '冲突的笔记另存一篇「标题（恢复副本）」，两边都留着，之后自己挑。' },
  { value: 'overwrite', label: '用备份覆盖现有',
    desc: '冲突的笔记用备份内容覆盖（可见性不变）；被覆盖的旧版会进版本历史，能找回。' },
]

export function backupFileCheck(file) {
  if (!file) return '请先选择备份 zip 文件'
  if (!/\.zip$/i.test(file.name || '')) return '整库恢复要选导出的备份 zip'
  if (file.size > 50 * 1024 * 1024) return '备份包不能超过 50MB'
  if (!file.size) return '备份包是空的，换一个试试'
  return ''
}

export function previewSummary(p) {
  if (!p) return ''
  const c = p.counts || {}
  const parts = [`备份里共 ${p.total ?? 0} 篇`]
  if (c.new) parts.push(`新增 ${c.new} 篇`)
  if (c.identical) parts.push(`已有相同 ${c.identical} 篇（不动）`)
  if (c.conflict) parts.push(`同名冲突 ${c.conflict} 篇（下面选怎么处理）`)
  if (c.failed) parts.push(`恢复不了 ${c.failed} 篇`)
  if (p.new_folders?.length) parts.push(`新建文件夹 ${p.new_folders.length} 个`)
  if (p.new_tags?.length) parts.push(`新建标签 ${p.new_tags.length} 个`)
  if (p.new_series?.length) parts.push(`新建合集 ${p.new_series.length} 本`)
  if (p.image_count) parts.push(`图片 ${p.image_count} 张跟随`)
  return parts.join(' · ')
}

export function resultSummary(r) {
  if (!r) return ''
  const c = r.counts || {}
  const parts = []
  if (c.created) parts.push(`新增 ${c.created} 篇`)
  if (c.copied) parts.push(`另存副本 ${c.copied} 篇`)
  if (c.overwritten) parts.push(`覆盖 ${c.overwritten} 篇`)
  if (c.skipped) parts.push(`跳过 ${c.skipped} 篇`)
  if (c.failed) parts.push(`失败 ${c.failed} 篇`)
  return parts.length ? parts.join(' · ') : '没有需要恢复的笔记'
}

export const ACTION_LABEL = {
  new: '新增', identical: '已有相同', conflict: '同名冲突', failed: '恢复不了',
}
export const RESULT_LABEL = {
  created: '已新增', copied: '已另存副本', overwritten: '已覆盖',
  skipped: '已跳过', failed: '失败',
}
