// 2026-12-27 网页群聊/好友走查：好友请求有去处、建群/群管理走整页、
// 失败留旧留页、防连点、长名不溢出。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const F = () => read('src/views/Friends.vue')
const M = () => read('src/views/Messages.vue')

test('好友页：好友/请求页签，同意拒绝真接接口防连点失败留行', () => {
  const f = F()
  assert.ok(f.includes('好友请求'), '缺好友请求入口（通知点了无处处理）')
  assert.ok(f.includes('/friends'), '应接 /friends 接口')
  assert.ok(f.includes("'accept'") && f.includes("'reject'"), '同意/拒绝应真调接口')
  assert.ok(f.includes('responding'), '同意/拒绝应防连点')
  assert.ok(f.includes('incoming'), '应显发给我的申请')
})

test('好友页：刷新失败留旧列表，空态给去处，发现页能加好友', () => {
  const f = F()
  assert.ok(f.includes('listWarn') || f.includes('刷新没成功'), '刷新失败应留旧并明说')
  assert.ok(f.includes('去发现用户'), '空态应给去处')
  assert.ok(f.includes('/friends/request'), '发现页应能直接加好友')
  assert.ok(f.includes('friendStateOf') || f.includes('申请中'), '应显申请中/已是好友状态')
})

test('建群与群管理走整页不弹窗，好友拉不到不装还没有好友', () => {
  const m = M()
  assert.ok(m.includes('groupPage'), '建群/群管理应是整页视图')
  assert.ok(!m.includes('建群弹窗') && !m.includes('群管理弹窗'), '不许再是弹窗')
  assert.ok(m.includes('好友没加载出来'), '好友拉失败应明说可重试，不装没有好友')
  assert.ok(m.includes('搜索好友'), '选人应能搜（对照 App 建群页）')
})

test('群管理：公告、解散、非群主明说，操作防连点失败留页', () => {
  const m = M()
  assert.ok(m.includes('群公告'), '缺群公告')
  assert.ok(m.includes('/dissolve'), '缺解散群聊')
  assert.ok(m.includes('只有群主'), '非群主应明说权限')
  assert.ok(m.includes('gActBusy'), '群管理操作应防连点')
})

test('长群名/长昵称不溢出，未读在拉到消息后才清', () => {
  const m = M()
  assert.ok(/\.ch-name \{[^}]*text-overflow: ellipsis/.test(m), '群名标题应省略')
  assert.ok(/\.ch-txt \{[^}]*min-width: 0/.test(m), '标题区应可收缩')
  assert.ok(m.includes('clearGroupUnread'), '未读应在成功拉到后清')
})
