// 2026-12-27 网页性能与资源深走：首屏分包/图片懒加载/重复请求/长列表 DOM
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const readRoot = p => fs.readFileSync(new URL('../../' + p, import.meta.url), 'utf8')

test('路由全部懒加载：router 不再静态 import 任何 view', () => {
  const s = read('src/router/index.js')
  assert.ok(!/import\s+\w+\s+from\s+["']@\/views\//.test(s), 'view 静态导入会把全站打进首屏')
  const lazy = s.match(/component:\s*\(\)\s*=>\s*import\(/g) || []
  assert.ok(lazy.length >= 40, `懒加载路由应 ≥40，实际 ${lazy.length}`)
})

test('main 不全量引入 ElementPlus 与全部图标，只注册用到的组件', () => {
  const s = read('src/main.js')
  assert.ok(!s.includes("import ElementPlus from 'element-plus'"), '全量 EP 进首屏')
  assert.ok(!s.includes('@element-plus/icons-vue'), '全部图标全局注册无人用')
  assert.ok(!s.includes("element-plus/dist/index.css"), '全量 EP CSS 进首屏')
  for (const c of ['ElButton', 'ElInput', 'ElTable', 'ElUpload', 'ElAutocomplete'])
    assert.ok(s.includes(c), `用到的 ${c} 要注册`)
})

test('入口不拉 highlight/katex：样式不在 main、AI 助手异步组件', () => {
  const m = read('src/main.js')
  assert.ok(!m.includes('highlight.js'), 'main 引 highlight 样式会把 969KB JS 拖进首屏预载')
  const a = read('src/App.vue')
  assert.ok(a.includes('defineAsyncComponent'), 'AIAssistant（含 markdown/katex）要异步加载')
  assert.ok(!a.includes("import AIAssistant from"), 'AIAssistant 不许静态进 App')
})

test('主页三份数据并行拉，不串行瀑布', () => {
  const s = read('src/views/Learn.vue')
  const body = s.slice(s.indexOf('async function loadAll'), s.indexOf('onMounted(loadAll)'))
  assert.ok(body.includes('Promise.allSettled'), '三请求并行、各自失败不连坐')
})

test('书房首屏不重复拉：watch immediate 与 onMounted 只留一处触发', () => {
  const s = read('src/views/Docs.vue')
  // 恢复网络/回前台的自动刷新是另一触发点（弱网批），不算首屏重复拉
  const initial = s.replace(/onNetRecovered\([\s\S]*?\)\)/, '')
  const mounts = initial.match(/loadRoom\(\)\s*;\s*loadFolders\(\)/g) || []
  assert.ok(mounts.length <= 1, `首屏 loadRoom+loadFolders 触发点应 ≤1，实际 ${mounts.length}`)
})

test('列表图片懒加载：广场封面/头像/配图、消息头像/气泡图、书封面', () => {
  for (const f of ['src/views/NotesSquare.vue', 'src/views/Messages.vue', 'src/components/BookCover.vue']) {
    const s = read(f)
    const imgs = s.match(/<img[^>]*>/g) || []
    const lazy = imgs.filter(t => t.includes('loading="lazy"'))
    assert.ok(lazy.length >= Math.ceil(imgs.length * 0.6),
      `${f} 图片应多数懒加载，${lazy.length}/${imgs.length}`)
  }
})

test('长列表先显一部分：评论与合集目录不全量建 DOM', () => {
  const r = read('src/views/NoteReader.vue')
  assert.ok(r.includes('visibleComments'), '评论要切片显示')
  assert.ok(!r.includes('v-for="c in comments"'), '评论不许全量 v-for')
  const s = read('src/views/Series.vue')
  assert.ok(s.includes('visibleChapters'), '合集目录要切片显示')
  assert.ok(!s.includes('v-for="(c, i) in detail.chapters"'), '目录不许全量 v-for')
})

test('后端 API 缓存口径：/api 默认不缓存，不再 public 600 兜底', () => {
  const s = readRoot('backend/app.py')
  const body = s.slice(s.indexOf('def add_header'), s.indexOf('# /uploads/'))
  assert.ok(body.includes("startswith('/api/')"), 'API 要单独定口径')
  assert.ok(!body.includes("'public, max-age=600'"), '私有接口不许进共享缓存')
})
