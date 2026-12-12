import { test } from 'node:test'
import assert from 'node:assert/strict'
import { MALL_CATEGORIES, inMallCategory, goodsAction, dmLabel, filterSettingsEntries, PRIVACY_ROWS } from '../src/utils/webSync4.js'

test('商城分类与App一致', () => {
  assert.deepEqual(MALL_CATEGORIES, ['全部', '主题', '装扮', '宠物', '权益'])
  assert.equal(inMallCategory({ type: 'theme' }, '主题'), true)
  assert.equal(inMallCategory({ type: 'avatar_frame' }, '装扮'), true)
  assert.equal(inMallCategory({ type: 'badge' }, '装扮'), true)
  assert.equal(inMallCategory({ type: 'ai_quota' }, '权益'), true)
  assert.equal(inMallCategory({ type: 'storage' }, '权益'), true)
  assert.equal(inMallCategory({ type: 'theme' }, '权益'), false)
  assert.equal(inMallCategory({ type: 'theme' }, '全部'), true)
})
test('商品按钮状态：买/不足/已拥有装备/使用中/可重复买', () => {
  assert.deepEqual(goodsAction({ type: 'theme', sku: 'theme:forest', cost: 500, owned: false }, 900, 'paper'), { key: 'buy', label: '500 知屿币', disabled: false })
  assert.equal(goodsAction({ type: 'theme', sku: 'theme:forest', cost: 500, owned: false }, 100, 'paper').key, 'poor')
  assert.equal(goodsAction({ type: 'theme', sku: 'theme:forest', cost: 500, owned: true }, 0, 'paper').key, 'equip')
  assert.equal(goodsAction({ type: 'theme', sku: 'theme:forest', cost: 500, owned: true }, 0, 'forest').key, 'equipped')
  assert.equal(goodsAction({ type: 'avatar_frame', sku: 'avatar_frame:gold', cost: 800, owned: true, equipped: true }, 0, 'paper').key, 'equipped')
  assert.equal(goodsAction({ type: 'badge', sku: 'badge:scholar', cost: 500, owned: true }, 0, 'paper').key, 'owned')
  assert.equal(goodsAction({ type: 'ai_quota', sku: 'ai_quota_5', cost: 100, owned: true }, 900, 'paper').key, 'buy')
})
test('隐私行与私信档位中文', () => {
  assert.ok(PRIVACY_ROWS.length >= 8)
  assert.ok(PRIVACY_ROWS.every(r => r.key && r.label && r.hint))
  assert.equal(dmLabel('all'), '所有人')
  assert.equal(dmLabel('followers'), '我关注的人')
  assert.equal(dmLabel('none'), '不接收私信')
})
test('搜索设置过滤入口', () => {
  const entries = [{ title: '外观', sub: '主题' }, { title: '隐私', sub: '私信' }, { title: '账号', sub: '邮箱密码' }]
  assert.equal(filterSettingsEntries(entries, '').length, 3)
  assert.deepEqual(filterSettingsEntries(entries, '主题').map(e => e.title), ['外观'])
  assert.deepEqual(filterSettingsEntries(entries, '密码').map(e => e.title), ['账号'])
  assert.equal(filterSettingsEntries(entries, '不存在的').length, 0)
})
