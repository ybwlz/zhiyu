// 网页版编辑器形态口径（2026-12-26）：默认单栏渲染、表格生成、AI 总结跟滚判断

// 源码分栏只许用户主动打开并记住；没选过（null）一律单栏，宽屏也不默认露源码
export function shouldShowSource(pref) {
  return pref === '1'
}

// 表格对齐 → markdown 分隔行（保存回转时用，保证对齐不丢）
export function alignSeparator(align) {
  if (align === 'center') return ':---:'
  if (align === 'right') return '---:'
  return '---'
}

// 插入表格初始化：rows 含表头行；单元格留空可直接点进去打字
export function buildTableHtml({ rows = 3, cols = 3, align = 'left', boldFirstCol = false } = {}) {
  const r = Math.max(2, Math.min(20, Number(rows) || 3))
  const c = Math.max(1, Math.min(10, Number(cols) || 3))
  const style = align && align !== 'left' ? ` style="text-align:${align}"` : ''
  const head = Array.from({ length: c }, (_, i) =>
    `<th${style}>${boldFirstCol && i === 0 ? '<strong>项目</strong>' : '列' + (i + 1)}</th>`).join('')
  const bodyRows = Array.from({ length: r - 1 }, () =>
    '<tr>' + Array.from({ length: c }, (_, i) =>
      `<td${style}>${boldFirstCol && i === 0 ? '<strong></strong>' : ''}</td>`).join('') + '</tr>').join('')
  return `<table><thead><tr>${head}</tr></thead><tbody>${bodyRows}</tbody></table><p><br></p>`
}

// AI 总结跟滚：只有贴着底部（或内容没满一屏）才自动滚；用户上滑看旧内容时不强拽
export function isNearBottom({ scrollTop = 0, scrollHeight = 0, clientHeight = 0 } = {}, threshold = 48) {
  return scrollHeight - clientHeight - scrollTop <= threshold
}
