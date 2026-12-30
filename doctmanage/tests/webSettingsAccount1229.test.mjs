// 2026-12-29 会话 peer 备注 + 网页设置/账号复走守卫
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('消息列表与聊天顶栏备注作主名、昵称作副名，搜索也能搜备注', () => {
  const s = read('src/views/Messages.vue')
  assert.ok(s.includes('c.peer.remark || c.peer.nickname'), '会话列表主名须备注优先')
  assert.ok(s.includes('peer.remark || peer.nickname'), '聊天顶栏主名须备注优先')
  assert.ok(s.includes('peer.remark') && s.includes('ch-id'), '顶栏副名须带昵称')
  const i = s.indexOf('filteredConvs')
  assert.ok(s.slice(i, i + 1200).includes('remark'), '会话搜索须能搜备注')
})

test('隐私页私信权限下拉在 390 不被标签挤没', () => {
  const s = read('src/views/Settings.vue')
  assert.ok(/\.dm-row \.dm-label\s*\{[^}]*width:\s*auto/.test(s), 'dm-label 须覆盖 560 断点 label 100% 宽')
  assert.ok(/\.dm-select\s*\{[^}]*min-width/.test(s), 'dm-select 须有最小宽不被挤成箭头')
})

test('阅读背景 paper 标签与阅读页一致叫跟随主题，不叫暖纸', () => {
  const s = read('src/views/Settings.vue')
  assert.ok(s.includes("v: 'paper', label: '跟随主题'"), 'paper 须标跟随主题')
  const r = read('src/views/NoteReader.vue')
  assert.ok(r.includes("setReaderBg('paper')\">{{ $t('跟随主题') }}"), '阅读页口径对照')
})

test('has_password 未知时不假装有密码：密码/注销页等加载完才给表单', () => {
  const s = read('src/views/Settings.vue')
  assert.ok(s.includes('hasPassword: null'), '初始须未知而非默认有密码')
  assert.ok(s.includes('hasPassword === null'), '未知时须明说正在确认/加载失败可重试')
})

test('账号加载失败重试期间开关不解锁、商城主题加载失败可重试、退出防连点', () => {
  const s = read('src/views/Settings.vue')
  const i = s.indexOf('loadAccount()')
  const body = s.slice(i, i + 1600)
  assert.ok(!body.startsWith('loadAccount() {\n      this.accountLoadError = false'),
    '重试一开始不许先清错误解锁开关（旧值可能已过期）')
  assert.ok(s.includes('loadOwnedThemes'), '商城主题已拥有列表须可重试加载')
  assert.ok(s.includes('mallThemesError'), '商城主题加载失败须明说，不把已买的装成没解锁')
  assert.ok(s.includes('loggingOut'), '退出登录须防连点')
})

test('主题四档顺序墨白/玄黑/蓝天/暖纸且设置页即时切换', () => {
  const t = read('src/design/theme.js')
  const i = t.indexOf('export const THEMES')
  const seg = t.slice(i, i + 500)
  const order = ['墨白', '玄黑', '蓝天', '暖纸'].map(x => seg.indexOf(x))
  assert.ok(order.every((v, k) => v >= 0 && (k === 0 || v > order[k - 1])), '四档顺序须对')
  const s = read('src/views/Settings.vue')
  assert.ok(s.includes('applyTheme(id)'), '点主题须即时 applyTheme')
})
