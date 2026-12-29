import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// theme.js 顶层读 localStorage，node 里先垫一个再动态导入
globalThis.localStorage = { _m: {}, getItem(k) { return this._m[k] ?? null }, setItem(k, v) { this._m[k] = String(v) }, removeItem(k) { delete this._m[k] } }
const theme = await import('../src/design/theme.js')
const settings = readFileSync(new URL('../src/views/Settings.vue', import.meta.url), 'utf8')
const dropdown = readFileSync(new URL('../src/components/ThemeDropdown.vue', import.meta.url), 'utf8')
const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8')
const auth = readFileSync(new URL('../src/stores/auth.js', import.meta.url), 'utf8')
const webSettings = readFileSync(new URL('../src/utils/webSettings.js', import.meta.url), 'utf8')

test('四主题顺序墨白默认/玄黑/蓝天/暖纸，商城三款带 sku', () => {
  assert.deepEqual(theme.THEMES.map(t => t.label), ['墨白', '玄黑', '蓝天', '暖纸'])
  assert.equal(theme.getTheme(), 'inkwhite')
  assert.deepEqual(theme.MALL_THEMES.map(t => t.sku), ['theme:forest', 'theme:sunset', 'theme:deepsea'])
})

test('付费主题没买不白嫖：预置/残留的商城主题按拥有情况回落墨白', () => {
  assert.equal(typeof theme.resolveOwnedTheme, 'function')
  assert.equal(theme.resolveOwnedTheme('forest', []), 'inkwhite')
  assert.equal(theme.resolveOwnedTheme('forest', ['theme:sunset']), 'inkwhite')
  assert.equal(theme.resolveOwnedTheme('forest', ['theme:forest']), 'forest')
  assert.equal(theme.resolveOwnedTheme('black', []), 'black')
  assert.equal(theme.resolveOwnedTheme('inkwhite', []), 'inkwhite')
})

test('全站守卫：启动时商城主题要核拥有，退出登录不把付费主题留给下一个人', () => {
  assert.match(main, /enforceOwnedTheme|resolveOwnedTheme/)
  assert.match(main, /my-items/)
  assert.match(settings, /enforceOwnedTheme/)
  assert.match(auth, /enforceOwnedTheme|applyTheme\('inkwhite'\)/)
})

test('顶栏主题名认商城主题，不把墨绿显示成墨白', () => {
  assert.match(dropdown, /ALL_THEMES\.find/)
})

test('玄黑/蓝天选中钮字色走对比变量，不白字压金底蓝底', () => {
  assert.match(settings, /\.seg-btn\.on \{[^}]*color: var\(--btn-text-contrast/)
  assert.match(settings, /\.dot-sky \{[^}]*color:/)
})

test('壁纸是真入口：跟随主题/纯净两档、保存并全站生效，搜索能搜到', () => {
  assert.equal(typeof theme.applyWallpaper, 'function')
  assert.equal(theme.normalizeWallpaper('plain'), 'plain')
  assert.equal(theme.normalizeWallpaper('乱填'), 'theme')
  assert.match(settings, /壁纸/)
  assert.match(settings, /applyWallpaper/)
  assert.match(webSettings, /壁纸/)
})
