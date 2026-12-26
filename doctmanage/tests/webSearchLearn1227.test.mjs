// 2026-12-27 搜人分页 + Learn 主页核真修复契约。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const F = () => read('src/views/Friends.vue')
const L = () => read('src/views/Learn.vue')

test('搜人：带 offset/limit 分页、明说共几人、加载更多去重', () => {
  const f = F()
  assert.ok(f.includes('offset=') && f.includes('limit='), '搜人请求应带分页参数')
  assert.ok(f.includes('共 {{ searchTotal }} 人') || f.includes('共') && f.includes('searchTotal'), '应明说共几人')
  assert.ok(f.includes('加载更多'), '应有加载更多入口')
  assert.ok(f.includes('seen') || f.includes('Set('), '加载更多应去重')
})

test('搜人：失败不装空、加载更多失败留旧结果可重试', () => {
  const f = F()
  assert.ok(f.includes('searchError'), '首次搜索失败应有失败态而非空态')
  assert.ok(f.includes('没加载出来') || f.includes('加载失败'), '失败应明说')
  assert.ok(f.includes('moreError'), '加载更多失败应留旧结果并给重试')
})

test('搜人：关注防连点、点人进主页用 public_id', () => {
  const f = F()
  assert.ok(f.includes('toggling'), '关注按钮应防连点')
  assert.ok(f.includes('public_id'), '进主页应优先 public_id')
})

test('关注/粉丝加载失败不装空不摆假0', () => {
  const f = F()
  assert.ok(f.includes('listError'), '关注粉丝加载失败应明说可重试')
  assert.ok(f.includes('listsLoaded'), '没加载出来时不显示 (0)')
})

test('Learn：学习工具入口齐（复习/题库/错题本/专注）且落点对', () => {
  const l = L()
  for (const [name, path] of [['复习计划', '/zhiyu/review'], ['题库', '/zhiyu/questions'], ['错题本', 'tab=wrong'], ['专注', '/zhiyu/focus']]) {
    assert.ok(l.includes(name), `Learn 缺入口 ${name}`)
    assert.ok(l.includes(path), `Learn 入口 ${name} 落点应含 ${path}`)
  }
})

test('Learn：部分失败不整页装空、待复习未知不摆假0', () => {
  const l = L()
  assert.ok(l.includes('statsKnown'), '复习数据没拿到时不许显示今日待复习 0 篇')
  assert.ok(l.includes('没加载出来') || l.includes('加载失败'), '失败应明说')
})

test('Learn：空态给去处、未读过的笔记不冒充上次读到', () => {
  const l = L()
  assert.ok(l.includes("go('/zhiyu/docs')") || l.includes('去阅览室'), '无阅读记录应给可点去处')
  assert.ok(l.includes('isRealRead') || l.includes('最近的笔记'), '回退笔记不许标上次读到这里')
})

test('题库页认 tab=wrong 直达错题本', () => {
  const q = read('src/views/Questions.vue')
  assert.ok(q.includes('route.query.tab') || q.includes('query.tab'), 'Questions 应读 query.tab 初始化')
})
