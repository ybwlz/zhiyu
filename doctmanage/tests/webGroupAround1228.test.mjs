// 网页群 @ 定位改接 around（2026-12-28）：旧实现往前翻页上限
// 40 页=2000 条，超老的 @ 明说没找到。改走后端 around 窗口接口
// 一次定位；不存在/被移出/解散/失败分别明说；定位窗口与最新页
// 之间的缺口往下滚时用 around(before=0) 逐段补齐，不留断层。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')

test('定位走 around 接口，不再往前翻 40 页', () => {
  assert.match(msg, /\/messages\/around\?message_id=/)
  assert.doesNotMatch(msg, /pages < 40/)
  assert.doesNotMatch(msg, /上限 40 页/)
})

test('around 失败分情形明说：不存在/不在群/解散/网络', () => {
  assert.match(msg, /没找到 @你的那条消息/)
  assert.match(msg, /你已不在这个群里了/)
  assert.match(msg, /这个群已经解散了/)
  assert.match(msg, /定位' \+ what \+ '时没加载出来/)
  assert.match(msg, /@你的那条消息/)
  assert.match(msg, /刚才搜到的那条消息/)
})

test('定位窗口游标接上：更早往上翻、缺口往下补', () => {
  assert.match(msg, /has_more_before/)
  assert.match(msg, /has_more_after/)
  assert.match(msg, /loadLaterGroup/)
  assert.match(msg, /before=0&after=/)
})

test('已在最新页时直接高亮不发 around 请求', () => {
  assert.match(msg, /locateGroupMsg[\s\S]{0,400}gMsgs\.some\(m => m\.id === msgId\)/)
})
