// 2026-12-26 网页版广场/商城/设置走查第一刀回归测试
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { goodsCover } from '../src/utils/webSync4.js'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('商城封面逐类场景，不再灰底单字', () => {
  assert.equal(goodsCover({ type: 'theme', sku: 'theme:forest' }).kind, 'theme-forest')
  assert.equal(goodsCover({ type: 'theme', sku: 'theme:sunset' }).kind, 'theme-sunset')
  assert.equal(goodsCover({ type: 'theme', sku: 'theme:deepsea' }).kind, 'theme-deepsea')
  assert.equal(goodsCover({ type: 'avatar_frame', sku: 'frame:gold' }).kind, 'frame-gold')
  assert.equal(goodsCover({ type: 'ai_quota' }).kind, 'quota')
  assert.equal(goodsCover({ type: 'pin' }).kind, 'pin')
  assert.equal(goodsCover({ type: 'storage' }).kind, 'storage')
  const mall = read('src/views/Mall.vue')
  assert.ok(!mall.includes('goods-cover-char'), '不应再有单字封面')
  assert.ok(!mall.includes("applyTheme('paper')"), '卸下商城主题应回默认墨白，不是暖纸')
  assert.ok(mall.includes("applyTheme('inkwhite')"))
})

test('广场推荐顶部有合集横幅轮播，搜索收进 tab 行右上', () => {
  const sq = read('src/views/NotesSquare.vue')
  assert.ok(sq.includes('series-banner'), '缺合集横幅轮播')
  assert.ok(sq.includes('bannerScroll'), '横幅应横向滚动')
  // 进广场就拉合集（推荐轮播要用），不是点合集 tab 才拉
  assert.ok(/mounted\(\)[\s\S]{0,400}loadSeries/.test(sq) || /created\(\)[\s\S]{0,400}loadSeries/.test(sq), '挂载时应拉合集')
})

test('设置：分组标题可见、退出登录不吸底盖入口、通用常驻语言、返回按钮说人话', () => {
  const st = read('src/views/Settings.vue')
  assert.ok(st.includes('set-group-name'), '分组名应渲染')
  assert.ok(!/\.set-logout-bar\s*\{[^}]*position:\s*sticky/.test(st), '退出登录不许 sticky 盖住入口')
  assert.ok(st.includes("'general'"), '通用常驻（语言在通用里）')
  assert.ok(st.includes('isDesktop'), '开机自启动仍按桌面显隐')
  assert.ok(!st.includes('点右上角返回设置主页'), '返回提示不说人话')
  assert.ok(st.includes('← {{ $t(backLabel) }}'), '子页返回说清回哪')
  assert.ok(st.includes('返回账号与安全'))
})
