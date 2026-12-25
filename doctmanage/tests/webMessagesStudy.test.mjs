// 2026-12-26 网页版消息/书房走查第二刀回归测试
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('消息：不放关注好友入口，建群与消息/隐私设置收进统一菜单', () => {
  const m = read('src/views/Messages.vue')
  assert.ok(!m.includes('关注 · 粉丝'), '消息页不应有「关注·粉丝」入口（定案）')
  assert.ok(m.includes('msg-menu'), '缺消息统一菜单')
  assert.ok(m.includes('新建群聊'), '菜单里应有新建群聊')
  assert.ok(m.includes('/zhiyu/settings/privacy'), '菜单里应直达消息与隐私设置')
})

test('消息：会话列表自动刷新、回前台刷新，翻看旧消息不被拽到底', () => {
  const m = read('src/views/Messages.vue')
  // 轮询不只刷当前会话，列表（未读/新会话）也要刷
  assert.ok(/setInterval[\s\S]{0,600}refreshLists/.test(m), '轮询应刷新会话列表')
  assert.ok(/refreshLists\(\)[\s\S]{0,200}loadConvs/.test(m), 'refreshLists 应拉会话列表')
  assert.ok(m.includes('visibilitychange'), '回前台应刷新')
  assert.ok(m.includes('nearBottom'), '只有贴着底部时才自动滚到底')
})

test('消息：建群没好友不是死胡同，给添加好友去处', () => {
  const m = read('src/views/Messages.vue')
  assert.ok(m.includes('/zhiyu/friends'), '建群空好友应给去添加好友的按钮')
})

test('书房：导入/上传/导出入口找得到、说人话', () => {
  const a = read('src/views/Admin.vue')
  assert.ok(a.includes('导入成笔记'), '导入入口应说清是把文件变成笔记')
  assert.ok(a.includes('上传原文件'), '上传入口应与导入区分')
  assert.ok(a.includes('/zhiyu/tasks'), '书房应有导出入口（去任务中心导出）')
  assert.ok(!a.includes('mini-act'), '导入/上传不许是标题下小字按钮')
})

test('书房：空态有去处按钮、回前台刷新', () => {
  const a = read('src/views/Admin.vue')
  assert.ok(a.includes('empty-act'), '空态应有动作按钮')
  assert.ok(a.includes('visibilitychange'), '回前台应刷新书房列表')
})
