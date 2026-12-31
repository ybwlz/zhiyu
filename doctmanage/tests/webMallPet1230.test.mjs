import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { goodsCover, filterCompanions, earnRuleAction } from '../src/utils/webSync4.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')
const pet = readFileSync(new URL('../src/views/Pet.vue', import.meta.url), 'utf8')
const ball = readFileSync(new URL('../src/components/ToolBall.vue', import.meta.url), 'utf8')

const catalog = [
  { species: 'pixel_cat', default_name: '团团', kind: '像素猫', locked: true, unlock_coins: 600 },
  { species: 'ink_drop', default_name: '阿玄', kind: '小墨滴', locked: false, unlock_coins: 1100 },
  { species: 'night_lamp', default_name: '耀', kind: '小夜灯', locked: true, unlock_coins: 1500 },
]

test('徽章封面和头像框不是同一张图：逐类广告图式封面', () => {
  assert.equal(goodsCover({ type: 'badge', sku: 'badge:scholar' }).kind, 'badge')
  assert.equal(goodsCover({ type: 'avatar_frame', sku: 'avatar_frame:gold' }).kind, 'frame-gold')
  assert.match(mall, /cover-badge/)
})

test('宠物分类的搜索和排序真的管伙伴货架（搜团团只剩团团）', () => {
  assert.deepEqual(filterCompanions(catalog, '团团', 'default').map(c => c.species), ['pixel_cat'])
  assert.deepEqual(filterCompanions(catalog, '墨滴', 'default').map(c => c.species), ['ink_drop'])
  // 排序按卡片标价：已解锁免费在前，锁着的按解锁价
  assert.deepEqual(filterCompanions(catalog, '', 'price-asc').map(c => c.species), ['ink_drop', 'pixel_cat', 'night_lamp'])
  assert.deepEqual(filterCompanions(catalog, '', 'price-desc').map(c => c.species), ['night_lamp', 'pixel_cat', 'ink_drop'])
  assert.match(mall, /filterCompanions\(pet\.value\?\.catalog/)
})

test('赚币规则是真入口：签到能点、专注/发布能去、被收藏只说明', () => {
  assert.deepEqual(earnRuleAction({ name: '每日签到' }), { key: 'checkin' })
  assert.deepEqual(earnRuleAction({ name: '专注满 25 分钟' }), { key: 'route', path: '/zhiyu/focus' })
  assert.deepEqual(earnRuleAction({ name: '发布公开笔记' }), { key: 'route', path: '/zhiyu/edit' })
  assert.equal(earnRuleAction({ name: '笔记被收藏' }), null)
  assert.match(mall, /onEarn\(r\)/)
})

test('宠物页哄睡后全局宠物也睡（不只菜单哄睡才睡）', () => {
  assert.match(pet, /zhiyu:pet-sleep/)
  assert.match(ball, /zhiyu:pet-sleep/)
})
