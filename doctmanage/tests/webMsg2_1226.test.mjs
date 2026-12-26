// 2026-12-26 网页消息/通知二轮深走回归：失败不装空、发送失败可重发、
// 群未读显出来、草稿按会话隔离、输入法回车不误发、通知刷新失败留旧。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const M = () => read('src/views/Messages.vue')
const N = () => read('src/views/Notifications.vue')

test('消息列表：加载中/失败明说可重试，不装还没有会话', () => {
  const m = M()
  assert.ok(m.includes('listLoading'), '缺列表加载态')
  assert.ok(m.includes('listError'), '缺列表失败态')
  assert.ok(m.includes('会话没加载出来'), '失败应明说不是没有会话')
  assert.ok(!/catch \(e\) \{ \/\* 忽略 \*\/ \}/.test(m), '不许再静默吞加载失败')
})

test('群聊：后端 unread_count 显未读徽标，不再逐群拉全量消息刷列表', () => {
  const m = M()
  assert.ok(m.includes('g.unread_count'), '群行应显未读数')
  assert.ok(!m.includes('loadGroupLastTimes'), '群列表接口已带 last_at/last_content，不许逐群拉全量历史')
})

test('发送失败：气泡留下来明说可重发，不删字不装没发过', () => {
  const m = M()
  assert.ok(m.includes('_failed'), '失败消息应留气泡标记')
  assert.ok(m.includes('没发出去') && m.includes('点此重发'), '失败应明说并给重发')
  assert.ok(m.includes('retrySend'), '缺重发逻辑')
  assert.ok(!m.includes("filter(m => !m._tmp)"), '不许失败就把乐观消息删掉')
})

test('输入框：中文输入法选词回车不误发、长文自适应高度', () => {
  const m = M()
  assert.ok(m.includes('isComposing'), 'Enter 应避开输入法组合中')
  assert.ok(m.includes('autoGrow'), '输入框应随内容长高')
})

test('草稿按会话隔离：切会话不把话带到别人那儿', () => {
  const m = M()
  assert.ok(m.includes('drafts'), '缺按会话存草稿')
  assert.ok(m.includes('stashDraft') && m.includes('restoreDraft'), '切换应存/恢复各自草稿')
})

test('聊天加载失败不装还没有消息；切会话旧响应不覆盖新会话', () => {
  const m = M()
  assert.ok(m.includes('chatError'), '缺聊天失败态')
  assert.ok(m.includes('loadSeq'), '缺竞态序号守卫')
})

test('日期分隔按本地日算，不用 UTC 的 toISOString', () => {
  const m = M()
  assert.ok(!/fmtDay[\s\S]{0,400}toISOString/.test(m), 'fmtDay 不许用 UTC 日期判今天/昨天')
})

test('通知中心：回前台/刷新失败留旧列表，切分类旧响应不串', () => {
  const n = N()
  assert.ok(n.includes('refreshError'), '刷新失败应留旧并明说')
  assert.ok(n.includes('loadSeq'), '缺分类切换竞态守卫')
  assert.ok(n.includes('serverOffset'), '翻页偏移应独立记，删了已看的不能跳过下一页')
})

test('通知文案：follow 不再是有人有新动态，私信无对方不跳 undefined', async () => {
  const { notiText, notiIcon } = await import('../src/utils/notiText.js')
  assert.equal(notiText({ type: 'follow', nickname: '小明' }), '小明 关注了你')
  assert.notEqual(notiIcon('follow'), 'bell')
  const n = N()
  assert.ok(!n.includes("'/zhiyu/messages?with=' + (n.actor_public_id || n.actor_id)"),
    'actor 缺失时不许拼出 with=undefined')
})

test('输入行右侧给右下 AI 球留位，发送按钮不被盖住', () => {
  assert.ok(M().includes('padding: 10px 88px'), 'chat-input-row 应右侧留位避开 AI 球')
})

test('手机聊天页高度扣底栏，输入框不被挤出屏', () => {
  assert.ok(M().includes('calc(100dvh - 56px - var(--sab))'), 'chatting 高度应扣 56px 底栏与安全区')
})
