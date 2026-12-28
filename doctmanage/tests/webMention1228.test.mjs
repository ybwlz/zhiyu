// @提醒网页侧（2026-12-28）：通知文案说人话、分类含 mention、
// 点开跳到对应评论/群聊、评论框与群聊框明说 @ 格式。
import assert from 'node:assert'
import { readFileSync } from 'node:fs'
import { notiText, notiIcon } from '../src/utils/notiText.js'

const read = (p) => readFileSync(new URL('../' + p, import.meta.url), 'utf8')

// 评论里被 @：文案带笔记名，不回「有新动态」
assert.match(
  notiText({ type: 'mention', nickname: '小明', doc_title: '高数笔记',
             extra: JSON.stringify({ kind: 'comment', comment_id: 7 }) }),
  /小明.*@.*高数笔记/)
// 群聊里被 @
assert.match(
  notiText({ type: 'mention', nickname: '小明',
             extra: JSON.stringify({ kind: 'group', group_id: 3, message_id: 9 }) }),
  /小明.*群聊.*@/)
assert.ok(notiIcon('mention'))

const notif = read('src/views/Notifications.vue')
assert.ok(notif.includes("types: 'comment,reply,mention'"), '评论回复分类应含 mention')
assert.ok(notif.includes("?group=' + e.group_id") || notif.includes('?group=${e.group_id}'),
  '群聊 mention 应跳到对应群')
assert.ok(notif.includes('&comment='), '评论 mention 应带 comment_id 跳转')

const reader = read('src/views/NoteReader.vue')
assert.ok(reader.includes('@昵称'), '评论框应明说 @ 格式')
assert.ok(reader.includes('data-comment-id'), '评论行应带 data-comment-id 供定位')

const msg = read('src/views/Messages.vue')
assert.ok(msg.includes('query.group'), '消息页应认 ?group= 直达群聊')
assert.ok(msg.includes('@昵称'), '群聊框应明说 @ 格式')

const settings = read('src/views/Settings.vue')
assert.ok(settings.includes('@'), '通知偏好评论类说明应含 @提醒')

console.log('webMention1228 ok')
