// 网页单聊搜聊天记录接入（2026-12-29）：此前只有群聊能搜，单聊
// 找旧消息只能往上翻。后端新增 /messages/search + /messages/around，
// 网页接整页搜索（与群搜索同口径）：入口、关键词高亮、语音/文件/
// 图片摘要不空白、找不到明说、失败可重试、总数超限明说、点结果
// around 定位高亮、切会话清态防竞态串话。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')

test('单聊有搜聊天记录入口，走后端搜索接口', () => {
  assert.match(msg, /:aria-label="\$t\('搜索聊天记录'\)"/)
  assert.match(msg, /openDmSearch/)
  assert.match(msg, /\/messages\/search\?with=/)
  assert.match(msg, /encodeURIComponent\(q\)/)
})

test('搜索整页：找不到明说、失败可重试、总数超限明说', () => {
  assert.match(msg, /dmSearchOpen/)
  assert.match(msg, /dmSearchError/)
  assert.match(msg, /dmSearchTotal > dmSearchResults\.length/)
})

test('点结果 around 定位高亮', () => {
  assert.match(msg, /locateDmMsg\(m\.id/)
  assert.match(msg, /\/messages\/around\?with=/)
  assert.match(msg, /data-dmsg-id/)
  assert.match(msg, /highlightDmMsg/)
})

test('切会话清搜索态、竞态守卫', () => {
  assert.match(msg, /_dmSearchSeq/)
  assert.match(msg, /resetDmSearch\(\)/)
})

test('摘要复用群搜索工具（语音秒数/文件名/图片不空白）', () => {
  assert.match(msg, /groupMsgSummary\(m\)/)
  assert.match(msg, /highlightSegments\(groupMsgSummary\(m\), dmSearchDoneQ\)/)
})
