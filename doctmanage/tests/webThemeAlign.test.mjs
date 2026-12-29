// 2026-12-26 网页主题对齐 App 定案（墨白默认/玄黑/蓝天/暖纸）+ 更新日志/checksums 回归测试
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

// theme.js 顶层读 localStorage、applyTheme 碰 document/window：先装最小桩再动态导入
const store = new Map()
globalThis.localStorage = {
  getItem: k => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: k => store.delete(k),
}
const attrs = {}
globalThis.document = {
  createElement: () => ({ style: {}, setAttribute() {}, classList: { toggle() {} } }),
  documentElement: {
    setAttribute: (k, v) => { attrs[k] = v },
    classList: { toggle: (c, on) => { attrs['class:' + c] = !!on } },
    style: { setProperty: (k, v) => { attrs[k] = v } },
  },
}
globalThis.window = {}
globalThis.getComputedStyle = () => ({ getPropertyValue: () => '' })

const theme = await import('../src/design/theme.js')

t('四主题顺序=墨白/玄黑/蓝天/暖纸（与 App 一致）', () => {
  assert.deepStrictEqual(theme.THEMES.map(x => x.id), ['inkwhite', 'black', 'sky', 'paper'])
  assert.deepStrictEqual(theme.THEMES.map(x => x.label), ['墨白', '玄黑', '蓝天', '暖纸'])
})
t('无保存记录默认墨白（不再默认暖纸）', () => {
  store.clear()
  assert.strictEqual(theme.getTheme(), 'inkwhite')
})
t('旧偏好迁移：简约→墨白、星空→玄黑、蓝天/暖纸保留、未知→墨白', () => {
  const cases = { minimal: 'inkwhite', white: 'inkwhite', starlight: 'black', sky: 'sky', paper: 'paper', inkwhite: 'inkwhite', black: 'black', forest: 'forest', garbage: 'inkwhite' }
  for (const [saved, want] of Object.entries(cases)) {
    store.clear(); store.set('kb-theme', saved)
    assert.strictEqual(theme.getTheme(), want, `${saved} 应迁移到 ${want}`)
  }
})
t('旧 vp-theme=dark 且无 kb-theme → 玄黑；light → 墨白', () => {
  store.clear(); store.set('vp-theme', 'dark'); assert.strictEqual(theme.getTheme(), 'black')
  store.clear(); store.set('vp-theme', 'light'); assert.strictEqual(theme.getTheme(), 'inkwhite')
})
t('applyTheme 旧 id 也迁移且立刻写 data-theme/dark 类（不用刷新）', () => {
  const th = theme.applyTheme('starlight')
  assert.strictEqual(th.id, 'black')
  assert.strictEqual(attrs['data-theme'], 'black')
  assert.strictEqual(attrs['class:dark'], true)
  assert.strictEqual(store.get('kb-theme'), 'black')
  theme.applyTheme('minimal')
  assert.strictEqual(attrs['data-theme'], 'inkwhite')
  assert.strictEqual(attrs['class:dark'], false)
})

const css = read('src/design/theme.css')
const block = id => {
  const m = css.match(new RegExp(`html\\[data-theme="${id}"\\] \\{([\\s\\S]*?)\\n\\}`))
  assert(m, `缺 html[data-theme="${id}"] 块`)
  return m[1]
}
t('CSS 四主题块齐全且无旧 starlight/minimal 块', () => {
  for (const id of ['inkwhite', 'black', 'sky', 'paper']) block(id)
  assert(!css.includes('data-theme="starlight"'), '仍有 starlight 块')
  assert(!css.includes('data-theme="minimal"'), '仍有 minimal 块')
})
t('墨白=白底近黑字、玄黑=黑底近白字（App 调色板）', () => {
  assert(block('inkwhite').includes('--bg: #f6f6f7')) // 2026-12-30 微对比分层：页底微灰、卡面纯白
  assert(block('black').includes('--bg: #0a0a0b'))
  assert(block('black').includes('--card-bg: #141416'), '玄黑卡面不能是浅灰')
})
t('每主题语义槽齐全（含侧栏/胶囊，不靠暖纸兜底）', () => {
  const keys = ['--bg', '--bg-soft', '--text1', '--text2', '--text3', '--border', '--card-bg', '--btn-bg', '--brand-1', '--sheet', '--on-sheet', '--hover', '--selected', '--divider', '--side-bg', '--pill-bg', '--pill-text', '--hairline']
  for (const id of ['inkwhite', 'black', 'sky', 'paper']) {
    const b = block(id)
    for (const k of keys) assert(b.includes(k + ':'), `${id} 缺 ${k}`)
  }
})
t(':root 默认=墨白（漏 data-theme 不掉暖纸/蓝紫）', () => {
  const root = css.match(/:root \{([\s\S]*?)\n\}/)[1]
  assert(root.includes('--bg: #f6f6f7'), ':root --bg 应为墨白微灰页底')
})
t('二维码黑码白底不随主题（全局守卫）', () => {
  assert(/\.zy-qr[^{]*\{[^}]*background:\s*#fff/.test(css), '缺 .zy-qr 白底守卫')
})

const app = read('src/App.vue')
t('App 背景按新主题 id 挂载（玄黑无星空背景、墨白素底）', () => {
  assert(!app.includes("'starlight'"), 'App.vue 仍引用 starlight')
  assert(!app.includes('data-theme="minimal"'), 'App.vue 仍引用 minimal')
})
const settings = read('src/views/Settings.vue')
t('设置页主题圆点类名跟新 id', () => {
  assert(settings.includes('.dot-inkwhite') && settings.includes('.dot-black'))
  assert(!settings.includes('.dot-starlight') && !settings.includes('.dot-minimal'))
})

const ap = read('src/views/AdminPanel.vue')
t('管理后台图表颜色读主题变量、不写死暖纸色', () => {
  assert(!ap.includes("'#8a7d6b'"), '图表仍写死暖纸灰 #8a7d6b')
  assert(!ap.includes("borderColor: '#f5efe2'"), '饼图边框仍写死暖纸底')
  assert(ap.includes('getComputedStyle'), '图表应读 CSS 变量')
  assert(/themeState/.test(ap), '切主题应重绘图表')
})

const cl = read('src/views/Changelog.vue')
// 当前版本以 downloads 副本真值为准派生断言，不写死版本号（发版同步副本后自动跟上）
const verCopy = JSON.parse(read('../downloads/version.json'))
t('更新日志接服务器 version.json 且含当前版本精简条目', () => {
  assert(cl.includes('version.json'), '日志页未接 version.json')
  assert(cl.includes(`'${verCopy.version}'`), `日志缺 ${verCopy.version}`)
})

const chk = JSON.parse(read('../downloads/checksums.json'))
const files = chk.files || chk
t('仓库 checksums 与服务器实际包对齐（安卓恰最新 3 个+Win，无旧包条目）', () => {
  const android = verCopy.build.android
  for (const f of [`zhiyu-flutter-v${android - 2}.apk`, `zhiyu-flutter-v${android - 1}.apk`, `zhiyu-flutter-v${android}.apk`, 'zhiyu-win32-x64.zip', '知屿安装器.exe'])
    assert(files[f]?.sha256, `checksums 缺 ${f}`)
  const apkBuilds = Object.keys(files).map(k => k.match(/^zhiyu-flutter-v(\d+)\.apk$/)?.[1]).filter(Boolean).map(Number)
  assert.deepEqual(apkBuilds.sort((x, y) => x - y), [android - 2, android - 1, android], 'checksums 安卓包应恰为最新 3 个')
})

console.log(`\n${pass} passed`)
