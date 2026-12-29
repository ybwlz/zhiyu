import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { goodsAction, goodsCover, myItemAction, inMallCategory } from '../src/utils/webSync4.js'
import { NAV_STYLES, resolveOwnedNavStyle, isPaidNavStyle } from '../src/design/navStyle.js'

const mall = readFileSync(new URL('../src/views/Mall.vue', import.meta.url), 'utf8')
const pet = readFileSync(new URL('../src/views/Pet.vue', import.meta.url), 'utf8')
const ball = readFileSync(new URL('../src/components/ToolBall.vue', import.meta.url), 'utf8')
const tabbar = readFileSync(new URL('../src/shells/mobile/MobileTabBar.vue', import.meta.url), 'utf8')
const settings = readFileSync(new URL('../src/views/Settings.vue', import.meta.url), 'utf8')
const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8')

const ink = { id: 11, sku: 'nav_style:ink_link', type: 'nav_style', cost: 800, owned: true }

test('导航样式归装扮类，买了能装备/卸下（不是已拥有死按钮）', () => {
  assert.equal(inMallCategory(ink, '装扮'), true)
  assert.deepEqual(goodsAction(ink, 0, 'inkwhite', 'classic'), { key: 'equip', label: '装备', disabled: false })
  assert.equal(goodsAction(ink, 0, 'inkwhite', 'ink_link').key, 'equipped')
  assert.equal(myItemAction({ sku: 'nav_style:ink_link' }, 'inkwhite', 'ink_link').key, 'unequip')
  assert.equal(myItemAction({ sku: 'nav_style:ink_link' }, 'inkwhite', 'classic').key, 'equip')
  assert.match(mall, /applyNavStyle/)
  assert.match(mall, /nav_style:classic/)
})

test('导航样式封面是底栏场景不是金圆圈，四款各有形态', () => {
  for (const id of ['floating_island', 'ink_link', 'stretch_label', 'spotlight']) {
    assert.equal(goodsCover({ type: 'nav_style', sku: 'nav_style:' + id }).kind, 'nav-' + id)
  }
  assert.match(mall, /cover-nav/)
})

test('付费导航样式未买不白嫖：残留/改存储回落经典，买了才留', () => {
  assert.equal(isPaidNavStyle('ink_link'), true)
  assert.equal(isPaidNavStyle('classic'), false)
  assert.equal(resolveOwnedNavStyle('ink_link', []), 'classic')
  assert.equal(resolveOwnedNavStyle('ink_link', ['nav_style:ink_link']), 'ink_link')
  assert.equal(resolveOwnedNavStyle('classic', []), 'classic')
  assert.equal(resolveOwnedNavStyle('bogus', []), 'classic')
  assert.deepEqual(NAV_STYLES.map(s => s.id), ['classic', 'floating_island', 'ink_link', 'stretch_label', 'spotlight'])
  assert.match(main, /enforceOwnedNavStyle/)
})

test('手机底栏真换形态：四款样式都落在 MobileTabBar', () => {
  for (const id of ['floating_island', 'ink_link', 'stretch_label', 'spotlight']) {
    assert.match(tabbar, new RegExp('data-nav-style="' + id + '"'))
  }
  assert.match(settings, /导航栏样式/)
  assert.match(settings, /setNavStyle/)
})

test('宠物默认位置（右下角没拖过）气泡/菜单不溢出右缘', () => {
  // 默认无 ballPos 时球在右下角，气泡居中 210px 会冲出屏幕，必须贴右
  assert.match(ball, /if \(!this\.ballPos\) return 'at-right'/)
})

test('宠物页性格/改名没改不假保存', () => {
  assert.match(pet, /customUnchanged/)
  assert.match(pet, /preset === id\) return|preset \|\| ''\) === id\) return/)
  assert.match(pet, /newName\.trim\(\) === pet\.name/)
})

test(':global 选择器整条包住（只包 html 会把样式打到 html 本身、整页挤成竖条）', () => {
  for (const src of [tabbar, pet, ball]) {
    assert.doesNotMatch(src, /:global\(html\[[^)]+\)\s+\./)
  }
})
