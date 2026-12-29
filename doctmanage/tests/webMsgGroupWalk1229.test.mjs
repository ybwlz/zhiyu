// 网页消息/群聊复走（2026-12-29）：
// ① 390 窄窗点「系统通知」没反应——msg-page 的 chatting 类只认
//    active/activeGroup，漏了 activeNotices，手机端列表不隐藏、
//    对话区不显示，点了像没点。
// ② 群管理/建群整页的成员列表被 220px 限高截断出半行——
//    .g-pick-page{max-height:none} 写在 .g-pick{max-height:220px}
//    之前，同权重后者赢，整页还要套内层滚动。
// ③ 文件只能单选（图片已多选）：多选文件逐个发，单个失败留
//    重发气泡不挡后面的，超限的点名跳过。
// ④ 消息列表没有「全部已读」：菜单里给入口，未读清零走后端
//    /messages/read-all，失败明说可重试不假清徽标。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')

test('窄窗系统通知能打开：chatting 类含 activeNotices', () => {
  assert.match(msg, /:class="\{ chatting:[^}]*activeNotices/)
})

test('整页成员列表不限高：g-pick-page 权重压过 g-pick', () => {
  assert.match(msg, /\.g-pick\.g-pick-page\s*\{\s*max-height:\s*none/)
})

test('文件可多选逐个发', () => {
  assert.match(msg, /ref="fileInput"[^>]*multiple/)
  assert.match(msg, /onFilePick[\s\S]{0,600}for \(const file of files\)/)
  assert.match(msg, /超过 20MB，已跳过/)
})

test('全部已读入口与失败明说', () => {
  assert.match(msg, /全部已读/)
  assert.match(msg, /\/messages\/read-all/)
  assert.match(msg, /全部已读没成功/)
  assert.match(msg, /totalUnread/)
})
