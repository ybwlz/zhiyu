// 2026-12-29 网页搜索复走契约：
// ① 搜索浮层键盘上下选历史/热门、回车确认选中、Esc 取消（此前只有回车提交，
//    历史/热门只能鼠标点，键盘党选不了）。
// ② 清除搜索要作废在途合集搜索（此前只作废用户/标签，旧合集请求回来
//    还能把结果/报错塞回去）。
// ③ 用户/标签翻页 offset 按页推进，不按已显示条数（去重后条数不涨时
//    会反复拉同一页，查看更多永远点不完）。
// ④ 关键词上限与后端一致（100 字），不在输入框里先拦、提交后四区一起报错。
// ⑤ 长词不撑破版面：历史/标签 chip 截断、结果条关键词截断、笔记长标题断行。
// ⑥ 游客空结果不谎称搜过用户（用户区明说去登录，空态文案要一致）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const sq = () => read('src/views/NotesSquare.vue')

test('搜索浮层：上下键选历史/热门，回车确认，Esc 取消', () => {
  const s = sq()
  assert.ok(s.includes('@keydown.down.prevent') && s.includes('@keydown.up.prevent'),
    '输入框要接上下键')
  assert.ok(s.includes('moveSearchPick'), '上下键移动选中项')
  assert.ok(s.includes('searchPick'), '有选中态')
  assert.ok(/ss-tag[^"]*on|on: searchPick/.test(s), '选中项要有高亮样式')
  assert.ok(s.includes('@keydown.esc'), 'Esc 取消搜索浮层')
})

test('清除搜索作废在途合集搜索', () => {
  const s = sq()
  const clear = s.slice(s.indexOf('clearSearch()'), s.indexOf('openSearch()'))
  assert.ok(clear.includes('_seriesSearchSeq'), 'clearSearch 要 bump 合集搜索序号')
  assert.ok(clear.includes('searchSeriesLoading = false'), '清掉合集加载态')
})

test('用户/标签翻页 offset 按页推进不按显示条数', () => {
  const s = sq()
  assert.ok(s.includes('searchUsersNextOffset'), '用户区记下一页 offset')
  assert.ok(s.includes('searchTagsNextOffset'), '标签区记下一页 offset')
  assert.ok(!s.includes('offset: this.searchUsers.length'), '不许按已显示人数算 offset')
  assert.ok(!s.includes('offset: this.searchTags.length'), '不许按已显示标签数算 offset')
})

test('关键词输入上限 100 与后端一致', () => {
  const s = sq()
  assert.ok(/ss-input[^>]*maxlength="100"|maxlength="100"[^>]*ss-input/.test(s)
    || s.includes('maxlength="100"'), '搜索输入框 maxlength=100')
})

test('长词不撑破：chip/结果条截断，标题断行', () => {
  const s = sq()
  assert.ok(/\.ss-tag \{[^}]*max-width[^}]*text-overflow: ellipsis/.test(s), '历史 chip 截断')
  assert.ok(/\.search-tag-chip \{[^}]*max-width[^}]*text-overflow: ellipsis/.test(s), '标签 chip 截断')
  assert.ok(/\.search-bar > span \{[^}]*text-overflow: ellipsis/.test(s), '结果条关键词截断')
  assert.ok(/\.row-title \{[^}]*overflow-wrap: anywhere/.test(s), '长标题断行不溢出')
  assert.ok(/\.banner-name \{[^}]*overflow-wrap: anywhere/.test(s), '合集长名断行')
})

test('游客空结果不谎称搜过用户', () => {
  const s = sq()
  assert.ok(s.includes('搜人需要登录'), '游客空态明说搜人要登录')
})
