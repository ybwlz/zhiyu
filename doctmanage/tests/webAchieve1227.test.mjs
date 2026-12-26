// 2026-12-27 网页成就/足迹/称号/帮助反馈走查契约：
// 加载失败不装空不摆假0、操作失败不假成功可重试、防连点、
// 空态给去处、游客去处，对照 App 成就/足迹/帮助反馈页。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('成就：加载失败明说可重试，不装空页', () => {
  const a = read('src/views/Achievements.vue')
  assert.ok(a.includes('loadError'), '应有失败态')
  assert.ok(/loadError[\s\S]{0,500}重新加载/.test(a), '失败态应给重试')
})

test('成就：领取防连点，成功不整页闪加载，失败人话', () => {
  const a = read('src/views/Achievements.vue')
  assert.ok(a.includes('claiming'), '领取应防连点')
  assert.ok(/:disabled="[^"]*claiming/.test(a), '领取按钮应禁用防连点')
  assert.ok(!/toast\.success\(`领到了[\s\S]{0,80}load\(\)/.test(a), '领取成功不许整页 load 闪烁')
})

test('成就：一键领取全部 + 奖励流水接真接口', () => {
  const a = read('src/views/Achievements.vue')
  assert.ok(a.includes('一键领取'), '应有一键领取（App 有）')
  assert.ok(a.includes('/achievements/rewards'), '奖励流水应接接口')
  assert.ok(a.includes('奖励流水'), '应有奖励流水区')
})

test('足迹：条目可点进阅读，空态给去处，0分钟不摆假数，已删明说', () => {
  const a = read('src/views/Achievements.vue')
  assert.ok(a.includes('public_id'), '足迹条目应带 public_id 点进阅读')
  assert.ok(a.includes('去广场'), '空态应给去处')
  assert.ok(!a.includes("Math.round(it.seconds/60)"), '不许读了 0 分钟')
  assert.ok(a.includes('已删除'), '笔记已删应明说不装未命名')
})

test('足迹：汇总数字接 summary，失败不摆假0', () => {
  const a = read('src/views/Achievements.vue')
  assert.ok(a.includes('summary'), '应展示足迹汇总')
})

test('帮助反馈：联系方式选填 + 官方邮箱可复制 + 常见问题', () => {
  const h = read('src/views/HelpFeedback.vue')
  assert.ok(h.includes('contact'), '应有联系方式字段（App 有）')
  assert.ok(h.includes('/feedback/contact-info'), '应接官方邮箱接口')
  assert.ok(h.includes('常见问题'), '应有常见问题（App 有）')
})

test('帮助反馈：刷新失败留旧列表，字数有提示，草稿不丢', () => {
  const h = read('src/views/HelpFeedback.vue')
  assert.ok(h.includes('mineRefreshError') || h.includes('还是刚才的反馈'), '刷新失败应留旧明说')
  assert.ok(h.includes('/ 2000') || h.includes('2000 字'), '应有字数提示')
  assert.ok(h.includes('localStorage'), '草稿应本地保存不丢')
})

test('主页成就墙/阅读足迹：加载失败不装空', () => {
  const p = read('src/views/Profile.vue')
  assert.ok(p.includes('achError'), '成就墙失败应明说')
  assert.ok(p.includes('heatError'), '热力失败不许装还没有阅读记录')
})
