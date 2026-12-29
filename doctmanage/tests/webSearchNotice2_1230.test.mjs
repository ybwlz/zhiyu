// 2026-12-30 网页搜索/通知二走：
// ① 搜索历史分账号（此前全局 kb-search-hist，换账号/游客能看到上一人搜过什么）
//    且坏数据（非数组）不许把浮层弄崩。
// ② 键盘上下选要滚到选中项并给读屏定位（长历史选中项在屏外等于没选）。
// ③ 长词截断处能看全词（title），空态长词不断行溢出。
// ④ 导入完成/失败通知有真文案、进「更新动态」类、点开有去处
//    （此前「有人 有新动态」、任何分类 tab 都筛不到、徽标求和对不上）。
// ⑤ 通知空态按类给去处（系统/更新不再一律扔广场）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const sq = () => read('src/views/NotesSquare.vue')
const nt = () => read('src/views/Notifications.vue')
const noti = () => read('src/utils/notiText.js')

test('搜索历史按账号分开存，游客单独一份', () => {
  const s = sq()
  assert.ok(s.includes('searchHistKey'), '有按账号算历史 key 的方法')
  assert.ok(/kb-search-hist:/.test(s), 'key 带账号后缀')
  assert.ok(!/localStorage\.(getItem|setItem|removeItem)\('kb-search-hist'\)/.test(s),
    '不许再读写全局历史 key')
})

test('搜索历史坏数据不崩：只认字符串数组', () => {
  const s = sq()
  assert.ok(/Array\.isArray/.test(s.slice(s.indexOf('loadHistory() {'), s.indexOf('pushHistory(q)'))),
    'loadHistory 要校验数组')
})

test('键盘选滚到选中项，输入框报选中项', () => {
  const s = sq()
  assert.ok(s.includes('scrollIntoView'), 'moveSearchPick 后滚到选中 chip')
  assert.ok(s.includes('aria-activedescendant'), '输入框 aria-activedescendant 指向选中项')
})

test('长词截断能看全词，空态长词断行', () => {
  const s = sq()
  assert.ok(/class="ss-tag"[^>]*:title=/.test(s), '历史 chip 带 title 全词')
  assert.ok(/search-tag-chip"[^>]*:title=/.test(s), '标签 chip 带 title 全词')
  assert.ok(/\.empty \{[^}]*overflow-wrap: anywhere/.test(s), '空态长词断行不溢出')
})

test('导入通知进更新动态类且有真文案与去处', () => {
  assert.ok(nt().includes('import_done') && nt().includes('import_failed'),
    '通知中心分类含导入两类')
  const t = noti()
  assert.ok(t.includes("case 'import_done'") && t.includes("case 'import_failed'"),
    'notiText 有导入文案，不再「有人 有新动态」')
  assert.ok(t.includes('/zhiyu/tasks'), '导入失败点开去任务中心看原因/重试')
})

test('通知空态按类给去处', () => {
  const s = nt()
  const cta = s.slice(s.indexOf('const emptyCta'), s.indexOf('const hasMore'))
  assert.ok(cta.includes('updates') && cta.includes('system'), '更新/系统空态有各自去处')
})
