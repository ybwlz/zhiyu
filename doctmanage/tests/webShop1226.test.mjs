import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { goodsAction, filterGoods } from '../src/utils/webSync4.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')
const router = readFileSync(new URL('../src/router/index.js', import.meta.url), 'utf8')

test('余额不足明说还差多少，不只写不足', () => {
  assert.deepEqual(
    goodsAction({ type: 'theme', sku: 'theme:forest', cost: 500, owned: false }, 320, 'inkwhite'),
    { key: 'poor', label: '还差 180 知屿币', disabled: true })
})

test('商品可按名字/说明搜、可按价格排序，分类仍生效', () => {
  const goods = [
    { id: 1, name: '主题 · 墨绿', desc: '深绿底', type: 'theme', cost: 500 },
    { id: 2, name: '头像框 · 鎏金', desc: '双层金线', type: 'avatar_frame', cost: 800 },
    { id: 3, name: '主题 · 晚霞', desc: '暖橙底', type: 'theme', cost: 800 },
  ]
  assert.deepEqual(filterGoods(goods, '主题', '', 'default').map(g => g.id), [1, 3])
  assert.deepEqual(filterGoods(goods, '全部', '金线', 'default').map(g => g.id), [2])
  assert.deepEqual(filterGoods(goods, '全部', '', 'price-desc').map(g => g.id), [2, 3, 1])
  assert.deepEqual(filterGoods(goods, '全部', '', 'price-asc').map(g => g.id), [1, 2, 3])
  assert.deepEqual(filterGoods(goods, '全部', '不存在', 'default'), [])
})

test('游客能逛商城：路由不拦、走公开商品接口、动作才唤起登录带回跳', () => {
  assert.doesNotMatch(router, /'\/zhiyu\/mall', '\/zhiyu\/learn'/)
  assert.match(mall, /\/mall\/goods/)
  assert.match(mall, /redirect: '\/zhiyu\/mall'/)
  assert.match(mall, /登录后购买|登录后查看/)
})

test('加载失败不装空：货架/我的物品/账单各有失败态可重试', () => {
  assert.match(mall, /homeError/)
  assert.match(mall, /itemsError/)
  assert.match(mall, /billsError/)
  assert.doesNotMatch(mall, /catch \{ myItems\.value = \[\] \}/)
  assert.doesNotMatch(mall, /catch \{ bills\.value = \[\] \}/)
  assert.match(mall, /pinNotesError/)
})

test('购买防连点且重试复用同一幂等键，兑换/装备也有忙碌守卫', () => {
  assert.match(mall, /buyKeys/)
  assert.doesNotMatch(mall, /idempotency_key: `\$\{g\.id\}-\$\{Date\.now\(\)\}/)
  assert.match(mall, /redeemBusy/)
  assert.match(mall, /if \(busy\.value\) return/)
})

test('账单可查看更多（分页），不再只有前100条装全部', () => {
  assert.match(mall, /billsHasMore/)
  assert.match(mall, /查看更多/)
  assert.match(mall, /offset/)
})

test('赚币规则显示每日封顶、卡片恒显价格', () => {
  assert.match(mall, /r\.cap/)
  assert.match(mall, /goods-price/)
})
