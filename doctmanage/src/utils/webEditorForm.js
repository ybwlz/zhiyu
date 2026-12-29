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

// 公式提取（2026-12-29 复走）：先护住围栏代码块/行内代码/转义 \$，
// 再抽 $$块公式$$ 与 $行内公式$。价格（$5 和 $10）不许被当公式吃掉：
// 行内公式内容首尾不许空格、不许纯数字金额。占位符用私用区字符，
// 与正文既有 %%EQ%% 字面不撞车（旧占位会把用户写的 %%EQ%%0%% 换成公式）。
export function extractMath(src) {
  const s = String(src || '')
  let mark = '\uE000EQ'
  while (s.includes(mark)) mark += 'X'
  const token = (i) => mark + i + '\uE001'
  const eqs = []
  const push = (eq, display) => { eqs.push({ eq: eq.trim(), display }); return token(eqs.length - 1) }
  // 按行切：围栏代码块整段原样保留
  const lines = s.split('\n')
  const out = []
  let fence = null
  let buf = []
  const flushBuf = () => { if (buf.length) { out.push(extractMathText(buf.join('\n'), push)); buf = [] } }
  for (const line of lines) {
    const m = line.match(/^\s{0,3}(`{3,}|~{3,})/)
    if (!fence && m) { flushBuf(); fence = m[1][0]; out.push(line); continue }
    if (fence) {
      out.push(line)
      if (m && m[1][0] === fence) fence = null
      continue
    }
    buf.push(line)
  }
  flushBuf()
  return { text: out.join('\n'), eqs, token, mark }
}

function extractMathText(s, push) {
  // 护住行内代码与转义 \$：先占位，抽完公式再还原
  const held = []
  const hold = (v) => { held.push(v); return '\uE002H' + (held.length - 1) + '\uE003' }
  let t = s.replace(/(`+)([\s\S]*?)\1/g, (m) => hold(m))
  t = t.replace(/\\\$/g, () => hold('\\$'))
  // 单遍扫描保顺序：$$ 优先于 $（同一位置先认块公式）
  t = t.replace(/\$\$([\s\S]+?)\$\$|\$([^$\n]+?)\$/g, (m, blockEq, inlineEq) => {
    if (blockEq !== undefined) return blockEq.trim() ? push(blockEq, true) : m
    const eq = inlineEq
    if (!eq.trim() || eq !== eq.trim()) return m // 首尾空格：多半是价格/普通美元符
    if (/^[\d.,\s%+-]+$/.test(eq)) return m // 纯金额数字不成公式
    return push(eq, false)
  })
  t = t.replace(/\uE002H(\d+)\uE003/g, (m, i) => held[+i] ?? m)
  return t
}
