// 网站编辑器/阅读页同步 App 夜修 + markdownSE 渲染口径（2026-12-12）：
// 引用卡 :::cite、待办复选框、[[toc]] 目录、代码 [!code focus/highlight/++/--/error/warning]、
// 片段/包含引用行。纯函数供单测；installNightMd 给 markdown-it 实例装规则。
// 编辑器回转靠 data-* 属性还原源码，不丢标记。
import { t as tr } from '../i18n/index.js'

export const escapeHtmlText = (s) => String(s ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')

// :::cite <id> <标题快照>（App 引用卡，一行）
export function parseCiteLine(line) {
  const m = String(line || '').trim().match(/^:::cite\s+(\S+)(?:\s+(.*))?$/)
  if (!m) return null
  return { id: m[1], title: (m[2] || '').trim() }
}

// 待办条首 [ ] / [x]
export function parseTodoText(text) {
  const m = String(text || '').match(/^\[([ xX])\]\s+(.*)$/s)
  if (!m) return null
  return { checked: m[1].toLowerCase() === 'x', text: m[2] }
}

export const isTocLine = (line) => /^\[\[toc\]\]$/.test(String(line || '').trim())

// <<< @/path{2} 片段引用 / <!--@include: path--> 包含引用：网站没有源文件，渲染引用卡
export function parseRefLine(line) {
  const s = String(line || '').trim()
  let m = s.match(/^<<<\s+(\S.*)$/)
  if (m) return { kind: 'snippet', path: m[1].trim() }
  m = s.match(/^<!--\s*@include:\s*(.+?)\s*-->$/)
  if (m) return { kind: 'include', path: m[1].trim() }
  return null
}

const DECOR = [
  [/\[!code focus\]/, 'focus'],
  [/\[!code highlight\]/, 'highlight'],
  [/\[!code \+\+\]/, 'diff-add'],
  [/\[!code --\]/, 'diff-del'],
  [/\[!code error\]/, 'error'],
  [/\[!code warning\]/, 'warning'],
]

// 剥掉行尾装饰标记（含前面的注释符），返回干净代码 + 每行类名
export function parseCodeDecorations(src) {
  const raw = String(src ?? '')
  const rawLines = raw.split(/\r?\n/)
  const lines = []
  let hasFocus = false
  const out = rawLines.map((line) => {
    const cls = []
    let s = line
    for (const [re, name] of DECOR) {
      if (re.test(s)) {
        cls.push(name)
        if (name === 'focus') hasFocus = true
        s = s.replace(new RegExp('\\s*(?://|#|--|/\\*)?\\s*' + re.source + '\\s*(?:\\*/)?\\s*$'), '')
      }
    }
    lines.push(cls)
    return s
  })
  if (out.length && out[out.length - 1] === '') lines.pop()
  return { code: out.join('\n'), lines, hasFocus }
}

// 高亮后的 HTML 按行切，跨行 <span> 在行尾闭合、下一行重开
export function splitHighlightedLines(html) {
  const parts = String(html ?? '').split('\n')
  const open = []
  return parts.map((part) => {
    const prefix = open.map((t) => `<span${t}>`).join('')
    const re = /<span([^>]*)>|<\/span>/g
    let m
    while ((m = re.exec(part))) {
      if (m[0] === '</span>') open.pop()
      else open.push(m[1])
    }
    return prefix + part + '</span>'.repeat(open.length)
  })
}

// 代码行 span 串：装饰类 + {n} 高亮 + focus 时非聚焦行模糊
export function codeLinesHtml(highlightedHtml, decor, highlights = []) {
  const parts = splitHighlightedLines(highlightedHtml.replace(/\n$/, ''))
  return parts.map((html, i) => {
    const cls = ['code-line', ...(decor.lines[i] || [])]
    if (highlights.includes(i + 1) && !cls.includes('highlight')) cls.push('highlight')
    if (decor.hasFocus && !cls.includes('focus')) cls.push('blurred')
    return `<span class="${cls.join(' ')}">${html || ' '}</span>`
  }).join('\n')
}

const citeCardHtml = (cite, editable) => {
  const title = escapeHtmlText(cite.title || tr('引用的笔记'))
  const inner = `<span class="cite-tag">${tr('引用')}</span><span class="cite-title">${title}</span><span class="cite-arrow">›</span>`
  const attrs = `class="cite-card" data-cite-id="${escapeHtmlText(cite.id)}" data-cite-title="${escapeHtmlText(cite.title)}"`
  return editable
    ? `<div ${attrs} contenteditable="false">${inner}</div>\n`
    : `<a ${attrs} href="/zhiyu/notes/${encodeURIComponent(cite.id)}">${inner}</a>\n`
}

const refCardHtml = (ref, rawLine) => {
  const label = ref.kind === 'snippet' ? tr('引用片段') : tr('引用文件')
  return `<div class="ref-card" contenteditable="false" data-raw-line="${escapeHtmlText(rawLine.trim())}">` +
    `<span class="cite-tag">${label}</span><span class="cite-title">${escapeHtmlText(ref.path)}</span></div>\n`
}

// 给 markdown-it 装夜修规则。editable=true 时引用卡是 div（编辑区不跳页，保存靠 data 还原）
export function installNightMd(md, { editable = false } = {}) {
  // 引用卡 / 目录 / 片段包含：整行块规则，抢在段落前
  md.block.ruler.before('paragraph', 'zhiyu_night_line', (state, startLine, endLine, silent) => {
    const pos = state.bMarks[startLine] + state.tShift[startLine]
    const max = state.eMarks[startLine]
    const line = state.src.slice(pos, max)
    const cite = parseCiteLine(line)
    const ref = cite ? null : parseRefLine(line)
    const toc = !cite && !ref && isTocLine(line)
    if (!cite && !ref && !toc) return false
    if (silent) return true
    const token = state.push('html_block', '', 0)
    token.map = [startLine, startLine + 1]
    token.content = cite ? citeCardHtml(cite, editable)
      : ref ? refCardHtml(ref, line)
      : '<nav class="md-toc" contenteditable="false" data-toc="1"><p class="md-toc-title">' + tr('目录') + '</p></nav>\n'
    state.line = startLine + 1
    return true
  })

  // 待办：列表条首 [ ]/[x] 变复选框，条不露源码；阅读页禁用、编辑页可点
  md.core.ruler.after('inline', 'zhiyu_todo', (state) => {
    const tokens = state.tokens
    for (let i = 0; i < tokens.length; i++) {
      if (tokens[i].type !== 'inline' || !tokens[i].children?.length) continue
      const first = tokens[i].children[0]
      if (first.type !== 'text') continue
      const todo = parseTodoText(first.content)
      if (!todo) continue
      // 只认列表条：往前找最近的 list_item_open（中间隔 paragraph_open）
      let li = -1
      for (let k = i - 1; k >= Math.max(0, i - 3); k--) {
        if (tokens[k].type === 'list_item_open') { li = k; break }
        if (tokens[k].type !== 'paragraph_open') break
      }
      if (li < 0) continue
      tokens[li].attrJoin('class', 'todo-item')
      first.content = todo.text
      const box = new state.Token('html_inline', '', 0)
      box.content = `<input type="checkbox" class="todo-box"${todo.checked ? ' checked' : ''}${editable ? '' : ' disabled'}> `
      tokens[i].children.unshift(box)
    }
    return true
  })
  return md
}

// [[toc]] 占位填目录：按容器内标题生成，点条滚到标题（阅读/编辑共用）
export function fillToc(root) {
  if (!root) return
  root.querySelectorAll('.md-toc[data-toc]').forEach((nav) => {
    const heads = [...root.querySelectorAll('h1, h2, h3')].filter((h) => !nav.contains(h))
    if (!heads.length) { nav.remove(); return }
    const items = heads.map((h, i) => {
      if (!h.id) h.id = 'toc-h-' + i
      const level = Number(h.tagName[1])
      return `<a class="md-toc-item lv${level}" href="#${h.id}">${escapeHtmlText(h.textContent.replace(/^§/, '').trim())}</a>`
    }).join('')
    nav.innerHTML = '<p class="md-toc-title">' + tr('目录') + '</p>' + items
  })
}
