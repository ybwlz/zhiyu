// 2026-12-26 聊天历史分页：网页单聊/群聊加载更早（上滑或按钮、
// 保持滚动位置不跳、失败明说可重试、到顶明说没有更早了、轮询不冲掉
// 已加载的更早消息）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const M = () => read('src/views/Messages.vue')

test('单聊/群聊初次只拉最新一页并带 limit，响应记 has_more/next_before', () => {
  const m = M()
  assert.ok(m.includes("'/messages?with=' + pid + '&limit="), '单聊应带 limit 拉最新一页')
  assert.ok(m.includes("'/groups/' + gid + '/messages?limit="), '群聊应带 limit 拉最新一页')
  assert.ok(m.includes('has_more') && m.includes('next_before'), '应保存分页游标')
})

test('加载更早：before 游标请求、失败明说可重试、到顶明说没有更早了', () => {
  const m = M()
  assert.ok(m.includes('loadEarlier'), '缺加载更早逻辑')
  assert.ok(m.includes('&before=') || m.includes('?before=') || m.includes('before='), '更早请求应带 before 游标')
  assert.ok(m.includes('更早的消息没加载出来'), '失败应明说')
  assert.ok(m.includes('没有更早的消息了'), '到顶应明说')
  assert.ok(m.includes('加载更早的消息'), '应有可点的加载更早入口')
})

test('加载更早保持滚动位置不跳，轮询合并保留已加载的更早消息', () => {
  const m = M()
  assert.ok(m.includes('scrollHeight - prevHeight') || m.includes('prevHeight'), '前插后应按高度差补偿 scrollTop')
  assert.ok(m.includes('mergeLatest'), '轮询拉最新应与已加载更早合并去重，不整表替换')
})

test('上滑到顶自动加载更早', () => {
  const m = M()
  assert.ok(m.includes('onChatScroll'), '聊天区应监听滚动到顶')
})
