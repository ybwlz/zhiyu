// 2026-12-27 专注暂停/恢复 + 网页宠物六只形象契约：
// 专注页有暂停/继续、暂停中不自动收尾、刷新恢复暂停态；
// 宠物页/商城/全局浮层用六只原创矢量形态，不再通用图标装宠物；
// 状态（睡眠/喂食/陪伴）有形态差异，气泡贴宠物同容器。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('专注页：暂停/继续接真接口，暂停中不自动收尾', () => {
  const f = read('src/views/Focus.vue')
  assert.ok(f.includes('/focus/pause'), '暂停走后端接口')
  assert.ok(f.includes('/focus/resume'), '继续走后端接口')
  assert.ok(f.includes('已暂停'), '暂停态明说')
  assert.ok(/paused/.test(f), '读服务端 paused')
  assert.ok(!/if\(s\.expired&&!autoFinishTried\)/.test(f) || /paused/.test(f.split('expired')[0].slice(-200)), '过期收尾不误伤暂停')
})

test('宠物形象：六只原创矢量形态齐全', () => {
  const c = read('src/components/PetFigure.vue')
  for (const sp of ['pixel_cat', 'pixel_moss', 'cartoon_moss', 'ink_drop', 'book_page', 'night_lamp'])
    assert.ok(c.includes(sp), sp)
  assert.ok(c.includes('<svg'), '矢量绘制')
  for (const st of ['sleep', 'feed', 'focus']) assert.ok(c.includes(st), '状态 ' + st)
})

test('宠物页与商城：不再通用图标装宠物', () => {
  const p = read('src/views/Pet.vue')
  assert.ok(p.includes('PetFigure'), '宠物页用六只形态')
  assert.ok(!p.includes('speciesIcon'), '宠物页删通用图标映射')
  const m = read('src/views/Mall.vue')
  assert.ok(m.includes('PetFigure'), '商城宠物货架用六只形态')
  assert.ok(!m.includes('speciesIcon'), '商城删通用图标映射')
})

test('全局浮层：领养后浮层是自己的宠物，未领养明说 AI 入口', () => {
  const t = read('src/components/ToolBall.vue')
  assert.ok(t.includes('PetFigure'), '浮层用宠物形态')
  assert.ok(t.includes('/pet'), '浮层读真实宠物种类')
  assert.ok(t.includes('tball-bubble'), '气泡与宠物同容器')
})
