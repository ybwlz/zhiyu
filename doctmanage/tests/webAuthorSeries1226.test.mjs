// 2026-12-26 网页他人主页合集 tab（接后端 /series?author_id=）
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('主页合集 tab：接按作者接口，计数用 total 不摆假 0', () => {
  const p = read('src/views/Profile.vue')
  assert.ok(p.includes("author_id: forUid"), '合集要按作者过滤拉取')
  assert.ok(p.includes("switchTab('series')"), '要有合集 tab 入口')
  assert.ok(p.includes('seriesTotal !== null'), '没拿到计数前不显示假 0')
  assert.ok(p.includes('d.total'), 'tab 计数用接口 total，不是已加载条数')
})

test('合集 tab：空态给去处、失败明说可重试不装空、刷新失败留旧内容', () => {
  const p = read('src/views/Profile.vue')
  assert.ok(p.includes('TA 还没有公开合集'), '他人空态要明说')
  assert.ok(p.includes('去广场看看合集'), '空态要给去处')
  assert.ok(p.includes('合集没加载出来') && p.includes('重新加载'), '加载失败要明说可重试')
  assert.ok(p.includes('已显示的还在'), '刷新/续加载失败已显示的要留着')
  assert.ok(p.includes('seriesRetryReset'), '重试要分清刷新第一页还是续加载')
})

test('合集卡点开进详情、查看更多分页、回前台刷新', () => {
  const p = read('src/views/Profile.vue')
  assert.ok(p.includes("'/zhiyu/series/' + s.id"), '合集卡点开进合集详情')
  assert.ok(p.includes('查看更多合集') && p.includes('mergeSeriesPage'), '超过一页要能查看更多且合并去重')
  assert.ok(p.includes('visibilitychange'), '回前台要自动刷新合集 tab')
  assert.ok(p.includes('resetSeries()'), '切换用户要重置合集状态，不串上一个人的')
})
