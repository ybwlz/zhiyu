import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { bubblePlacement } from '../src/utils/webPet.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')
const pet = readFileSync(new URL('../src/views/Pet.vue', import.meta.url), 'utf8')
const ball = readFileSync(new URL('../src/components/ToolBall.vue', import.meta.url), 'utf8')

test('签到/兑换码/解锁伙伴后余额当场刷新，签到按钮当场变已签到（不等整页重拉）', () => {
  assert.match(mall, /home\.value\.checked_in_today = true/)
  assert.match(mall, /r\.data\.balance[\s\S]{0,120}checked_in_today|checked_in_today[\s\S]{0,120}r\.data\.balance/)
  // 兑换码成功用服务端回的 balance 当场更新
  assert.match(mall, /res\.data\.balance/)
  // 解锁伙伴用 pet.coins 当场更新余额卡
  assert.match(mall, /home\.value\.balance = r\.data\.pet\.coins/)
})

test('全部页搜伙伴名只剩伙伴时，不再同时报没搜到商品', () => {
  assert.match(mall, /showGoodsEmpty/)
  assert.match(mall, /companions\.value\.length/)
})

test('商品有详情：点封面/名字看详情，详情里能兑换/装备/卸下，取消文案人话', () => {
  assert.match(mall, /detailGoods/)
  assert.match(mall, /openDetail\(g\)/)
  assert.match(mall, /\$t\('详情'\)|\$t\('商品详情'\)/)
  assert.match(mall, /detailGoods[\s\S]{0,2000}\$t\('取消'\)/)
})

test('装备/卸下徽章头像框后本地状态当场同步，重拉失败也不显示旧状态', () => {
  assert.match(mall, /applyEquipLocal/)
})

test('气泡贴边不溢出：窄屏球在中左时气泡向右对齐而不是冲出右缘', () => {
  // 320 窄屏、球 x=132（中心 155<160）：旧逻辑 at-left 气泡 128+210=338 溢出
  // 六走订正：320 宽球 x=132 时贴右左缘 -28 冲出屏幕，两边都放不下应居中
  assert.equal(bubblePlacement(132, 600, 320, 844).includes('at-right'), false)
  assert.equal(bubblePlacement(8, 600, 390, 844).includes('at-left'), true)
  assert.equal(bubblePlacement(330, 600, 390, 844).includes('at-right'), true)
  assert.equal(bubblePlacement(8, 20, 390, 844).includes('below'), true)
  assert.equal(bubblePlacement(8, 600, 390, 844).includes('below'), false)
  assert.match(ball, /bubblePlacement/)
})

test('长按开菜单后不移动宠物，单击微抖不漂移位置', () => {
  assert.match(ball, /longFired\) return/)
  assert.match(ball, /if \(!this\.drag\.moved\) return|drag\.moved\) \{[^}]*ballPos/)
})

test('连摸制止台词隔一会儿重置，不永远同一句', () => {
  assert.match(ball, /lastPatAt/)
})

test('宠物页解锁确认取消文案是取消，不是再想想', () => {
  assert.doesNotMatch(pet, /再想想/)
  assert.match(pet, /cancelButtonText: tr\('取消'\)/)
})
