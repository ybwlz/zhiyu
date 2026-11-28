// 科目类型图标：数学符号（∫/∑）是文字本身、保留；其余科目用 AppIcon 细线图标。
// RecentMarquee 与 SpotlightCarousel 共用。
export const TYPE_GLYPH = { 高等数学: '∫', 中学公式: '∑' }

export const TYPE_ICON = {
  线性代数: 'calculator',
  概率论: 'dice',
  数据结构: 'tree',
  计算机组成原理: 'settings',
  操作系统: 'wrench',
  计算机网络: 'globe',
  英语: 'type',
  政治: 'doc',
}

export const typeGlyph = (type) => TYPE_GLYPH[type] || ''
export const typeIcon = (type) => TYPE_ICON[type] || 'doc'
