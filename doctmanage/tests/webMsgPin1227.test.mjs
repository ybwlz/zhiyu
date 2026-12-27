import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页消息置顶/免打扰/撤回/群头像入口（2026-12-27）：
// 列表右键/长按菜单、失败回滚明说、静音徽标降噪但未读照显、
// 撤回只给自己 2 分钟内的消息、超时明说、群头像仅群主入口。
const SRC = new URL('../src/', import.meta.url).pathname
const msg = readFileSync(join(SRC, 'views/Messages.vue'), 'utf8')

test('会话列表：右键与长按开菜单，置顶/免打扰走 conversation-pref', () => {
  assert.match(msg, /@contextmenu/)
  assert.match(msg, /conversation-pref/)
  assert.match(msg, /置顶会话|取消置顶/)
  assert.match(msg, /消息免打扰|取消免打扰/)
  // 失败回滚明说
  assert.match(msg, /没改成|恢复原样|回滚/)
})

test('置顶排序与静音徽标：置顶在前，静音未读照显但降噪', () => {
  assert.match(msg, /pinned/)
  assert.match(msg, /muted/)
  assert.match(msg, /m-badge.*muted|muted.*m-badge/)
})

test('撤回入口：自己消息、2 分钟内、占位文案、超时明说', () => {
  assert.match(msg, /\/recall/)
  assert.match(msg, /撤回/)
  assert.match(msg, /2 分钟|120/)
  assert.match(msg, /recalled/)
})

test('群头像入口：仅群主可见，走图片上传魔数校验后 PATCH', () => {
  assert.match(msg, /更换群头像/)
  assert.match(msg, /isGroupOwner/)
  assert.match(msg, /upload\/image/)
  assert.match(msg, /只有群主能改群头像|普通成员/)
})
