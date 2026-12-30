// 2026-12-26 网页阅读页走查：公式直达露源码 / 系列上下篇 / 私密打分评论 / 进度口径 / 图片缩放 / 代码复制
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import MarkdownIt from 'markdown-it'
import { mathInlinePlugin, mathjaxSrc } from '../src/utils/mathjax-render.js'
import { bodyProgressPct, scrollYForBodyRatio, pickSeriesNeighbors, isPublicDoc } from '../src/utils/webReader.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const reader = () => read('src/views/NoteReader.vue')

test('公式：MathJax 从站点根路径加载，嵌套路由直达/刷新也不 404；桌面 file 协议走相对路径', () => {
  assert.equal(mathjaxSrc('https:'), '/mathjax/tex-svg.js')
  assert.equal(mathjaxSrc('http:'), '/mathjax/tex-svg.js')
  assert.equal(mathjaxSrc('file:'), './mathjax/tex-svg.js')
  const html = read('index.html')
  assert.ok(!html.includes('src="./mathjax/tex-svg.js"'), 'index.html 不能再用相对路径（生产构建不改写，嵌套路由必 404 露源码）')
  // 2026-12-31 首屏性能：index.html 不再急载 2.1MB tex-svg.js，
  // 阅读页经 ensureMathJax 按需补载根路径脚本（上方 mathjaxSrc 已验）
  assert.ok(!/<script[^>]+src="[^"]*tex-svg\.js"/.test(html), 'index.html 不许急载 MathJax（每页白下 2.1MB）')
  const mj = read('src/utils/mathjax-render.js')
  assert.ok(mj.includes('ensureMathJax'), '要有自愈加载：脚本失败/迟到时补载并通知重渲染，不能永久露源码')
  assert.ok(mj.includes('zhiyu:mathjax-ready'), 'MathJax 就绪要发事件让阅读页重渲染公式')
  const s = reader()
  assert.ok(s.includes('zhiyu:mathjax-ready') && s.includes('mathReady'), '阅读页要监听 MathJax 就绪并重渲染正文/评论公式')
})

test('公式插件：行内/行间成公式，货币写法不误伤，链接文字里的公式不卡死', () => {
  const md = new MarkdownIt({ html: false }).use(mathInlinePlugin)
  assert.ok(md.render('勾股 $a^2+b^2=c^2$ 好').includes('math-fallback'), '行内公式应被识别（无 MathJax 时走 fallback 标记）')
  assert.ok(md.render('$$x^2$$').includes('math-fallback'), '行间公式应被识别')
  const money = md.render('这本 $5 那本 $10 都不贵')
  assert.ok(!money.includes('math-fallback'), '货币 $5 … $10 不能被当公式吞掉: ' + money)
  const link = md.render('[$x^2$ 公式](https://example.com)')
  assert.ok(link.includes('href="https://example.com"'), '链接文字含公式应正常成链接: ' + link)
})

test('系列上下篇：优先合集章节（by-doc），不是同作者乱序', () => {
  const items = [{
    series: { id: 5, title: '走查合集' }, position: 2, total: 3,
    previous: { doc_id: 11, public_id: 'chap1', title: '第一章' },
    next: { doc_id: 12, public_id: 'chap3', title: '第三章' },
  }]
  const n = pickSeriesNeighbors(items)
  assert.equal(n.prev.public_id, 'chap1')
  assert.equal(n.next.public_id, 'chap3')
  assert.equal(n.label, '走查合集 · 第 2/3 章')
  assert.equal(pickSeriesNeighbors([]), null)
  assert.equal(pickSeriesNeighbors(null), null)
  const first = pickSeriesNeighbors([{ series: { title: '合集' }, position: 1, total: 2, previous: null, next: { public_id: 'c2', title: '二' } }])
  assert.equal(first.prev, null)
  assert.equal(first.next.public_id, 'c2')
  const s = reader()
  assert.ok(s.includes('/series/by-doc/'), '阅读页要先查合集上下文再兜底同作者')
})

test('私密笔记不显打分与评论，公开笔记照常', () => {
  assert.equal(isPublicDoc({ visibility: 'public' }), true)
  assert.equal(isPublicDoc({ visibility: 'private' }), false)
  assert.equal(isPublicDoc(null), false)
  const s = reader()
  assert.ok(/v-if="!immersive && isPublic" class="rd-fold"/.test(s) || s.includes('isPublic') && s.includes('主题评分'),
    '评分分区要按公开与否显隐')
  assert.ok(/v-if="!immersive && isPublic" class="comment-box"/.test(s), '评论区私密不渲染')
})

test('阅读进度只算正文：正文结尾到视口底即 100%，评论区不算', () => {
  // 正文 top=200 高=2000，视口 800：滚到 1400 时正文底（2200）正好到视口底
  assert.equal(bodyProgressPct(0, 800, 200, 2000), 0)
  assert.equal(bodyProgressPct(1400, 800, 200, 2000), 100)
  assert.equal(bodyProgressPct(3000, 800, 200, 2000), 100, '滚进评论区仍是 100，不能超过也不能回落')
  const mid = bodyProgressPct(800, 800, 200, 2000)
  assert.ok(mid > 40 && mid < 60, '中段约一半: ' + mid)
  // 短文一屏看完即 100
  assert.equal(bodyProgressPct(0, 800, 200, 400), 100)
  // 拖进度条跳到 100% 落在正文结尾，不是页底评论区
  assert.equal(scrollYForBodyRatio(1, 800, 200, 2000), 1400)
  assert.equal(scrollYForBodyRatio(0, 800, 200, 2000), 200)
  const s = reader()
  assert.ok(!s.includes('document.documentElement.scrollHeight - window.innerHeight'),
    '进度/跳转不能再用整页高度（含评论打分）')
})

test('图片查看器：双指缩放 + 拖动 + 双击，不能只有静态大图', () => {
  const v = read('src/components/ImageViewer.vue')
  assert.ok(v.includes('touchmove') || v.includes('pointermove'), '要处理触摸/指针移动做缩放拖动')
  assert.ok(/scale/.test(v) && /translate/.test(v), '图片要有 scale+translate 变换')
  assert.ok(v.includes('dblclick') || v.includes('doubleTap') || v.includes('lastTap'), '双击放大/还原')
  assert.ok(v.includes('wheel'), '桌面滚轮缩放')
})

test('代码块：触屏能点复制，长行横滑不换行截断', () => {
  const css = read('src/styles/docs-theme.css')
  assert.ok(css.includes('@media (hover: none)'), '无 hover 设备要常显复制按钮')
  const s = reader()
  assert.ok(s.includes('code-lang') && /closest\('\.code-block-wrapper'\)|code-lang.*copy|copy.*code-lang/s.test(s),
    '点语言标签也要能复制（平时显语言、点变复制）')
  assert.ok(/pre code \{[^}]*white-space:\s*pre/.test(s) || css.includes('white-space: pre'),
    '代码长行不换行，靠横滑看全')
})
