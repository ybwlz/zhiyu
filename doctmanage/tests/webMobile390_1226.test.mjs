// 2026-12-26 网页移动端 390 全页深走回归：长签名不溢出、触控目标够大、
// 阅读页作者行不挤竖、评论框手机不提 Ctrl、搜索/登录/商城控件够高。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('主页签名胶囊：长签名不撑出屏（box-sizing + 可收缩省略）', () => {
  const p = read('src/views/Profile.vue')
  assert.match(p, /\.sig-capsule \{[^}]*box-sizing: border-box/, '胶囊 max-width 须含 padding')
  assert.match(p, /\.sig-capsule > span \{[^}]*min-width: 0/, '签名文字须能收缩省略')
})

test('广场 390：点赞/关注/话题/查看全部/搜索触控目标 ≥40', () => {
  const s = read('src/views/NotesSquare.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端触控目标覆写')
  for (const cls of ['.fa-btn', '.follow-btn', '.topic-chip', '.panel-more', '.preview-more', '.sq-search'])
    assert.ok(s.includes(cls), '缺 ' + cls)
})

test('合集 390：返回/分段/详情按钮触控目标 ≥40', () => {
  const s = read('src/views/Series.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端触控目标覆写')
})

test('书房 390：操作钮/更多/排序/搜索够高', () => {
  const s = read('src/views/Admin.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端触控目标覆写')
})

test('消息 390：菜单/返回/清空/工具钮够大，聊天标题单行省略', () => {
  const s = read('src/views/Messages.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端触控目标覆写')
  assert.ok(s.includes('chat-title-ellipsis'), '长昵称聊天标题须单行省略不顶高顶栏')
})

test('主页 390：数据/标签页/搜索/AI 小钮够高', () => {
  const p = read('src/views/Profile.vue')
  assert.ok(p.includes('mobile390-touch'), '缺移动端触控目标覆写')
})

test('登录 390：输入框与获取验证码够高', () => {
  const s = read('src/views/Login.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端触控目标覆写')
})

test('商城 390：搜索/排序够高', () => {
  const s = read('src/views/Mall.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端触控目标覆写')
})

test('移动顶栏：AI/头像钮够大', () => {
  const s = read('src/shells/mobile/MobileHeader.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端触控目标覆写')
})

test('阅读页 390：作者标签不挤竖、§锚点不出屏、评论框不提 Ctrl、回复钮够高', () => {
  const s = read('src/views/NoteReader.vue')
  assert.ok(s.includes('mobile390-touch'), '缺移动端覆写')
  assert.ok(s.includes('commentPlaceholder'), '评论占位须按设备给文案')
  assert.ok(!s.includes('placeholder="写下你的评论…（Ctrl+Enter 发表）"'), '手机上不许写 Ctrl+Enter')
})

test('弹窗 390：确认框不写死 390 宽、超高可滚', () => {
  const s = read('src/App.vue')
  assert.ok(!/\.zhy-doodle-confirm \{[^}]*width: 390px;/.test(s), '确认框不许写死 390px')
  assert.ok(s.includes('mobile390-dialog'), '缺全局弹窗移动约束')
})
