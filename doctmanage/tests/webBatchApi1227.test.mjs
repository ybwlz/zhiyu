import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 后端批量接口组（2026-12-27）网页侧：消息页群头像接群列表随行
// member_preview（群头像图优先、无则前 4 位成员拼贴、无预览退回
// 群图标），不再逐群拉详情只为拼头像；旧后端没这字段也不崩。

const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')
const messages = read('views/Messages.vue')

test('群列表行用随行 member_preview 拼头像', () => {
  assert.match(messages, /groupPreview\(g\)/)
  assert.match(messages, /g\.member_preview/)
  assert.match(messages, /class="group-collage"/)
  // 群自身头像优先于成员拼贴
  assert.match(messages, /v-if="g\.avatar"[^>]*thumbUrl\(g\.avatar/)
  // 没头像没预览才退回群图标
  assert.match(messages, /<AppIcon v-else name="users" \/>/)
})

test('groupPreview 封顶 4 位且旧后端无字段不崩', () => {
  assert.match(messages, /member_preview\.slice\(0, 4\)/)
  assert.match(messages, /Array\.isArray\(g && g\.member_preview\)/)
})

test('群聊会话头同样用随行预览，不另拉', () => {
  assert.match(messages, /activeGroupRow/)
  assert.match(messages, /groupPreview\(activeGroupRow\)/)
})

test('拼贴圆裁切不裁未读徽标', () => {
  // .group-avatar 不能 overflow:hidden（徽标在容器外沿 -3px）
  const rule = messages.match(/\.group-avatar \{([^}]*)\}/)
  assert.ok(rule, '找不到 .group-avatar 规则')
  assert.doesNotMatch(rule[1], /overflow:\s*hidden/)
  assert.match(messages, /\.group-collage \{[^}]*border-radius:\s*50%/)
  assert.match(messages, /\.group-collage \{[^}]*overflow:\s*hidden/)
})
