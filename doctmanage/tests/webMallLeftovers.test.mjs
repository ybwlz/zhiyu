import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { petCompanionAction, myItemAction, filterPinNotes, pinSubmitState } from '../src/utils/webSync4.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')

test('宠物分类真有货：伙伴按钮状态（陪伴中/解锁/差币/领养/换养）', () => {
  assert.deepEqual(petCompanionAction({ current: true, locked: false, unlock_coins: 600 }, true, 2000),
    { key: 'current', label: '正在陪你', disabled: true })
  assert.deepEqual(petCompanionAction({ current: false, locked: true, unlock_coins: 600 }, true, 2000),
    { key: 'unlock', label: '600 知屿币解锁', disabled: false })
  assert.deepEqual(petCompanionAction({ current: false, locked: true, unlock_coins: 600 }, true, 100),
    { key: 'poor', label: '还差 500 知屿币', disabled: true })
  assert.deepEqual(petCompanionAction({ current: false, locked: false, unlock_coins: 0 }, false, 0),
    { key: 'adopt', label: '免费领养', disabled: false })
  assert.deepEqual(petCompanionAction({ current: false, locked: false, unlock_coins: 600 }, true, 0),
    { key: 'adopt', label: '换它陪你', disabled: false })
  // 商城接真宠物接口，不再恒空态跳转
  assert.match(mall, /api\.get\('\/pet'\)/)
  assert.match(mall, /\/pet\/adopt/)
  assert.match(mall, /\/pet\/unlock/)
  assert.doesNotMatch(mall, /宠物在宠物页领养/)
})

test('置顶改整页选笔记：可搜、单选、没选禁用明说、失败留页，不再弹窗点即买', () => {
  const notes = [{ id: 1, title: '三角函数复习' }, { id: 2, title: '英语单词' }]
  assert.equal(filterPinNotes(notes, '').length, 2)
  assert.deepEqual(filterPinNotes(notes, '三角').map(n => n.id), [1])
  assert.equal(filterPinNotes(notes, '不存在').length, 0)
  assert.deepEqual(pinSubmitState(null, 200, 900),
    { disabled: true, label: '先选一篇公开笔记' })
  assert.deepEqual(pinSubmitState({ id: 1 }, 200, 900),
    { disabled: false, label: '花 200 知屿币置顶 24 小时' })
  assert.deepEqual(pinSubmitState({ id: 1 }, 200, 100),
    { disabled: true, label: '知屿币不足，还差 100' })
  assert.doesNotMatch(mall, /note-pick-list/)
  assert.match(mall, /pin-page/)
  assert.match(mall, /pinError/)
})

test('我的物品可直接装备/卸下（含徽章），扩容明说状态', () => {
  assert.deepEqual(myItemAction({ sku: 'avatar_frame:gold', equipped: false }, 'inkwhite'),
    { key: 'equip', label: '装备', disabled: false })
  assert.deepEqual(myItemAction({ sku: 'avatar_frame:gold', equipped: true }, 'inkwhite'),
    { key: 'unequip', label: '使用中 · 卸下', disabled: false })
  assert.deepEqual(myItemAction({ sku: 'theme:forest', equipped: false }, 'forest'),
    { key: 'unequip', label: '使用中 · 卸下', disabled: false })
  assert.deepEqual(myItemAction({ sku: 'theme:forest', equipped: false }, 'inkwhite'),
    { key: 'equip', label: '装备', disabled: false })
  assert.deepEqual(myItemAction({ sku: 'badge:scholar', equipped: false }, 'inkwhite'),
    { key: 'equip', label: '装备', disabled: false })
  assert.deepEqual(myItemAction({ sku: 'badge:scholar', equipped: true }, 'inkwhite'),
    { key: 'unequip', label: '使用中 · 卸下', disabled: false })
  assert.deepEqual(myItemAction({ sku: 'storage_1gb', equipped: false }, 'inkwhite'),
    { key: 'active', label: '生效中', disabled: true })
  assert.match(mall, /myItemAction\(it/)
})

test('余额卡桌面收紧，不再满栏宽', () => {
  assert.match(mall, /\.balance-card \{[^}]*max-width: 520px/)
})
