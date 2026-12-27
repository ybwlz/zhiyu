// 2026-12-28 网页宠物逐帧动画+全局浮层核真：
// 六只活的动作（呼吸/眨眼/各自小动作）+性格节奏差异+reduced-motion停；
// 浮层单击只拖动、长按开五项菜单、双击摸它；位置持久化且钳回视口；
// 气泡/菜单贴宠物同容器、宠物不在时气泡不在；喂食状态对比可读防连点失败明说。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('PetFigure：呼吸+眨眼+六只各自小动作，不是静态贴纸', () => {
  const c = read('src/components/PetFigure.vue')
  assert.ok(!c.includes('不做逐帧动画'), '旧静态口径已删')
  assert.ok(/@keyframes pet-breathe/.test(c), '呼吸动画')
  assert.ok(/@keyframes pet-blink/.test(c), '眨眼动画')
  assert.ok(c.includes('pet-eye'), '眼睛可眨')
  // 六只各自的小动作钩子
  for (const k of ['pet-tail', 'pet-sprout', 'pet-fluff', 'pet-wobble', 'pet-corner', 'pet-glow'])
    assert.ok(c.includes(k), '小动作 ' + k)
  assert.ok(/prefers-reduced-motion/.test(c), 'reduced-motion 停动画')
  assert.ok(/@media \(prefers-reduced-motion: reduce\) \{[^}]*animation: none/.test(c), 'reduced-motion 真停')
})

test('性格节奏：活泼动得多、安静动得少（纯逻辑）', async () => {
  const m = await import('../src/utils/webPet.js')
  assert.equal(typeof m.petTempo, 'function', 'petTempo 存在')
  assert.equal(m.petTempo('cartoon_moss', ''), 'lively')
  assert.equal(m.petTempo('pixel_moss', ''), 'calm')
  assert.equal(m.petTempo('ink_drop', 'lively'), 'lively', '预设覆盖本性')
  assert.equal(m.petTempo('cartoon_moss', 'quiet'), 'calm', '安静预设压住活泼本性')
  assert.equal(m.petTempo('night_lamp', 'custom'), 'calm', '自定义回本性')
  const c = read('src/components/PetFigure.vue')
  assert.ok(c.includes('tempo-lively') && c.includes('tempo-calm'), '节奏落到样式')
})

test('浮层手势：单击只拖动、长按开菜单、双击摸它', () => {
  const t = read('src/components/ToolBall.vue')
  assert.ok(/longPress|long-press|长按/.test(t), '长按逻辑')
  assert.ok(t.includes('tball-menu'), '五项菜单容器')
  for (const label of ['喂食', '专注', '睡眠', '聊天', '主页'])
    assert.ok(t.includes(label), '菜单项 ' + label)
  assert.ok(!/@dblclick="openAI"/.test(t), '双击不再直接开AI（双击是摸它）')
  assert.ok(/dblclick/.test(t) && /pat|摸/.test(t), '双击摸它')
  // 单击（未拖动、非长按）不再摸头
  assert.ok(!/if \(wasClick\) \{\s*if \(wasMin\) return\s*this\.pet\(\)/.test(t), '单击不摸头')
})

test('浮层菜单动作接真接口：喂食/睡眠防连点失败明说、已喂食可读', () => {
  const t = read('src/components/ToolBall.vue')
  assert.ok(t.includes('/pet/checkin'), '喂食走真接口')
  assert.ok(t.includes('/pet/interact'), '睡眠/专注走真接口')
  assert.ok(/menuBusy|busy/.test(t), '防连点锁')
  assert.ok(/已喂食/.test(t), '已喂食状态明说')
  assert.ok(/toast|menuError|失败/.test(t), '失败明说不假成功')
})

test('位置持久化钳回视口；气泡菜单与宠物同在同不在', () => {
  const t = read('src/components/ToolBall.vue')
  assert.ok(/clampPos|clamp/.test(t), '恢复/缩放时钳回视口')
  assert.ok(t.includes('localStorage'), '位置持久化')
  // 面板打开/收起小圆点时气泡与菜单都不在
  assert.ok(/bubble = null/.test(t) && /menuOpen = false/.test(t), '宠物藏起时气泡菜单同藏')
  assert.ok(/v-if="menuOpen && !minimized"/.test(t), '收起时菜单不在')
})

test('宠物页：双击摸它、传性格节奏、已喂食对比成对', () => {
  const p = read('src/views/Pet.vue')
  assert.ok(/@dblclick/.test(p), '宠物页双击摸它')
  assert.ok(!/@click="interact\('tap'\)"/.test(p), '单击不再摸它')
  assert.ok(/tempo/.test(p), '宠物页传节奏')
  assert.ok(/button\.primary:disabled \{[^}]*color: var\(--text2\)/.test(p), '已喂食字色可读')
})
