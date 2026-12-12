import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mcpStatusLabel, permLabel, achCategoryLabel, rewardStateLabel, fmtMinutes, bestHourLabel, taskStatusLabel } from '../src/utils/webSync3.js'

test('MCP状态与权限中文', () => {
  assert.equal(mcpStatusLabel('active'), '使用中')
  assert.equal(mcpStatusLabel('revoked'), '已撤销')
  assert.equal(mcpStatusLabel('expired'), '已过期')
  assert.equal(permLabel('read'), '只读')
  assert.equal(permLabel('draft'), '可建草稿')
  assert.equal(permLabel('publish'), '可发布')
})
test('成就分类与奖励状态中文不露英文键', () => {
  assert.equal(achCategoryLabel('reading'), '阅读')
  assert.equal(achCategoryLabel('social'), '社交')
  assert.equal(achCategoryLabel('series'), '合集')
  assert.equal(rewardStateLabel('claimable'), '可领取')
  assert.equal(rewardStateLabel('claimed'), '已领取')
  assert.equal(rewardStateLabel('none'), '未达成')
})
test('专注时长与最佳时段', () => {
  assert.equal(fmtMinutes(0), '0 分钟')
  assert.equal(fmtMinutes(45), '45 分钟')
  assert.equal(fmtMinutes(125), '2 小时 5 分')
  assert.equal(fmtMinutes(120), '2 小时')
  assert.equal(bestHourLabel(null), '还没有专注记录')
  assert.equal(bestHourLabel({ start_hour: 20, end_hour: 22 }), '20:00–22:00')
})
test('任务状态中文', () => {
  assert.equal(taskStatusLabel('pending'), '排队中')
  assert.equal(taskStatusLabel('running'), '进行中')
  assert.equal(taskStatusLabel('done'), '已完成')
  assert.equal(taskStatusLabel('failed'), '失败了')
})
