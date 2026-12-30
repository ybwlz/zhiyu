// ── MathJax 外部化集成 ──
// MathJax 组件化加载与 vite 打包不兼容（TDZ/死锁黑屏），改为运行时从 tex-svg.js 加载：
//   - index.html 只预置 window.MathJax 配置、不急载脚本（2026-12-31：
//     tex-svg.js 2.1MB 官网/广场用不到）；ensureMathJax 按需补载
//     必须根路径：相对路径 ./mathjax 在 /zhiyu/notes/<key> 这类嵌套路由直达/刷新时
//     会解析成 /zhiyu/notes/mathjax/...，SPA 回退返回 HTML，公式全露源码（2026-12-26 实锤；
//     vite dev 会把相对路径改写成根路径，所以本地一直看不出来，只有生产包中招）
//   - ensureMathJax() 自愈：脚本失败/迟到时补载根路径脚本，就绪后发
//     zhiyu:mathjax-ready 事件，阅读页监听后重渲染，公式不永久露源码
//   - mathInlinePlugin：markdown-it 插件，$...$ / $$...$$ 用 MathJax.tex2svg 同步渲染成 SVG

/** MathJax 脚本地址：网页走根路径（嵌套路由也不丢），桌面 file:// 走相对路径 */
export function mathjaxSrc(protocol) {
  return protocol === 'file:' ? './mathjax/tex-svg.js' : '/mathjax/tex-svg.js'
}

let mathjaxPromise = null
/** 确保 MathJax 已加载；已就绪立即 resolve，失败/未加载则补载一次 */
export function ensureMathJax() {
  if (typeof window === 'undefined') return Promise.resolve(false)
  if (window.MathJax && window.MathJax.tex2svg) return Promise.resolve(true)
  if (mathjaxPromise) return mathjaxPromise
  mathjaxPromise = new Promise((resolve) => {
    if (!window.MathJax) {
      window.MathJax = {
        tex: { inlineMath: [['$', '$']], displayMath: [['$$', '$$']] },
        svg: { fontCache: 'global' },
        options: { skipHtmlTags: ['script', 'noscript', 'style', 'textarea', 'pre', 'code'] },
      }
    }
    const s = document.createElement('script')
    s.src = mathjaxSrc(window.location.protocol)
    s.onload = () => {
      const ok = !!(window.MathJax && window.MathJax.tex2svg)
      if (ok) window.dispatchEvent(new Event('zhiyu:mathjax-ready'))
      resolve(ok)
    }
    s.onerror = () => resolve(false)
    document.head.appendChild(s)
  })
  return mathjaxPromise
}

/**
 * markdown-it 插件：行内规则匹配 $...$（行内）与 $$...$$（独立显示），
 * 放在 emphasis 规则之前，避免公式内的 * _ 被 markdown 解析破坏。
 * 货币写法不误伤：开 $ 后不能是空格、闭 $ 前不能是空格、闭 $ 后不能紧跟数字
 * （"$5 那本 $10" 不是公式）。
 */
export function mathInlinePlugin(md) {
  ensureMathJax()
  md.inline.ruler.before('emphasis', 'math_inline', (state, silent) => {
    const src = state.src
    if (src[state.pos] !== '$') return false
    let i = state.pos + 1
    let isDisplay = false
    if (src[i] === '$') { isDisplay = true; i++ }
    const contentStart = i
    while (i < src.length && src[i] !== '$') i++
    if (i >= src.length) return false // 无闭合 $，按普通文本
    if (isDisplay) {
      if (src[i + 1] !== '$') return false
      i++
    } else if (src[i + 1] === '$') {
      return false // 这是 $$，交给 display 分支
    }
    const content = src.slice(contentStart, i - (isDisplay ? 1 : 0))
    if (!content.trim()) return false
    if (content.includes('\n') && !isDisplay) return false // 行内公式不允许换行
    if (!isDisplay) {
      if (/^\s/.test(content) || /\s$/.test(content)) return false
      const after = src[i + 1]
      if (after && /[0-9]/.test(after)) return false // 闭 $ 后紧跟数字是货币写法
    }
    const endPos = i + (isDisplay ? 2 : 1)
    if (!silent) {
      const token = state.push('math_inline', 'math', 0)
      token.content = content
      token.meta = { display: isDisplay }
    }
    // silent 模式（链接文字扫描等）也必须推进 pos，否则扫描方原地打转
    state.pos = endPos
    return true
  })

  // 渲染规则：tex2svg 同步输出 SVG（MathJax 未就绪时先占位，就绪事件后阅读页重渲染）
  md.renderer.rules.math_inline = (tokens, idx) => {
    const tex = tokens[idx].content
    const display = !!(tokens[idx].meta && tokens[idx].meta.display)
    try {
      if (typeof window !== 'undefined' && window.MathJax && window.MathJax.tex2svg) {
        return window.MathJax.tex2svg(tex, { display }).outerHTML
      }
    } catch (e) { /* fallback */ }
    ensureMathJax()
    const esc = tex.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    return display
      ? `<div class="math-fallback" style="text-align:center;padding:8px 0;">$$${esc}$$</div>`
      : `<span class="math-fallback">$${esc}$</span>`
  }
}

/** 渲染后触发 MathJax 处理容器内未渲染的公式（备用；当前渲染器用 tex2svg 同步渲染） */
export function typesetMath(el) {
  if (!el || !window.MathJax) return
  const run = () => {
    try {
      if (window.MathJax.typesetPromise) window.MathJax.typesetPromise([el]).catch(() => {})
    } catch (e) { /* 忽略 */ }
  }
  if (window.MathJax.typesetPromise) run()
  else if (window.MathJax.startup && window.MathJax.startup.promise) {
    window.MathJax.startup.promise.then(run).catch(() => {})
  }
}
