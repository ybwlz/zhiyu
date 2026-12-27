import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { goodsAction, myItemAction } from '../src/utils/webSync4.js'
import { notiText, notiDetail } from '../src/utils/notiText.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')
const admin = readFileSync(new URL('../src/views/AdminPanel.vue', import.meta.url), 'utf8')

test('徽章已拥有可装备、佩戴中可卸下（货架与我的物品一致）', () => {
  assert.deepEqual(
    goodsAction({ type: 'badge', sku: 'badge:scholar', cost: 500, owned: true, equipped: false }, 0, 'inkwhite'),
    { key: 'equip', label: '装备', disabled: false })
  assert.equal(
    goodsAction({ type: 'badge', sku: 'badge:scholar', cost: 500, owned: true, equipped: true }, 0, 'inkwhite').key,
    'equipped')
  assert.deepEqual(myItemAction({ sku: 'badge:scholar', equipped: true }, 'inkwhite'),
    { key: 'unequip', label: '使用中 · 卸下', disabled: false })
  assert.deepEqual(myItemAction({ sku: 'badge:scholar', equipped: false }, 'inkwhite'),
    { key: 'equip', label: '装备', disabled: false })
  assert.match(mall, /\/mall\/badge\/unequip/)
})

test('管理员扣币入口：确认写清后果、备注必填、防连点', () => {
  assert.match(admin, /\/admin\/coins\/deduct/)
  assert.match(admin, /扣除知屿币|扣币/)
  assert.match(admin, /备注必填/)
  assert.match(admin, /granting/)
})

test('全站币流水：按类型筛、正负都显、中文类型', () => {
  assert.match(admin, /全站知屿币流水|知屿币流水/)
  assert.match(admin, /coinReason/)
  assert.match(admin, /管理员扣除/)
  assert.match(admin, /l\.label/)
})

test('扣币通知文案不说成发放', () => {
  const n = { type: 'admin_coins', extra: JSON.stringify({ amount: -120, note: '刷币回收', kind: 'deduct' }) }
  assert.match(notiText(n), /扣除.*120/)
  assert.match(notiDetail(n), /扣除.*120/)
  assert.match(notiDetail(n), /刷币回收/)
  const g = { type: 'admin_coins', extra: JSON.stringify({ amount: 50, note: '' }) }
  assert.match(notiText(g), /发放了 50/)
})
