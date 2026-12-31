import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { goodsCover, detailBalanceText } from '../src/utils/webSync4.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')
const pet = readFileSync(new URL('../src/views/Pet.vue', import.meta.url), 'utf8')

test('商品详情币不够不说「兑换后剩 -890」', () => {
  const poor = detailBalanceText({ cost: 1000 }, 110, 'poor')
  assert.ok(!poor.includes('-890'), poor)
  assert.match(poor, /还差 890/)
  const ok = detailBalanceText({ cost: 100 }, 110, 'buy')
  assert.match(ok, /兑换后剩 10/)
  assert.match(mall, /detailBalanceText/)
})

test('头像框铜棕/鎏金封面能分清，不是同一只灰环', () => {
  const bronze = goodsCover({ type: 'avatar_frame', sku: 'avatar_frame:bronze' })
  const gold = goodsCover({ type: 'avatar_frame', sku: 'avatar_frame:gold' })
  assert.notEqual(bronze.kind, gold.kind)
  assert.match(mall, /frame-bronze/)
  assert.match(mall, /frame-gold/)
})

test('宠物心情说明只出现一次（气泡里），信息行不重复同一句', () => {
  assert.doesNotMatch(pet, /\$st\(pet\.mood, 'desc'\)/)
})
