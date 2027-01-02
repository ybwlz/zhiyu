<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick, watch } from 'vue'
import { t as tr } from '@/i18n/index.js'
import { useRoute, useRouter } from 'vue-router'
import MarkdownIt from 'markdown-it'
import Container from 'markdown-it-container'
import hljs from 'highlight.js'
import 'highlight.js/styles/github.css'
import { full as emoji } from 'markdown-it-emoji'
import { mathInlinePlugin, ensureMathJax } from '@/utils/mathjax-render.js'
import { bodyProgressPct, scrollYForBodyRatio, pickSeriesNeighbors, isPublicDoc, commentDraftKey, serializeCommentDraft, parseCommentDraft, marginNotesFromRows, canDownloadDoc } from '@/utils/webReader.js'
import { buildSelectionAnnotation, decodeZyik, inkDraftMetas, planInkRender, findAnchorSegments } from '@/utils/webAnnotate.js'
import { installNightMd, parseCodeDecorations, codeLinesHtml, fillToc } from '@/utils/mdNight.js'
import { isNearBottom } from '@/utils/webEditorForm.js'
import alerts from 'markdown-it-github-alerts'
import mdImgSize from '@/utils/mdImgSize.js'
import anchor from 'markdown-it-anchor'
import { ChatLineSquare } from '@element-plus/icons-vue'
import api from '@/utils/api.js'
import { humanError } from '@/utils/humanError.js'
import { useAuthStore } from '@/stores/auth.js'
import ImageViewer from '@/components/ImageViewer.vue'
import PdfPreview from '@/components/PdfPreview.vue'
import DoodleBall from '@/components/DoodleBall.vue'
import BookmarksPanel from '@/components/BookmarksPanel.vue'
import OpenInAppBar from '@/components/OpenInAppBar.vue'
import { setupAnnotation, bindAnnotations, bindAnnGlobal } from '@/utils/annotation.js'
import AppIcon from '@/design/AppIcon.vue'
import toast from '@/utils/toast.js'
import { confirmDialog } from '@/utils/confirm.js'
import { canPaperNote, canPipeline, aiTaskTitle, registerAiTask } from '@/utils/webPipeline.js'
import { attachmentInfo, fmtFileSize } from '@/utils/attachmentPreview.js'
import { exportFilename } from '@/utils/webExportSeries.js'
import {
  mentionQueryAtEnd, filterMentionCandidates, moveMentionIndex, applyMentionPick,
} from '@/utils/mentionPicker.js'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

// 沉浸式阅读：从阅览室进来（?from=docs）只剩文章 + 上下篇，作者卡片/TA 的其他笔记/主题评分/评论区全部隐藏；
// 从广场进来保持原样。上下篇仍用现有 loadNeighbors 逻辑（同作者 → 同科目 → 公开列表），不另造口径。
const immersive = computed(() => route.query.from === 'docs')
// 从哪来回哪去：阅览室 ?from=docs → 回阅览室；书房 ?from=study → 回书房；广场 ?from=notes（或无参数）→ 回笔记广场
const backTarget = computed(() => (route.query.from === 'docs' ? '/zhiyu/docs' : (route.query.from === 'study' ? '/zhiyu/admin' : '/zhiyu/notes')))
// 桌面端（Tauri）：右上角有 3 个窗口按钮（138px），工具栏右侧要给它们让位，否则目录/排版/搜索会被盖住点不到
const isDesktopApp = typeof navigator !== 'undefined' && navigator.userAgent.includes('Electron')

const doc = ref(null)
const loading = ref(true)
const notFound = ref(false)
const interact = ref({ liked: false, favorited: false, shared: false })
const comments = ref([])
// 评论服务端分页（2026-12-27 遗留组四）：一页 30 条，点加载更多续拉，
// 不再全量拉回本地切片（热门笔记几百条评论此前整包下载）。
// commentStart 是当前列表第一条在全部评论里的位置：发表后跳到最新一页时 >0。
const COMMENT_PAGE = 30
const commentTotal = ref(0)
const commentStart = ref(0)
const commentHasMore = ref(false)
const commentMoreLoading = ref(false)
const commentMoreError = ref(false)
const highlightComment = ref(null) // @通知定位到的评论高亮，几秒后自动消
const visibleComments = computed(() => comments.value)
const commentText = ref('')
// 手机没有 Ctrl 键，占位别提桌面快捷键
const commentPlaceholder = computed(() => replyTarget.value
  ? tr('回复 @') + (replyTarget.value.nickname || replyTarget.value.username) + '…'
  : auth.isLogin
    ? (typeof window !== 'undefined' && window.innerWidth <= 768 ? tr('写下你的评论…') : tr('写下你的评论…（Ctrl+Enter 发表）'))
    : tr('写下你的评论…登录后发表，写的内容不会丢'))
const commentAnchor = ref('')
const busy = ref(false)
// ── 主题评分 ──
const dimLabels = { professional: '专业', practical: '实用', readable: '易读', insight: '感悟' }
const allTags = ['简洁明了', '内容充实', '值得一读', '干货满满', '有所收获']
const rating = ref({ count: 0, total: 0, dims: {}, tags: {}, mine: null, my_tags: [], remaining_today: 3 })
// 评分没拿到前 count=0 是假的：记 loaded/error，失败明说、不摆 0 人、
// 面板打不开（mine 未知时盲填提交会覆盖自己已有评分）。
const ratingLoaded = ref(false)
const ratingError = ref(false)
const rateOpen = ref(false)
const rateForm = ref({ professional: 0, practical: 0, readable: 0, insight: 0, tags: [] })
const loadRating = async () => {
  if (!isPublic.value) return
  const forDoc = docId.value
  try {
    const res = await api.get(`/notes/${forDoc}/rating`)
    if (docId.value !== forDoc) return // 已切篇，旧篇评分不盖新篇
    rating.value = res.data
    ratingLoaded.value = true
    ratingError.value = false
  } catch (e) {
    if (docId.value !== forDoc) return
    ratingError.value = true
  }
}
const openRate = async () => {
  if (!requireLogin()) return
  if (!ratingLoaded.value) {
    await loadRating()
    if (!ratingLoaded.value) { toast.warning(tr('评分没加载出来，先重新加载，免得覆盖你原来的评分')); return }
  }
  const m = rating.value.mine || {}
  rateForm.value = { professional: m.professional || 0, practical: m.practical || 0, readable: m.readable || 0, insight: m.insight || 0, tags: [...(rating.value.my_tags || [])] }
  rateSectionOpen.value = true
  rateOpen.value = true
}
const toggleTag = (t) => {
  const i = rateForm.value.tags.indexOf(t)
  if (i >= 0) rateForm.value.tags.splice(i, 1)
  else rateForm.value.tags.push(t)
}
const submitRating = async () => {
  if (busy.value) return
  if (isMine.value) { toast.warning(tr('不能给自己的笔记评分')); return }
  if (!ratingLoaded.value) { toast.warning(tr('评分没加载出来，先重新加载，免得覆盖你原来的评分')); return }
  const vals = [rateForm.value.professional, rateForm.value.practical, rateForm.value.readable, rateForm.value.insight]
  if (vals.some(v => v < 1 || v > 5)) { toast.warning(tr('请为专业、实用、易读、感悟各打 1-5 星')); return }
  busy.value = true
  const forDoc = docId.value
  try {
    const res = await api.post(`/notes/${forDoc}/rating`, { ...rateForm.value })
    toast.success(res.data.earned ? tr('评分成功，获得 2 知屿币') : tr('评分已更新'))
    if (docId.value !== forDoc) { busy.value = false; return }
    rateOpen.value = false
    await loadRating()
  } catch (e) {
    toast.error(humanError(e, tr('评分失败')))
  }
  busy.value = false
}
const stars = (v) => {
  const n = Math.max(0, Math.min(5, Math.round(Number(v) || 0)))
  return '★'.repeat(n) + '☆'.repeat(5 - n)
}
const pct = (n) => (rating.value.count > 0 ? Math.round(n / rating.value.count * 100) : 0)
// 雷达图（5 轴 = 5 个评价标签，数值 = 占比）
const radarCx = 110, radarCy = 96, radarR = 60
const radarAngle = (i) => -Math.PI / 2 + (i - 1) * 2 * Math.PI / 5
const radarTag = (i) => Object.keys(rating.value.tags)[i - 1] || ''
const radarTip = (i, ratio) => [radarCx + radarR * ratio * Math.cos(radarAngle(i)), radarCy + radarR * ratio * Math.sin(radarAngle(i))]
const radarRatio = (i) => {
  const n = rating.value.tags[radarTag(i)] || 0
  return rating.value.count > 0 ? n / rating.value.count : 0
}
const radarPoly = (gridRatio) => {
  const pts = []
  for (let i = 1; i <= 5; i++) {
    const ratio = gridRatio != null ? gridRatio : radarRatio(i)
    const [x, y] = radarTip(i, ratio)
    pts.push(x.toFixed(1) + ',' + y.toFixed(1))
  }
  return pts.join(' ')
}
// 占比提示：跟随鼠标，显示在鼠标右上方
const tipShow = ref(false)
const tipX = ref(0)
const tipY = ref(0)
const onRateMove = (e) => {
  tipShow.value = true
  tipX.value = e.offsetX + 14
  tipY.value = e.offsetY - 148
}
// 定位当前阅读位置的段落作为评论锚点
const pickAnchor = () => {
  const viewTop = window.scrollY
  const viewBottom = viewTop + window.innerHeight
  const mid = viewTop + window.innerHeight * 0.4
  // 1) 优先：取「视口内 / 视口上方最近」的标题，贴近用户当前阅读位置。
  //    旧逻辑取的是 mid 线上方最近标题，长页面（标题稀疏）时会把锚点定位到离视口很远的标题。
  const headings = document.querySelectorAll('.markdown-body h2, .markdown-body h3, .markdown-body h4')
  let best = null        // mid 线上方最近的标题
  let bestInView = null  // mid 线下方、视口内第一个标题
  for (const h of headings) {
    const absTop = h.getBoundingClientRect().top + window.scrollY
    if (absTop > viewBottom) break
    if (absTop <= mid) best = h
    else if (!bestInView) bestInView = h
  }
  const target = best || bestInView
  if (target) {
    commentAnchor.value = target.innerText.trim().slice(0, 60)
    toast.success(tr('已定位段落：') + commentAnchor.value)
    return
  }
  // 2) 兜底：取当前视口内的第一个段落文本前 40 字作为锚点
  const paras = document.querySelectorAll('.markdown-body p, .markdown-body li')
  for (const p of paras) {
    const top = p.getBoundingClientRect().top + window.scrollY
    if (top >= viewTop && top <= viewBottom) {
      const txt = p.innerText.trim().slice(0, 40)
      if (txt) { commentAnchor.value = txt; toast.success(tr('已定位到该段落')); return }
    }
  }
  commentAnchor.value = ''
  toast.info(tr('未找到可定位的段落，将作为整篇评论'))
}
const readStart = ref(Date.now())

// 选中正文文字 → 在「选中文字」的右下角显示「定位到评论」按钮。
// 位置取选区矩形（不跟鼠标走，鼠标移开不影响）；选区文字变化才更新；取消选中（点空白）才消失。
const selTip = ref({ show: false, x: 0, y: 0, lastTxt: '' })
let selTimer = null
const onSelChange = () => {
  clearTimeout(selTimer)
  selTimer = setTimeout(() => {
    const sel = window.getSelection()
    const txt = sel ? sel.toString().trim() : ''
    const node = sel ? sel.anchorNode : null
    const inBody = node && (node.nodeType === 1 ? node : node.parentElement)?.closest?.('.reader-md, .markdown-body')
    if (!txt || txt.length < 2 || !inBody) {
      if (selTip.value.show) selTip.value.show = false
      return
    }
    // 选区文字没变 → 保持原位
    if (selTip.value.show && selTip.value.lastTxt === txt) return
    try {
      // 取选区「结束点」（选中的最后一个字符处），按钮固定显示在它的右上方。
      // 不用整个选区的边界框（跨行时会偏到最右），不用鼠标位置（会漂移）。
      const endRange = sel.getRangeAt(0).cloneRange()
      endRange.collapse(false)
      const rect = endRange.getBoundingClientRect()
      if (!rect) return
      // 工具栏居中于 x：按半宽钳进视口，390 窄屏选到行首/行尾也不溢出
      const half = isMine.value ? 150 : 56
      const x = Math.min(Math.max(rect.left + 6, half + 8), Math.max(half + 8, window.innerWidth - half - 8))
      selTip.value = { show: true, lastTxt: txt, x, y: Math.max(8, rect.top - 44) }
    } catch (e) { /* 忽略 */ }
  }, 120)
}
const hideSelTip = () => { clearTimeout(selTimer); selTip.value.show = false }
const locateBySelection = () => {
  const sel = window.getSelection()
  const txt = sel ? sel.toString().trim() : ''
  if (txt.length >= 2) {
    commentAnchor.value = txt.slice(0, 60)
    toast.success(tr('已定位到选中段落'))
  } else {
    pickAnchor()
  }
  selTip.value.show = false
  // 立即滚动到评论区，让用户看到锚点效果并可直接输入评论
  nextTick(() => {
    const box = document.querySelector('.comment-box')
    if (box) box.scrollIntoView({ behavior: 'smooth', block: 'start' })
    setTimeout(() => inputRef.value?.focus(), 400)
  })
}
// 从评论区锚点跳回正文对应位置，平滑滚动后用浏览器原生选区选中锚点文字（点击别处自动取消）
const scrollToAnchorText = (text) => {
  const t = String(text || '').trim()
  if (!t) return
  const mb = document.querySelector('.reader-md, .markdown-body')
  if (!mb) return
  // 用锚点前缀（前 12 字）做匹配键：markdown 行内格式（粗体/公式/链接）会把选中文字拆成多个文本节点，
  // 完整 60 字跨节点匹配必然失败；前缀 12 字足够定位到段落
  const key = t.length > 12 ? t.slice(0, 12) : t
  const walker = document.createTreeWalker(mb, NodeFilter.SHOW_ELEMENT)
  const TAGS = ['P', 'LI', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'TD', 'BLOCKQUOTE', 'PRE', 'DIV']
  let best = null
  while (walker.nextNode()) {
    const el = walker.currentNode
    if (!TAGS.includes(el.tagName)) continue
    if ((el.textContent || '').includes(key)) { best = el; break }
  }
  if (!best) { toast.info(tr('正文中找不到该锚点文字（内容可能已修改）')); return }
  best.scrollIntoView({ behavior: 'smooth', block: 'center' })
  // 等滚动到位后用 Range 选中锚点文字（浏览器原生选中样式）
  setTimeout(() => {
    try {
      const textNode = [...best.childNodes].find(n => n.nodeType === 3 && n.textContent.includes(key))
      const range = document.createRange()
      if (textNode) {
        const start = textNode.textContent.indexOf(key)
        range.setStart(textNode, start)
        range.setEnd(textNode, start + key.length)
      } else {
        range.selectNodeContents(best)
      }
      const sel = window.getSelection()
      sel.removeAllRanges()
      sel.addRange(range)
    } catch (e) { /* 忽略 */ }
  }, 450)
}
const reported = ref(0)

const slugify = (s) => {
  const text = String(s || '').replace(/<[^>]+>/g, '')
  return text
    .trim()
    .toLowerCase()
    .replace(/[^\w\u4e00-\u9fa5]+/g, '-')
    .replace(/-+/g, '-')
    .replace(/^-|-$/g, '') || 'section'
}
const md = new MarkdownIt({ html: false, linkify: true, breaks: true, highlight: (code, lang) => {
  if (lang && hljs.getLanguage(lang)) return hljs.highlight(code, { language: lang }).value
  return hljs.highlightAuto(code).value
}}).use(anchor, {
  level: [1, 2, 3],
  slugify,
  permalink: anchor.permalink.linkInsideHeader({ symbol: '§', class: 'header-anchor', placement: 'before' }),
}).use(emoji).use(mathInlinePlugin).use(mdImgSize)
setupAnnotation(md)
installNightMd(md) // 夜修同步：引用卡/待办/目录/片段引用
// 自定义块容器：例题 / 公式 / 提示 / 信息 / 警告 / 注意（:::example / :::formula / :::tip …）
const createBlock = (klass, defaultTitle) => [Container, klass, {
  render(tokens, idx) {
    const token = tokens[idx]
    const info = token.info.trim().slice(klass.length).trim()
    if (token.nesting === 1) {
      if (klass === 'details') return `<details class="custom-block details"><summary>${info || defaultTitle}</summary>\n`
      return `<div class="${klass} custom-block"><p class="custom-block-title">${info || defaultTitle}</p>\n`
    }
    if (klass === 'details') return `</details>\n`
    return `</div>\n`
  }
}]
md.use(...createBlock('example', tr('例题')))
md.use(...createBlock('formula', tr('公式')))
md.use(...createBlock('tip', tr('提示')))
md.use(...createBlock('info', tr('信息')))
md.use(...createBlock('warning', tr('警告')))
md.use(...createBlock('danger', tr('注意')))
md.use(...createBlock('details', tr('详细信息')))
md.use(alerts) // GitHub 风格警报：> [!NOTE] / [!TIP] / [!IMPORTANT] / [!WARNING] / [!CAUTION]

// ── 代码块：容器包裹 + 行高亮 {n} + 行号 :line-numbers（与 Docs 阅读一致） ──
md.renderer.rules.fence = function (tokens, idx, options, env, self) {
  const token = tokens[idx]
  const unescape = (str) => md.utils.unescapeAll(str).trim()
  const info = token.info ? unescape(token.info) : ''
  let rawInfo = info
  let langName = ''
  let lineNumbersMode = false
  let lineNumbersStart = 1
  const highlights = []
  // 1. 标题 [foo]（code-group tab 用）
  const titleMatch = rawInfo.match(/\[(.*?)\]/)
  if (titleMatch) rawInfo = rawInfo.replace(/\[.*?\]/, '')
  // 2. 高亮 {4,6-10}
  const rangeMatch = rawInfo.match(/\{([0-9,\s-]+)\}/)
  if (rangeMatch) {
    const rangeStr = rangeMatch[1]
    rawInfo = rawInfo.replace(/\{.*?\}/, '')
    rangeStr.split(',').forEach(part => {
      part = part.trim()
      if (part.includes('-')) {
        const [s, e] = part.split('-')
        for (let i = parseInt(s, 10); i <= parseInt(e, 10); i++) highlights.push(i)
      } else if (part) highlights.push(parseInt(part, 10))
    })
  }
  // 3. 行号 :line-numbers(=start)?
  const lnMatch = rawInfo.match(/:line-numbers(?:=(\d+))?/)
  if (lnMatch) {
    lineNumbersMode = true
    if (lnMatch[1]) lineNumbersStart = parseInt(lnMatch[1], 10)
    rawInfo = rawInfo.replace(/:line-numbers(?:=\d+)?/, '')
  }
  // 4. 语言
  langName = rawInfo.trim().split(/\s+/)[0] || ''
  // 5. 高亮代码（先剥 [!code …] 装饰，行类标在 span 上）
  const decor = parseCodeDecorations(token.content)
  let code = options.highlight ? options.highlight(decor.code, langName) : ''
  if (!code) code = md.utils.escapeHtml(decor.code)
  code = codeLinesHtml(code, decor, highlights)
  // 6. 行数
  const lines = token.content.split(/\r?\n/)
  if (lines[lines.length - 1] === '') lines.pop()
  // 7. wrapper 类
  const wrapperClasses = ['code-block-wrapper']
  if (lineNumbersMode) wrapperClasses.push('line-numbers-mode')
  // 8. code-group 内第一个加 active
  if (idx > 0 && tokens[idx - 1].type === 'container_code-group_open') {
    wrapperClasses.push('active')
  }
  const highlightOverlay = '' // 行高亮走 code-line 类
  // 10. 行号
  let lineNumbersHtml = ''
  if (lineNumbersMode) {
    lineNumbersHtml = '<div class="line-numbers-wrapper">'
    for (let i = 0; i < lines.length; i++) lineNumbersHtml += `<span class="line-number">${lineNumbersStart + i}</span><br>`
    lineNumbersHtml += '</div>'
  }
  const label = `<span class="code-lang">${langName || 'text'}</span>`
  const copyBtn = `<button class="copy-code-btn" aria-label="${tr('复制代码')}" data-code="${encodeURIComponent(token.content)}"></button>`
  return `<div class="${wrapperClasses.join(' ')}">` +
    `<div class="code-header">${label}${copyBtn}</div>` +
    lineNumbersHtml + highlightOverlay +
    `<pre class="language-${langName}"><code class="language-${langName}">${code}</code></pre>` +
    `</div>`
}
// ── 代码组 ::: code-group（tabs 切换） ──
md.use(Container, 'code-group', {
  render: function (tokens, idx) {
    if (tokens[idx].nesting === 1) {
      let tabs = ''
      let i = idx + 1
      let first = true
      while (i < tokens.length && tokens[i].type !== 'container_code-group_close') {
        if (tokens[i].type === 'fence') {
          const info = tokens[i].info ? md.utils.unescapeAll(tokens[i].info).trim() : ''
          const m = info.match(/\[(.*?)\]/)
          const title = m ? m[1] : (info.split(/\s+/)[0] || 'Code')
          tabs += `<div class="code-group-tab ${first ? 'active' : ''}" role="tab" tabindex="${first ? '0' : '-1'}" aria-selected="${first ? 'true' : 'false'}">${title}</div>`
          first = false
        }
        i++
      }
      return `<div class="code-group"><div class="code-group-tabs" role="tablist" aria-label="${tr('代码示例')}">${tabs}</div><div class="code-group-blocks">\n`
    }
    return `</div></div>\n`
  }
})
// tabs 切换 + 复制按钮（document 委托）
const onCodeGroupClick = (e) => {
  // 评论/AI 总结里的图同样点开大图（正文图走 onContentClick；这里文档委托，
  // 不给整段评论 div 加 @click，免得键盘焦点多一个无意义的 Tab 位）
  if (e.target.tagName === 'IMG' && e.target.closest('.c-content, .summary-body')) {
    viewerUrl.value = e.target.currentSrc || e.target.src
    viewerOpen.value = true
    return
  }
  // 点语言标签也复制（平时显语言、点变复制；触屏没有 hover）
  if (e.target.classList.contains('code-lang')) {
    const btn = e.target.closest('.code-block-wrapper')?.querySelector('.copy-code-btn')
    if (btn) btn.click()
    return
  }
  if (e.target.classList.contains('copy-code-btn')) {
    const code = decodeURIComponent(e.target.getAttribute('data-code') || '')
    const label = e.target.closest('.code-block-wrapper')?.querySelector('.code-lang')
    const done = () => {
      e.target.classList.add('copied')
      if (label) {
        // 原语言只记第一次：连点时 label 已是「已复制」，再当原语言存就会永久卡死
        if (!label.dataset.lang) label.dataset.lang = label.textContent
        clearTimeout(label._copyTimer)
        label.textContent = tr('已复制'); label.style.opacity = '1'
        label._copyTimer = setTimeout(() => { label.textContent = label.dataset.lang; label.style.opacity = '' }, 2000)
      }
      clearTimeout(e.target._copyTimer)
      e.target._copyTimer = setTimeout(() => e.target.classList.remove('copied'), 2000)
    }
    const fallback = () => {
      const ta = document.createElement('textarea')
      ta.value = code; ta.style.position = 'fixed'; ta.style.opacity = '0'
      document.body.appendChild(ta); ta.select()
      let ok = false
      try { ok = document.execCommand('copy') } catch (err) { ok = false }
      ta.remove()
      if (ok) done(); else toast.error(tr('复制失败，长按代码手动复制'))
    }
    if (navigator.clipboard?.writeText) navigator.clipboard.writeText(code).then(done).catch(fallback)
    else fallback()
    return
  }
  if (e.target.classList.contains('code-group-tab')) {
    const tabs = e.target.parentElement
    const blocks = tabs.nextElementSibling
    if (!blocks || !blocks.classList.contains('code-group-blocks')) return
    const idx = [...tabs.children].indexOf(e.target)
    tabs.querySelectorAll('.code-group-tab').forEach((t) => {
      const on = t === e.target
      t.classList.toggle('active', on)
      t.setAttribute('aria-selected', on ? 'true' : 'false')
      t.tabIndex = on ? 0 : -1
    })
    blocks.querySelectorAll('.code-block-wrapper').forEach((b, i) => b.classList.toggle('active', i === idx))
  }
}
// 代码组 tab 键盘：Enter/空格选中，左右方向键在 tab 间移动并选中
const onCodeGroupKey = (e) => {
  const tab = e.target?.closest?.('.code-group-tab')
  if (!tab) return
  const tabs = [...tab.parentElement.querySelectorAll('.code-group-tab')]
  const i = tabs.indexOf(tab)
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); tab.click() }
  else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
    e.preventDefault()
    const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length]
    next.click(); next.focus()
  }
}
// MathJax 迟到/补载就绪后重渲染，公式不永久露源码
const mathReady = ref(!!(window.MathJax && window.MathJax.tex2svg))
const onMathReady = () => { mathReady.value = true }
ensureMathJax()
const rendered = computed(() => { void mathReady.value; return doc.value ? md.render(doc.value.content) : '' })

// 路由参数是对外 key（public_id），兼容旧数字 id 链接；数字 id 等拿到文档后从 doc 取
const docKey = computed(() => route.params.key || route.params.id)
const docId = computed(() => doc.value?.id || null)
const isPublic = computed(() => isPublicDoc(doc.value))
// 批注/页边注只有作者能建改删（后端同一道门，App 的笔也只对自己文章出现）；
// 别人的笔记网页只读展示，不摆点了才报错的按钮。
const isMine = computed(() => !!doc.value && auth.isLogin && doc.value.user_id === auth.user?.id)
// 作者关下载时非作者/非管理员：下载按钮与附件预览/下载一律不摆（后端同口径拦截，点了才报错最烦）
const canDownload = computed(() => canDownloadDoc(doc.value, auth.isLogin ? auth.user : null))
// 附件卡（2026-12-26 覆盖全类型）：统一解析公开相对路径与私密签名 URL，
// 图片/PDF/Office/文本/音视频给预览，压缩包等明说不支持在线预览只给下载。
const previewOpen = ref(false)
const attInfo = computed(() => attachmentInfo(doc.value?.attachment))
const attSizeText = computed(() => fmtFileSize(doc.value?.attachment_size))
const attPreview = ref(null) // {kind:'text'|'video'|'audio', text?, error?}
async function openAttachmentPreview() {
  const info = attInfo.value
  if (!info || !info.previewable) return
  if (info.kind === 'document') { previewOpen.value = true; return }
  if (info.kind === 'image') { viewerUrl.value = info.url; viewerOpen.value = true; return }
  if (info.kind === 'video' || info.kind === 'audio') { attPreview.value = { kind: info.kind }; return }
  // 文本/CSV：走附件自身 URL（私密带签名）拉取，上限 256KB 防大文件卡死
  attPreview.value = { kind: 'text', text: '', loading: true }
  try {
    const r = await fetch(info.url)
    if (!r.ok) throw new Error('http ' + r.status)
    const buf = await r.arrayBuffer()
    const slice = buf.slice(0, 256 * 1024)
    attPreview.value = {
      kind: 'text',
      text: new TextDecoder('utf-8', { fatal: false }).decode(slice),
      truncated: buf.byteLength > slice.byteLength,
    }
  } catch (e) {
    attPreview.value = { kind: 'text', error: tr('文本预览加载失败，可以下载后查看') }
  }
}

// ── 阅读大纲 ──
const outline = ref([])
const outlineOpen = ref(false)
const activeId = ref('')
const collectOutline = () => {
  const mb = document.querySelector('.markdown-body')
  const hs = mb ? [...mb.querySelectorAll('h1, h2, h3')] : []
  // 同时缓存标题位置，滚动时不再逐个 getBoundingClientRect（避免强制同步布局卡顿）
  outline.value = hs.map(h => ({ id: h.id, title: h.innerText.replace(/^§\s*/, '').trim().slice(0, 40), level: Number(h.tagName[1]), top: h.getBoundingClientRect().top + window.scrollY }))
}
const scrollToHeading = (id) => {
  const el = document.getElementById(id)
  if (el) {
    const top = el.getBoundingClientRect().top + window.scrollY - 90
    window.scrollTo({ top, behavior: 'smooth' })
    outlineOpen.value = false
  }
}

// ── 底部进度条：点按 / 拖动跳转 ──
// 拖动时滑块跟手指/鼠标走（dragRatio），不跟滚动进度走：滚动事件有延迟，
// 而且不阻止默认行为时浏览器会把拖动当成“选中文字”，选区自动滚动跟程序滚动打架，
// 直接用滚动进度画滑块就会一跳一跳；松手后 dragRatio 清空，滑块回到滚动进度（两者一致，不跳变）
const trackRef = ref(null)
let seeking = false
const dragRatio = ref(null)
const shownProgress = computed(() => dragRatio.value !== null ? Math.round(dragRatio.value * 100) : readProgress.value)
// 正文范围（进度口径只算正文，评论/打分区不算）
const bodyRange = () => {
  const mdEl = document.querySelector('.reader-md')
  if (!mdEl) return null
  return { top: mdEl.getBoundingClientRect().top + window.scrollY, height: mdEl.offsetHeight }
}
const seekToEvent = (e) => {
  const track = trackRef.value
  if (!track) return
  const rect = track.getBoundingClientRect()
  const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width))
  dragRatio.value = ratio
  const b = bodyRange()
  if (b) window.scrollTo({ top: scrollYForBodyRatio(ratio, window.innerHeight, b.top, b.height), behavior: seeking ? 'instant' : 'smooth' })
}
const onTrackDown = (e) => {
  // 阻止浏览器把这次拖动当成“选中文字”：不阻止的话，拖动会选中正文、选区自动滚动跟程序滚动打架，页面就一跳一跳
  e.preventDefault()
  seeking = true
  try { e.currentTarget.setPointerCapture(e.pointerId) } catch (err) {}
  seekToEvent(e)
}
const onTrackMove = (e) => { if (seeking) seekToEvent(e) }
const onTrackUp = () => { seeking = false; dragRatio.value = null; onScrollProgress(); saveProgress() }

// ── 正文内搜索：把命中包成 <mark>，上下切换跳转；关闭时拆掉标记 ──
const clearSearchMarks = () => {
  const mb = document.querySelector('.reader-md')
  if (!mb) return
  mb.querySelectorAll('mark.rd-find').forEach((m) => {
    const p = m.parentNode
    if (!p) return
    p.replaceChild(document.createTextNode(m.textContent), m)
    p.normalize()
  })
  searchMarks.value = []
  searchIdx.value = -1
}
const jumpToMatch = (i) => {
  const marks = searchMarks.value
  if (!marks.length) return
  searchIdx.value = ((i % marks.length) + marks.length) % marks.length
  marks.forEach((m, j) => m.classList.toggle('on', j === searchIdx.value))
  marks[searchIdx.value].scrollIntoView({ behavior: 'smooth', block: 'center' })
}
const runSearch = () => {
  clearSearchMarks()
  const q = (searchQuery.value || '').trim()
  if (!q) return
  const mb = document.querySelector('.reader-md')
  if (!mb) return
  const lower = q.toLowerCase()
  const walker = document.createTreeWalker(mb, NodeFilter.SHOW_TEXT)
  const nodes = []
  while (walker.nextNode()) {
    const n = walker.currentNode
    if (!n.nodeValue || !n.nodeValue.toLowerCase().includes(lower)) continue
    if (n.parentElement && n.parentElement.closest('mjx-container')) continue
    nodes.push(n)
  }
  for (const node of nodes) {
    const frag = document.createDocumentFragment()
    let rest = node.nodeValue
    while (true) {
      const i = rest.toLowerCase().indexOf(lower)
      if (i === -1) { if (rest) frag.appendChild(document.createTextNode(rest)); break }
      if (i > 0) frag.appendChild(document.createTextNode(rest.slice(0, i)))
      const m = document.createElement('mark')
      m.className = 'rd-find'
      m.textContent = rest.slice(i, i + q.length)
      frag.appendChild(m)
      searchMarks.value.push(m)
      rest = rest.slice(i + q.length)
    }
    node.parentNode.replaceChild(frag, node)
  }
  if (searchMarks.value.length) jumpToMatch(0)
}
let searchTimer = null
const onSearchInput = () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(runSearch, 300)
}
const closeSearch = () => { searchOpen.value = false; searchQuery.value = ''; clearSearchMarks() }
const readProgress = ref(0)
const onScrollProgress = () => {
  const b = bodyRange()
  readProgress.value = b ? bodyProgressPct(window.scrollY, window.innerHeight, b.top, b.height) : 0
}
const onScrollOutline = () => {
  if (!outline.value.length) return
  const mid = window.scrollY + window.innerHeight * 0.3
  let cur = ''
  for (const h of outline.value) {
    if (h.top <= mid) cur = h.id
  }
  activeId.value = cur
}
// ── 当前章节 + 本章剩余时间 ──
//    当前章节 = 滚动位置所在的最近 h2/h3（无标题时用全文）；剩余分钟 = 本章剩余字数 / 400 字每分钟。
const currentChapter = computed(() => {
  const h = outline.value.find(o => o.id === activeId.value)
  return h ? h.title : (doc.value?.title || '')
})
const remainMin = computed(() => {
  // 依赖 readProgress：滚动时重新计算，否则 computed 不会跟随滚动更新
  void readProgress.value
  if (readProgress.value >= 100) return 0
  const total = (doc.value?.content || '').replace(/\s/g, '').length
  if (!total) return 0
  const b = bodyRange()
  if (!b || b.height <= window.innerHeight) return Math.max(1, Math.round(total / 400))
  // 本章范围：当前标题 top → 下一标题 top（无下一标题则到正文末，不含评论区）
  const idx = outline.value.findIndex(o => o.id === activeId.value)
  const end = idx >= 0 && outline.value[idx + 1] ? outline.value[idx + 1].top : b.top + b.height
  const left = Math.max(0, end - (window.scrollY + window.innerHeight * 0.5))
  // 本章剩余字数 ≈ 全文字数 × 本章剩余高度占正文高度的比例
  const remainChars = Math.round(total * (left / b.height))
  // 还有内容没读完时至少显示 1 分钟（短文章总字数 <400 时直接 round 会得 0，误显“即将读完”）
  return remainChars > 0 ? Math.max(1, Math.round(remainChars / 400)) : 0
})
const remainText = computed(() => {
  if (readProgress.value >= 100) return outline.value.length ? tr('本章已读完') : tr('已读完正文')
  if (!outline.value.length) return remainMin.value > 0 ? tr('还剩约 {p1} 分钟', { p1: remainMin.value }) : tr('即将读完')
  return remainMin.value > 0 ? tr('本章还剩约 {p1} 分钟', { p1: remainMin.value }) : tr('本章即将读完')
})

// ── 阅读进度本地存取（供阅览室「正在读」用：zhiyu_progress_<docId>） ──
//    后端 read_logs 只有累计秒数、无按篇查询接口，所以进度只存本地；换设备不带走。
const progressKey = () => 'zhiyu_progress_' + docId.value
const saveProgress = () => {
  if (!docId.value || !doc.value) return
  try {
    localStorage.setItem(progressKey(), JSON.stringify({
      pct: readProgress.value,
      heading: currentChapter.value,
      y: window.scrollY,
      ts: Date.now(),
    }))
  } catch (e) { /* 忽略 */ }
  // 云端同步（best-effort：失败只留本地，不打扰阅读；≥98% 自动标记读完；游客只存本地，不每 3 秒打 401）
  if (!auth.isLogin) return
  api.post('/reading-progress', {
    doc_id: docId.value,
    pct: readProgress.value,
    heading: currentChapter.value || null,
    finished: readProgress.value >= 98,
  }).catch(() => {})
}
let saveTimer = null
const saveProgressThrottled = () => {
  if (saveTimer) return
  saveTimer = setTimeout(() => { saveTimer = null; saveProgress() }, 3000)
}
const restoreProgress = async () => {
  if (route.query.focus === 'comment') return
  // 书签跳转：?jump=<pct> 优先于上次进度
  const jump = Number(route.query.jump)
  if (Number.isFinite(jump) && jump >= 0 && jump <= 100) {
    jumpToPct(jump)
    // 文末作者/评分是异步渲染的，首跳时页高还没定型，0.8 秒后再按同一百分比补跳一次；
    // 用户若已手动滚动则不再补跳
    const y0 = window.scrollY
    setTimeout(() => { if (Math.abs(window.scrollY - y0) < 2) jumpToPct(jump) }, 800)
    return
  }
  // 云端优先（换设备也带走），拿不到再用本地；游客不发注定 401 的请求
  let pct = null
  if (auth.isLogin) {
    try {
      const r = await api.get('/reading-progress', { params: { doc_id: docId.value } })
      if (r.data && typeof r.data.pct === 'number') pct = r.data.pct
    } catch (e) { /* 忽略，走本地 */ }
  }
  if (pct == null) {
    try {
      const p = JSON.parse(localStorage.getItem(progressKey()) || 'null')
      if (p && typeof p.pct === 'number') pct = p.pct
    } catch (e) { /* 忽略 */ }
  }
  if (pct == null || pct < 2 || pct > 97) return
  const jumpTo = () => { const b = bodyRange(); if (b) window.scrollTo({ top: scrollYForBodyRatio(pct / 100, window.innerHeight, b.top, b.height), behavior: 'instant' }) }
  jumpTo()
  const y0 = window.scrollY
  setTimeout(() => { if (Math.abs(window.scrollY - y0) < 2) jumpTo() }, 1100)
}

// 滚动处理统一 rAF 节流：一次滚动帧内只执行一次，避免高频 getBoundingClientRect 卡顿
// 上下栏只由单击正文切换（yao 定案），滚动绝不自动藏/现——滚着读时栏忽隐忽现最烦
let scrollRaf = 0
const onScroll = () => {
  if (scrollRaf) return
  scrollRaf = requestAnimationFrame(() => {
    scrollRaf = 0
    onScrollProgress()
    onScrollOutline()
    saveProgressThrottled()
  })
}
let outlineRefreshTimer = null
const refreshOutlineSoon = () => {
  if (outlineRefreshTimer) clearTimeout(outlineRefreshTimer)
  outlineRefreshTimer = setTimeout(() => { collectOutline(); onScrollOutline(); onScrollProgress() }, 160)
}
const outlineWatch = watch(rendered, () => {
  fillToc(document.querySelector('.reader-card .markdown-body'))
  collectOutline()
  bindAnnotations(document.querySelector('.reader-card .markdown-body'), annMap.value, { editable: false })
  window.dispatchEvent(new Event('zhiyu:doodle-reflow'))
  loadAnnData()
}, { flush: 'post' })

// 路由切换（上一篇/下一篇/作者笔记）时重新加载
watch(() => route.params.key, (newKey, oldKey) => {
  // 草稿先存回旧篇再清空：直接清会把上一篇草稿带进下一篇（实测串篇），
  // 防抖 400ms 内切篇还会把旧草稿写到新篇 key 下
  if (oldKey && oldKey !== newKey) persistCommentDraft(oldKey)
  // 切篇先结算旧篇：未满 60 秒的阅读时长与待存进度不清就丢/串到新篇
  reportRead()
  saveProgress()
  if (saveTimer) { clearTimeout(saveTimer); saveTimer = null }
  annMap.value = {}
  marginNotes.value = []
  annError.value = false
  selTip.value.show = false
  delCmtOpen.value = false
  delCmtTarget.value = null
  annDelOpen.value = false
  highlightComment.value = null
  if (cmtDraftTimer) { clearTimeout(cmtDraftTimer); cmtDraftTimer = null }
  commentText.value = ''
  commentAnchor.value = ''
  replyTarget.value = null
  emojiOpen.value = false
  summary.value = ''
  summaryLoading.value = false
  if (summaryAbort) { summaryAbort.abort(); summaryAbort = null }
  rating.value = { count: 0, total: 0, dims: {}, tags: {}, mine: null, my_tags: [], remaining_today: 3 }
  ratingLoaded.value = false
  ratingError.value = false
  rateOpen.value = false
  author.value = null
  authorNotes.value = []
  friendState.value = ''
  seriesId.value = null
  seriesLabel.value = ''
  neighborKind.value = ''
  attPreview.value = null
  previewOpen.value = false
  viewerOpen.value = false
  commentsError.value = false
  loadError.value = false
  notFound.value = false
  doc.value = null
  comments.value = []
  cmtMentionOpen.value = false
  cmtMentionPeople.value = null
  commentTotal.value = 0
  commentStart.value = 0
  commentHasMore.value = false
  commentMoreError.value = false
  commentMoreLoading.value = false
  outline.value = []
  interact.value = {}
  prevNote.value = null
  nextNote.value = null
  summaryOpen.value = false
  inkDrafts.value = []
  inkDraftError.value = false
  annDraft.value = null
  mnEditId.value = null
  mnDelId.value = null
  closeSearch()
  toolbarVisible.value = loadToolbarPref() !== 'closed'
  if (focusMode.value) setFocus(false)
  typesetOpen.value = false
  outlineOpen.value = false
  bookmarksOpen.value = false
  bookmarked.value = false
  authorOpen.value = false
  rateSectionOpen.value = false
  readProgress.value = 0
  activeId.value = ''
  reported.value = 0
  readStart.value = Date.now()
  load()
})
// ── 全屏阅读器 UI（微信读书式）：点正文中央呼出工具栏，Esc / ← 回阅览室 ──
//    工具栏与底部进度条同显同隐；大纲是左侧滑出抽屉；排版 / 搜索是工具栏下的面板。
//    工具栏显隐偏好（P0'-2，P0-11 未兑现）：首次进入默认展开一次；用户点正文收起/呼出后
//    记住选择（zhiyu_reader_toolbar），下次按他的选择来，不再每次强制展开。
const TOOLBAR_PREF_KEY = 'zhiyu_reader_toolbar'
const loadToolbarPref = () => {
  try { return localStorage.getItem(TOOLBAR_PREF_KEY) } catch (e) { return null }
}
const toolbarVisible = ref(loadToolbarPref() !== 'closed')
const saveToolbarPref = () => {
  try { localStorage.setItem(TOOLBAR_PREF_KEY, toolbarVisible.value ? 'open' : 'closed') } catch (e) {}
}
const typesetOpen = ref(false)
const searchOpen = ref(false)
// 更多菜单（窄屏）：书签/搜索收进 ⋯ 菜单，工具栏单行放不下也不重叠；桌面端四个按钮全露，不显示更多
const moreOpen = ref(false)
const searchQuery = ref('')
const searchMarks = ref([])
const searchIdx = ref(-1)
const hintVisible = ref(false)
let hintTimer = null

// 排版：字号 / 行距 / 字体 / 背景 / 亮度，存本地（zhiyu_reader_typeset），只影响本阅读器正文
const typeset = ref({ fs: 15.5, lh: 2, font: 'sans', bg: 'paper', brightness: 100 })
try {
  const saved = JSON.parse(localStorage.getItem('zhiyu_reader_typeset') || 'null')
  if (saved && typeof saved.fs === 'number') {
    typeset.value = {
      fs: saved.fs, lh: saved.lh || 2,
      font: saved.font === 'serif' ? 'serif' : 'sans',
      bg: ['paper', 'cream', 'dark'].includes(saved.bg) ? saved.bg : 'paper',
      brightness: typeof saved.brightness === 'number' ? Math.min(100, Math.max(60, saved.brightness)) : 100,
    }
  }
} catch (e) { /* 忽略 */ }
const mdStyle = computed(() => ({
  fontSize: typeset.value.fs + 'px',
  lineHeight: typeset.value.lh,
  fontFamily: typeset.value.font === 'serif' ? 'var(--font-display)' : undefined,
}))
const saveTypeset = () => {
  try { localStorage.setItem('zhiyu_reader_typeset', JSON.stringify(typeset.value)) } catch (e) {}
}
const setFontSize = (fs) => {
  typeset.value.fs = Math.min(19, Math.max(13.5, fs))
  saveTypeset()
}
const setLineHeight = (lh) => {
  typeset.value.lh = lh
  saveTypeset()
}
const setFont = (f) => { typeset.value.font = f; saveTypeset() }
const setReaderBg = (b) => { typeset.value.bg = b; saveTypeset() }
const setBrightness = (v) => { typeset.value.brightness = Math.min(100, Math.max(60, Number(v) || 100)); saveTypeset() }
watch(() => [typeset.value.fs, typeset.value.lh, typeset.value.font], () => nextTick(refreshOutlineSoon))

// 书签：存本地（zhiyu_bookmarks，docId → { heading, pct, ts, title, key }）。
// 后端没有书签接口，书签只留在这台设备上；title/key 一并存下，书签列表页直接用，
// 老条目没有 title/key 时列表页再按 id 查 /docs/<id> 补。
const bookmarked = ref(false)
const bookmarksOpen = ref(false)
const loadBookmark = () => {
  try {
    const all = JSON.parse(localStorage.getItem('zhiyu_bookmarks') || '{}')
    bookmarked.value = !!all[docId.value]
  } catch (e) { bookmarked.value = false }
}
const toggleBookmark = () => {
  let all = {}
  try { all = JSON.parse(localStorage.getItem('zhiyu_bookmarks') || '{}') } catch (e) {}
  if (all[docId.value]) {
    delete all[docId.value]
    bookmarked.value = false
    toast.info(tr('已取消书签'))
  } else {
    all[docId.value] = { heading: currentChapter.value, pct: readProgress.value, ts: Date.now(), title: doc.value?.title || '', key: docKey.value || '' }
    bookmarked.value = true
    toast.success(tr('已加入书签'))
  }
  try { localStorage.setItem('zhiyu_bookmarks', JSON.stringify(all)) } catch (e) {}
}
// 跳到指定阅读百分比（书签跳转 / ?jump= 用）
const jumpToPct = (pct) => {
  const p = Math.min(100, Math.max(0, Number(pct) || 0))
  const b = bodyRange()
  if (b) window.scrollTo({ top: scrollYForBodyRatio(p / 100, window.innerHeight, b.top, b.height), behavior: 'instant' })
}
// 书签列表里点了一条：本篇直接跳位置；别篇先跳过去，加载完再按 ?jump= 定位
const onBookmarkJump = (item) => {
  if (!item) return
  bookmarksOpen.value = false
  if (String(item.id) === String(docId.value)) {
    nextTick(() => jumpToPct(item.pct))
    return
  }
  if (item.key) {
    router.push('/zhiyu/notes/' + item.key + '?jump=' + Math.round(item.pct || 0))
  } else {
    toast.info(tr('这条旧书签没有文章链接，无法跳转'))
  }
}

const closePanels = () => { typesetOpen.value = false; searchOpen.value = false; outlineOpen.value = false; bookmarksOpen.value = false; moreOpen.value = false }
// 搜索面板打开后把焦点放进输入框：不能直接在模板里写 document.querySelector——
// 模板内联表达式里的 document 会被编译成 _ctx.document（undefined），一点搜索就报 pageerror。
const focusSearchInput = () => { nextTick(() => document.querySelector('.rd-search-input')?.focus()) }
const exitReader = () => { router.push(backTarget.value) }
// ── 一键沉浸（2026-12-29 桌面放宽）：隐工具栏/底栏/左右栏与全局 AI 球，正文卡占八九成宽，
//    顶部细进度 + 右下悬浮组（目录/回顶/到底/退出）；Esc 先退出沉浸、再按一次才离开阅读页。
//    与上方 immersive（阅览室进来藏作者卡/评论）是两回事，别混。
const focusMode = ref(false)
const setFocus = (on) => {
  focusMode.value = on
  document.body.classList.toggle('reader-focus', on)
  if (on) closePanels()
  // 卡宽变了，标题位置全变：等布局落定重采大纲锚点，目录高亮/剩余时间才不指错章
  nextTick(() => { collectOutline(); onScrollOutline(); onScrollProgress() })
}
const scrollReaderTop = () => window.scrollTo({ top: 0, behavior: 'smooth' })
const scrollReaderBottom = () => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' })
const onKeyDown = (e) => {
  if (e.key !== 'Escape') return
  if (typesetOpen.value || searchOpen.value || outlineOpen.value || bookmarksOpen.value || moreOpen.value) { closePanels(); return }
  if (focusMode.value) { setFocus(false); return }
  // 正在输入框里打字时按 Esc 不退出（避免写评论时误触回阅览室）
  const t = e.target
  if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return
  exitReader()
}
// 正文中央轻点呼出 / 收起工具栏：选了文字、点了链接/按钮/图片/代码操作时不触发
const onReaderTap = (e) => {
  const t = e.target
  // 只单击正文切换（yao 定案）：评分星/标签、评论文字、作者区、上下篇这些
  // 都在 article 里，此前点哪都切栏，点星评分栏就没了、版面还跟着跳
  if (!t.closest('.reader-md')) return
  if (t.closest('a, button, input, textarea, img, .code-block-wrapper, mark, .ann-block, summary')) return
  const sel = window.getSelection()
  if (sel && sel.toString().trim()) return
  // 点正文开关上下栏，并记住偏好
  toolbarVisible.value = !toolbarVisible.value
  saveToolbarPref()
  if (!toolbarVisible.value) closePanels()
}

// 全局 AI 助手「写评论」动作 → 填评论框
const onAiComment = (e) => {
  const text = e.detail?.text
  if (!text) return
  commentText.value = text
  nextTick(() => inputRef.value?.focus())
  toast.success(tr('AI 评论草稿已填入，可修改后发表'))
}

// 全局 AI 助手「插入笔记」动作 → 把 AI 内容追加到当前笔记（仅限自己的笔记）
const onAiInsert = async (e) => {
  const text = (e.detail?.text || '').trim()
  if (!text || !doc.value) return
  if (doc.value.user_id !== auth.user?.id) {
    toast.warning(tr('这是别人的笔记，不能直接插入；可用「存为笔记」保存到你的书房'))
    return
  }
  // 统一走 diff 预览：写入草稿并跳编辑页，编辑页自动弹红绿 diff，用户确认后才保存（不再直接写库）
  try {
    localStorage.setItem('zhiyu_draft_' + docId.value, JSON.stringify({
      title: doc.value.title, type: doc.value.type || tr('笔记'), visibility: doc.value.visibility,
      content: (doc.value.content || '') + '\n\n' + text, ts: Date.now(), ai: true,
    }))
  } catch (err) {}
  toast.info(tr('AI 的内容已带到编辑页，确认后再保存到这篇笔记。'))
  router.push('/zhiyu/edit/' + docId.value + '?from=note')
}
// 全局 AI 助手「去编辑页查看修改」→ 跳当前笔记的编辑页（编辑页会自动加载 AI 草稿并弹红绿 diff）
const onAiGotoCurrentEdit = () => {
  if (docId.value) router.push('/zhiyu/edit/' + docId.value + '?from=note')
}
const loadError = ref(false)
const commentsError = ref(false)
const applyCommentPage = (data, start, append) => {
  const items = Array.isArray(data?.items) ? data.items : []
  comments.value = append ? [...comments.value, ...items] : items
  commentTotal.value = typeof data?.total === 'number' ? data.total : comments.value.length
  commentStart.value = start
  commentHasMore.value = !!data?.has_more
}
const loadComments = async () => {
  const forDoc = docId.value
  try {
    const cm = await api.get(`/notes/${forDoc}/comments`, { params: { limit: COMMENT_PAGE, offset: 0 } })
    if (docId.value !== forDoc) return // 已切篇，旧篇评论不盖新篇
    applyCommentPage(cm.data, 0, false)
    commentsError.value = false
    commentMoreError.value = false
  } catch (e) { if (docId.value === forDoc) commentsError.value = true /* 留旧评论，界面明说可重试，不装没评论 */ }
}
const loadMoreComments = async () => {
  if (commentMoreLoading.value || !commentHasMore.value) return
  commentMoreLoading.value = true
  commentMoreError.value = false
  const forDoc = docId.value
  try {
    const offset = commentStart.value + comments.value.length
    const cm = await api.get(`/notes/${forDoc}/comments`, { params: { limit: COMMENT_PAGE, offset } })
    if (docId.value !== forDoc) { commentMoreLoading.value = false; return }
    applyCommentPage(cm.data, commentStart.value, true)
  } catch (e) { if (docId.value === forDoc) commentMoreError.value = true /* 已显示的留着，按钮变重试，不塌列表 */ }
  commentMoreLoading.value = false
}
// 发表后跳到最新一页：新评论在最后，逐页点加载更多找它太烦；
// 界面明说已跳到最新，可一键回第一页从头看
const loadLatestComments = async () => {
  const forDoc = docId.value
  const total = commentTotal.value + 1
  const start = Math.max(0, total - COMMENT_PAGE)
  try {
    const cm = await api.get(`/notes/${forDoc}/comments`, { params: { limit: COMMENT_PAGE, offset: start } })
    if (docId.value !== forDoc) return
    applyCommentPage(cm.data, start, false)
    commentsError.value = false
    commentMoreError.value = false
  } catch (e) { if (docId.value === forDoc) commentsError.value = true }
}
let loadSeq = 0
const load = async () => {
  const seq = ++loadSeq
  const forKey = docKey.value
  loading.value = true
  loadError.value = false
  notFound.value = false
  try {
    const res = await api.get('/docs/by-key/' + forKey)
    if (seq !== loadSeq) return // 已切到下一篇，旧响应不盖新篇
    doc.value = res.data
  } catch (e) {
    if (seq !== loadSeq) return
    if (e.response?.status === 403 || e.response?.status === 404) notFound.value = true
    else loadError.value = true
  }
  if (seq !== loadSeq) return
  if (doc.value) {
    try {
      const st = await api.get(`/notes/${docId.value}/interact`)
      if (seq !== loadSeq) return // 切篇后旧篇互动状态不盖新篇按钮
      interact.value = st.data
    } catch (e) { /* 互动状态拿不到不拖垮正文，按钮点了会再报 */ }
    if (isPublic.value) await loadComments()
    readStart.value = Date.now()
  }
  loading.value = false
  await nextTick()
  // 正文 DOM 这时才真正上屏（loading 期间 rendered 已算好、watch 已空跑），
  // 批注必须在这里再绑一次并拉数据，否则批注框不展开、不填字
  bindAnnotations(document.querySelector('.reader-card .markdown-body'), annMap.value, { editable: false })
  loadAnnData()
  loadInkDrafts()
  collectOutline()
  loadAuthor()
  loadRating()
  loadNeighbors()
  loadBookmark()
  restoreCommentDraft()
  // 回到上次读到的位置（本地进度，见 restoreProgress）
  setTimeout(restoreProgress, 350)
  // 通知跳转：?focus=comment 时定位到评论区，带 comment=id 时定位到那条评论。
  // 那条不在首屏（评论多）就走 around 跳到它所在页；已删明说，
  // 不静默滚到评论框装没事（改前点 @ 通知经常找不到还不说）。
  if (route.query.focus === 'comment') {
    const cid = route.query.comment
    if (cid && !comments.value.some(c => String(c.id) === String(cid))) {
      try {
        const cm = await api.get(`/notes/${docId.value}/comments`,
          { params: { limit: COMMENT_PAGE, around: cid } })
        applyCommentPage(cm.data, cm.data?.offset || 0, false)
      } catch (e) {
        if (e.response?.status === 404) toast.warning(tr('那条评论已经不在了，下面是这篇的评论区'))
        else toast.warning(tr('没定位到那条评论，下面是这篇的评论区'))
      }
    }
    await nextTick()
    setTimeout(() => {
      const el = (cid && document.querySelector(`[data-comment-id="${cid}"]`))
        || document.querySelector('.comment-box')
      if (cid && el?.dataset?.commentId) {
        highlightComment.value = String(cid)
        setTimeout(() => { highlightComment.value = null }, 5000)
      }
      if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }, 350)
  }
}

// 阅读时长上报（离开页面或每 60s）
const reportRead = async () => {
  // 游客不发注定 401 的上报；文档没加载出来也不发 /notes/null/read
  if (!auth.isLogin || !docId.value) return
  const secs = Math.floor((Date.now() - readStart.value) / 1000) - reported.value
  if (secs < 5) return
  reported.value += secs
  try { await api.post(`/notes/${docId.value}/read`, { seconds: secs }) } catch (e) { /* 忽略 */ }
}
let readTimer = null
onMounted(() => {
  bindAnnGlobal({ onDel: onDelAnn })
  load()
  readTimer = setInterval(reportRead, 60000)
  window.addEventListener('scroll', onScroll, { passive: true })
  window.addEventListener('resize', refreshOutlineSoon)
  window.addEventListener('keydown', onKeyDown)
  window.addEventListener('zhiyu:ai-comment', onAiComment)
  window.addEventListener('zhiyu:ai-insert', onAiInsert)
  window.addEventListener('zhiyu:ai-goto-current-edit', onAiGotoCurrentEdit)
  document.addEventListener('selectionchange', onSelChange)
  document.addEventListener('click', onCodeGroupClick)
  document.addEventListener('keydown', onCodeGroupKey)
  window.addEventListener('zhiyu:mathjax-ready', onMathReady)
  // 首次打开阅读器：工具栏默认已展开（见上方偏好），只用一枚轻 toast 告诉用户
  // “点正文中央可收起工具栏”；toast 贴在顶部工具栏下方，绝不盖评论输入框（只提示一次）
  try {
    if (!localStorage.getItem('zhiyu_reader_hint_shown')) {
      hintVisible.value = true
      hintTimer = setTimeout(() => { hintVisible.value = false }, 3500)
      localStorage.setItem('zhiyu_reader_hint_shown', '1')
    }
  } catch (e) { /* 忽略 */ }
})
onBeforeUnmount(() => {
  document.body.classList.remove('reader-focus')
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('resize', refreshOutlineSoon)
  window.removeEventListener('keydown', onKeyDown)
  window.removeEventListener('zhiyu:ai-comment', onAiComment)
  window.removeEventListener('zhiyu:ai-insert', onAiInsert)
  window.removeEventListener('zhiyu:ai-goto-current-edit', onAiGotoCurrentEdit)
  document.removeEventListener('selectionchange', onSelChange)
  document.removeEventListener('click', onCodeGroupClick)
  document.removeEventListener('keydown', onCodeGroupKey)
  window.removeEventListener('zhiyu:mathjax-ready', onMathReady)
  if (hintTimer) clearTimeout(hintTimer)
  if (saveTimer) { clearTimeout(saveTimer); saveTimer = null }
  saveProgress()
})
onBeforeUnmount(() => {
  clearInterval(readTimer)
  reportRead()
})

const requireLogin = () => {
  if (!auth.isLogin) {
    persistCommentDraft() // 先把没发表的评论落本机，登录回来恢复
    // 没写评论时别提「写的内容」——点赞/AI 总结/下载唤登录说这句是串话
    toast.warning(commentText.value.trim() ? tr('请先登录，写的内容已存好，登录后回来接着发') : tr('请先登录，登录后回来接着看'))
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return false
  }
  return true
}
const interactBusy = ref('')
const toggleLike = async () => {
  if (!requireLogin() || interactBusy.value) return
  interactBusy.value = 'like'
  const forDoc = docId.value
  try {
    if (interact.value.liked) await api.delete(`/notes/${forDoc}/like`)
    else await api.post(`/notes/${forDoc}/like`)
    if (docId.value !== forDoc) { interactBusy.value = ''; return } // 在途切篇不串改新篇按钮与计数
    if (docId.value === forDoc) interact.value.liked = !interact.value.liked
    doc.value.likes_count = Math.max(0, (doc.value.likes_count || 0) + (interact.value.liked ? 1 : -1))
  } catch (e) {
    // 别处已点过（另一标签页/App）：把本地状态对齐，别卡在点不亮
    if (e.response?.data?.error === 'already_liked' && docId.value === forDoc) interact.value.liked = true
    else toast.error(humanError(e, tr('操作失败')))
  }
  interactBusy.value = ''
}
const toggleFav = async () => {
  if (!requireLogin() || interactBusy.value) return
  interactBusy.value = 'fav'
  const forDoc = docId.value
  try {
    if (interact.value.favorited) await api.delete(`/notes/${forDoc}/favorite`)
    else await api.post(`/notes/${forDoc}/favorite`)
    if (docId.value !== forDoc) { interactBusy.value = ''; return } // 在途切篇不串改新篇按钮与计数
    if (docId.value === forDoc) interact.value.favorited = !interact.value.favorited
    doc.value.favorites_count = Math.max(0, (doc.value.favorites_count || 0) + (interact.value.favorited ? 1 : -1))
  } catch (e) {
    if (e.response?.data?.error === 'already_favorited' && docId.value === forDoc) interact.value.favorited = true
    else toast.error(humanError(e, tr('操作失败')))
  }
  interactBusy.value = ''
}
const share = async () => {
  if (!requireLogin() || interactBusy.value) return
  if (interact.value.shared) { toast.info(tr('已转发过')); return }
  interactBusy.value = 'share'
  const forDoc = docId.value
  try {
    await api.post(`/notes/${forDoc}/share`)
    if (docId.value === forDoc) interact.value.shared = true
    toast.success(tr('已转发到你的主页'))
  } catch (e) {
    if (e.response?.data?.error === 'already_shared') { if (docId.value === forDoc) interact.value.shared = true; toast.info(tr('已转发过')) }
    else toast.error(humanError(e, tr('操作失败')))
  }
  interactBusy.value = ''
}
const download = async () => {
  if (!requireLogin()) return
  try {
    const res = await api.post(`/notes/${docId.value}/download`)
    if (!(res.data.content || '').trim()) { toast.error(tr('笔记正文为空，没什么可下载的')); return }
    const blob = new Blob([res.data.content], { type: 'text/markdown;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = exportFilename(res.data.title || doc.value?.title, 'md')
    document.body.appendChild(a); a.click(); a.remove()
    setTimeout(() => URL.revokeObjectURL(a.href), 4000)
    doc.value.downloads_count += 1
    toast.success(tr('下载成功'))
  } catch (e) { toast.error(humanError(e, tr('下载失败，稍后再试'))) }
}
const replyTarget = ref(null)
const inputRef = ref(null)
// 评论 @选人（遗留组九）：候选走后端接口（参与者+作者，作者没评论
// 也在），首次打开面板时懒拉、按篇缓存；键盘上下选/回车 Tab 确认/Esc 关。
const cmtMentionOpen = ref(false)
const cmtMentionQuery = ref('')
const cmtMentionIndex = ref(0)
const cmtMentionPeople = ref(null) // null=还没拉
const cmtMentionLoading = ref(false)
const cmtMentionError = ref(false)
const cmtMentionPanel = ref(null)
const cmtMentionCandidates = computed(() =>
  filterMentionCandidates(cmtMentionPeople.value || [], cmtMentionQuery.value, auth.user?.id))
const loadCmtMentionPeople = async () => {
  if (!docId.value || cmtMentionLoading.value) return
  const forDoc = docId.value
  cmtMentionLoading.value = true
  cmtMentionError.value = false
  try {
    const r = await api.get(`/notes/${forDoc}/comments/mention-candidates`)
    if (docId.value !== forDoc) { cmtMentionLoading.value = false; return }
    cmtMentionPeople.value = r.data?.items || []
  } catch (e) { if (docId.value === forDoc) cmtMentionError.value = true }
  cmtMentionLoading.value = false
}
const onCommentInput = () => {
  autoGrowComment()
  if (!auth.isLogin) { cmtMentionOpen.value = false; return }
  const q = mentionQueryAtEnd(commentText.value)
  if (q !== null) {
    cmtMentionQuery.value = q
    cmtMentionIndex.value = 0
    cmtMentionOpen.value = true
    if (cmtMentionPeople.value === null) loadCmtMentionPeople()
  } else cmtMentionOpen.value = false
}
const pickCmtMention = (person) => {
  commentText.value = applyMentionPick(commentText.value, person.username)
  cmtMentionOpen.value = false
  nextTick(() => { inputRef.value?.focus(); autoGrowComment() })
}
const onCommentKeydown = (e) => {
  if (e.isComposing || e.keyCode === 229) return
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault(); cmtMentionOpen.value = false; sendComment(); return
  }
  if (!cmtMentionOpen.value) return
  if (e.key === 'Escape') { e.preventDefault(); cmtMentionOpen.value = false; return }
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault()
    cmtMentionIndex.value = moveMentionIndex(
      cmtMentionIndex.value, e.key === 'ArrowDown' ? 1 : -1,
      cmtMentionCandidates.value.length)
    nextTick(() => cmtMentionPanel.value
      ?.querySelector('.cmt-mention-row.active')?.scrollIntoView({ block: 'nearest' }))
    return
  }
  if (e.key === 'Enter' || e.key === 'Tab') {
    const person = cmtMentionCandidates.value[cmtMentionIndex.value]
    if (person) { e.preventDefault(); pickCmtMention(person) }
    else if (e.key === 'Tab') cmtMentionOpen.value = false
  }
}
// 评论框自适应高度（textarea，最高 120px 后内部滚动）
const autoGrowComment = () => {
  const el = inputRef.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.min(120, el.scrollHeight) + 'px'
}
const startReply = (c) => {
  if (!requireLogin()) return
  replyTarget.value = c
  inputRef.value?.focus()
}
// 删除评论：自定义主题确认框（不用浏览器原生 confirm）
const delCmtOpen = ref(false)
const delCmtTarget = ref(null)
const delCmtBusy = ref(false)
const askDelCmt = (c) => { delCmtTarget.value = c; delCmtOpen.value = true }
const confirmDelCmt = async () => {
  const c = delCmtTarget.value
  if (!c) return
  delCmtBusy.value = true
  const forDoc = docId.value
  try {
    await api.delete(`/notes/${forDoc}/comments/${c.id}`)
    if (docId.value !== forDoc) { delCmtOpen.value = false; delCmtTarget.value = null; return }
    comments.value = comments.value.filter(x => x.id !== c.id)
    if (replyTarget.value?.id === c.id) replyTarget.value = null
    commentTotal.value = Math.max(0, commentTotal.value - 1)
    doc.value.comments_count = Math.max(0, (doc.value.comments_count || 0) - 1)
    toast.success(tr('评论已删除'))
    delCmtOpen.value = false
    delCmtTarget.value = null
  } catch (e) {
    toast.error(humanError(e, tr('删除失败')))
  } finally {
    delCmtBusy.value = false
  }
}
const cancelReply = () => { replyTarget.value = null }
// 评论草稿存本机：游客写了字点发表去登录，登录回来原文还在（以前直接跳登录页，字全丢）
let cmtDraftTimer = null
const persistCommentDraft = (key) => {
  try {
    const raw = serializeCommentDraft({ text: commentText.value, anchor: commentAnchor.value })
    if (raw) localStorage.setItem(commentDraftKey(key || docKey.value), raw)
    else localStorage.removeItem(commentDraftKey(key || docKey.value))
  } catch (e) { /* 忽略 */ }
}
const clearCommentDraft = () => { try { localStorage.removeItem(commentDraftKey(docKey.value)) } catch (e) { /* 忽略 */ } }
const restoreCommentDraft = () => {
  try {
    const d = parseCommentDraft(localStorage.getItem(commentDraftKey(docKey.value)))
    if (d && !commentText.value) { commentText.value = d.text; if (d.anchor) commentAnchor.value = d.anchor; nextTick(autoGrowComment) }
  } catch (e) { /* 忽略 */ }
}
watch([commentText, commentAnchor], () => {
  if (cmtDraftTimer) clearTimeout(cmtDraftTimer)
  cmtDraftTimer = setTimeout(persistCommentDraft, 400)
})
const sendComment = async () => {
  if (busy.value) return
  if (!requireLogin()) return
  const content = commentText.value.trim()
  if (!content) return
  if (content.length > 1000) { toast.warning(tr('评论最多 1000 字，先删掉一些再发')); return }
  busy.value = true
  const forDoc = docId.value
  try {
    await api.post(`/notes/${forDoc}/comments`, { content, anchor: commentAnchor.value, parent_id: replyTarget.value?.id || null })
    // 在途切了篇：评论已发到旧篇，别清新篇输入框/草稿、别给新篇计数+1
    if (docId.value !== forDoc) { toast.success(tr('评论成功')); busy.value = false; return }
    commentText.value = ''
    commentAnchor.value = ''
    replyTarget.value = null
    cmtMentionOpen.value = false
    cmtMentionPeople.value = null
    clearCommentDraft()
    nextTick(autoGrowComment)
    doc.value.comments_count = (doc.value.comments_count || 0) + 1
    await loadLatestComments()
    toast.success(tr('评论成功'))
  } catch (e) { toast.error(humanError(e, tr('评论失败'))) }
  busy.value = false
}
const commentLikeBusy = ref(0)
const toggleCommentLike = async (c) => {
  if (!requireLogin() || commentLikeBusy.value) return
  commentLikeBusy.value = c.id
  const was = !!c.liked_by_me
  c.liked_by_me = !was
  c.likes_count = Math.max(0, (c.likes_count || 0) + (was ? -1 : 1))
  try {
    const r = was
      ? await api.delete(`/notes/${docId.value}/comments/${c.id}/like`)
      : await api.post(`/notes/${docId.value}/comments/${c.id}/like`)
    if (typeof r.data?.likes_count === 'number') c.likes_count = r.data.likes_count
  } catch (e) {
    if (e.response?.data?.error === 'already_liked') { c.liked_by_me = true }
    else { c.liked_by_me = was; c.likes_count = Math.max(0, (c.likes_count || 0) + (was ? 1 : -1)); toast.error(humanError(e, tr('点赞失败'))) }
  }
  commentLikeBusy.value = 0
}
const goUser = (uid) => { if (uid) router.push('/zhiyu/user/' + uid) }
const openNote = (n) => { const k = n?.public_id || n?.id; const f = route.query.from; if (k) router.push('/zhiyu/notes/' + k + (f ? '?from=' + f : '')) }

// ── 评论 emoji 快捷 ──
const emojis = ['👍', '🔥', '😂', '💯', '🙏', '📚', '💡', '✨', '❤️', '👏']
const emojiOpen = ref(false)
const insertEmoji = (e) => { commentText.value += e }
// ── 上一篇 / 下一篇：先同作者，再同科目（type），最后才兜底公开列表顺序 ──
const prevNote = ref(null)
const nextNote = ref(null)
const neighborKind = ref('') // series | author | type | public
const seriesLabel = ref('')
const seriesId = ref(null) // 本章所属合集，标签点开回目录
const loadNeighbors = async () => {
  if (!doc.value) return
  const forDoc = docId.value
  const authorId = doc.value.user_id
  const docType = doc.value.type
  neighborKind.value = ''
  // 合集章节优先：编进合集的文章上下篇就是上一章/下一章，不按同作者乱序
  try {
    const sr = await api.get(`/series/by-doc/${forDoc}`)
    if (docId.value !== forDoc) return
    const sn = pickSeriesNeighbors(sr.data?.data?.items || sr.data?.items)
    if (sn) {
      seriesId.value = sn.seriesId
      seriesLabel.value = sn.label
      // 只有一章时上下章都空：仍留回合集目录入口，上下篇走同作者兜底
      if (sn.prev || sn.next) {
        prevNote.value = sn.prev
        nextNote.value = sn.next
        neighborKind.value = 'series'
        return
      }
    }
  } catch (e) { /* 忽略，往下走 */ }
  const pick = (list) => {
    const idx = (list || []).findIndex(n => n.id === forDoc)
    if (idx < 0) return false
    if (idx > 0) prevNote.value = list[idx - 1] || null
    if (idx < list.length - 1) nextNote.value = list[idx + 1] || null
    return !!(prevNote.value || nextNote.value)
  }
  try {
    const an = await api.get(`/users/${authorId}/notes?scope=public`)
    if (docId.value !== forDoc) return
    if (pick(an.data || [])) { neighborKind.value = 'author'; return }
  } catch (e) { /* 忽略，往下走 */ }
  try {
    const res = await api.get('/docs?scope=public')
    if (docId.value !== forDoc) return
    const sameType = (res.data || []).filter(n => n.type === docType)
    if (pick(sameType)) { neighborKind.value = 'type'; return }
    if (pick(res.data || [])) { neighborKind.value = 'public'; return }
  } catch (e) { /* 忽略 */ }
}
const neighborLabel = computed(() => neighborKind.value === 'series' ? seriesLabel.value : neighborKind.value === 'author' ? tr('同作者') : neighborKind.value === 'type' ? tr('同科目') : neighborKind.value === 'public' ? tr('公开列表') : '')

// ── AI 总结 ──
const summary = ref('')
const summaryLoading = ref(false)
const summaryOpen = ref(false)
const summaryMd = (t) => { void mathReady.value; return md.render(t) }
// 生成中面板自动跟滚：贴着底部才跟，用户上滑看旧内容时不强拽；滑回底部自动恢复跟滚
const summaryBodyRef = ref(null)
const summaryFollow = ref(true)
let summaryAbort = null
// 关总结面板 = 真断流（不让它在后台继续生成烧额度），已出的保留
const closeSummary = () => { if (summaryAbort) summaryAbort.abort(); summaryOpen.value = false }
const onSummaryScroll = () => {
  const el = summaryBodyRef.value
  if (el) summaryFollow.value = isNearBottom(el)
}
watch(summary, () => {
  if (!summaryFollow.value) return
  nextTick(() => {
    const el = summaryBodyRef.value
    if (el) el.scrollTop = el.scrollHeight
  })
})
const renderCmt = (t) => { void mathReady.value; return md.render(t || '') }

// ── 正文图片点击放大 / 批注交互 ──
const viewerOpen = ref(false)
const viewerUrl = ref('')
const onContentClick = (e) => {
  const t = e.target
  const mark = t?.closest?.('.ann-mark')
  if (mark) { flashMarginNote(mark.dataset.annId); return }
  // 批注由全局委托处理（capture 阶段已拦截），这里只处理图片放大
  if (t && t.tagName === 'IMG') {
    viewerUrl.value = t.currentSrc || t.src
    viewerOpen.value = true
  }
}
// 正文 / 评论里的图片加载失败时直接隐藏（上传文件缺失时也不留破图）
const onContentImgError = (e) => {
  const t = e.target
  if (!t || t.tagName !== 'IMG' || t.dataset.imgRetryShown) return
  t.dataset.imgRetryShown = '1'
  const holder = document.createElement('button')
  holder.type = 'button'
  holder.className = 'img-retry'
  holder.textContent = tr('图片加载失败，点击重试')
  holder.onclick = () => {
    const u = t.dataset.origSrc || t.src
    t.dataset.imgRetryShown = ''
    t.style.display = ''
    holder.remove()
    t.src = u + (u.includes('?') ? '&' : '?') + '_r=' + Date.now()
  }
  t.dataset.origSrc = t.src
  t.style.display = 'none'
  t.insertAdjacentElement('afterend', holder)
}
// 删除批注（作者）：先确认；先把正文存好再删批注记录，任一步失败都不丢数据
const annDelOpen = ref(false)
const annDelTarget = ref(null)
const annDelBusy = ref(false)
const onDelAnn = (block, index) => {
  if (!auth.isLogin || doc.value?.user_id !== auth.user?.id) { toast.warning(tr('只能删除自己笔记的批注')); return }
  annDelTarget.value = { block, index }
  annDelOpen.value = true
}
const confirmDelAnn = async () => {
  const target = annDelTarget.value
  if (!target || annDelBusy.value) return
  const { block, index } = target
  const id = block.getAttribute('data-ann-id') || ''
  annDelBusy.value = true
  try {
    let newContent = doc.value.content || ''
    if (id) {
      newContent = newContent.replace(new RegExp(':::annotation\\s+' + id + '\\s*:::'), '').replace(/\n{3,}/g, '\n\n')
    } else {
      const re = /:::annotation\n[\s\S]*?\n:::/g
      let i = 0
      newContent = newContent.replace(re, (m) => {
        i += 1
        return i === index + 1 ? '' : m
      })
    }
    if (newContent === (doc.value.content || '')) {
      toast.warning(tr('正文里没找到这条批注，未删除'))
      annDelOpen.value = false
      return
    }
    await api.put('/docs/' + docId.value, { content: newContent, type: doc.value.type, title: doc.value.title })
    doc.value.content = newContent
    if (id) {
      delete annMap.value[id]
      marginNotes.value = marginNotes.value.filter(x => String(x.id) !== String(id))
      try { await api.delete('/annotations/' + id) } catch (e) { toast.warning(tr('批注已从正文移除，记录清理失败，刷新后可能还在')) }
    }
    toast.success(tr('批注已删除'))
    annDelOpen.value = false
    annDelTarget.value = null
  } catch (e) { toast.error(humanError(e, tr('删除失败，批注还在'))) }
  annDelBusy.value = false
}

// 批注记录加载（新格式批注：文字/笔迹存 note_annotations，按 id 拉取渲染）
const annMap = ref({})
const annError = ref(false)
const marginNotes = ref([])
const loadAnnData = async () => {
  if (!docId.value) return
  const forDoc = docId.value
  try {
    const res = await api.get('/notes/' + forDoc + '/annotations')
    if (docId.value !== forDoc) return // 旧篇批注不盖新篇
    const m = {}
    for (const r of res.data || []) {
      if (r.kind === 'note' && !r.ann_type) m[r.id] = { note_text: r.note_text || '', strokes: Array.isArray(r.strokes) ? r.strokes : [], canvas_w: r.canvas_w || 0, canvas_h: r.canvas_h || 0, img_path: r.img_path || '' }
    }
    annMap.value = m
    marginNotes.value = marginNotesFromRows(res.data || [])
    annError.value = false
    bindAnnotations(document.querySelector('.reader-card .markdown-body'), annMap.value, { editable: false })
    applyAnnMarks()
  } catch (e) { if (docId.value === forDoc) annError.value = true /* 留旧批注，界面明说可重试，不装没有批注 */ }
}
const jumpMarginNote = (n) => {
  // 正文里标上了就直接滚到标记（跨行内格式也是完整一段）；没标上
  // 再按锚点文字找段落，找不到 scrollToAnchorText 会明说
  const mark = document.querySelector('.ann-mark[data-ann-id="' + n.id + '"]')
  if (mark) { mark.scrollIntoView({ behavior: 'smooth', block: 'center' }); return }
  if (n.anchor) { scrollToAnchorText(n.anchor); return }
  if (typeof n.progress === 'number') jumpToPct(n.progress * 100)
}
// ── 高亮/下划线/页边注标回正文锚点（只读标记，不改正文数据）──
// 锚点跨行内格式（加粗/链接/代码把一句话拆成多个文本节点）时
// 按节点分段逐段包标记，整段都标上、点任意一段都能定位；
// 锚不到的在页边注条目里明说，不装标上了。
const applyAnnMarks = () => {
  const root = document.querySelector('.reader-card .markdown-body')
  if (!root) return
  root.querySelectorAll('.ann-mark').forEach(el => el.replaceWith(document.createTextNode(el.textContent || '')))
  root.normalize()
  const BLOCKS = 'p, li, h1, h2, h3, h4, h5, h6, td, th, blockquote, pre, div'
  // 收集可标文本节点（批注框/代码块/已有标记内不标），段落间插分隔
  const collect = () => {
    const texts = []
    const nodes = []
    let lastBlock = null
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT)
    let node
    while ((node = walker.nextNode())) {
      const parent = node.parentElement
      if (!parent || parent.closest('.ann-block, pre')) continue // 行内代码/已有标记内也能标，代码块不标
      const block = parent.closest(BLOCKS)
      if (lastBlock && block !== lastBlock) { texts.push(null); nodes.push(null) }
      lastBlock = block
      texts.push(node.textContent || '')
      nodes.push(node)
    }
    return { texts, nodes }
  }
  for (const n of marginNotes.value) {
    if (!['highlight', 'underline', 'margin-note'].includes(n.type) || !n.anchor) continue
    const { texts, nodes } = collect()
    const segs = findAnchorSegments(texts, n.anchor)
    n.anchored = !!segs
    if (!segs) continue
    for (const seg of segs) {
      const node = nodes[seg.node]
      if (!node) continue
      const range = document.createRange()
      range.setStart(node, seg.start)
      range.setEnd(node, seg.end)
      const mark = document.createElement('mark')
      mark.className = 'ann-mark ann-mark-' + n.type
      mark.dataset.annId = String(n.id)
      mark.title = n.type === 'margin-note' && n.text ? n.text : tr(n.label)
      try { range.surroundContents(mark) } catch (e) { n.anchored = false }
    }
  }
}
// 点正文标记/书签印章 → 滚到页边注条目看内容并闪一下
const flashMarginNote = (id) => {
  // 宽屏右栏与文末各有一份页边注（同一时刻只露一份）：闪看得见的那份，别滚去隐藏的
  const els = [...document.querySelectorAll('[data-mn-id="' + id + '"]')]
  const el = els.find(e => e.getClientRects().length) || els[0]
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.classList.add('mn-flash')
  setTimeout(() => el.classList.remove('mn-flash'), 1600)
}
// ── 选区新建高亮/下划线/文字批注（仅自己笔记，走既有批注接口）──
const annBusy = ref(false)
const annDraft = ref(null) // { sel, text } 文字批注小编辑卡（选区工具栏展开）
const postSelectionAnn = async (type, sel, text) => {
  const payload = buildSelectionAnnotation(type, sel, text, (readProgress.value || 0) / 100)
  if (!payload) { toast.warning(tr('先选中一段文字再批注')); return false }
  annBusy.value = true
  try {
    await api.post('/notes/' + docId.value + '/annotations', payload)
  } catch (e) {
    toast.error(humanError(e, tr('批注没存上，稍后再试')))
    annBusy.value = false
    return false
  }
  annBusy.value = false
  selTip.value.show = false
  annDraft.value = null
  window.getSelection()?.removeAllRanges()
  toast.success(type === 'highlight' ? tr('已高亮') : type === 'underline' ? tr('已加下划线') : tr('批注已保存'))
  await loadAnnData() // 刷新后仍在：以服务端列表为准重标锚点
  return true
}
const createSelectionAnn = (type) => {
  if (annBusy.value || !isMine.value) return
  const sel = selTip.value.lastTxt || ''
  if (type === 'margin-note') {
    annDraft.value = { sel, text: '' }
    const half = Math.min(184, window.innerWidth / 2 - 8)
    selTip.value.x = Math.min(Math.max(selTip.value.x, half + 8), Math.max(half + 8, window.innerWidth - half - 8))
    nextTick(() => document.querySelector('.sel-ann-input')?.focus())
    return
  }
  postSelectionAnn(type, sel, '')
}
const saveAnnDraft = () => {
  if (!annDraft.value || annBusy.value) return
  if (!annDraft.value.text.trim()) { toast.warning(tr('写一句批注再保存')); return }
  postSelectionAnn('margin-note', annDraft.value.sel, annDraft.value.text.trim())
}
// ── 自己的页边注改/删（他人的只读，不给按钮）──
const mnEditId = ref(null)
const mnEditText = ref('')
const mnDelId = ref(null)
const mnBusy = ref(false)
const editMarginNote = (n) => { mnEditId.value = n.id; mnEditText.value = n.text || ''; mnDelId.value = null }
const saveMarginNote = async (n) => {
  if (mnBusy.value) return
  mnBusy.value = true
  try {
    await api.put('/annotations/' + n.id, { note_text: mnEditText.value.trim() })
    n.text = mnEditText.value.trim()
    mnEditId.value = null
    toast.success(tr('已保存'))
    applyAnnMarks()
  } catch (e) { toast.error(humanError(e, tr('没存上，改动还在编辑框里'))) }
  mnBusy.value = false
}
const delMarginNote = async (n) => {
  if (mnBusy.value) return
  mnBusy.value = true
  try {
    await api.delete('/annotations/' + n.id)
    marginNotes.value = marginNotes.value.filter(x => x.id !== n.id)
    mnDelId.value = null
    toast.success(tr('已删除'))
    applyAnnMarks()
  } catch (e) { toast.error(humanError(e, tr('没删掉，这条还在'))) }
  mnBusy.value = false
}
// ── 手写草稿墨迹只读（App 草稿在 ink_strokes，网页只能看、改去 App）──
const inkDrafts = ref([])
const inkDraftError = ref(false)
const inkDraftMore = ref(0)
const loadInkDrafts = async () => {
  inkDrafts.value = []
  inkDraftError.value = false
  inkDraftMore.value = 0
  if (!auth.isLogin || !docId.value) return // 统一墨迹接口需登录；游客不摆假空区
  const forDoc = docId.value
  let metas
  try {
    const res = await api.get('/inks?note_id=' + forDoc)
    if (docId.value !== forDoc) return
    metas = inkDraftMetas(res.data)
  } catch (e) { if (docId.value === forDoc) inkDraftError.value = true; return }
  inkDraftMore.value = Math.max(0, metas.length - 20)
  const out = []
  for (const m of metas.slice(0, 20)) {
    const item = { id: m.id, plan: null, error: '' }
    try {
      const bin = await api.get('/inks/' + m.id + '/strokes', { responseType: 'arraybuffer' })
      const strokes = decodeZyik(bin.data)
      item.plan = planInkRender(strokes, m.canvas_w || 0, m.canvas_h || 0)
      if (!item.plan.totalStrokes) item.error = tr('这条草稿没有笔画')
    } catch (e) { item.error = tr('这条草稿的墨迹读不出来，去 App 里看') }
    out.push(item)
  }
  if (docId.value !== forDoc) return
  inkDrafts.value = out
  await nextTick()
  drawInkDrafts()
}
const drawInkDrafts = () => {
  document.querySelectorAll('canvas.ink-draft-canvas').forEach(cv => {
    const d = inkDrafts.value.find(x => String(x.id) === cv.dataset.draftId)
    const page = d?.plan?.pages[Number(cv.dataset.pageIdx || 0)]
    if (!page) return
    const cssW = cv.clientWidth || 640
    const scale = Math.min(2, 1200 / Math.max(1, cssW))
    cv.width = Math.round(cssW * scale)
    cv.height = Math.round(cssW * (page.viewH / page.viewW) * scale)
    const ctx = cv.getContext('2d')
    if (!ctx) return
    // 暖纸垫底：玄黑主题下墨迹也不沉底（纸面恒为暖纸色）
    ctx.fillStyle = '#f5efe2'
    ctx.fillRect(0, 0, cv.width, cv.height)
    const sx = cv.width / page.viewW, sy = cv.height / page.viewH
    ctx.lineCap = 'round'; ctx.lineJoin = 'round'
    for (const s of page.strokes) {
      ctx.save()
      ctx.globalAlpha = s.alpha
      ctx.strokeStyle = s.color
      ctx.lineWidth = Math.max(1, s.width * sx)
      ctx.beginPath()
      s.points.forEach((p, i) => {
        const x = (p[0] - page.minX) * sx, y = (p[1] - page.minY) * sy
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y)
      })
      if (s.points.length === 1) ctx.lineTo((s.points[0][0] - page.minX) * sx + 0.1, (s.points[0][1] - page.minY) * sy)
      ctx.stroke()
      ctx.restore()
    }
  })
}
// 保险：批注数据一更新就重新绑定（防正文重渲染/数据加载的竞态导致批注没填上）
watch(annMap, () => {
  nextTick(() => {
    const root = document.querySelector('.reader-card .markdown-body')
    if (root) bindAnnotations(root, annMap.value, { editable: false })
  })
}, { deep: true })
// ── AI 流水线入口（网站版）：纸 AI 整理成笔记 / 出题到任务中心 / 生成闪卡。
// 明确点才建 ai/tasks 任务（不点不建），产物待确认进任务中心，不自动入库。
const pipelineBusy = ref('')
const showPaperNote = computed(() => canPaperNote(doc.value, auth.user))
const showPipeline = computed(() => canPipeline(doc.value, auth.user) || (!auth.isLogin && doc.value?.visibility === 'public'))
async function startAiTask(kind, target) {
  if (!requireLogin()) return
  if (pipelineBusy.value) return
  pipelineBusy.value = kind + ':' + (target || '')
  try {
    const payload = kind === 'paper_note'
      ? { kind, resource_id: docId.value }
      : { kind, target, resource_id: docId.value }
    const r = await api.post('/ai/tasks', payload)
    const taskId = r.data?.data?.task_id
    if (!taskId) throw new Error(tr('任务没建起来'))
    registerAiTask({
      taskId, kind, target: target || null,
      title: aiTaskTitle(kind, target, doc.value?.title),
      status: r.data.data.status || 'pending',
      params: payload, savedItems: [],
      at: new Date().toLocaleString('zh-CN', { hour12: false }),
    })
    toast.success(tr('已开始，去任务中心看进度'))
    router.push('/zhiyu/tasks')
  } catch (e) {
    toast.error(e?.response?.data?.error?.message || e?.response?.data?.error || tr('没建起来，稍后再试'))
  }
  pipelineBusy.value = ''
}
const aiSummary = async () => {
  if (summaryLoading.value) return // 连点开两条流会串字、双倍烧额度
  if (!requireLogin()) return
  summaryOpen.value = true
  summaryLoading.value = true
  summaryFollow.value = true
  summary.value = ''
  try {
    const token = localStorage.getItem('kb_token') || ''
    summaryAbort = new AbortController()
    const resp = await fetch('/api/ai/chat', {
      method: 'POST',
      signal: summaryAbort.signal,
      headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
      body: JSON.stringify({ question: tr('请总结这篇笔记的核心要点（分点列出），并说明哪些地方需要特别注意'), note_id: docId.value, stream: true }),
    })
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}))
      summary.value = resp.status === 402 ? tr('免费额度已用完，可去知屿币商城兑换 AI 次数。')
        : resp.status === 401 ? tr('登录已过期，请重新登录后再总结。')
        : tr('总结没生成出来，请稍后再试。')
    } else {
      const reader = resp.body.getReader()
      const decoder = new TextDecoder('utf-8')
      let buf = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += decoder.decode(value, { stream: true })
        const parts = buf.split('\n\n')
        buf = parts.pop()
        for (const part of parts) {
          const line = part.split('\n').find(l => l.startsWith('data:'))
          if (!line) continue
          try {
            const obj = JSON.parse(line.slice(5).trim())
            if (obj.delta) summary.value += obj.delta
            else if (obj.error) summary.value += (summary.value ? '\n\n' : '') + tr('（总结中断，可重新点 AI 总结再试）')
          } catch (e) { /* 忽略 */ }
        }
      }
    }
  } catch (e) {
    if (e && e.name === 'AbortError') {
      if (summary.value) summary.value += '\n\n' + tr('（已停止）')
    } else {
      summary.value = summary.value
        ? summary.value + '\n\n' + tr('（总结中断，可重新点 AI 总结再试）')
        : tr('网络不通，总结没生成出来，可重新点 AI 总结再试。')
    }
  }
  summaryAbort = null
  summaryLoading.value = false
}

// ── 作者卡片 ──
// 文末分区默认收起，点开再展开（微信读书式）
const authorOpen = ref(false)
const rateSectionOpen = ref(false)
const author = ref(null)
const authorRestricted = computed(() => !!(author.value?.cancelled || author.value?.restricted || author.value?.profile_private))
const authorNotes = ref([])
const friendState = ref('')
const loadAuthor = async () => {
  if (!doc.value?.user_id) return
  const forDoc = docId.value
  const authorId = doc.value.user_id
  try {
    const [ap, an] = await Promise.all([
      api.get('/users/' + authorId),
      api.get(`/users/${authorId}/notes?scope=public`),
    ])
    if (docId.value !== forDoc) return // 已切篇，旧作者卡不盖新篇
    author.value = ap.data
    authorNotes.value = (an.data || []).filter(n => n.id !== forDoc).slice(0, 15)
    if (auth.isLogin && auth.user?.id !== authorId) {
      const fr = await api.get('/friends')
      if (docId.value !== forDoc) return
      if (fr.data?.list) {
        const f = fr.data.list.find(x => x.other_id === authorId)
        friendState.value = f ? (f.status === 'accepted' ? '好友' : (f.direction === 'incoming' ? '待处理' : '申请中')) : ''
      }
    }
  } catch (e) { /* 忽略 */ }
}
const followBusy = ref(false)
const toggleFollowAuthor = async () => {
  if (!requireLogin() || followBusy.value || !author.value) return
  // 取关先确认并点名（与广场/关注列表同口径，误点找不回来）
  if (author.value.is_following) {
    try {
      await confirmDialog(tr('确定取消关注「{a}」吗？', { a: author.value.nickname || author.value.username || '' }), tr('取消关注'),
        { confirmButtonText: tr('取消关注'), cancelButtonText: tr('再想想'), type: 'warning' })
    } catch (e) { return }
  }
  followBusy.value = true
  try {
    const res = await api.post('/follows/toggle', { user_id: author.value.id })
    author.value.is_following = res.data.following
    if (typeof res.data.followers_count === 'number') author.value.followers_count = res.data.followers_count
    toast.success(res.data.following ? tr('已关注') : tr('已取消关注'))
  } catch (e) { toast.error(humanError(e, tr('操作失败'))) }
  followBusy.value = false
}
const friendReqBusy = ref(false)
const sendFriendReq = async () => {
  if (!requireLogin() || friendReqBusy.value) return
  friendReqBusy.value = true
  try {
    const res = await api.post('/friends/request', { user_id: doc.value.user_id })
    // 对方已申请我时后端直接成好友，别误显「申请中」
    friendState.value = res.data?.auto_accepted ? '好友' : '申请中'
    toast.success(res.data?.auto_accepted ? tr('对方也申请了你，已成为好友') : tr('好友申请已发送'))
  } catch (e) {
    const st = e.response?.data?.state
    if (st === 'friends') friendState.value = '好友'
    else if (st === 'pending_out') friendState.value = '申请中'
    else if (st === 'pending_in') friendState.value = '待处理'
    toast.error(humanError(e, tr('发送失败')))
  }
  friendReqBusy.value = false
}
</script>

<template>
  <div class="reader-page" :class="{ 'has-toolbar': toolbarVisible && !focusMode, focus: focusMode, 'rd-bg-cream': typeset.bg === 'cream', 'rd-bg-dark': typeset.bg === 'dark' }">
    <!-- 沉浸顶部细进度：工具栏/底栏都藏了，进度只剩这一条贴顶细线 -->
    <div v-if="doc && focusMode" class="rd-focus-progress" :style="{ width: readProgress + '%' }" aria-hidden="true"></div>
    <!-- 亮度：低于 100% 时盖一层黑色半透明遮罩（不拦截点击，工具栏/抽屉/弹窗在它上面） -->
    <div v-if="typeset.brightness < 100" class="rd-dim" :style="{ background: 'rgba(0,0,0,' + ((100 - typeset.brightness) / 100).toFixed(2) + ')' }"></div>

    <!-- 顶部工具栏：点正文中央呼出 / 再点收起；Esc 或 ← 回阅览室 -->
    <Transition name="rd-bar">
      <header v-if="toolbarVisible && !focusMode && doc" class="rd-toolbar" :class="{ 'rd-toolbar--desktop': isDesktopApp }">
        <button class="rd-tb-btn rd-back" type="button" :aria-label="$t('返回')" @click="exitReader">
          <span class="rd-back-arrow">←</span>
        </button>
        <span class="rd-tb-title">{{ doc.title }}</span>
        <div class="rd-tb-acts">
          <button class="rd-tb-btn" :class="{ on: outlineOpen }" type="button" :aria-expanded="outlineOpen" @click="outlineOpen = !outlineOpen; typesetOpen = false; searchOpen = false; bookmarksOpen = false; moreOpen = false"><AppIcon name="list" /> {{ $t('目录') }}</button>
          <button class="rd-tb-btn" :class="{ on: typesetOpen }" type="button" :aria-expanded="typesetOpen" @click="typesetOpen = !typesetOpen; outlineOpen = false; searchOpen = false; bookmarksOpen = false; moreOpen = false"><AppIcon name="type" /> {{ $t('排版') }}</button>
          <button class="rd-tb-btn rd-tb-opt" :class="{ on: bookmarked }" type="button" :aria-expanded="bookmarksOpen" :aria-pressed="bookmarked" @click="bookmarksOpen = !bookmarksOpen; typesetOpen = false; outlineOpen = false; searchOpen = false; moreOpen = false"><AppIcon name="pin" /> {{ bookmarked ? $t('已书签') : $t('书签') }}</button>
          <button class="rd-tb-btn rd-tb-opt" :class="{ on: searchOpen }" type="button" :aria-expanded="searchOpen" @click="searchOpen = !searchOpen; typesetOpen = false; outlineOpen = false; bookmarksOpen = false; moreOpen = false; if (searchOpen) focusSearchInput()"><AppIcon name="search" /> {{ $t('搜索') }}</button>
          <button class="rd-tb-btn rd-tb-opt" type="button" @click="setFocus(true)"><AppIcon name="maximize" /> {{ $t('沉浸') }}</button>
          <button class="rd-tb-btn rd-tb-more" :class="{ on: moreOpen }" type="button" :aria-expanded="moreOpen" :aria-label="$t('更多')" @click="moreOpen = !moreOpen; typesetOpen = false; searchOpen = false; outlineOpen = false; bookmarksOpen = false"><AppIcon name="more" /> {{ $t('更多') }}</button>
        </div>
      </header>
    </Transition>

    <!-- 更多菜单（窄屏）：书签 / 搜索收在这里；点遮罩或选一项后关闭 -->
    <div v-if="toolbarVisible && moreOpen" class="rd-more-mask" @click="moreOpen = false"></div>
    <div v-if="toolbarVisible && moreOpen" class="rd-more-menu" role="menu" :aria-label="$t('阅读更多')" v-trap.menu="() => moreOpen = false">
      <button class="rd-more-item" :class="{ on: bookmarked }" type="button" :aria-expanded="bookmarksOpen" :aria-pressed="bookmarked" @click="bookmarksOpen = !bookmarksOpen; typesetOpen = false; outlineOpen = false; searchOpen = false; moreOpen = false"><AppIcon name="pin" /> {{ bookmarked ? $t('已书签') : $t('书签') }}</button>
      <button class="rd-more-item" :class="{ on: searchOpen }" type="button" :aria-expanded="searchOpen" @click="searchOpen = !searchOpen; typesetOpen = false; outlineOpen = false; bookmarksOpen = false; moreOpen = false; if (searchOpen) focusSearchInput()"><AppIcon name="search" /> {{ $t('搜索') }}</button>
      <button class="rd-more-item" type="button" @click="moreOpen = false; setFocus(true)"><AppIcon name="maximize" /> {{ $t('沉浸阅读') }}</button>
    </div>

    <!-- 排版面板 -->
    <Transition name="rd-bar">
      <div v-if="toolbarVisible && typesetOpen" class="rd-panel rd-typeset">
        <div class="rd-ts-row">
          <span class="rd-ts-label">{{ $t('字号') }}</span>
          <button class="rd-ts-btn" type="button" :aria-label="$t('减小字号')" @click="setFontSize(typeset.fs - 1)">A−</button>
          <span class="rd-ts-val">{{ typeset.fs }}px</span>
          <button class="rd-ts-btn" type="button" :aria-label="$t('增大字号')" @click="setFontSize(typeset.fs + 1)">A＋</button>
        </div>
        <div class="rd-ts-row">
          <span class="rd-ts-label">{{ $t('行距') }}</span>
          <button class="rd-ts-btn" :class="{ on: typeset.lh === 1.8 }" type="button" :aria-pressed="typeset.lh === 1.8" @click="setLineHeight(1.8)">{{ $t('紧凑') }}</button>
          <button class="rd-ts-btn" :class="{ on: typeset.lh === 2 }" type="button" :aria-pressed="typeset.lh === 2" @click="setLineHeight(2)">{{ $t('标准') }}</button>
          <button class="rd-ts-btn" :class="{ on: typeset.lh === 2.3 }" type="button" :aria-pressed="typeset.lh === 2.3" @click="setLineHeight(2.3)">{{ $t('疏朗') }}</button>
        </div>
        <div class="rd-ts-row">
          <span class="rd-ts-label">{{ $t('字体') }}</span>
          <button class="rd-ts-btn" :class="{ on: typeset.font === 'serif' }" type="button" :aria-pressed="typeset.font === 'serif'" @click="setFont('serif')">{{ $t('衬线') }}</button>
          <button class="rd-ts-btn" :class="{ on: typeset.font === 'sans' }" type="button" :aria-pressed="typeset.font === 'sans'" @click="setFont('sans')">{{ $t('无衬线') }}</button>
        </div>
        <div class="rd-ts-row">
          <span class="rd-ts-label">{{ $t('背景') }}</span>
          <button class="rd-ts-btn" :class="{ on: typeset.bg === 'paper' }" type="button" :aria-pressed="typeset.bg === 'paper'" @click="setReaderBg('paper')">{{ $t('跟随主题') }}</button>
          <button class="rd-ts-btn" :class="{ on: typeset.bg === 'cream' }" type="button" :aria-pressed="typeset.bg === 'cream'" @click="setReaderBg('cream')">{{ $t('米白') }}</button>
          <button class="rd-ts-btn" :class="{ on: typeset.bg === 'dark' }" type="button" :aria-pressed="typeset.bg === 'dark'" @click="setReaderBg('dark')">{{ $t('暗色') }}</button>
        </div>
        <div class="rd-ts-row">
          <AppIcon name="sun" class="rd-ts-sun" />
          <span class="rd-ts-label">{{ $t('亮度') }}</span>
          <input class="rd-ts-range" type="range" min="60" max="100" step="5" :value="typeset.brightness" :aria-label="$t('亮度')" @input="setBrightness($event.target.value)" />
          <span class="rd-ts-val">{{ typeset.brightness }}%</span>
        </div>
      </div>
    </Transition>

    <!-- 搜索面板 -->
    <Transition name="rd-bar">
      <div v-if="toolbarVisible && searchOpen" class="rd-panel rd-search">
        <AppIcon name="search" />
        <input v-model="searchQuery" class="rd-search-input" type="search" :aria-label="$t('在正文中搜索')" :placeholder="$t('在正文中搜索…')" @input="onSearchInput" @keyup.enter="jumpToMatch(searchIdx + 1)" />
        <span class="rd-search-count">{{ searchMarks.length ? `${searchIdx + 1} / ${searchMarks.length}` : (searchQuery ? $t('无匹配') : '') }}</span>
        <button class="rd-search-nav" type="button" :aria-label="$t('上一个匹配')" :disabled="!searchMarks.length" @click="jumpToMatch(searchIdx - 1)">↑</button>
        <button class="rd-search-nav" type="button" :aria-label="$t('下一个匹配')" :disabled="!searchMarks.length" @click="jumpToMatch(searchIdx + 1)">↓</button>
        <button class="rd-search-x" type="button" :aria-label="$t('关闭搜索')" @click="closeSearch">✕</button>
      </div>
    </Transition>

    <div v-if="loading" class="center-hint">{{ $t('加载中…') }}</div>
    <div v-else-if="loadError" class="center-hint">
      {{ $t('笔记加载失败，检查网络后重试') }}
      <div><button class="back-btn" @click="load">{{ $t('重试') }}</button></div>
    </div>
    <div v-else-if="notFound" class="center-hint">
      {{ $t('笔记不存在或没有权限查看') }}
      <div><button class="back-btn" :aria-label="$t('返回广场')" @click="router.push('/zhiyu/notes')">←</button></div>
    </div>

    <div v-else class="reader-layout">
      <!-- 宽屏左栏：常驻目录（≥1440 才露，窄屏仍走工具栏目录抽屉）；条目/高亮与抽屉同一份 outline -->
      <aside class="rd-rail rd-rail-left" :aria-label="$t('目录')">
        <div class="rd-rail-sticky">
          <div class="rd-ol-title">{{ $t('目录') }}</div>
          <div class="rd-rail-book">{{ doc.title }}</div>
          <nav class="rd-rail-list">
            <div
              v-for="h in outline" :key="'rail-' + h.id"
              class="rd-ol-item"
              :class="{ 'indent-2': h.level === 2, 'indent-3': h.level === 3, active: activeId === h.id }"
              tabindex="0" role="button" :aria-label="$t('跳到「') + h.title + '」'" :aria-current="activeId === h.id ? 'true' : undefined"
              @click="scrollToHeading(h.id)" @keydown.enter.prevent.self="scrollToHeading(h.id)" @keydown.space.prevent.self="scrollToHeading(h.id)"
            >{{ h.title }}</div>
            <div v-if="outline.length === 0" class="rd-ol-empty">{{ $t('本篇暂无小节标题') }}</div>
          </nav>
          <button v-if="seriesId" type="button" class="pn-toc rd-rail-series" @click="router.push('/zhiyu/series/' + seriesId)">《{{ seriesLabel.split(' · ')[0] }}{{ $t('》目录 ›') }}</button>
          <div v-if="prevNote || nextNote" class="rd-rail-pn">
            <button v-if="prevNote" type="button" class="rd-rail-pn-btn" @click="openNote(prevNote)">← {{ neighborKind === 'series' ? $t('上一章') : $t('上一篇') }}<span>{{ prevNote.title }}</span></button>
            <button v-if="nextNote" type="button" class="rd-rail-pn-btn" @click="openNote(nextNote)">{{ neighborKind === 'series' ? $t('下一章') : $t('下一篇') }} →<span>{{ nextNote.title }}</span></button>
          </div>
        </div>
      </aside>
      <article class="reader-card" @click="onReaderTap">
        <div class="reader-head">
          <h1 class="reader-title">{{ doc.title }}</h1>
          <div class="reader-meta">
            <span class="author" tabindex="0" role="button" :aria-label="$t('查看作者') + (doc.author_nickname || doc.author_username || $t('系统')) + $t('的主页')" @keydown.enter.prevent.self="goUser(doc.author_public_id || doc.user_id)" @keydown.space.prevent.self="goUser(doc.author_public_id || doc.user_id)" @click="goUser(doc.author_public_id || doc.user_id)">
              <span class="avatar-mini">{{ (doc.author_nickname || doc.author_username || '?').slice(0, 1) }}</span>
              {{ doc.author_nickname || doc.author_username || $t('系统') }}
            </span>
            <span class="type-badge">{{ doc.type }}</span>
            <span class="time">{{ doc.updated_at }}</span>
          </div>
          <OpenInAppBar v-if="doc.public_id" kind="note" :target-key="doc.public_id"
            :title="doc.title" :is-public="isPublic" />
        </div>

        <div class="reader-md-wrap">
          <div class="markdown-body reader-md" :style="mdStyle" v-html="rendered" @click="onContentClick" @error.capture="onContentImgError"></div>
          <!-- 书签印章：浮在正文上层盖着字、不移动排版（App 同形态）；点开滚到条目看心得 -->
          <button v-for="n in marginNotes.filter(x => x.type === 'bookmark' && x.progress !== null)" :key="'stamp-' + n.id"
            type="button" class="mn-stamp" :aria-label="$t('书签：') + (n.text || n.anchor || $t('心得'))"
            :title="n.text || $t('书签')"
            :style="{ top: (n.progress * 100) + '%', left: n.stampX !== null ? (n.stampX * 100) + '%' : 'calc(100% - 18px)' }"
            @click="flashMarginNote(n.id)">{{ $t('签') }}</button>
        </div>

        <ImageViewer :visible="viewerOpen" :url="viewerUrl" @close="viewerOpen = false" />
        <PdfPreview v-if="previewOpen && doc" :doc-id="docId" :title="doc.title" @close="previewOpen = false" />
        <DoodleBall v-if="doc" target=".reader-card" :doc-id="docId" :is-mine="doc.user_id === auth.user?.id" />

        <!-- 页边注：书签/高亮/下划线/页边注/贴图列出，点条目跳回锚点；自己的可改删，他人的只读 -->
        <div v-if="annError" class="ann-load-err">{{ $t('批注没加载出来，显示的可能不全') }} <button type="button" @click="loadAnnData">{{ $t('重试') }}</button></div>
        <section v-if="marginNotes.length" class="margin-notes mn-inline">
          <h3 class="mn-title">{{ $t('页边注（{n}）', { n: marginNotes.length }) }}</h3>
          <div v-for="n in marginNotes" :key="n.id" class="mn-item" :data-mn-id="n.id">
            <button type="button" class="mn-main" @click="jumpMarginNote(n)">
              <span class="mn-label">{{ $t(n.label) }}</span>
              <span class="mn-body">
                <span v-if="n.anchor" class="mn-anchor">{{ n.anchor }}</span>
                <span v-if="n.text && mnEditId !== n.id" class="mn-text">{{ n.text }}</span>
                <img v-if="n.img" :src="n.img" :alt="$t('页边注图片')" class="mn-img" loading="lazy" />
                <span v-if="n.anchor && n.anchored === false" class="mn-audit">{{ $t('正文里没找到这段文字（内容可能已修改），标记没标上') }}</span>
                <span v-if="n.audit === 'blocked'" class="mn-audit">{{ $t('仅你可见') }}</span>
              </span>
            </button>
            <div v-if="isMine && mnEditId === n.id" class="mn-edit">
              <textarea v-model="mnEditText" class="mn-edit-input" rows="2" :aria-label="$t('批注内容')" :placeholder="$t('写一句…')"></textarea>
              <div class="mn-edit-acts">
                <button type="button" :disabled="mnBusy" @click="saveMarginNote(n)">{{ $t('保存') }}</button>
                <button type="button" :disabled="mnBusy" @click="mnEditId = null">{{ $t('取消') }}</button>
              </div>
            </div>
            <div v-else-if="isMine" class="mn-acts">
              <template v-if="mnDelId === n.id">
                <span class="mn-del-q">{{ $t('删掉这条？') }}</span>
                <button type="button" class="mn-danger" :disabled="mnBusy" @click="delMarginNote(n)">{{ $t('确认删除') }}</button>
                <button type="button" :disabled="mnBusy" @click="mnDelId = null">{{ $t('取消') }}</button>
              </template>
              <template v-else>
                <button type="button" @click="editMarginNote(n)">{{ $t('改') }}</button>
                <button type="button" @click="mnDelId = n.id">{{ $t('删') }}</button>
              </template>
            </div>
          </div>
        </section>

        <!-- 手写草稿墨迹只读：App 里写的草稿，网页暖纸垫底看，改去 App -->
        <div v-if="inkDraftError" class="ann-load-err">{{ $t('手写草稿没加载出来') }} <button type="button" @click="loadInkDrafts">{{ $t('重试') }}</button></div>
        <section v-if="inkDrafts.length" class="ink-drafts">
          <h3 class="mn-title">{{ $t('手写草稿（{n}）', { n: inkDrafts.length }) }}</h3>
          <p class="ink-draft-hint">{{ $t('网页只能看，改笔画去 App 里。') }}</p>
          <div v-for="d in inkDrafts" :key="d.id" class="ink-draft">
            <p v-if="d.error" class="ink-draft-err">{{ d.error }}</p>
            <template v-else-if="d.plan">
              <canvas v-for="(page, pi) in d.plan.pages" :key="pi" class="ink-draft-canvas"
                :data-draft-id="d.id" :data-page-idx="pi"
                :style="{ aspectRatio: page.viewW + ' / ' + page.viewH }"
                role="img" :aria-label="$t('手写草稿第 ') + (pi + 1) + $t(' 页，共 ') + d.plan.totalStrokes + $t(' 笔')"></canvas>
              <p v-if="d.plan.thinned" class="ink-draft-hint">{{ $t('笔画很多（') }}{{ d.plan.totalStrokes }} {{ $t('笔），网页已抽稀显示，完整样子去 App 看。') }}</p>
            </template>
          </div>
          <p v-if="inkDraftMore" class="ink-draft-hint">{{ $t('还有') }} {{ inkDraftMore }} {{ $t('条草稿没列出来，去 App 里看全部。') }}</p>
        </section>

        <!-- 附件卡：类型/大小说清，能预览给预览，不能预览明说 -->
        <div v-if="attInfo" class="att-card">
          <span class="att-ic"><AppIcon name="paperclip" /></span>
          <div class="att-meta">
            <p class="att-name">{{ doc.title }}<span v-if="attInfo.ext">.{{ attInfo.ext }}</span></p>
            <p class="att-sub">{{ attInfo.label }}<template v-if="attSizeText"> · {{ attSizeText }}</template><template v-if="!canDownload"> {{ $t('· 作者未开放下载') }}</template><template v-else-if="!attInfo.previewable"> {{ $t('· 该类型不支持在线预览，下载后查看') }}</template></p>
          </div>
          <button v-if="canDownload && attInfo.previewable" type="button" class="att-btn solid" @click="openAttachmentPreview">{{ $t('预览') }}</button>
          <a v-if="canDownload" class="att-btn" :href="attInfo.url" :download="(doc.title || $t('附件')) + (attInfo.ext ? '.' + attInfo.ext : '')" rel="noopener">{{ $t('下载附件') }}</a>
        </div>
        <Teleport to="body">
          <div v-if="attPreview" class="att-preview-mask" @click.self="attPreview = null">
            <div class="att-preview" role="dialog" aria-modal="true" :aria-label="$t('附件预览')" v-trap="() => attPreview = null">
              <header class="att-preview-head">
                <span>{{ doc.title }}<span v-if="attInfo?.ext">.{{ attInfo.ext }}</span></span>
                <button type="button" class="att-preview-x" :aria-label="$t('关闭附件预览')" @click="attPreview = null" :title="$t('关闭')">✕</button>
              </header>
              <video v-if="attPreview.kind === 'video'" :src="attInfo.url" controls playsinline class="att-media"></video>
              <audio v-else-if="attPreview.kind === 'audio'" :src="attInfo.url" controls class="att-media"></audio>
              <p v-else-if="attPreview.loading" class="att-preview-state">{{ $t('正在加载文本预览…') }}</p>
              <p v-else-if="attPreview.error" class="att-preview-state">{{ attPreview.error }}</p>
              <template v-else>
                <pre class="att-text">{{ attPreview.text }}</pre>
                <p v-if="attPreview.truncated" class="att-preview-state">{{ $t('内容较长，只预览了前一部分，完整内容请下载附件') }}</p>
              </template>
            </div>
          </div>
        </Teleport>

        <!-- 互动条 -->
        <div class="action-bar">
          <button class="act-btn" :class="{ on: interact.liked }" :disabled="!!interactBusy" :aria-label="$t('点赞')" @click="toggleLike">
            <AppIcon name="like" /> {{ doc.likes_count }}
          </button>
          <button class="act-btn" :class="{ on: interact.favorited }" :disabled="!!interactBusy" :aria-label="$t('收藏')" @click="toggleFav">
            <AppIcon name="star" :filled="interact.favorited" /> {{ doc.favorites_count }}
          </button>
          <button class="act-btn" :class="{ on: interact.shared }" :disabled="!!interactBusy" @click="share">{{ $t('↗ 转发') }}</button>
          <button v-if="canDownload" class="act-btn" @click="download"><AppIcon name="download" /> {{ $t('下载') }} {{ doc.downloads_count }}</button>
          <button class="act-btn" :class="{ on: summaryOpen }" @click="aiSummary"><AppIcon name="bot" /> {{ $t('AI 总结') }}</button>
          <button v-if="showPaperNote" class="act-btn" :disabled="!!pipelineBusy" @click="startAiTask('paper_note')"><AppIcon name="bot" /> {{ $t('AI 整理成笔记') }}</button>
          <button v-if="showPipeline" class="act-btn" :disabled="!!pipelineBusy" @click="startAiTask('pipeline', 'questions')"><AppIcon name="bot" /> {{ $t('出题到任务中心') }}</button>
          <button v-if="showPipeline" class="act-btn" :disabled="!!pipelineBusy" @click="startAiTask('pipeline', 'flashcards')"><AppIcon name="bot" /> {{ $t('生成闪卡') }}</button>
        </div>

        <!-- AI 总结面板 -->
        <div v-if="summaryOpen" class="summary-panel">
          <div class="summary-head">
            <span><AppIcon name="bot" /> {{ $t('AI 总结') }}</span>
            <span v-if="summaryLoading" class="summary-loading">{{ $t('生成中…') }}</span>
            <button v-if="summaryLoading" type="button" class="anchor-x" @click="closeSummary">{{ $t('停止') }}</button>
            <button type="button" class="anchor-x" :aria-label="$t('关闭 AI 总结')" @click="closeSummary">✕</button>
          </div>
          <div ref="summaryBodyRef" class="summary-body" :class="{ streaming: summaryLoading }" @scroll="onSummaryScroll">
            <div v-html="summaryMd(summary)"></div>
            <span v-if="summaryLoading" class="summary-caret" aria-hidden="true"></span>
          </div>
        </div>

        <!-- 作者卡片（默认收起，点开再展开）；沉浸模式不渲染 -->
        <section v-if="author && !immersive" class="rd-fold" :class="{ open: authorOpen }">
          <button class="rd-fold-head" type="button" :aria-expanded="authorOpen" @click="authorOpen = !authorOpen">
            <span class="rd-fold-avatar">{{ (author.nickname || author.username || '?').slice(0, 1) }}</span>
            <span class="rd-fold-title">{{ author.nickname || author.username }}</span>
            <span class="rd-fold-sub">{{ $t('作者') }}</span>
            <span class="rd-fold-chev">›</span>
          </button>
          <div v-show="authorOpen" class="author-card">
          <div class="author-left">
            <span class="author-avatar" aria-hidden="true" @click="goUser(author.public_id || author.id)">
              {{ (author.nickname || author.username || '?').slice(0, 1) }}
            </span>
            <div class="author-info">
              <div class="author-name" tabindex="0" role="button" :aria-label="$t('查看') + (author.nickname || author.username) + $t('的主页')" @keydown.enter.prevent.self="goUser(author.public_id || author.id)" @keydown.space.prevent.self="goUser(author.public_id || author.id)" @click="goUser(author.public_id || author.id)">
                {{ author.nickname || author.username }}
                <span v-if="author.badge === 'scholar'" class="badge-gold"><AppIcon name="award" /> {{ $t('学霸') }}</span>
                <span v-if="author.username" class="author-uid">@{{ author.username }}</span>
              </div>
              <div class="author-bio">{{ author.bio || $t('这个人很懒，什么也没写') }}</div>
            </div>
          </div>
          <div v-if="!authorRestricted" class="author-right">
            <button v-if="auth.user?.id !== author.id" class="fr-btn" :disabled="followBusy" @click="toggleFollowAuthor">{{ author.is_following ? $t('已关注') : $t('＋ 关注') }}</button>
            <button v-if="auth.isLogin && auth.user?.id !== author.id && !friendState" class="fr-btn" :disabled="friendReqBusy" @click="sendFriendReq">{{ friendReqBusy ? $t('发送中…') : $t('＋ 加好友') }}</button>
            <button v-else-if="friendState === '待处理'" class="fr-btn" @click="router.push('/zhiyu/friends?tab=friends')">{{ $t('对方申请了你，去处理') }}</button>
            <span v-else-if="friendState === '好友'" class="fr-state">{{ $t('✓ 已是好友') }}</span>
            <span v-else-if="friendState === '申请中'" class="fr-state"><AppIcon name="hourglass" /> {{ $t('申请中') }}</span>
          </div>
          <div v-if="authorNotes.length" class="author-notes">
            <span class="an-label">{{ $t('TA 的其他笔记：') }}</span>
            <span v-for="n in authorNotes" :key="n.id" class="an-item" tabindex="0" role="button" :aria-label="$t('打开《') + n.title + '》'" @keydown.enter.prevent.self="openNote(n)" @keydown.space.prevent.self="openNote(n)" @click="openNote(n)">{{ n.title }}</span>
          </div>
          </div>
        </section>

        <!-- 主题评分（默认收起，点开再展开）；沉浸模式不渲染 -->
        <section v-if="!immersive && isPublic" class="rd-fold" :class="{ open: rateSectionOpen }">
          <button class="rd-fold-head" type="button" :aria-expanded="rateSectionOpen" @click="rateSectionOpen = !rateSectionOpen">
            <span class="rd-fold-title">{{ $t('主题评分') }}</span>
            <span v-if="ratingLoaded" class="rd-fold-sub">{{ rating.count }} {{ $t('人已评分') }}</span>
            <span v-else-if="ratingError" class="rd-fold-sub">{{ $t('评分没加载出来') }}</span>
            <span class="rd-fold-chev">›</span>
          </button>
          <div v-show="rateSectionOpen" class="rate-section">
          <div class="rate-bar">
            <button v-if="!isMine" class="rate-btn" @click="openRate"><AppIcon name="star" /> {{ $t('主题评分') }}</button>
            <span v-if="isMine" class="rate-count">{{ $t('不能给自己的笔记评分') }}</span>
            <span v-if="ratingLoaded" class="rate-count">{{ rating.count }} {{ $t('人已评分') }}</span>
            <span v-else-if="ratingError" class="rate-count">{{ $t('评分没加载出来，已有评分还在') }}
              <button type="button" class="rate-retry" @click="loadRating">{{ $t('重新加载') }}</button></span>
            <span v-else class="rate-count">{{ $t('评分加载中…') }}</span>
          </div>
          <div v-if="ratingLoaded && rating.count > 0" class="rate-stats">
            <div class="rate-left">
              <div class="rate-score">{{ rating.total }}<span class="rate-score-max"> / 10</span></div>
              <div class="rate-score-label">{{ $t('综合得分') }}<span class="rate-q" :data-tip="$t('综合得分 = 专业、实用、易读、感悟四维平均 ×2，满分 10 分')">ⓘ</span></div>
              <div class="rate-people">{{ $t('共') }} {{ rating.count }} {{ $t('人参与评分') }}</div>
            </div>
            <div class="rate-mid">
              <div v-for="(label, key) in dimLabels" :key="key" class="rate-dim">
                <span class="rd-name">{{ $t(label) }}</span>
                <span class="rd-stars">{{ stars(rating.dims[key] || 0) }}</span>
              </div>
            </div>
            <div class="rate-right" @mousemove="onRateMove" @mouseleave="tipShow = false">
              <div class="rt-tooltip" :class="{ show: tipShow }" :style="{ left: tipX + 'px', top: tipY + 'px' }">
                <div class="rtt-title">{{ $t('用户评价占比(%)') }}</div>
                <div v-for="(n, tag) in rating.tags" :key="tag" class="rtt-row">
                  <span class="rtt-dot">·</span>{{ $t(tag) }}<b>{{ pct(n) }}</b>
                </div>
              </div>
              <svg class="radar" viewBox="0 0 220 200">
                <polygon v-for="l in [0.33, 0.66, 1]" :key="'g' + l" :points="radarPoly(l)" class="radar-grid" />
                <line v-for="i in 5" :key="'a' + i" :x1="radarTip(i, 1)[0]" :y1="radarTip(i, 1)[1]" :x2="radarCx" :y2="radarCy" class="radar-axis" />
                <polygon :points="radarPoly(null)" class="radar-data" />
                <circle v-for="i in 5" :key="'d' + i" :cx="radarTip(i, radarRatio(i))[0]" :cy="radarTip(i, radarRatio(i))[1]" r="3" class="radar-dot" />
                <text v-for="i in 5" :key="'t' + i" :x="radarTip(i, 1.32)[0]" :y="radarTip(i, 1.32)[1]" text-anchor="middle" class="radar-label">{{ $t(radarTag(i)) }}</text>
              </svg>
            </div>
          </div>
          <div v-if="rateOpen" class="rate-panel" :aria-label="$t('主题评分')">
<div class="rate-dialog-head">
          <span>{{ $t('主题评分') }}</span>
          <button type="button" class="anchor-x" :aria-label="$t('关闭主题评分')" @click="rateOpen = false">✕</button>
        </div>
        <div class="rate-dialog-sub">
          <span class="rds-mine">{{ $t('我的评分') }}</span>
          <span class="rds-record">{{ $t('评分记录(') }}{{ rating.count }})</span>
        </div>
        <div class="rate-dialog-note">{{ $t('注：请根据实际情况进行评分，恶意评分将受到处罚。参与评分后可获得') }} <b>{{ $t('2 知屿币') }}</b> {{ $t('奖励。今日剩余') }} <b>{{ rating.remaining_today }}</b> {{ $t('次。') }}</div>
        <div class="rate-dialog-dims">
          <div v-for="(label, key) in dimLabels" :key="key" class="rdd-row">
            <span class="rdd-name">{{ $t(label) }}</span>
            <span class="rdd-stars">
              <span v-for="i in 5" :key="i" class="rdd-star" :class="{ on: rateForm[key] >= i }" tabindex="0" role="radio" :aria-checked="rateForm[key] === i" :aria-label="$t('{label} {i} 星', { label: $t(label), i })" @click="rateForm[key] = i" @keydown.enter.prevent.self="rateForm[key] = i" @keydown.space.prevent.self="rateForm[key] = i">{{ i <= rateForm[key] ? '★' : '☆' }}</span>
            </span>
          </div>
        </div>
        <div class="rate-dialog-tags">
          <span class="rdt-label">{{ $t('主题评价：') }}</span>
          <span v-for="t in allTags" :key="t" class="rdt-pill" :class="{ on: rateForm.tags.includes(t) }" tabindex="0" role="button" :aria-pressed="rateForm.tags.includes(t)" @click="toggleTag(t)" @keydown.enter.prevent.self="toggleTag(t)" @keydown.space.prevent.self="toggleTag(t)">{{ $t(t) }}</span>
        </div>
        <div class="rate-dialog-foot">
          <button class="rdf-cancel" @click="rateOpen = false">{{ $t('取消') }}</button>
          <button class="rdf-save" :disabled="busy" @click="submitRating">{{ $t('提交评分') }}</button>
        </div>
          </div>
          </div>
        </section>

        <!-- 选中文字定位：Teleport 到 body，避开 .reader-card 的 backdrop-filter 破坏 fixed 视口定位 -->
        <Teleport to="body">
          <div v-if="selTip.show" class="sel-tip" :style="{ left: selTip.x + 'px', top: selTip.y + 'px' }" @keydown.esc="annDraft = null; hideSelTip()">
            <template v-if="annDraft">
              <textarea v-model="annDraft.text" class="sel-ann-input" rows="2" :aria-label="$t('批注内容')" :placeholder="$t('写一句批注…')"></textarea>
              <div class="sel-ann-acts">
                <button type="button" :disabled="annBusy" @click="saveAnnDraft">{{ $t('保存批注') }}</button>
                <button type="button" :disabled="annBusy" @click="annDraft = null">{{ $t('取消') }}</button>
              </div>
            </template>
            <template v-else>
              <button type="button" @mousedown.prevent @click="locateBySelection"><el-icon class="tip-icon"><ChatLineSquare /></el-icon> {{ $t('引用') }}</button>
              <template v-if="isMine">
                <button type="button" :disabled="annBusy" @mousedown.prevent @click="createSelectionAnn('highlight')">{{ $t('高亮') }}</button>
                <button type="button" :disabled="annBusy" @mousedown.prevent @click="createSelectionAnn('underline')">{{ $t('下划线') }}</button>
                <button type="button" :disabled="annBusy" @mousedown.prevent @click="createSelectionAnn('margin-note')">{{ $t('批注') }}</button>
              </template>
            </template>
          </div>
        </Teleport>

        <!-- 评论区；沉浸模式不渲染 -->
        <div v-if="!immersive && isPublic" class="comment-box">
          <h3 class="comment-title">{{ $t('评论（{n}）', { n: doc.comments_count }) }}</h3>
          <div v-if="commentAnchor" class="comment-anchor" tabindex="0" role="button" :aria-label="$t('跳到评论的原文段落')" @keydown.enter.prevent.self="scrollToAnchorText(commentAnchor)" @keydown.space.prevent.self="scrollToAnchorText(commentAnchor)" @click="scrollToAnchorText(commentAnchor)"><AppIcon name="pin" /> {{ $t('评论段落：') }}{{ commentAnchor }} <button type="button" class="anchor-x" :aria-label="$t('取消引用段落')" @click.stop="commentAnchor = ''">✕</button></div>
          <div v-if="replyTarget" class="reply-banner">
            {{ $t('↪ 回复') }} <b>@{{ replyTarget.nickname || replyTarget.username }}</b> <button type="button" class="anchor-x" :aria-label="$t('取消回复')" @click="cancelReply">✕</button>
          </div>
          <div class="comment-input-row">
            <div class="emoji-wrap">
              <button class="anchor-btn" :data-tip="$t('插入表情')" :aria-label="$t('插入表情')" @click="emojiOpen = !emojiOpen"><AppIcon name="smile" /></button>
              <Transition name="bell-panel">
                <div v-if="emojiOpen" class="emoji-panel" role="dialog" :aria-label="$t('选择表情')" v-trap.menu="() => emojiOpen = false">
                  <button v-for="e in emojis" :key="e" class="emoji-item" :aria-label="$t('插入表情') + e" @click="insertEmoji(e)">{{ e }}</button>
                </div>
              </Transition>
            </div>
            <div class="cmt-input-wrap">
              <div v-if="cmtMentionOpen" ref="cmtMentionPanel" class="cmt-mention-panel" role="listbox" :aria-label="$t('选择要提醒的人')">
                <div v-if="cmtMentionLoading" class="cmt-mention-empty">{{ $t('正在加载可以 @ 的人…') }}</div>
                <div v-else-if="cmtMentionError" class="cmt-mention-empty">{{ $t('候选没加载出来') }} <button type="button" class="cmt-mention-retry" @click="loadCmtMentionPeople">{{ $t('重试') }}</button></div>
                <div v-else-if="!cmtMentionCandidates.length" class="cmt-mention-empty">{{ $t('没有匹配的人（可以 @ 评论参与者和作者）') }}</div>
                <button v-for="(person, pi) in cmtMentionCandidates" :key="person.id" type="button" class="cmt-mention-row" :class="{ active: pi === cmtMentionIndex }" role="option" :aria-selected="pi === cmtMentionIndex" @mouseenter="cmtMentionIndex = pi" @click="pickCmtMention(person)">
                  <span class="cmt-mention-ava"><img v-if="person.avatar" loading="lazy" decoding="async" :src="person.avatar" alt="" /><span v-else>{{ (person.nickname || person.username || '?').slice(0, 1) }}</span></span>
                  <span class="cmt-mention-name">{{ person.nickname || person.username }}</span>
                  <span v-if="person.is_author" class="cmt-mention-author">{{ $t('作者') }}</span>
                  <span class="cmt-mention-uname">@{{ person.username }}</span>
                </button>
              </div>
              <textarea ref="inputRef" v-model="commentText" class="comment-input" rows="1" :placeholder="commentPlaceholder" :aria-label="$t('写评论')" @input="onCommentInput" @keydown="onCommentKeydown"></textarea>
            </div>
            <span v-if="commentText.length > 900" class="cmt-count" :class="{ over: commentText.trim().length > 1000 }">{{ commentText.trim().length }}/1000</span>
            <button class="comment-send" :disabled="busy || commentText.trim().length > 1000" @click="sendComment">{{ $t('发表') }}</button>
          </div>
          <div class="comment-at-hint">{{ $t('输入 @ 可以选人提醒对方来看（评论参与者和作者都在，上下键选、回车确认）') }}</div>
          <div v-if="commentsError" class="ann-load-err">{{ $t('评论没加载出来') }} <button type="button" @click="loadComments">{{ $t('重试') }}</button></div>
          <div v-else-if="comments.length === 0" class="no-comment">{{ $t('还没有评论，抢个沙发') }}</div>
          <div v-for="c in visibleComments" :key="c.id" :data-comment-id="c.id" class="comment-item" :class="{ &quot;has-parent&quot;: c.parent_id, &quot;cmt-highlight&quot;: highlightComment === String(c.id) }">
            <span class="c-avatar">
              <img v-if="c.avatar" loading="lazy" decoding="async" :src="c.avatar" alt="avatar" />
              <span v-else>{{ (c.nickname || c.username || '?').slice(0, 1) }}</span>
            </span>
            <div class="c-body">
              <div v-if="c.anchor" class="c-anchor" tabindex="0" role="button" :aria-label="$t('跳到这条评论的原文段落')" @keydown.enter.prevent.self="scrollToAnchorText(c.anchor)" @keydown.space.prevent.self="scrollToAnchorText(c.anchor)" @click="scrollToAnchorText(c.anchor)"><AppIcon name="pin" /> {{ c.anchor }}</div>
              <div class="c-meta">
                <span class="c-name" tabindex="0" role="button" :aria-label="$t('查看') + (c.nickname || c.username) + $t('的主页')" @keydown.enter.prevent.self="goUser(c.user_public_id || c.user_id)" @keydown.space.prevent.self="goUser(c.user_public_id || c.user_id)" @click="goUser(c.user_public_id || c.user_id)">{{ c.nickname || c.username }}</span>
                <span v-if="c.parent_id" class="c-reply-to">{{ (c.parent_nickname || c.parent_username) ? $t('回复 @') + (c.parent_nickname || c.parent_username) : $t('回复已删除的评论') }}</span>
                <span class="c-time">{{ c.created_at }}</span>
              </div>
              <div class="c-content" v-html="renderCmt(c.content)" @error.capture="onContentImgError"></div>
              <button class="c-reply-btn c-like" :class="{ on: c.liked_by_me }" :disabled="commentLikeBusy === c.id" :aria-label="(c.liked_by_me ? $t('取消点赞') : $t('点赞')) + (c.nickname || c.username) + $t('的评论')" :aria-pressed="!!c.liked_by_me" @click="toggleCommentLike(c)"><AppIcon name="like" /> {{ c.likes_count || 0 }}</button>
              <button class="c-reply-btn" :aria-label="$t('回复') + (c.nickname || c.username) + $t('的评论')" @click="startReply(c)">{{ $t('回复') }}</button>
              <button v-if="auth.user && c.user_id === auth.user.id" class="c-reply-btn c-del" :aria-label="$t('删除我的这条评论')" @click="askDelCmt(c)">{{ $t('删除') }}</button>
            </div>
          </div>
          <div v-if="commentStart > 0" class="c-jumped">
            {{ $t('已跳到最新评论（共') }} {{ commentTotal }} {{ $t('条）') }}
            <button type="button" class="c-jumped-btn" @click="loadComments">{{ $t('从头看评论') }}</button>
          </div>
          <button v-if="commentHasMore" type="button" class="c-more" :disabled="commentMoreLoading" @click="loadMoreComments">
            {{ commentMoreLoading ? $t('正在加载…') : commentMoreError ? $t('没加载出来，点这里重试') : $t('显示更多评论（已显示 ') + (commentStart + comments.length) + $t(' / 共 ') + commentTotal + $t(' 条）') }}
          </button>
        </div>

        <!-- 合集章节：回目录 -->
        <button v-if="seriesId" type="button" class="pn-toc" @click="router.push('/zhiyu/series/' + seriesId)">《{{ seriesLabel.split(' · ')[0] }}{{ $t('》目录 ›') }}</button>
        <!-- 上一篇 / 下一篇 -->
        <div class="prev-next">
          <div v-if="prevNote" class="pn-item" tabindex="0" role="button" :aria-label="$t('上一篇《') + prevNote.title + '》'" @keydown.enter.prevent.self="openNote(prevNote)" @keydown.space.prevent.self="openNote(prevNote)" @click="openNote(prevNote)">
            <span class="pn-dir-row"><span class="pn-dir">← {{ neighborKind === 'series' ? $t('上一章') : $t('上一篇') }}</span><span v-if="neighborLabel" class="pn-src">{{ neighborLabel }}</span></span>
            <span class="pn-title">{{ prevNote.title }}</span>
          </div>
          <div v-else class="pn-item disabled">← {{ neighborKind === 'series' ? $t('已是第一章') : $t('已是第一篇') }}</div>
          <div v-if="nextNote" class="pn-item right" tabindex="0" role="button" :aria-label="$t('下一篇《') + nextNote.title + '》'" @keydown.enter.prevent.self="openNote(nextNote)" @keydown.space.prevent.self="openNote(nextNote)" @click="openNote(nextNote)">
            <span class="pn-dir-row"><span class="pn-dir">{{ neighborKind === 'series' ? $t('下一章') : $t('下一篇') }} →</span><span v-if="neighborLabel" class="pn-src">{{ neighborLabel }}</span></span>
            <span class="pn-title">{{ nextNote.title }}</span>
          </div>
          <div v-else class="pn-item disabled right">{{ neighborKind === 'series' ? $t('已是最后一章') : $t('已是最后一篇') }} →</div>
        </div>
      </article>
      <!-- 宽屏右栏：阅读进度 + 页边注（≥1440 才露；页边注与文末那份同一数据同一改删，
           宽屏藏文末份、窄屏藏右栏，同一时刻只露一份） -->
      <aside class="rd-rail rd-rail-right" :aria-label="$t('阅读进度与页边注')">
        <div class="rd-rail-sticky">
          <div class="rd-rail-prog">
            <div class="rd-ol-title">{{ $t('正在读') }}</div>
            <div class="rd-rail-chapter">{{ currentChapter }}</div>
            <div class="rd-rail-track"><div class="rd-rail-fill" :style="{ width: readProgress + '%' }"></div></div>
            <div class="rd-rail-prog-meta"><span>{{ readProgress }}%</span><span>{{ remainText }}</span></div>
            <button type="button" class="rd-rail-bm" :class="{ on: bookmarked }" @click="bookmarksOpen = true"><AppIcon name="pin" /> {{ bookmarked ? $t('已书签 · 看书签') : $t('书签') }}</button>
          </div>
          <div class="rd-rail-notes">
            <div class="rd-ol-title">{{ $t('页边注') }}<template v-if="marginNotes.length">{{ $t('（{n}）', { n: marginNotes.length }) }}</template></div>
            <div v-if="annError" class="ann-load-err">{{ $t('批注没加载出来') }} <button type="button" @click="loadAnnData">{{ $t('重试') }}</button></div>
            <div v-else-if="!marginNotes.length" class="rd-rail-empty">{{ isMine ? $t('还没有页边注，选中正文就能高亮、批注。') : $t('暂无页边注。') }}</div>
            <div v-for="n in marginNotes" :key="'rail-mn-' + n.id" class="mn-item" :data-mn-id="n.id">
              <button type="button" class="mn-main" @click="jumpMarginNote(n)">
                <span class="mn-label">{{ $t(n.label) }}</span>
                <span class="mn-body">
                  <span v-if="n.anchor" class="mn-anchor">{{ n.anchor }}</span>
                  <span v-if="n.text && mnEditId !== n.id" class="mn-text">{{ n.text }}</span>
                  <img v-if="n.img" :src="n.img" :alt="$t('页边注图片')" class="mn-img" loading="lazy" />
                  <span v-if="n.anchor && n.anchored === false" class="mn-audit">{{ $t('正文里没找到这段文字（内容可能已修改），标记没标上') }}</span>
                  <span v-if="n.audit === 'blocked'" class="mn-audit">{{ $t('仅你可见') }}</span>
                </span>
              </button>
              <div v-if="isMine && mnEditId === n.id" class="mn-edit">
                <textarea v-model="mnEditText" class="mn-edit-input" rows="2" :aria-label="$t('批注内容')" :placeholder="$t('写一句…')"></textarea>
                <div class="mn-edit-acts">
                  <button type="button" :disabled="mnBusy" @click="saveMarginNote(n)">{{ $t('保存') }}</button>
                  <button type="button" :disabled="mnBusy" @click="mnEditId = null">{{ $t('取消') }}</button>
                </div>
              </div>
              <div v-else-if="isMine" class="mn-acts">
                <template v-if="mnDelId === n.id">
                  <span class="mn-del-q">{{ $t('删掉这条？') }}</span>
                  <button type="button" class="mn-danger" :disabled="mnBusy" @click="delMarginNote(n)">{{ $t('确认删除') }}</button>
                  <button type="button" :disabled="mnBusy" @click="mnDelId = null">{{ $t('取消') }}</button>
                </template>
                <template v-else>
                  <button type="button" @click="editMarginNote(n)">{{ $t('改') }}</button>
                  <button type="button" @click="mnDelId = n.id">{{ $t('删') }}</button>
                </template>
              </div>
            </div>
          </div>
        </div>
      </aside>
    </div>

    <!-- 沉浸悬浮组：目录 / 回顶 / 到底 / 退出（Esc 也能退出沉浸） -->
    <div v-if="doc && focusMode" class="rd-focus-tools" role="group" :aria-label="$t('沉浸阅读工具')">
      <button type="button" @click="outlineOpen = true"><AppIcon name="list" /> {{ $t('目录') }}</button>
      <button type="button" @click="scrollReaderTop">{{ $t('↑ 回顶') }}</button>
      <button type="button" @click="scrollReaderBottom">{{ $t('↓ 到底') }}</button>
      <button type="button" class="rd-focus-exit" @click="setFocus(false)"><AppIcon name="maximize" /> {{ $t('退出沉浸') }}</button>
    </div>

    <!-- 大纲：左侧滑出抽屉（点条目跳转后自动收起） -->
    <Transition name="rd-fade">
      <div v-if="outlineOpen && doc" class="rd-mask" @click="outlineOpen = false"></div>
    </Transition>
    <Transition name="rd-drawer">
      <aside v-if="outlineOpen && doc" class="rd-outline" role="dialog" :aria-label="$t('目录')" v-trap="() => outlineOpen = false">
        <div class="rd-ol-head">
          <span class="rd-ol-title">{{ $t('目录') }}</span>
          <button class="rd-ol-x" type="button" :aria-label="$t('关闭目录')" @click="outlineOpen = false">✕</button>
        </div>
        <div class="rd-ol-book">{{ doc.title }}</div>
        <div class="rd-ol-list">
          <div
            v-for="h in outline" :key="h.id"
            class="rd-ol-item"
            :class="{ 'indent-2': h.level === 2, 'indent-3': h.level === 3, active: activeId === h.id }"
            tabindex="0" role="button" :aria-label="$t('跳到「') + h.title + '」'" :aria-current="activeId === h.id ? 'true' : undefined"
            @click="scrollToHeading(h.id)" @keydown.enter.prevent.self="scrollToHeading(h.id)" @keydown.space.prevent.self="scrollToHeading(h.id)"
          >{{ h.title }}</div>
          <div v-if="outline.length === 0" class="rd-ol-empty">{{ $t('本篇暂无小节标题') }}</div>
        </div>
      </aside>
    </Transition>

    <!-- 书签列表：左侧滑出抽屉（点条目跳到对应位置） -->
    <BookmarksPanel
      :open="bookmarksOpen"
      :doc-id="docId"
      :doc-title="doc?.title || ''"
      :doc-key="docKey"
      :doc-heading="currentChapter"
      :doc-pct="readProgress"
      :bookmarked="bookmarked"
      @close="bookmarksOpen = false"
      @toggle="toggleBookmark"
      @jump="onBookmarkJump"
    />

    <!-- 底部常驻进度细线：底部栏收起时显示进度（底部栏展开时它隐藏，两者不叠）；3px 铜棕贴底，不挡正文 -->
    <div v-if="doc && !toolbarVisible && !focusMode" class="reading-bar-bottom" :style="{ width: readProgress + '%' }"></div>

    <!-- 底部进度条：跟工具栏同显同隐（只单击正文切换，滚动不动它）；轨道可点按 / 拖动跳转 -->
    <Transition name="rd-bar">
      <footer v-if="doc && toolbarVisible && !focusMode" class="rd-bottombar">
        <div class="rd-bb-row">
          <span class="rd-bb-chapter">{{ currentChapter }}</span>
          <div
            ref="trackRef" class="rd-bb-track"
            @pointerdown="onTrackDown" @pointermove="onTrackMove" @pointerup="onTrackUp" @pointercancel="onTrackUp"
          >
            <div class="rd-bb-fill" :style="{ width: shownProgress + '%' }"></div>
            <div class="rd-bb-thumb" :style="{ left: shownProgress + '%' }"></div>
          </div>
          <span class="rd-bb-pct">{{ shownProgress }}%</span>
          <span class="rd-bb-remain">{{ remainText }}</span>
        </div>
      </footer>
    </Transition>

    <!-- 首次提示：轻 toast，贴在顶部工具栏下方，不盖评论输入框 -->
    <Transition name="rd-bar">
      <div v-if="hintVisible && doc" class="rd-hint">{{ $t('点正文中央可收起工具栏') }}</div>
    </Transition>

    <!-- 删除批注确认 -->
    <div v-if="annDelOpen" class="rate-modal" @click.self="annDelOpen = false">
      <div class="rate-dialog" role="alertdialog" aria-modal="true" :aria-label="$t('删除批注')" v-trap="() => annDelOpen = false">
        <div class="rate-dialog-head">
          <span>{{ $t('删除批注') }}</span>
          <button type="button" class="anchor-x" :aria-label="$t('取消删除批注')" @click="annDelOpen = false">✕</button>
        </div>
        <p class="del-cmt-tip">{{ $t('确定删除这条批注吗？删除后不可恢复。') }}</p>
        <div class="rate-dialog-foot">
          <button class="rdf-cancel" @click="annDelOpen = false">{{ $t('取消') }}</button>
          <button class="rdf-save del-cmt-save" :disabled="annDelBusy" @click="confirmDelAnn">{{ annDelBusy ? $t('删除中…') : $t('确认删除') }}</button>
        </div>
      </div>
    </div>

    <!-- 删除评论确认（自定义主题风格，非浏览器原生框） -->
    <div v-if="delCmtOpen" class="rate-modal" @click.self="delCmtOpen = false">
      <div class="rate-dialog" role="alertdialog" aria-modal="true" :aria-label="$t('删除评论')" v-trap="() => delCmtOpen = false">
        <div class="rate-dialog-head">
          <span>{{ $t('删除评论') }}</span>
          <button type="button" class="anchor-x" :aria-label="$t('取消删除评论')" @click="delCmtOpen = false">✕</button>
        </div>
        <p class="del-cmt-tip">{{ $t('确定删除这条评论吗？删除后不可恢复。') }}</p>
        <div class="rate-dialog-foot">
          <button class="rdf-cancel" @click="delCmtOpen = false">{{ $t('取消') }}</button>
          <button class="rdf-save del-cmt-save" :disabled="delCmtBusy" @click="confirmDelCmt">{{ delCmtBusy ? $t('删除中…') : $t('确认删除') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* 全屏阅读：没有应用侧栏、没有顶栏、没有底栏，正文从视口顶部开始 */
/* overflow-x 用 clip 不用 hidden：hidden 会把本页变成滚动容器，宽屏左右栏的 sticky 直接失效（滚下去栏没了） */
.reader-page { min-height: 100vh; padding: calc(68px + var(--sat)) var(--sp-6) 88px; box-sizing: border-box; overflow-x: clip; background: var(--bg); }
/* 排版背景：暖纸是默认（沿用全局暖纸 token）；米白/暗色只改本阅读器子树内的变量，铜棕点缀不动 */
.reader-page.rd-bg-cream {
  --bg: #faf7ef; --bg-soft: #fffdf7;
  --text1: rgba(56, 47, 40, .94); --text2: rgba(112, 96, 76, .75);
  --border: rgba(96, 74, 44, .16); --hairline: rgba(96, 74, 44, .12);
  --card-bg: #fffdf7; --btn-bg: #fffdf7; --overlay-bg: rgba(56, 47, 40, .42);
}
.reader-page.rd-bg-dark {
  --bg: #221e1a; --bg-soft: #2b2620;
  --text1: rgba(233, 224, 210, .94); --text2: rgba(190, 175, 152, .78);
  --border: rgba(233, 224, 210, .16); --hairline: rgba(233, 224, 210, .12);
  --card-bg: #2b2620; --btn-bg: #2b2620; --overlay-bg: rgba(0, 0, 0, .55);
  --code-kw: #ff7b72; --code-str: #7ee787; --code-num: #79c0ff; --code-com: #8b949e;
  --code-tit: #d2a8ff; --code-typ: #79c0ff; --code-attr: #ffa657; --code-meta: #8b949e;
}
/* 亮度遮罩：盖住正文区，不拦截点击；工具栏（110）/ 抽屉（131）/ 弹窗（1200）都在它上面 */
.rd-dim { position: fixed; inset: 0; z-index: 100; pointer-events: none; }
/* 顶部留白恒定为工具栏高：此前随工具栏显隐增减，中途单击切栏正文整段跳 40px 丢位置；
   栏收起时只在文首多一截空白，读到中途切栏纹丝不动。has-toolbar 类保留作状态标记。 */
/* 底部常驻进度细线：上下栏收起时显示进度，底部栏展开时隐藏，两者不叠；
   3px 铜棕贴在屏幕最底边，不挡正文、不拦截点击。 */
.reading-bar-bottom {
  position: fixed; bottom: 0; left: 0; height: 3px; z-index: 120;
  background: var(--brand-1);
  transition: width .15s ease-out;
  pointer-events: none;
}

/* ── 顶部工具栏（fixed，实底 + 底细线；总高 52px + 安全区，内容区仍是 52px）──
   注意：背景必须是实底，不能是 92% 半透明 + 毛玻璃——正文滚到工具栏底下时，
   h2 的章节角标（01/02…）和标题字会透出来，在工具栏里叠成残影（横屏已复现）。 */
.rd-toolbar {
  position: fixed; top: 0; left: 0; right: 0; z-index: 110;
  display: flex; align-items: center; gap: var(--sp-4);
  height: calc(52px + var(--sat)); box-sizing: border-box;
  padding: var(--sat) 16px 0;
  background: var(--bg);
  border-bottom: 1px solid var(--hairline, var(--border));
}
/* 桌面端：工具栏右侧给窗口按钮（最小化/最大化/关闭，共 138px）让位，
   否则最右边的目录/排版/搜索会被窗口按钮盖住、点不到 */
.rd-toolbar--desktop { padding-right: 146px; }
.rd-tb-btn {
  display: inline-flex; align-items: center; gap: 5px;
  border: none; background: transparent; color: var(--text2);
  font-size: 13.5px; cursor: pointer; padding: 6px var(--sp-2); border-radius: var(--r-sm); min-height: 40px;
  white-space: nowrap; box-sizing: border-box; flex-shrink: 0;
}
.rd-tb-btn .app-ic { width: 16px; height: 16px; }
.rd-tb-btn:hover { color: var(--brand-1); }
.rd-tb-btn.on { color: var(--brand-1); font-weight: var(--fw-semi); }
.rd-back { color: var(--text1); font-weight: var(--fw-semi); flex-shrink: 0; }
.rd-back-arrow { font-size: var(--fs-base); }
.rd-tb-title {
  flex: 1; min-width: 0; text-align: center;
  font-size: 14.5px; font-weight: var(--fw-semi); color: var(--text1);
  font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.rd-tb-acts { display: flex; align-items: center; gap: 2px; flex: 1 1 auto; min-width: 0; overflow-x: auto; scrollbar-width: none; }
.rd-tb-acts::-webkit-scrollbar { display: none; }
/* 更多按钮只在窄屏出现（桌面端四个按钮全露）；更多菜单是工具栏下的右对齐下拉 */
.rd-tb-more { display: none; }
.rd-more-mask { position: fixed; inset: 0; z-index: 111; background: transparent; }
.rd-more-menu {
  position: fixed; top: calc(52px + var(--sat) + 6px); right: 8px; z-index: 112;
  min-width: 148px; padding: 6px;
  background: var(--bg-soft); border: 1px solid var(--border); border-radius: var(--r-md);
  box-shadow: var(--shadow-1);
  display: flex; flex-direction: column;
}
.rd-more-item {
  display: flex; align-items: center; gap: 10px;
  min-height: 44px; padding: 10px var(--sp-3); border: none; background: transparent;
  color: var(--text1); font-size: 14px; cursor: pointer; border-radius: var(--r-sm); text-align: left;
  white-space: nowrap; box-sizing: border-box;
}
.rd-more-item .app-ic { width: 16px; height: 16px; color: var(--text2); flex-shrink: 0; }
.rd-more-item.on { color: var(--brand-1); font-weight: var(--fw-semi); }
.rd-more-item:hover { background: color-mix(in srgb, var(--brand-1) 8%, transparent); }

/* ── 工具栏下的面板（排版 / 搜索）：top 必须跟工具栏同高（52px + 安全区），
   否则刘海机上工具栏 52+sat 高、面板却从 52px 起，第一行会被工具栏盖住 ── */
.rd-panel {
  position: fixed; top: calc(52px + var(--sat)); left: 0; right: 0; z-index: 109;
  display: flex; align-items: center; gap: 14px;
  padding: 8px 16px;
  background: var(--bg);
  border-bottom: 1px solid var(--hairline, var(--border));
}
.rd-ts-row { display: flex; align-items: center; gap: var(--sp-2); flex-wrap: wrap; }
.rd-typeset { flex-wrap: wrap; row-gap: 6px; }
.rd-ts-sun { width: 16px; height: 16px; color: var(--text2); flex-shrink: 0; }
.rd-ts-range { width: 130px; accent-color: var(--brand-1); cursor: pointer; }
/* 排版标签列：定宽 + 不换行 + 不参与压缩——中文在 flex 里最小内容宽只有 1 个字，
   行被挤时标签会先缩成一字一行竖排；定死它，超宽的行宁可让按钮换行 */
.rd-ts-label { font-size: var(--fs-md); color: var(--text2); flex-shrink: 0; white-space: nowrap; min-width: 28px; }
.rd-ts-btn {
  min-height: 40px; padding: 5px 13px; border-radius: 999px; cursor: pointer;
  border: 1px solid var(--border); background: var(--card-bg);
  color: var(--text2); font-size: var(--fs-md);
}
.rd-ts-btn:hover { color: var(--brand-1); border-color: var(--brand-1); }
.rd-ts-btn.on { color: var(--brand-1); border-color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.rd-ts-val { font-size: var(--fs-md); color: var(--text1); min-width: 38px; text-align: center; }
.rd-search { gap: 10px; }
.rd-search .app-ic { width: 16px; height: 16px; color: var(--text2); flex-shrink: 0; }
.rd-search-input {
  flex: 1; min-width: 0; border: none; outline: none; background: transparent;
  font-size: 14px; color: var(--text1); padding: var(--sp-1) 0;
}
.rd-search-count { font-size: 12.5px; color: var(--text2); flex-shrink: 0; }
.rd-search-nav, .rd-search-x {
  border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--card-bg);
  color: var(--text2); font-size: var(--fs-md); cursor: pointer; padding: var(--sp-1) 10px; flex-shrink: 0; min-height: 40px; min-width: 40px;
}
.rd-search-nav:disabled { opacity: .4; cursor: default; }
.rd-search-nav:hover:not(:disabled), .rd-search-x:hover { color: var(--brand-1); border-color: var(--brand-1); }

/* 搜索命中：铜棕淡底，当前命中加深 */
.markdown-body :deep(mark.rd-find) {
  background: color-mix(in srgb, var(--brand-1) 22%, transparent);
  color: inherit; border-radius: 3px; padding: 0 1px;
}
.markdown-body :deep(mark.rd-find.on) {
  background: var(--brand-1); color: #fff;
}

/* 行内公式：MathJax 容器默认是 display:inline，overflow-x / max-width 对行内元素无效，
   长公式（(2) cos 2α = … 这种一整行）会直接溢出卡片、右端被裁且没法看全。
   改成 inline-block 后 max-width:100% + 块内横滑生效；短公式仍留在行内无变化，
   基线由容器内的 strut 决定，MathJax 自己的 vertical-align 偏移保留，对齐不变。
   （行间 $$ 公式 docs-theme.css 已有 block + 横滑规则，这里不重复。） */
.markdown-body :deep(mjx-container:not([display="true"])) {
  display: inline-block;
  max-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
}

/* ── 大纲抽屉（左侧滑出）+ 遮罩 ── */
.rd-mask {
  position: fixed; inset: 0; z-index: 130;
  background: var(--overlay-bg);
}
.rd-outline {
  position: fixed; top: 0; left: 0; bottom: 0; z-index: 131;
  width: min(78vw, 320px);
  background: var(--bg-soft);
  border-right: 1px solid var(--hairline, var(--border));
  display: flex; flex-direction: column;
  padding: 12px 0 var(--sp-4);
}
.rd-ol-head {
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 16px var(--sp-2);
}
.rd-ol-title { font-size: var(--fs-sm); font-weight: var(--fw-bold); letter-spacing: .28em; color: var(--brand-1); font-family: var(--font-display); }
.rd-ol-x { border: none; background: transparent; color: var(--text2); font-size: 14px; cursor: pointer; padding: var(--sp-1) var(--sp-2); min-width: 40px; min-height: 40px; }
.rd-ol-x:hover { color: var(--brand-1); }
.rd-ol-book {
  padding: 0 16px 10px; margin-bottom: var(--sp-2);
  font-size: var(--fs-base); font-weight: var(--fw-bold); color: var(--text1); font-family: var(--font-display);
  border-bottom: 1px solid var(--hairline, var(--border));
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.rd-ol-list { overflow-y: auto; display: flex; flex-direction: column; gap: 2px; padding: 0 10px; min-height: 0; }
.rd-ol-item {
  flex-shrink: 0;
  padding: 6px 10px; border-radius: var(--r-sm); cursor: pointer; min-height: 40px; display: flex; align-items: center; box-sizing: border-box;
  font-size: 13.5px; color: var(--text2); line-height: 1.5;
  font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  transition: color .15s;
}
.rd-ol-item.indent-2 { padding-left: 22px; }
.rd-ol-item.indent-3 { padding-left: var(--sp-8); }
.rd-ol-item:hover { color: var(--brand-1); }
.rd-ol-item.active { color: var(--brand-1); font-weight: var(--fw-bold); }
.rd-ol-empty { padding: 14px var(--sp-2); text-align: center; color: var(--text2); font-size: var(--fs-sm); }

/* ── 底部进度条（随工具栏同显同隐；底部留出 gesture 条安全区）── */
.rd-bottombar {
  position: fixed; left: 0; right: 0; bottom: 0; z-index: 110;
  padding: 7px 16px calc(9px + var(--sab));
  background: color-mix(in srgb, var(--bg) 92%, transparent);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-top: 1px solid var(--hairline, var(--border));
}
/* 底部栏压成一行（批次 12-4）：章节名 + 进度轨 + 百分比 + 剩余时间同一行 */
.rd-bb-row { display: flex; align-items: center; gap: 10px; }
.rd-bb-chapter {
  flex: 0 1 auto; min-width: 0; max-width: 32%;
  font-size: 12.5px; color: var(--text2);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.rd-bb-track {
  position: relative; height: 22px; cursor: pointer;
  flex: 1 1 200px; min-width: 80px;
  display: flex; align-items: center;
  touch-action: none;
  /* 拖动进度条时禁止选中文字：否则鼠标一拖就选中正文、选区滚动跟跳转打架导致跳变 */
  user-select: none; -webkit-user-select: none;
}
.rd-bb-pct, .rd-bb-remain { flex-shrink: 0; font-size: var(--fs-sm); color: var(--text2); white-space: nowrap; }
.rd-bb-track::before {
  content: ''; position: absolute; left: 0; right: 0; top: 50%;
  height: 2px; margin-top: -1px; border-radius: 2px;
  background: var(--hairline, var(--border));
}
.rd-bb-fill {
  position: absolute; left: 0; top: 50%; height: 2px; margin-top: -1px;
  background: var(--brand-1); border-radius: 2px;
}
.rd-bb-thumb {
  position: absolute; top: 50%; width: 14px; height: 14px; margin: -7px 0 0 -7px;
  border-radius: 50%; background: var(--bg-soft);
  border: 2px solid var(--brand-1);
}

/* 首次提示：工具栏底边再往下 12px（也要算安全区，免得刘海机上提示叠进工具栏） */
.rd-hint {
  position: fixed; left: 50%; top: calc(64px + var(--sat)); transform: translateX(-50%); z-index: 105;
  padding: 9px 18px; border-radius: 999px; white-space: nowrap;
  max-width: calc(100vw - 32px);
  background: color-mix(in srgb, var(--bg-soft) 92%, transparent);
  border: 1px solid var(--border); color: var(--text2); font-size: var(--fs-md);
  box-shadow: var(--shadow-1); pointer-events: none;
}

/* 工具栏 / 面板 / 抽屉 / 遮罩的出入场 */
.rd-bar-enter-active, .rd-bar-leave-active { transition: opacity .2s ease, transform .2s ease; }
.rd-bar-enter-from, .rd-bar-leave-to { opacity: 0; }
.rd-toolbar.rd-bar-enter-from, .rd-toolbar.rd-bar-leave-to { transform: translateY(-100%); }
.rd-bottombar.rd-bar-enter-from, .rd-bottombar.rd-bar-leave-to { transform: translateY(100%); }
.rd-drawer-enter-active, .rd-drawer-leave-active { transition: transform .25s ease; }
.rd-drawer-enter-from, .rd-drawer-leave-to { transform: translateX(-100%); }
.rd-fade-enter-active, .rd-fade-leave-active { transition: opacity .2s ease; }
.rd-fade-enter-from, .rd-fade-leave-to { opacity: 0; }

.center-hint { text-align: center; color: var(--text2); padding: 28px 0; }
.back-btn {
  margin-top: 12px; padding: 8px 20px; min-height: 40px; border: none; border-radius: 999px;
  background: var(--brand-1); color: #fff; cursor: pointer;
}
/* 全屏阅读：单列居中，大纲已退到左侧抽屉，作者笔记在文末作者卡片里 */
.reader-layout {
  display: block;
  max-width: 760px;
  margin: 0 auto;
  padding: 0 20px;
  box-sizing: border-box;
  min-width: 0;
}
/* 正文栏：不是卡片——纸面无边框、无阴影，行宽收窄到约 680px 居中，像杂志栏 */
.reader-card {
  position: relative;
  min-width: 0;
  width: 100%;
  max-width: 680px;
  margin: 0 auto;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
  padding: 40px var(--sp-2);
  backdrop-filter: none;
  -webkit-backdrop-filter: none;
  box-sizing: border-box;
}
/* ── 桌面三栏（2026-12-29，yao：电脑端正文只占半屏）：
   左常驻目录 + 正文舒适列 + 右进度/页边注，版面铺满；正文不拉满（880/940 封顶保行宽）。
   1200–1439 还摆不下三栏，先单列放宽一档；<1200 维持原杂志栏。 ── */
.rd-rail { display: none; }
@media (min-width: 1200px) and (max-width: 1439px) {
  .reader-layout { max-width: 920px; }
  .reader-card { max-width: 820px; }
}
@media (min-width: 1440px) {
  .reader-layout {
    display: grid;
    grid-template-columns: 220px minmax(0, 1fr) 260px;
    gap: 28px;
    align-items: start;
    max-width: 1480px;
    padding: 0 24px;
  }
  .reader-card { max-width: 880px; }
  /* 栏要撑满整行高，里面的 sticky 才有得粘（align-items:start 会把栏压成内容高，滚下去栏就没了） */
  .rd-rail { display: block; min-width: 0; align-self: stretch; }
  .mn-inline { display: none; } /* 页边注改在右栏露，文末那份藏起免得两份 */
}
@media (min-width: 1760px) {
  .reader-layout {
    grid-template-columns: 280px minmax(0, 1fr) 320px;
    gap: 40px;
    max-width: 1700px;
    padding: 0 32px;
  }
  .reader-card { max-width: 940px; }
}
.rd-rail-sticky {
  position: sticky; top: 76px;
  max-height: calc(100vh - 100px); overflow-y: auto;
  padding: 8px 2px 24px; scrollbar-width: thin;
}
.rd-rail-left .rd-rail-sticky { border-right: 1px solid var(--hairline, var(--border)); padding-right: 18px; }
.rd-rail-right .rd-rail-sticky { border-left: 1px solid var(--hairline, var(--border)); padding-left: 18px; }
.rd-rail-book {
  margin: 8px 0 12px; padding-bottom: 12px;
  border-bottom: 1px solid var(--hairline, var(--border));
  font-size: var(--fs-base); font-weight: var(--fw-bold); color: var(--text1); font-family: var(--font-display);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.rd-rail-list { display: flex; flex-direction: column; gap: 2px; }
.rd-rail-series { margin-top: 16px; }
.rd-rail-pn { margin-top: 18px; padding-top: 14px; border-top: 1px solid var(--hairline, var(--border)); display: flex; flex-direction: column; gap: 8px; }
.rd-rail-pn-btn {
  border: none; background: none; padding: 0; cursor: pointer; text-align: left;
  color: var(--text2); font-size: 12.5px; font-family: inherit; line-height: 1.5;
}
.rd-rail-pn-btn span { display: block; color: var(--text1); font-size: 13.5px; font-weight: var(--fw-semi); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rd-rail-pn-btn:hover, .rd-rail-pn-btn:hover span { color: var(--brand-1); }
.rd-rail-prog { padding-bottom: 18px; margin-bottom: 18px; border-bottom: 1px solid var(--hairline, var(--border)); }
.rd-rail-chapter { margin: 8px 0 10px; font-size: 14px; font-weight: var(--fw-bold); color: var(--text1); font-family: var(--font-display); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rd-rail-track { height: 3px; border-radius: 2px; background: var(--hairline, var(--border)); overflow: hidden; }
.rd-rail-fill { height: 100%; background: var(--brand-1); transition: width .15s ease-out; }
.rd-rail-prog-meta { display: flex; justify-content: space-between; gap: 8px; margin-top: 8px; font-size: 12.5px; color: var(--text2); }
.rd-rail-bm {
  margin-top: 14px; display: inline-flex; align-items: center; gap: 5px;
  border: 1px solid var(--border); background: transparent; color: var(--text2);
  border-radius: 999px; padding: 6px 14px; font-size: 13px; cursor: pointer; font-family: inherit;
}
.rd-rail-bm .app-ic { width: 14px; height: 14px; }
.rd-rail-bm:hover, .rd-rail-bm.on { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.rd-rail-notes .rd-ol-title { display: block; margin-bottom: 12px; }
.rd-rail-empty { color: var(--text2); font-size: 13px; line-height: 1.7; }

/* ── 一键沉浸：隐工具栏/底栏/左右栏，正文卡八九成宽，字栏仍收在 1020 内不拉满 ── */
.rd-focus-progress {
  position: fixed; top: 0; left: 0; height: 3px; z-index: 126;
  background: var(--brand-1); transition: width .15s ease-out; pointer-events: none;
}
.reader-page.focus { padding: 36px 0 90px; }
.reader-page.focus .reader-layout { display: block; max-width: none; padding: 0; }
.reader-page.focus .rd-rail { display: none; }
.reader-page.focus .mn-inline { display: block; }
.reader-page.focus .reader-card {
  width: min(88vw, 1680px); max-width: none;
  background: var(--card-bg);
  border: 1px solid var(--hairline, var(--border));
  border-radius: 18px;
  box-shadow: var(--shadow-1);
  padding: 52px clamp(20px, 6vw, 110px) 64px;
}
.reader-page.focus .reader-head,
.reader-page.focus .reader-md-wrap,
.reader-page.focus .margin-notes,
.reader-page.focus .ink-drafts,
.reader-page.focus .att-card,
.reader-page.focus .action-bar,
.reader-page.focus .summary-panel,
.reader-page.focus .rd-fold,
.reader-page.focus .comment-box,
.reader-page.focus .pn-toc,
.reader-page.focus .prev-next { max-width: 1020px; margin-left: auto; margin-right: auto; }
.rd-focus-tools {
  position: fixed; right: 22px; bottom: 26px; z-index: 125;
  display: flex; flex-direction: column; align-items: flex-end; gap: 8px;
}
.rd-focus-tools button {
  display: inline-flex; align-items: center; gap: 6px;
  border: 1px solid var(--border); background: var(--bg-soft); color: var(--text1);
  border-radius: 999px; padding: 9px 16px; font-size: 13.5px; cursor: pointer;
  font-family: inherit; box-shadow: var(--shadow-1);
}
.rd-focus-tools button .app-ic { width: 15px; height: 15px; }
.rd-focus-tools button:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
@media (max-width: 900px) {
  .reader-page.focus { padding-top: 18px; }
  .reader-page.focus .reader-card { width: 94vw; padding: 30px 18px 44px; border-radius: 14px; }
  .rd-focus-tools { right: 14px; bottom: 18px; }
}
.reader-head { margin-bottom: 28px; padding-bottom: var(--sp-6); border-bottom: 1px solid var(--hairline, var(--border)); }
.reader-title { font-size: var(--title-lg); font-weight: var(--fw-xbold); margin: 0 0 var(--sp-3); color: var(--text1); font-family: var(--font-display); letter-spacing: .01em; }
.reader-meta { display: flex; align-items: center; gap: var(--sp-3); flex-wrap: wrap; }
.author { display: inline-flex; align-items: center; gap: 7px; font-size: 13.5px; color: var(--text2); cursor: pointer; }
.author:hover { color: var(--brand-1); }
.avatar-mini {
  width: 24px; height: 24px; border-radius: 50%;
  background: var(--brand-1);
  color: #fff; font-size: var(--fs-sm);
  display: inline-flex; align-items: center; justify-content: center;
}
.type-badge {
  font-size: 11.5px; padding: 3px 10px; border-radius: 999px;
  color: var(--brand-1); background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, transparent);
}
.time { font-size: 12.5px; color: var(--text2); }

.markdown-body { line-height: 2; font-size: 15.5px; color: var(--text1); }
/* 段落节奏：段与段之间留出呼吸，不靠卡片分隔 */
.markdown-body :deep(p) { margin: 0 0 1.5em; }
.markdown-body :deep(h1), .markdown-body :deep(h2), .markdown-body :deep(h3), .markdown-body :deep(h4) { font-family: var(--font-display); letter-spacing: .01em; }
/* 长 URL / 英文单词自动换行，防止右侧内容被裁剪（移动端尤其明显） */
.markdown-body :deep(p),
.markdown-body :deep(li),
.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3),
.markdown-body :deep(h4),
.markdown-body :deep(td) {
  overflow-wrap: break-word;
  word-break: break-word;
}
.markdown-body :deep(h1) { font-size: 1.9rem; margin: 1.6em 0 .8em; }
.markdown-body :deep(h2) { font-size: 1.45rem; margin: 2.4em 0 1em; padding-bottom: 10px; border-bottom: 1px solid var(--hairline, var(--border)); }
.markdown-body :deep(h3) { font-size: 1.2rem; margin: 2em 0 .8em; }
.markdown-body :deep(pre) { background: color-mix(in srgb, var(--bg-soft) 80%, transparent); color: var(--text1); border: 1px solid var(--border); border-radius: var(--r-md); padding: var(--sp-4); overflow-x: auto; }
.markdown-body :deep(code) { background: color-mix(in srgb, var(--text1) 8%, transparent); border-radius: 5px; padding: 2px 6px; font-size: 13.5px; overflow-wrap: anywhere; word-break: break-word; }
.markdown-body :deep(pre code) { background: transparent; padding: 0; white-space: pre; overflow-wrap: normal; word-break: normal; }
.markdown-body :deep(table) { border-collapse: collapse; margin: 14px 0; width: 100%; display: block; overflow-x: auto; }
/* 表格列宽底线（m47）：中文无空格，单元格 min-content 只有一字宽，自动布局在窄屏下会把窄列压成一字一竖排；
   每列至少 5em（约 5 个汉字），超宽的表在卡片内横滑，不溢出页面 */
.markdown-body :deep(th), .markdown-body :deep(td) { border: 1px solid var(--border); padding: var(--sp-2) var(--sp-3); min-width: 5em; }
.markdown-body :deep(img) { max-width: 100%; height: auto; border-radius: 10px; cursor: zoom-in; }
/* 分隔线：左粗向右渐细（不用浏览器默认灰线） */
.markdown-body :deep(hr) {
  border: none; height: 3px; margin: 2.2em 0; border-radius: 3px;
  background: linear-gradient(90deg, var(--brand-1), color-mix(in srgb, var(--brand-1) 35%, transparent) 45%, transparent 92%);
  clip-path: polygon(0 0, 100% 42%, 100% 58%, 0 100%);
}
.markdown-body :deep(blockquote) { border-left: 3px solid var(--brand-1); margin: 14px 0; padding: 6px var(--sp-4); color: var(--text2); background: color-mix(in srgb, var(--brand-1) 6%, transparent); border-radius: 0 10px 10px 0; }

.rate-panel {
  margin-top: var(--sp-3); padding: 14px 16px;
  border: 1px solid color-mix(in srgb, var(--brand-1) 30%, transparent);
  border-radius: var(--r-lg); background: var(--bg-soft);
}
.summary-panel {
  margin: 0 0 var(--sp-4); padding: 14px 16px;
  border-radius: var(--r-lg);
  background: var(--bg-soft);
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, transparent);
}
.summary-head {
  display: flex; align-items: center; gap: 10px;
  font-size: 14px; font-weight: var(--fw-bold); color: var(--text1);
  margin-bottom: var(--sp-3);
}
.summary-loading { font-size: var(--fs-sm); color: var(--brand-1); font-weight: 400; }
.summary-body {
  font-size: 13.5px; line-height: 1.8; color: var(--text1);
  max-height: 440px; overflow-y: auto; overscroll-behavior: contain;
  padding-right: 6px;
}
.summary-caret {
  display: inline-block; width: 8px; height: 16px; margin-left: 2px;
  background: var(--brand-1); vertical-align: text-bottom;
  animation: summary-blink 1s steps(1) infinite;
}
@keyframes summary-blink { 0%, 55% { opacity: 1; } 56%, 100% { opacity: 0; } }
.summary-body :deep(p) { margin: 0 0 var(--sp-2); }
.summary-body :deep(li) { margin-bottom: var(--sp-1); }
.action-bar {
  display: flex; gap: 10px; flex-wrap: wrap;
  margin-top: var(--sp-6); padding-top: 14px; border-top: 1px solid var(--border);
}
.act-btn {
  box-sizing: border-box; line-height: 1.25; min-height: 40px; padding: 7px 15px; border-radius: 999px;
  border: 1px solid var(--border); background: var(--btn-bg);
  color: var(--text2); font-size: 13.5px; cursor: pointer;
  transition: all .2s; display: inline-flex; align-items: center; gap: 5px;
}
.act-btn .app-ic { width: 15px; height: 15px; }
.act-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
/* 附件卡（2026-12-26）：类型/大小/预览/下载一处说清，不再裸链接 */
.att-card {
  display: flex; align-items: center; gap: 12px; flex-wrap: wrap;
  margin-top: var(--sp-6); padding: 10px 14px;
  border: 1px solid var(--border); border-radius: 14px; background: var(--btn-bg);
}
.att-ic { display: inline-flex; color: var(--brand-1); }
.att-ic .app-ic { width: 20px; height: 20px; }
.att-meta { flex: 1; min-width: 180px; }
.att-name { margin: 0; font-size: 14px; font-weight: var(--fw-semi); color: var(--text1); word-break: break-all; }
.att-sub { margin: 2px 0 0; font-size: 12.5px; color: var(--text3, var(--text2)); }
.att-btn {
  min-height: 40px; padding: 7px 14px; border-radius: 999px; font-size: 13px; cursor: pointer;
  border: 1px solid var(--border); background: transparent; color: var(--text2);
  text-decoration: none; display: inline-flex; align-items: center; white-space: nowrap;
}
.att-btn:hover { color: var(--brand-1); border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); }
.att-btn.solid { background: var(--brand-1); border-color: var(--brand-1); color: #fff; }
.att-preview-mask {
  position: fixed; inset: 0; z-index: 1200; display: flex;
  align-items: center; justify-content: center; padding: 20px;
  background: rgba(0, 0, 0, .55);
}
.att-preview {
  width: min(860px, 100%); max-height: 88vh; display: flex; flex-direction: column;
  border-radius: 16px; background: var(--bg, #fff); color: var(--text1);
  border: 1px solid var(--border); overflow: hidden;
}
.att-preview-head {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 12px 16px; border-bottom: 1px solid var(--border); font-size: 14px; font-weight: var(--fw-semi);
}
.att-preview-x { border: 0; background: transparent; color: var(--text2); cursor: pointer; font-size: 15px; }
.att-media { width: 100%; max-height: 76vh; background: #1a1a1c; }
audio.att-media { background: transparent; padding: 24px 16px; box-sizing: border-box; }
.att-text {
  margin: 0; padding: 16px; overflow: auto; white-space: pre-wrap; word-break: break-word;
  font-size: 13.5px; line-height: 1.7; color: var(--text1);
}
.att-preview-state { margin: 0; padding: 20px 16px; font-size: 13.5px; color: var(--text2); }
.act-btn.on {
  color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 12%, transparent);
  border-color: color-mix(in srgb, var(--brand-1) 35%, transparent);
}

.reply-banner {
  display: flex; align-items: center; gap: var(--sp-2);
  padding: var(--sp-2) 14px; margin-bottom: var(--sp-2);
  border-radius: 10px;
  font-size: 12.5px; color: var(--text2);
  background: color-mix(in srgb, var(--brand-1) 8%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, transparent);
}
.reply-banner b { color: var(--brand-1); }
.comment-item.has-parent { margin-left: 34px; position: relative; }
.comment-item.has-parent::before {
  content: ''; position: absolute; left: -16px; top: 0; bottom: 0;
  width: 2px; border-radius: 2px;
  background: color-mix(in srgb, var(--brand-1) 22%, transparent);
}
.c-reply-to {
  font-size: var(--fs-sm); color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  padding: 1px var(--sp-2); border-radius: 999px;
}
.c-reply-btn {
  border: none; background: none; cursor: pointer;
  font-size: var(--fs-sm); color: var(--text2);
  padding: 4px 8px; margin-top: 2px; min-height: 40px;
}
.c-reply-btn:hover { color: var(--brand-1); }
.c-del:hover { color: #ef4444 !important; }
.del-cmt-tip { font-size: 13.5px; line-height: 1.8; color: var(--text2); margin: var(--sp-2) 0 var(--sp-1); }
.del-cmt-save { background: var(--danger, #e45) !important; background-image: none !important; }
.author-card {
  display: flex; flex-wrap: wrap; align-items: center; gap: 14px;
  padding: 12px 0; margin-bottom: var(--sp-4);
  border-radius: 0;
  background: none;
  border: none;
  border-top: 1px solid var(--border);
}
/* ── 文末分区折叠（作者 / 评分默认收起）── */
.rd-fold { margin-top: 24px; border-top: 1px solid var(--border); }
.rd-fold-head {
  display: flex; align-items: center; gap: 10px; width: 100%;
  min-height: 40px; padding: 10px 2px; background: none; border: none; cursor: pointer; text-align: left;
}
.rd-fold-avatar {
  width: 30px; height: 30px; border-radius: 50%; flex-shrink: 0;
  display: inline-flex; align-items: center; justify-content: center;
  font-size: var(--fs-md); font-weight: var(--fw-bold); color: #fff; background: var(--brand-1);
}
.rd-fold-title { font-size: 14.5px; font-weight: var(--fw-bold); color: var(--text1); font-family: var(--font-display); }
.rd-fold-sub { font-size: 12.5px; color: var(--text2); }
.rd-fold-chev { margin-left: auto; color: var(--text2); font-size: 18px; line-height: 1; transition: transform .2s ease; }
.rd-fold.open .rd-fold-chev { transform: rotate(90deg); }
.rd-fold .author-card { border-top: none; margin-bottom: 0; padding-top: var(--sp-1); }
.rd-fold .rate-section { margin-top: 0; }
.author-left { display: flex; align-items: center; gap: var(--sp-3); flex: 1; min-width: 200px; }
.author-avatar {
  width: 44px; height: 44px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 18px; font-weight: var(--fw-bold); color: #fff;
  background: var(--brand-1);
  cursor: pointer; flex-shrink: 0;
}
.author-name { font-size: var(--fs-base); font-weight: var(--fw-bold); color: var(--text1); cursor: pointer; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.badge-gold { font-size: 11.5px; font-weight: var(--fw-bold); background: color-mix(in srgb, var(--brand-1) 12%, transparent); color: var(--brand-1); border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent); padding: 1px var(--sp-2); border-radius: 999px; display: inline-flex; align-items: center; gap: 3px; }
.badge-gold .app-ic { width: 12px; height: 12px; }
.author-uid { font-size: var(--fs-sm); color: var(--text2); font-weight: 400; }
.author-bio { font-size: 12.5px; color: var(--text2); margin-top: 3px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 420px; }
.author-right { flex-shrink: 0; }
.fr-btn {
  min-height: 40px; padding: 7px var(--sp-4); border-radius: 999px; cursor: pointer;
  border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent);
  background: color-mix(in srgb, var(--brand-1) 10%, transparent);
  color: var(--brand-1); font-size: var(--fs-md);
  transition: all .2s;
}
.fr-btn:hover { background: var(--brand-1); color: #fff; border-color: transparent; }
.fr-state { font-size: 12.5px; color: var(--text2); padding: 6px var(--sp-3); border: 1px dashed var(--border); border-radius: 999px; }
.author-notes { width: 100%; display: flex; flex-wrap: wrap; align-items: center; gap: var(--sp-2); padding-top: var(--sp-3); border-top: 1px dashed var(--border); }
.an-label { font-size: var(--fs-sm); color: var(--text2); }
.an-item {
  font-size: 12.5px; color: var(--brand-1); cursor: pointer;
  padding: 3px 10px; border-radius: 999px;
  background: color-mix(in srgb, var(--brand-1) 8%, transparent);
  max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.an-item:hover { background: color-mix(in srgb, var(--brand-1) 18%, transparent); }
.pn-toc { display: block; margin: 0 0 10px; border: none; background: none; color: var(--brand-1); font-size: var(--fs-sm); cursor: pointer; padding: 4px 0; font-family: inherit; }
.prev-next {
  display: flex; gap: 12px; margin-top: 20px;
}
.pn-item {
  flex: 1; min-width: 0; display: flex; flex-direction: column; gap: var(--sp-1);
  padding: 2px 0 0; border-radius: 0;
  background: none; border: none;
  cursor: pointer; transition: all .2s;
}
.pn-item:hover .pn-title { color: var(--brand-1); }
.pn-item.right { text-align: right; }
.pn-item.disabled { opacity: .45; cursor: default; transform: none !important; }
.pn-dir { font-size: var(--fs-sm); letter-spacing: 0.12em; color: var(--text2); }
.pn-dir-row { display: flex; align-items: center; gap: var(--sp-2); }
.pn-src { font-size: var(--fs-xs); letter-spacing: 0; color: var(--brand-1); border: 1px solid color-mix(in srgb, var(--brand-1) 30%, transparent); padding: 1px var(--sp-2); border-radius: 999px;  white-space: nowrap; flex-shrink: 0; }
.pn-title { font-family: var(--font-display); font-size: var(--fs-lg); font-weight: var(--fw-semi); color: var(--text1); max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* ── 主题评分 ── */
.rate-section { margin-top: 24px; }
.rate-bar { display: flex; align-items: center; justify-content: center; gap: 10px; margin-bottom: var(--sp-3); }
.rate-btn { border: none; background: none; color: var(--text1); font-size: 14.5px; font-weight: var(--fw-semi); padding: 6px var(--sp-1); min-height: 40px; cursor: pointer; display: inline-flex; align-items: center; gap: 5px; }
.rate-btn .app-ic { width: 15px; height: 15px; color: var(--brand-1); }
.rate-btn:hover { color: var(--brand-1); }
.rate-count { color: var(--text2); font-size: var(--fs-md); }
.rate-stats { display: flex; gap: 18px; align-items: stretch; border-top: 1px solid var(--border); padding-top: 12px; flex-wrap: wrap; }
.rate-left { min-width: 130px; display: flex; flex-direction: column; align-items: center; justify-content: center; }
.rate-score { font-size: 26px; font-weight: var(--fw-xbold); color: var(--text1); line-height: 1.1; }
.rate-score-max { font-size: 14px; color: var(--text2); font-weight: 400; }
.rate-score-label { font-size: 12.5px; color: var(--text2); margin-top: 3px; }
.rate-q { cursor: help; margin-left: 2px; }
.rate-people { font-size: var(--fs-sm); color: var(--text2); margin-top: 3px; }
.rate-mid { flex: 1; min-width: 190px; display: flex; flex-direction: column; justify-content: center; gap: 7px; }
.rate-dim { display: flex; align-items: center; gap: 10px; }
.rd-name { font-size: 12.5px; color: var(--text2); width: 34px; }
.rd-stars { font-size: 13.5px; letter-spacing: 1px; color: var(--brand-1); }
.rate-right { flex: 1.2; min-width: 220px; display: flex; flex-direction: column; justify-content: center; gap: 7px; position: relative; }
.radar { width: 190px; height: 168px; display: block; margin: 0 auto; }
.radar-grid { fill: none; stroke: var(--text2); stroke-opacity: .3; stroke-width: 1; }
.radar-axis { stroke: var(--text2); stroke-opacity: .22; stroke-width: 1; }
.radar-data { fill: color-mix(in srgb, var(--brand-1) 32%, transparent); stroke: var(--brand-1); stroke-width: 2; stroke-linejoin: round; }
.radar-dot { fill: var(--brand-1); }
.radar-label { font-size: 10.5px; fill: var(--text2); }
.rt-tooltip { position: absolute; background: var(--card-bg); border: 1px solid var(--border); border-radius: var(--r-sm); padding: var(--sp-2) var(--sp-3); font-size: 11.5px; color: var(--text1); box-shadow: var(--shadow-1); opacity: 0; visibility: hidden; transition: opacity .12s; z-index: 50; min-width: 128px; pointer-events: none; }
.rt-tooltip.show { opacity: 1; visibility: visible; }
.rtt-title { font-weight: var(--fw-bold); margin-bottom: 5px; font-size: 11.5px; color: var(--text1); }
.rtt-row { display: flex; gap: 6px; align-items: center; padding: 2px 0; color: var(--text2); }
.rtt-row b { margin-left: auto; color: var(--text1); font-weight: var(--fw-bold); }
/* 评分弹窗 */
.rate-modal { position: fixed; inset: 0; background: var(--overlay-bg); z-index: 1200; display: flex; align-items: center; justify-content: center; padding: 20px; }
.rate-dialog { width: 470px; max-width: 100%; background: var(--bg-soft); border: 1px solid var(--border); border-radius: var(--r-lg); padding: 18px var(--sp-6); box-shadow: var(--shadow-1); box-sizing: border-box; }
.rate-dialog-head { display: flex; align-items: center; justify-content: space-between; font-size: var(--fs-lg); font-weight: var(--fw-bold); margin-bottom: var(--sp-3); }
.rate-dialog-sub { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
.rds-mine { font-size: 13.5px; font-weight: var(--fw-bold); }
.rds-record { font-size: var(--fs-sm); color: var(--text2); }
.rate-dialog-note { font-size: var(--fs-sm); color: var(--text2); background: var(--card-bg); border: 1px solid var(--border); border-radius: var(--r-sm); padding: var(--sp-2) 10px; margin-bottom: var(--sp-4); line-height: 1.65; }
.rate-dialog-note b { color: var(--brand-1); }
.rate-dialog-dims { display: flex; flex-direction: column; gap: 4px; margin-bottom: var(--sp-3); }
.rdd-row { display: flex; align-items: center; gap: var(--sp-3); }
.rdd-name { font-size: 13.5px; width: 44px; }
.rdd-stars { display: flex; gap: 3px; }
.rdd-star { font-size: 22px; color: #d1d5db; cursor: pointer; transition: transform .1s; line-height: 1; min-width: 40px; min-height: 40px; display: inline-flex; align-items: center; justify-content: center; }
.rdd-star.on { color: var(--brand-1); }
.rdd-star:hover { transform: scale(1.15); }
.rate-dialog-tags { margin-bottom: 14px; }
.rdt-label { font-size: var(--fs-md); margin-right: var(--sp-1); }
.rdt-pill { display: inline-flex; align-items: center; min-height: 40px; box-sizing: border-box; font-size: var(--fs-sm); padding: var(--sp-1) var(--sp-3); border-radius: 999px; border: 1px solid var(--border); background: var(--card-bg); color: var(--text2); margin: 5px 6px 0 0; cursor: pointer; }
.rdt-pill.on { color: #fff; background: var(--brand-1); border-color: transparent; }
.rate-dialog-foot { display: flex; justify-content: flex-end; gap: 10px; }
.rdf-cancel { min-height: 40px; padding: var(--sp-2) 18px; border-radius: 999px; border: 1px solid var(--border); background: transparent; color: var(--text2); cursor: pointer; }
.rdf-save { min-height: 40px; padding: var(--sp-2) 20px; border: none; border-radius: 999px; background: var(--brand-1); color: #fff; cursor: pointer; font-weight: var(--fw-semi); }
.rdf-save:disabled { opacity: .5; cursor: not-allowed; }
.comment-box { margin-top: 24px; }
.comment-title { font-size: var(--fs-lg); font-weight: var(--fw-bold); margin: 0 0 var(--sp-3); color: var(--text1); }
.emoji-wrap { position: relative; }
.emoji-panel {
  position: absolute; bottom: 40px; left: 0; z-index: 50;
  display: flex; flex-wrap: wrap; gap: 2px;
  width: 210px; padding: var(--sp-2);
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: var(--r-md); box-shadow: var(--shadow-1);
}
.emoji-item {
  min-width: 40px; min-height: 40px; border: none; background: none; cursor: pointer;
  font-size: var(--fs-lg); padding: var(--sp-1); border-radius: 6px;
  transition: transform .12s;
}
.emoji-item:hover { transform: scale(1.25); background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.comment-input-row { display: flex; gap: 10px; margin-bottom: 6px; align-items: flex-end; }
.cmt-input-wrap { position: relative; flex: 1; display: flex; min-width: 0; }
.cmt-input-wrap .comment-input { width: 100%; box-sizing: border-box; }
.cmt-mention-panel {
  position: absolute; left: -50px; right: 0; bottom: calc(100% + 6px); z-index: 50;
  background: var(--bg-soft); border: 1px solid var(--border); border-radius: 14px;
  padding: 6px; box-shadow: var(--shadow-1); max-height: 288px; overflow-y: auto;
  box-sizing: border-box;
}
.cmt-mention-empty { padding: 12px; font-size: var(--fs-sm); color: var(--text2); }
.cmt-mention-retry { border: none; background: none; color: var(--brand-1); cursor: pointer; font: inherit; padding: 0 4px; }
.cmt-mention-row {
  display: flex; align-items: center; gap: 10px; width: 100%; box-sizing: border-box;
  padding: 8px 10px; border: none; border-radius: 10px; background: transparent;
  color: var(--text1); cursor: pointer; text-align: left; font-family: inherit;
}
.cmt-mention-row:hover { background: color-mix(in srgb, var(--brand-1) 10%, transparent); }
.cmt-mention-row.active { background: color-mix(in srgb, var(--brand-1) 18%, transparent); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--brand-1) 45%, transparent); }
.cmt-mention-ava {
  width: 32px; height: 32px; border-radius: 50%; flex-shrink: 0; overflow: hidden;
  background: color-mix(in srgb, var(--brand-1) 55%, transparent); color: #fff;
  display: flex; align-items: center; justify-content: center; font-weight: var(--fw-bold); font-size: 13px;
}
.cmt-mention-ava img { width: 100%; height: 100%; object-fit: cover; }
.cmt-mention-name { font-size: var(--fs-md); font-weight: var(--fw-semi); flex: 0 0 auto; max-width: 45%; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.cmt-mention-author { font-size: var(--fs-sm); color: var(--brand-1); border: 1px solid color-mix(in srgb, var(--brand-1) 45%, transparent); border-radius: 999px; padding: 0 7px; flex-shrink: 0; }
.cmt-mention-uname { font-size: var(--fs-sm); color: var(--text2); flex: 1 1 auto; min-width: 0; text-align: right; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.comment-at-hint { font-size: 12px; color: var(--text2); margin-bottom: 10px; }
.comment-input {
  flex: 1; padding: 10px var(--sp-4); border-radius: var(--r-lg); min-height: 40px; max-height: 120px;
  border: 1px solid var(--border); background: var(--btn-bg); color: var(--text1);
  font-size: 14px; line-height: 1.6; font-family: inherit; outline: none; resize: none;
}
.comment-input:focus { border-color: color-mix(in srgb, var(--brand-1) 55%, transparent); }
.cmt-count { font-size: 12px; color: var(--text2); font-variant-numeric: tabular-nums; white-space: nowrap; }
.cmt-count.over { color: #b4442c; font-weight: var(--fw-bold); }
.comment-send {
  box-sizing: border-box; line-height: 1.25; min-height: 40px; padding: 8px 18px; border: none; border-radius: 999px;
  background: var(--brand-1);
  color: #fff; font-size: 13.5px; font-weight: var(--fw-semi); cursor: pointer; flex-shrink: 0;
}
.no-comment { color: var(--text2); font-size: var(--fs-md); padding: 10px 0; }
.c-more { display: block; margin: 10px auto 4px; box-sizing: border-box; line-height: 1.25; min-height: 40px; padding: 8px 20px; border: 1px solid var(--border); border-radius: 999px; background: var(--card-bg); color: var(--text2); font-size: 13.5px; cursor: pointer; }
.c-more:hover { color: var(--text1); }
.c-more:disabled { opacity: .6; cursor: default; }
.c-jumped { display: flex; align-items: center; justify-content: center; gap: 10px; margin: 14px auto 4px; color: var(--text2); font-size: 13px; }
.c-jumped-btn { min-height: 40px; padding: 4px 14px; border: 1px solid var(--border); border-radius: 999px; background: var(--card-bg); color: var(--text2); font-size: 13px; cursor: pointer; }
.c-jumped-btn:hover { color: var(--text1); }
.comment-anchor {
  display: inline-flex; align-items: center; gap: var(--sp-2);
  font-size: 12.5px; color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 9%, transparent);
  border: 1px solid color-mix(in srgb, var(--brand-1) 25%, transparent);
  border-radius: 999px; padding: 5px 14px; margin-bottom: 8px; min-height: 40px; box-sizing: border-box;
  cursor: pointer;
}
.comment-anchor:hover { background: color-mix(in srgb, var(--brand-1) 16%, transparent); }
.sel-tip {
  position: fixed; z-index: 400; transform: translateX(-50%);
  background: var(--bg-soft); border: 1px solid var(--border);
  border-radius: 10px; padding: 5px var(--sp-2); box-shadow: var(--shadow-1);
  display: flex; align-items: center; gap: 2px;
  max-width: calc(100vw - 16px); box-sizing: border-box;
}
.sel-ann-input {
  width: min(260px, calc(100vw - 120px)); box-sizing: border-box; resize: vertical;
  border: 1px solid var(--border); border-radius: var(--r-sm);
  background: var(--card-bg); color: var(--text1); font: inherit; font-size: 14px; padding: 6px 8px;
}
.sel-ann-acts { display: flex; flex-direction: column; }
.reader-md-wrap { position: relative; }
/* 标记是 JS 动态包进正文的，没有 scoped 属性，必须 :deep */
.markdown-body :deep(mark.ann-mark) { color: inherit; cursor: pointer; border-radius: 2px; background: transparent; }
.markdown-body :deep(mark.ann-mark-highlight) { background: color-mix(in srgb, #ffd93d 45%, transparent); }
.markdown-body :deep(mark.ann-mark-underline) { border-bottom: 2px solid var(--brand-1); }
.markdown-body :deep(mark.ann-mark-margin-note) { border-bottom: 2px dotted var(--brand-1); }
.mn-stamp {
  position: absolute; z-index: 3; transform: translate(-50%, -50%);
  width: 26px; height: 26px; border-radius: 6px; padding: 0;
  border: 1.5px solid #b4442c; color: #b4442c;
  background: color-mix(in srgb, #b4442c 10%, var(--card-bg));
  font-size: 13px; font-weight: var(--fw-bold); line-height: 1; cursor: pointer;
}
.mn-stamp:hover, .mn-stamp:focus-visible { background: color-mix(in srgb, #b4442c 24%, var(--card-bg)); }
.sel-tip button {
  min-height: 40px; border: none; background: transparent; color: var(--brand-1);
  font-size: var(--fs-md); cursor: pointer; padding: var(--sp-1) var(--sp-2); white-space: nowrap;
  display: inline-flex; align-items: center; gap: var(--sp-1);
}
.sel-tip .tip-icon { font-size: 14px; }
.sel-tip button:hover { opacity: .8; }
.anchor-x { cursor: pointer; color: var(--text2); background: none; border: 0; font: inherit; padding: 0 2px; }
.anchor-x:hover { color: #ef4444; }
.anchor-btn {
  width: 40px; height: 40px; border-radius: 999px; flex-shrink: 0;
  border: 1px solid var(--border); background: var(--btn-bg);
  display: inline-flex; align-items: center; justify-content: center; color: var(--text2);
  font-size: var(--fs-lg); cursor: pointer; transition: all .2s;
}
.anchor-btn .app-ic { width: 18px; height: 18px; }
.anchor-btn:hover { border-color: color-mix(in srgb, var(--brand-1) 45%, transparent); transform: scale(1.05); }
.comment-anchor .app-ic, .c-anchor .app-ic { width: 13px; height: 13px; }
.c-anchor {
  display: inline-flex; align-items: center; gap: var(--sp-1);
  font-size: var(--fs-sm); color: var(--brand-1);
  background: color-mix(in srgb, var(--brand-1) 8%, transparent);
  border-radius: var(--r-sm); padding: 3px 10px;
  margin-bottom: 6px; width: fit-content;
  overflow: hidden; white-space: nowrap; text-overflow: ellipsis; max-width: 100%;
  cursor: pointer;
}
.c-anchor:hover { background: color-mix(in srgb, var(--brand-1) 16%, transparent); }
.comment-item { display: flex; gap: var(--sp-3); padding: 10px 0; border-top: 1px solid var(--border); }
/* @通知定位高亮：主题色混底，玄黑下也看得清，5 秒后自动消 */
.comment-item.cmt-highlight {
  background: color-mix(in srgb, var(--brand-1) 16%, transparent);
  box-shadow: inset 3px 0 0 var(--brand-1);
  border-radius: 8px; padding-left: 10px; padding-right: 10px;
}
.c-avatar {
  width: 32px; height: 32px; border-radius: 50%; flex-shrink: 0;
  background: var(--brand-1);
  color: #fff; font-size: 14px;
  display: inline-flex; align-items: center; justify-content: center;
  overflow: hidden;
}
.c-avatar img { width: 100%; height: 100%; object-fit: cover; }
.c-body { flex: 1; min-width: 0; }
.c-meta { display: flex; gap: 10px; align-items: center; margin-bottom: var(--sp-1); }
.c-name { font-size: 13.5px; font-weight: var(--fw-semi); color: var(--brand-1); cursor: pointer; }
.c-time { font-size: var(--fs-sm); color: var(--text2); }
.c-content { font-size: 14px; color: var(--text1); line-height: 1.6; word-break: break-word; }
.c-content :deep(img) { max-width: 100%; height: auto; border-radius: 10px; cursor: zoom-in; }
.summary-body :deep(img) { max-width: 100%; height: auto; border-radius: 10px; cursor: zoom-in; }

/* 手机端：卡片铺满屏幕（去掉卡片围边，和 docs 一致），内容不再撑开 */
@media (max-width: 720px) {
  .reader-page { padding: calc(64px + var(--sat)) 0 110px; }
  .reader-card {
    background: transparent;
    border: none;
    box-shadow: none;
    border-radius: 0;
    backdrop-filter: none;
    padding: 20px var(--sp-4);
  }
  .reader-title { font-size: var(--title-md); }
  .reader-layout { padding: 0 var(--sp-1); }
  /* 工具栏：手机上不放文章标题（正文标题就在下面），书签/搜索收进更多菜单；
     实底不毛玻璃，滚动不晃（顶留安全区）；按钮 ≥44px 触摸目标 */
  .rd-toolbar { gap: var(--sp-1); padding: var(--sat) 8px 0; background: var(--bg); backdrop-filter: none; -webkit-backdrop-filter: none; }
  .rd-tb-btn { font-size: 12.5px; padding: 7px 5px; min-height: 44px; }
  .rd-tb-opt { display: none; }
  .rd-tb-more { display: inline-flex; }
  .rd-tb-title { display: none; }
  .rd-panel { background: var(--bg); backdrop-filter: none; -webkit-backdrop-filter: none; }
  .rd-bottombar { padding: 8px 16px calc(12px + var(--sab)); background: var(--bg); backdrop-filter: none; -webkit-backdrop-filter: none; }
  /* 首次提示手机上挪到底栏上方：贴顶会正好盖住标题第一行 */
  .rd-hint { top: auto; bottom: calc(96px + var(--sab)); }
  /* 窄屏底部栏单行放不下：章节 + 百分比 + 剩余时间一行，进度轨另起一行 */
  .rd-bb-row { flex-wrap: wrap; gap: var(--sp-1) 10px; }
  .rd-bb-track { flex: 1 1 100%; order: 3; min-width: 120px; }
  .rd-bb-chapter { max-width: 55%; }
  .markdown-body :deep(blockquote) { padding: 6px 10px; }
}
@media (max-width: 560px) {
  .rd-bb-remain { margin-left: auto; }
}

</style>

<style>
/* 代码块：主题感知的半透明背景（浅色主题=浅灰，深色/星空主题=半透明深色，透明度随主题加大），文字跟随主题色 */
.reader-md pre {
  background: color-mix(in srgb, var(--bg-soft) 80%, transparent) !important;
  color: var(--text1) !important;
  border: 1px solid var(--border) !important;
  border-radius: var(--r-md) !important;
  padding: var(--sp-4) !important;
  overflow-x: auto !important;
}
.reader-md pre code {
  background: transparent !important;
  color: inherit !important;
  padding: 0 !important;
}
/* 代码高亮配色：跟随主题变量（星空/深色=亮色系，浅色=鲜艳深色系），覆盖 hljs 默认暗淡配色 */
.reader-md .hljs-keyword, .reader-md .hljs-literal, .reader-md .hljs-selector-tag { color: var(--code-kw) !important; }
.reader-md .hljs-string, .reader-md .hljs-regexp, .reader-md .hljs-addition { color: var(--code-str) !important; }
.reader-md .hljs-number, .reader-md .hljs-symbol { color: var(--code-num) !important; }
.reader-md .hljs-comment, .reader-md .hljs-quote { color: var(--code-com) !important; font-style: italic; }
.reader-md .hljs-title, .reader-md .hljs-section, .reader-md .hljs-function .hljs-title, .reader-md .hljs-class .hljs-title { color: var(--code-tit) !important; }
.reader-md .hljs-type, .reader-md .hljs-built_in { color: var(--code-typ) !important; }
.reader-md .hljs-attr, .reader-md .hljs-attribute, .reader-md .hljs-selector-attr { color: var(--code-attr) !important; }
.reader-md .hljs-meta { color: var(--code-meta) !important; }
.reader-md .hljs-variable, .reader-md .hljs-template-variable { color: var(--code-typ) !important; }
.reader-md .hljs-deletion { color: var(--code-kw) !important; }
/* 表格隔行底色：跟随阅读器主题变量（docs-theme.css 里的 --c-bg-soft 是写死的 #f9f9f9，暗色下会整块发白） */
.reader-md th { background: color-mix(in srgb, var(--text1) 7%, transparent) !important; }
.reader-md tr:nth-child(2n) { background: color-mix(in srgb, var(--text1) 4%, transparent) !important; }

/* mobile390-touch：作者行长昵称省略不挤竖「作者」、回复钮够高、文末不被底栏盖 */
@media (max-width: 768px) {
  .rd-fold-title { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .rd-fold-sub, .rd-fold-chev { flex-shrink: 0; white-space: nowrap; }
  .c-reply-btn { min-height: 40px; padding: 6px 10px; }
  .reader-layout { padding-bottom: 110px; }
}


/* 页边注（App 书签/高亮/下划线/页边注/贴图只读列表）与加载失败重试 */
.ann-load-err { margin: 18px 0 0; padding: 10px 14px; border: 1px solid var(--border); border-radius: var(--r-md); color: var(--text2); font-size: 13.5px; }
.ann-load-err button { margin-left: 8px; border: none; background: none; color: var(--accent, var(--text1)); cursor: pointer; font: inherit; text-decoration: underline; }
.margin-notes { margin-top: 20px; }
.mn-title { font-size: 16px; color: var(--text1); margin: 0 0 10px; }
.mn-item { width: 100%; padding: 8px 10px; margin-bottom: 6px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--card-bg); box-sizing: border-box; }
.mn-item.mn-flash { border-color: var(--brand-1); box-shadow: 0 0 0 2px color-mix(in srgb, var(--brand-1) 35%, transparent); }
.mn-main { display: flex; gap: 10px; width: 100%; text-align: left; padding: 0; border: none; background: none; cursor: pointer; font: inherit; }
.mn-acts, .mn-edit-acts { display: flex; align-items: center; gap: 6px; margin-top: 8px; }
.mn-acts button, .mn-edit-acts button { min-height: 40px; border: 1px solid var(--border); background: none; color: var(--text2); border-radius: 999px; padding: 3px 12px; font: inherit; font-size: 13px; cursor: pointer; }
.mn-acts button:hover, .mn-edit-acts button:hover { color: var(--text1); border-color: var(--brand-1); }
.mn-acts .mn-danger { color: #b4442c; border-color: #b4442c; }
.mn-del-q { color: var(--text2); font-size: 13px; }
.mn-edit { margin-top: 8px; }
.mn-edit-input { width: 100%; box-sizing: border-box; resize: vertical; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-soft); color: var(--text1); font: inherit; font-size: 14px; padding: 6px 8px; }
.ink-drafts { margin-top: 20px; }
.ink-draft { margin-bottom: 14px; }
.ink-draft-canvas { display: block; width: 100%; height: auto; border: 1px solid var(--border); border-radius: var(--r-md); background: #f5efe2; margin-bottom: 8px; }
.ink-draft-hint { color: var(--text2); font-size: 13px; margin: 4px 0 10px; }
.ink-draft-err { color: var(--text2); font-size: 13.5px; border: 1px dashed var(--border); border-radius: var(--r-md); padding: 10px 12px; }
.mn-label { flex-shrink: 0; font-size: 12px; color: var(--text2); border: 1px solid var(--border); border-radius: 999px; padding: 2px 8px; height: fit-content; }
.mn-body { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.mn-anchor { color: var(--text2); font-size: 13px; border-left: 3px solid var(--border); padding-left: 8px; overflow-wrap: anywhere; }
.mn-text { color: var(--text1); font-size: 14px; overflow-wrap: anywhere; white-space: pre-wrap; }
.mn-img { max-width: 100%; border-radius: var(--r-sm); }
.mn-audit { color: var(--text2); font-size: 12px; }
.c-like.on { color: var(--accent, var(--text1)); font-weight: var(--fw-semi); }
.reader-md .img-retry { display: block; margin: 10px 0; padding: 12px 16px; border: 1px dashed var(--border); border-radius: var(--r-md); background: var(--card-bg); color: var(--text2); cursor: pointer; font: inherit; }
/* AI 总结流式生成中：底部新字以渐隐晕染收尾，不硬蹦 */
.summary-body.streaming {
  -webkit-mask-image: linear-gradient(180deg, #fff calc(100% - 56px), rgba(255,255,255,.25) 100%);
  mask-image: linear-gradient(180deg, #fff calc(100% - 56px), rgba(255,255,255,.25) 100%);
}
</style>
