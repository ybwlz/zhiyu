// 2026-12-30 网页主题四档复走（墨白默认/玄黑/蓝天/暖纸）+ downloads 同步 build96
// 核真发现：①仓内 downloads 副本停在 build95/1.17.10，线上已 96/1.17.11，
//   部署/恢复会把线上盖回 95；package.json 与更新日志页也停在 1.17.10。
// ②开屏预绘只给深色档设 data-theme，其余档一律先闪暖纸米白开屏——墨白默认
//   用户每次刷新先看一屏暖纸色；旧 vp-theme=dark 无 kb-theme 时也闪浅色。
// ③meta theme-color 写死白色，玄黑下手机浏览器顶栏一圈白边。
// ④玄黑背景只有规则点阵、无星（yao 定：星空要有星、毛玻璃通透），
//   星空档并入玄黑后星星丢了。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const readRoot = p => fs.readFileSync(new URL('../../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

t('downloads 副本同步线上 build96/1.17.11（老包恰 v94/v95/v96）', () => {
  const v = JSON.parse(readRoot('downloads/version.json'))
  const c = JSON.parse(readRoot('downloads/checksums.json'))
  assert.strictEqual(v.version, '1.17.11')
  assert.deepStrictEqual(v.build, { android: 96, windows: 12 })
  assert.strictEqual(v.apk_url, 'https://www.zhiyur.cn/downloads/zhiyu-flutter-v96.apk')
  assert.strictEqual(v.sha256, 'af2b38948478ca5b97f4c0ab51424ab420ce58c753c313f8ae849787918d8a83')
  assert.strictEqual(v.size, 41805993)
  assert.deepStrictEqual(c['zhiyu-flutter-v96.apk'], { sha256: v.sha256, size: v.size })
  const builds = Object.keys(c).map(k => k.match(/^zhiyu-flutter-v(\d+)\.apk$/)?.[1]).filter(Boolean).map(Number).sort((a, b) => a - b)
  assert.deepStrictEqual(builds, [94, 95, 96], 'checksums 安卓包应恰为最新 3 个')
  assert(v.notes[0].includes('build 96') && v.notes[0].includes('1.17.11'), '最新日志不是 build96')
  assert.strictEqual(JSON.parse(read('package.json')).version, '1.17.11', 'package.json 版本未同步')
  const cl = read('src/views/Changelog.vue')
  assert(cl.includes("version: '1.17.11'"), '更新日志页无 1.17.11')
  assert(cl.indexOf("version: '1.17.11'") < cl.indexOf("version: '1.17.10'"), '1.17.11 应排在 1.17.10 前')
})

const index = read('index.html')
t('开屏预绘四档都设 data-theme 且旧偏好全迁移（不闪暖纸）', () => {
  for (const legacy of ['starlight', 'minimal', 'white']) assert(index.includes(legacy), `预绘未迁移 ${legacy}`)
  assert(index.includes('vp-theme'), '预绘未读旧 vp-theme')
  assert(/setAttribute\('data-theme',\s*kbTheme\)/.test(index), '预绘未无条件设 data-theme')
  for (const id of ['inkwhite', 'sky', 'paper']) assert(index.includes(`data-theme="${id}"`), `开屏无 ${id} 底色`)
})

t('applyTheme 同步 meta theme-color（玄黑顶栏不白边）', () => {
  const theme = read('src/design/theme.js')
  assert(theme.includes('theme-color'), 'applyTheme 未更新 theme-color')
})

t('玄黑有星、纯净壁纸档收星', () => {
  const bg = read('src/components/MinimalBackground.vue')
  assert(bg.includes('m-stars'), 'MinimalBackground 无星层')
  assert(/data-theme="black"\][^{]*\.m-stars|data-theme=.black.\][\s\S]{0,80}m-stars/.test(bg), '星层未限定玄黑显示')
  const css = read('src/design/theme.css')
  assert(/data-wallpaper="plain"\] \.m-stars/.test(css), '纯净档未收星层')
  assert(!/:global\([^)]*\)\s+\./.test(bg), ':global() 后挂后代选择器会被编译吞掉、规则落到 html 本身（玄黑整页消失）')
})

t('四档语义守卫：墨白按钮不铜黄、蓝天有天、玄黑卡面不浅灰', () => {
  const css = read('src/design/theme.css')
  const block = id => css.match(new RegExp(`html\\[data-theme="${id}"\\] \\{([\\s\\S]*?)\\n\\}`))[1]
  assert(block('inkwhite').includes('--tan-btn: #26292e'), '墨白实心按钮应墨色')
  assert(block('black').includes('--card-bg: #141416'), '玄黑卡面不能浅灰')
  assert(read('src/components/SkyBackground.vue').includes('cloud'), '蓝天背景无云')
  assert(read('src/App.vue').includes("themeState.id === 'sky'"), '蓝天背景未按主题挂载')
})

console.log(`\n${pass} passed`)
