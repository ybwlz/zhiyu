// 网页 mention 定位核真（2026-12-28）：通知中心+三小面板共用 notiTarget。
// 核真缺口：群 @ extra 带 message_id 但跳转丢弃、消息页不定位不高亮；
// 评论 @ 能 around 翻页定位但不高亮，看不出是哪条。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { notiTarget } from '../src/utils/notiText.js'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')
const reader = readFileSync(new URL('../src/views/NoteReader.vue', import.meta.url), 'utf8')

test('群 mention 跳转带 message_id 定位参数', () => {
  const n = { type: 'mention', extra: JSON.stringify({ kind: 'group', group_id: 7, message_id: 123 }) }
  assert.equal(notiTarget(n), '/zhiyu/messages?group=7&msg=123')
})

test('群 mention 无 message_id（旧通知）仍只进群不乱定位', () => {
  const n = { type: 'mention', extra: JSON.stringify({ kind: 'group', group_id: 7 }) }
  assert.equal(notiTarget(n), '/zhiyu/messages?group=7')
})

test('评论 mention 跳转带 comment 定位参数', () => {
  const n = { type: 'mention', doc_id: 5, public_id: 'abc', doc_title: '题', extra: JSON.stringify({ kind: 'comment', comment_id: 42 }) }
  assert.equal(notiTarget(n), '/zhiyu/notes/abc?focus=comment&comment=42')
})

test('消息页：按 msg 参数往前翻找+高亮+找不到明说', () => {
  assert.match(msg, /locateGroupMsg/)
  assert.match(msg, /data-gmsg-id/)
  assert.match(msg, /gmsg-highlight|highlightGMsg/)
  assert.match(msg, /没找到 @你的那条消息/)
})

test('阅读页：定位到的评论高亮', () => {
  assert.match(reader, /cmt-highlight|highlightComment/)
})

test('评论 @ 候选接口失败明说可重试（核真已有）', () => {
  assert.match(reader, /候选没加载出来/)
  assert.match(reader, /cmtMentionError[\s\S]{0,200}重试|重试[\s\S]{0,80}loadCmtMentionPeople/)
})
