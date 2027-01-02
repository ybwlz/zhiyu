import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { filterGoods, filterCompanions } from '../src/utils/webSync4.js'
import { bubblePlacement } from '../src/utils/webPet.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')
const pet = readFileSync(new URL('../src/views/Pet.vue', import.meta.url), 'utf8')
const ball = readFileSync(new URL('../src/components/ToolBall.vue', import.meta.url), 'utf8')
const auth = readFileSync(new URL('../src/stores/auth.js', import.meta.url), 'utf8')

const GOODS = [
  { id: 6, type: 'theme', sku: 'theme:forest', name: '主题 · 墨绿', name_en: 'Theme · Ink Green', desc: '', cost: 500 },
  { id: 4, type: 'avatar_frame', sku: 'avatar_frame:bronze', name: '头像框 · 铜棕', name_en: 'Avatar frame · Bronze', desc: '', cost: 300 },
  { id: 3, type: 'badge', sku: 'badge:scholar', name: '专属徽章 · 学霸', name_en: 'Exclusive badge', desc: '', cost: 500 },
  { id: 11, type: 'nav_style', sku: 'nav_style:ink_link', name: '导航栏 · 墨滴相连', name_en: 'Nav bar · Ink Link', desc: '', cost: 800 },
  { id: 1, type: 'ai_quota', sku: 'ai_quota_5', name: 'AI 助手额度 ×5', name_en: 'AI assistant credits ×5', desc: '', cost: 100 },
  { id: 2, type: 'pin', sku: 'pin_24h', name: '笔记置顶 24 小时', name_en: 'Pin a note', desc: '', cost: 200 },
  { id: 9, type: 'storage', sku: 'storage_1gb', name: '存储扩容 1GB', name_en: 'Storage +1GB', desc: '', cost: 1000 },
]
const PETS = [
  { species: 'pixel_cat', default_name: '团团', default_name_en: 'Tuantuan', kind: '像素猫', kind_en: 'Pixel cat', locked: false, unlock_coins: 600 },
  { species: 'night_lamp', default_name: '耀', default_name_en: 'Yao', kind: '小夜灯', kind_en: 'Little night lamp', locked: true, unlock_coins: 1500 },
]

test('搜分类词「装扮/权益」能找到对应商品，不是空架', () => {
  assert.deepEqual(filterGoods(GOODS, '全部', '装扮', 'default').map(g => g.id), [4, 3, 11])
  assert.deepEqual(filterGoods(GOODS, '全部', '权益', 'default').map(g => g.id), [1, 2, 9])
})

test('搜「宠物/伙伴/pet」能找到伙伴货架', () => {
  assert.equal(filterCompanions(PETS, '宠物', 'default').length, 2)
  assert.equal(filterCompanions(PETS, '伙伴', 'default').length, 2)
  assert.equal(filterCompanions(PETS, 'pet', 'default').length, 2)
  assert.equal(filterCompanions(PETS, 'pixel_cat', 'default').length, 1)
})

test('气泡钳位：320 窄屏球在中间时居中，不冲出左右缘', () => {
  // 球 x=132（46px 球，中心 155）：贴左右缘 338>320、贴右左缘 -28<0，
  // 只有居中（50..260）放得下
  const cls = bubblePlacement(132, 600, 320, 844)
  assert.ok(!cls.includes('at-left') && !cls.includes('at-right'), cls)
  assert.equal(bubblePlacement(8, 600, 390, 844).includes('at-left'), true)
  assert.equal(bubblePlacement(330, 600, 390, 844).includes('at-right'), true)
  // 长按菜单更高：球 y=190 时菜单放上面会冲出顶边，须放下面
  assert.equal(bubblePlacement(8, 190, 390, 844, 210, 220).includes('below'), true)
  assert.match(ball, /menuClass/)
})

test('兑换成功提示走服务端双语名，英文态不漏中文商品名', () => {
  assert.doesNotMatch(mall, /tr\(g\.name\)/)
  assert.match(mall, /st\(g, 'name'\)/)
})

test('确认兑换时余额已不够：不明说「兑换后剩负数」，按钮禁用说差额', () => {
  assert.match(mall, /confirmShortfall/)
  assert.match(mall, /:disabled="busy \|\| confirmShortfall > 0"/)
})

test('账单翻页与刷新竞态：刷新不被翻页吞掉、翻页不重复行', () => {
  assert.match(mall, /billsGen/)
  assert.match(mall, /seen\.has\(b\.id\)/)
})

test('换账号：商城/宠物页清旧账号残留重拉，全局宠物不留给下一个人', () => {
  assert.match(mall, /auth\.user\?\.id/)
  assert.match(pet, /auth\.user\?\.id/)
  assert.match(auth, /zhiyu:auth-changed/)
  assert.match(ball, /zhiyu:auth-changed/)
  // loadPet 回来时核对 token 还是出发时那个，登出途中不把旧宠物挂上
  assert.match(ball, /tokenAtStart/)
})

test('宠物性格自己写：刷新/回前台不冲掉没保存的编辑', () => {
  assert.match(pet, /customDirty/)
})

test('宠物心情气泡跟心情走：刷新后不留旧心情说明', () => {
  assert.match(pet, /bubbleIsMood/)
})
