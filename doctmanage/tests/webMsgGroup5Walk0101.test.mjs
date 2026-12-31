// 网页消息/群聊五走（2027-01-01）：
// ① 发送幂等：弱网响应丢了点重发会发两条一模一样的。前端每条
//    消息生成 client_msg_id、重发复用同一个，后端认重不落第二行。
// ② 转发：网页此前没有任何转发入口（单条/多选都没有），消息
//    长按/右键也没菜单。补消息菜单（复制/转发/多选/撤回）、
//    多选模式与转发选会话整页；别人的语音不能转发（后端只认
//    自己上传的），撤回/失败/发送中的不能选。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')
const en = readFileSync(new URL('../src/i18n/en-messages.js', import.meta.url), 'utf8')
const fwd = await import('../src/utils/webForward.js')

test('client_msg_id：每条新消息生成、重发复用', () => {
  assert.match(msg, /newClientMsgId/)
  // 文字私聊/群聊、图片、文件、语音发送都带
  assert.ok((msg.match(/client_msg_id/g) || []).length >= 6,
    '发送路径应普遍带 client_msg_id')
  const retry = msg.slice(msg.indexOf('async retrySend'), msg.indexOf('// ── 建群'))
  assert.match(retry, /client_msg_id: r\.clientMsgId/)
  const id1 = fwd.newClientMsgId()
  const id2 = fwd.newClientMsgId()
  assert.notEqual(id1, id2)
  assert.match(id1, /^[A-Za-z0-9_-]{8,64}$/)
})

test('消息菜单：长按/右键/更多按钮，含复制转发多选', () => {
  assert.match(msg, /openMsgMenu/)
  assert.match(msg, /@contextmenu\.prevent="openMsgMenu/)
  assert.match(msg, /msg-menu/)
  assert.match(msg, /copyMsgText/)
  assert.match(msg, /startSelect\(/)
  assert.match(msg, /openForward\(/)
})

test('多选转发：可选判定与载荷', () => {
  const me = 7
  assert.equal(fwd.isForwardable({ id: 1, kind: 'text', content: 'hi' }, me), true)
  assert.equal(fwd.isForwardable({ id: 2, kind: 'recalled', content: 'x' }, me), false)
  assert.equal(fwd.isForwardable({ id: 3, kind: 'text', content: 'x', _failed: true }, me), false)
  assert.equal(fwd.isForwardable({ id: 4, kind: 'text', content: 'x', _tmp: true }, me), false)
  // 别人的语音不能转发，自己的可以
  const voice = { id: 5, kind: 'voice', content: '[语音] 3秒', sender_id: 8,
    attachment: { url: '/uploads/chat/0123456789abcdef.webm', name: '语音.webm', size: 10, duration: 3 } }
  assert.equal(fwd.isForwardable(voice, me), false)
  assert.equal(fwd.isForwardable({ ...voice, sender_id: me }, me), true)
  assert.deepEqual(fwd.forwardPayload({ kind: 'text', content: '你好' }), { content: '你好' })
  const fp = fwd.forwardPayload({ kind: 'file', content: 'a.pdf',
    attachment: { url: '/uploads/chat/0123456789abcdef.pdf?sig=x', name: 'a.pdf', size: 99, mime: 'application/pdf', extra: 1 } })
  assert.equal(fp.kind, 'file')
  assert.equal(fp.attachment.name, 'a.pdf')
  assert.equal(fp.attachment.extra, undefined)
  assert.deepEqual(fwd.toggleSelected([1, 2], 2), [1])
  assert.deepEqual(fwd.toggleSelected([1], 3), [1, 3])
})

test('转发选会话整页 + 英文不漏', () => {
  assert.match(msg, /forwardOpen/)
  assert.match(msg, /doForward\(/)
  for (const k of ['转发', '多选消息', '复制', '已选 {n} 条', '转发到', '取消多选']) {
    assert.ok(en.includes(`"${k}"`), 'en-messages 缺 ' + k)
  }
})
