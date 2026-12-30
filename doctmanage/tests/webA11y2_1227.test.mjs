import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'

const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const theme = read('src/design/theme.css')
const app = read('src/App.vue')
const main = read('src/main.js')

// ── 对比度：解析每个主题块的 --bg/--card-bg 与次要字色，算 WCAG 比值 ──
function parseColor(v) {
  v = v.trim()
  let m = v.match(/^#([0-9a-f]{6})$/i)
  if (m) return [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16)).concat(1)
  m = v.match(/^rgba?\(([^)]+)\)$/)
  if (m) { const p = m[1].split(',').map((s) => parseFloat(s)); return [p[0], p[1], p[2], p[3] ?? 1] }
  return null
}
function lum([r, g, b]) {
  const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4 }
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
}
function contrast(fg, bg) {
  const blended = [0, 1, 2].map((i) => fg[i] * fg[3] + bg[i] * (1 - fg[3]))
  const [l1, l2] = [lum(blended), lum(bg)].sort((a, b) => b - a)
  return (l1 + 0.05) / (l2 + 0.05)
}
function themeBlocks() {
  const blocks = {}
  const re = /(^|\n)(:root|html\.dark|html\[data-theme="(\w+)"\])\s*\{([^}]*)\}/g
  let m
  while ((m = re.exec(theme))) {
    const name = m[3] || m[2]
    const vars = {}
    for (const vm of m[4].matchAll(/(--[\w-]+):\s*([^;]+);/g)) vars[vm[1]] = vm[2].trim()
    blocks[name] = { ...(blocks[name] || {}), ...vars }
  }
  return blocks
}

test('次要文字/占位色双主题对比度 ≥4.5（墨白/玄黑为重点，其余主题同口径）', () => {
  const blocks = themeBlocks()
  // html.dark 与 data-theme 叠加：black/forest/deepsea 实际 = dark + 本块
  const merged = {}
  for (const [name, vars] of Object.entries(blocks)) {
    merged[name] = ['black', 'forest', 'deepsea'].includes(name)
      ? { ...blocks[':root'], ...blocks['html.dark'], ...vars }
      : { ...blocks[':root'], ...vars }
  }
  for (const name of [':root', 'inkwhite', 'black', 'sky', 'paper', 'forest', 'sunset', 'deepsea']) {
    const v = merged[name]
    const bg = parseColor(v['--bg']), card = parseColor(v['--card-bg']), sheet = parseColor(v['--sheet'])
    for (const key of ['--text2', '--text3']) {
      const fg = parseColor(v[key])
      assert.ok(contrast(fg, bg) >= 4.5, `${name} ${key} on --bg = ${contrast(fg, bg).toFixed(2)} < 4.5`)
      assert.ok(contrast(fg, card) >= 4.5, `${name} ${key} on --card-bg = ${contrast(fg, card).toFixed(2)} < 4.5`)
    }
    const os2 = parseColor(v['--on-sheet-2'])
    assert.ok(contrast(os2, sheet) >= 4.5, `${name} --on-sheet-2 on --sheet = ${contrast(os2, sheet).toFixed(2)} < 4.5`)
  }
})

test('全站键盘焦点框可见且不被固定栏盖住', () => {
  assert.ok(/:focus-visible[^{]*\{[^}]*outline:\s*2px solid/.test(theme), 'theme.css 有全局 focus-visible 焦点框')
  assert.ok(theme.includes('scroll-padding-top'), '锚点/聚焦滚动留出顶栏高度')
  assert.ok(theme.includes('scroll-padding-bottom'), '聚焦滚动留出底栏高度')
  assert.ok(/::placeholder\s*\{[^}]*color:\s*var\(--text3\)/.test(theme), '原生输入框占位符走达标的 text3')
})

test('跳过导航 + 主内容地标', () => {
  assert.ok(app.includes('skip-link'), 'App 有跳过导航链接')
  assert.ok(app.includes('href="#main-content"'), '跳过链接指向主内容')
  assert.ok(/<main[^>]*id="main-content"/.test(app), '非壳层页面有 main 地标')
  const shell = read('src/shells/app/AppShell.vue')
  assert.ok(/<main[^>]*id="main-content"/.test(shell), '应用壳 main 带同一 id，跳过链接两层都落得上')
  assert.ok(shell.includes(':aria-label="$t(\'应用导航\')"'), '侧栏导航有名字')
  assert.ok(read('src/components/NavBar.vue').includes(':aria-label="$t(\'主导航\')"'), '官网顶栏导航有名字')
  assert.ok(read('src/shells/mobile/MobileTabBar.vue').includes(':aria-label="$t(\'底部导航\')"'), '手机底栏导航有名字')
  // 页面内不得再嵌第二个 main（地标重复读屏会迷路）
  for (const f of ['NotesSquare', 'Admin', 'Home']) {
    assert.ok(!read(`src/views/${f}.vue`).includes('<main'), `${f} 不再嵌套 main`)
  }
})

test('弹窗/菜单焦点陷阱指令：Esc 关闭、Tab 不出圈、关闭回焦点、方向键走菜单', () => {
  assert.ok(existsSync(new URL('../src/utils/focusTrap.js', import.meta.url)), '有 focusTrap 工具')
  const trap = read('src/utils/focusTrap.js')
  assert.ok(trap.includes('Escape'), 'Esc 关闭')
  assert.ok(trap.includes("'Tab'") || trap.includes('"Tab"'), 'Tab 陷阱')
  assert.ok(trap.includes('ArrowDown') && trap.includes('ArrowUp'), '菜单方向键')
  assert.ok(trap.includes('previouslyFocused') && trap.includes('.focus()'), '关闭后焦点回触发元素')
  assert.ok(main.includes("directive('trap'"), 'main.js 注册 v-trap')
  const users = [
    'src/components/CaptureSheet.vue', 'src/components/AvatarCrop.vue',
    'src/components/BookmarksPanel.vue', 'src/components/UpdateDialog.vue',
    'src/components/ThemeDropdown.vue', 'src/components/VisibilitySelect.vue',
    'src/views/Mall.vue', 'src/views/Messages.vue', 'src/views/NotesSquare.vue',
    'src/components/NavBar.vue', 'src/shells/app/AppShell.vue',
    'src/shells/mobile/MobileHeader.vue',
  ]
  for (const f of users) assert.ok(read(f).includes('v-trap'), `${f} 挂了 v-trap`)
})

test('关键列表/卡片键盘可达（Enter 打开）', () => {
  const sq = read('src/views/NotesSquare.vue')
  assert.ok(/row-title[^>]*@keydown\.enter/.test(sq) || /<button[^>]*class="row-title-btn"/.test(sq), '广场标题键盘可开')
  assert.ok(sq.includes('aria-pressed') || sq.includes('aria-current'), '广场 tab 选中态读得出')
  const msg = read('src/views/Messages.vue')
  assert.ok((msg.match(/class="msg-item[^"]*"[^>]*tabindex="0"/g) || []).length >= 4, '消息列表四类会话项都可聚焦')
  assert.ok(msg.includes('@keydown.enter'), '消息项 Enter 打开')
  const admin = read('src/views/Admin.vue')
  assert.ok(/book-cell[^>]*tabindex="0"/.test(admin), '书房书格可聚焦')
  assert.ok(admin.includes('@keydown.enter'), '书格 Enter 打开')
  const mall = read('src/views/Mall.vue')
  assert.ok(/<button[^>]*role="radio"/.test(mall), '商城置顶单选项是真 button 可聚焦')
  const set = read('src/views/Settings.vue')
  assert.ok(set.includes('role="switch"') && set.includes(':aria-checked'), '设置开关是真 switch 语义')
})

test('图标按钮有名字、图片有 alt、搜索框有标签', () => {
  const files = [
    'src/components/AIAssistant.vue', 'src/views/Messages.vue', 'src/views/Friends.vue',
    'src/views/EditNote.vue', 'src/views/Admin.vue',
  ]
  for (const f of files) {
    const s = read(f)
    for (const m of s.matchAll(/<button\b[^>]*data-tip="([^"]+)"[^>]*>/g)) {
      assert.ok(m[0].includes('aria-label'), `${f} data-tip="${m[1]}" 的按钮缺 aria-label`)
    }
  }
  assert.ok(read('src/components/AvatarCrop.vue').includes(':alt="$t(\'头像预览\')"'), '裁剪图有 alt')
  assert.ok(read('src/components/DoodleBall.vue').includes(':aria-label'), '涂鸦色板按钮有名字')
})

test('hover 才出现的操作键盘聚焦时也出现', () => {
  assert.ok(read('src/components/NavBar.vue').includes(':focus-within .bell-del') || read('src/components/NavBar.vue').includes('.bell-del:focus-visible'), '通知删除钮聚焦可见')
  assert.ok(read('src/views/Admin.vue').includes(':focus-within .book-more') || read('src/views/Admin.vue').includes('.book-more:focus-visible'), '书格更多钮聚焦可见')
  assert.ok(read('src/views/Docs.vue').includes(':focus-within .desk-out') || read('src/views/Docs.vue').includes('.desk-out:focus-visible'), '书桌行箭头聚焦可见')
})

test('标题层级：主要页有 h1 且不跳级抽查', () => {
  assert.ok(read('src/views/Settings.vue').includes('<h1'), '设置页页标题是 h1')
  assert.ok(read('src/views/Admin.vue').includes('<h1'), '书房页标题是 h1')
  assert.ok(read('src/views/NotesSquare.vue').includes('<h1'), '广场有 h1')
  assert.ok(read('src/views/Messages.vue').includes('<h1'), '消息页有 h1')
})

test('错误提示读屏能听见（role=alert）', () => {
  const set = read('src/views/Settings.vue')
  assert.ok(!/class="set-msg err"(?! role)/.test(set), '设置页错误提示带 role=alert')
})
