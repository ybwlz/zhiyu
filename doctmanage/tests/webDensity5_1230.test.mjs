// 网页密度专项五（2026-12-30，yao 定：大按钮大列表大文字/页面套页面/滑动区太小收紧，
// 文案人话、页底不堆入口、触控 ≥40、玄黑可读、邮箱脱敏）：
// 商城/宠物/设置/我的收密度。商城照示例图形态不改结构（分类/封面场景/导航样式
// 可买可装备不动）；设置分组整页子设置不动只收行高间距；宠物全局统一逻辑不动。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const mall = read('src/views/Mall.vue')
const pet = read('src/views/Pet.vue')
const set = read('src/views/Settings.vue')
const prof = read('src/views/Profile.vue')

test('商城：标题/余额卡/货架/行收紧，触控 ≥40，结构不动', () => {
  assert.doesNotMatch(mall, /\.mall-page \{[^}]*padding: var\(--page-pad-top\) 24px 60px;/, '页底不再留 60px')
  assert.doesNotMatch(mall, /\.page-title \{ font-size: var\(--title-lg\);/, '标题不再 28px 大字')
  assert.doesNotMatch(mall, /\.balance-card \{[^}]*padding: 24px 28px;/, '余额卡收紧')
  assert.doesNotMatch(mall, /\.balance-num \{ font-size: 44px;/, '余额数字收一档')
  assert.doesNotMatch(mall, /\.section-title \{[^}]*margin: 26px 0 14px;/, '分区标题间距收紧')
  assert.doesNotMatch(mall, /\.goods-cover \{ height: 120px;/, '封面高度收紧')
  assert.doesNotMatch(mall, /\.goods-body \{ padding: var\(--sp-4\) 20px 20px; \}/, '商品卡内距收紧')
  assert.doesNotMatch(mall, /\.log-row \{[^}]*padding: 11px/, '明细行收紧')
  assert.doesNotMatch(mall, /\.pin-row \{[^}]*padding: 14px 16px;/, '选笔记行收紧')
  assert.match(mall, /\.checkin-btn \{[^}]*min-height: 40px/, '签到钮触控 ≥40')
  assert.match(mall, /\.cat-chip \{[^}]*min-height: 40px/, '分类钮触控 ≥40')
  assert.match(mall, /\.exchange-btn \{[^}]*min-height: 40px/, '兑换钮触控 ≥40')
  assert.match(mall, /\.item-btn \{[^}]*min-height: 40px/, '物品钮触控 ≥40')
  assert.match(mall, /\.pin-back \{[^}]*min-height: 40px/, '回商城触控 ≥40')
  assert.match(mall, /\.earn-go \{[^}]*min-height: 40px/, '赚币入口触控 ≥40')
  // 结构不动：分类/封面场景/导航样式可买可装备、兑换码、明细入口一个不少
  for (const label of ['兑换码', '知屿币明细', '我的物品']) assert.ok(mall.includes(label), '商城入口保留：' + label)
  assert.ok(mall.includes('cover-nav'), '导航样式封面保留')
  assert.ok(mall.includes('MALL_CATEGORIES'), '分类货架保留')
})

test('宠物：页框/主区/伙伴格/行收紧，触控 ≥40，五项不动', () => {
  assert.doesNotMatch(pet, /\.box-page \{ padding: var\(--page-pad-top\) 32px 76px;/, '页底不再留 76px')
  assert.doesNotMatch(pet, /\.box-title \{[^}]*font-size: var\(--title-sm\)/, '标题不再 20px')
  assert.doesNotMatch(pet, /\.box-tip \{ text-align: center; padding: 44px 0;/, '加载态收紧')
  assert.doesNotMatch(pet, /\.pet-main \{[^}]*padding: 18px 0;/, '主区收紧')
  assert.doesNotMatch(pet, /\.pet-name \{[^}]*font-size: 22px;/, '名字收一档')
  assert.doesNotMatch(pet, /\.card \{[^}]*padding: 18px 10px;/, '伙伴卡收紧')
  assert.match(pet, /\.box-back \{[^}]*min-height: 40px/, '返回钮触控 ≥40')
  assert.match(pet, /\.pet-acts button, \.card button, \.row-form button, \.custom-acts button \{[^}]*min-height: 40px/, '动作钮触控 ≥40')
  assert.match(pet, /\.seg button \{[^}]*min-height: 40px/, '性格钮触控 ≥40')
  assert.match(pet, /\.row-form input \{[^}]*min-height: 40px/, '改名输入触控 ≥40')
  // 喂食/专注/睡眠/聊天、双击摸摸、伙伴们、改名/性格/喂养记录不动
  for (const label of ['喂食', '专注', '睡眠', '聊天', '伙伴们', '改名字', '性格', '喂养记录']) assert.ok(pet.includes(label), '宠物入口保留：' + label)
  assert.ok(pet.includes('@dblclick'), '双击摸摸保留')
})

test('设置：只收行高间距，触控 ≥40，分组整页子设置与邮箱脱敏不动', () => {
  assert.doesNotMatch(set, /\.settings-page \{[^}]*padding: var\(--page-pad-top\) 20px 60px;/, '页底不再留 60px')
  assert.doesNotMatch(set, /\.set-title \{\n  font-family: var\(--font-display\);\n  font-size: var\(--title-lg\);/, '标题不再 28px')
  assert.doesNotMatch(set, /\.set-card \{\n  position: relative;\n  background: transparent; border: none;\n  border-radius: 0; padding: 20px var\(--sp-6\) var\(--sp-2\);/, '分区内距收紧')
  assert.doesNotMatch(set, /\.set-row \{[^}]*min-height: 52px;/, '设置行高收紧')
  assert.doesNotMatch(set, /\.set-entry \{[^}]*padding: 14px 6px;/, '入口行收紧')
  assert.doesNotMatch(set, /\.set-empty \{[^}]*padding: 40px 0;/, '空态收紧')
  assert.match(set, /\.set-entry \{[^}]*min-height: 48px/, '入口行触控 ≥40')
  assert.match(set, /\.set-btn \{[^}]*min-height: 40px/, '设置钮触控 ≥40')
  assert.match(set, /\.seg-btn \{[^}]*min-height: 40px/, '分段钮触控 ≥40')
  assert.match(set, /\.set-search-input \{[^}]*min-height: 40px/, '搜索设置触控 ≥40')
  assert.match(set, /\.logout-btn \{[^}]*min-height: 44px/, '退出登录触控 ≥40')
  // 分组入口整页子设置、搜索设置、退出登录在主页底部、邮箱只显脱敏值
  for (const label of ['搜索设置', '账号与安全', '退出登录']) assert.ok(set.includes(label), '设置入口保留：' + label)
  assert.ok(set.includes('后端回的是脱敏邮箱'), '邮箱脱敏口径保留')
})

test('我的：头区/统计/页签/列表收紧，触控 ≥40，入口不少', () => {
  assert.doesNotMatch(prof, /\.profile-page \{ min-height: 100vh; padding: 92px var\(--sp-6\) 60px;/, '页框收紧')
  assert.doesNotMatch(prof, /\.profile-state \{ padding: 80px 20px;/, '空态收紧')
  assert.doesNotMatch(prof, /\.center \{ text-align: center; color: var\(--text2\); padding: 80px 0; \}/, '加载态收紧')
  assert.doesNotMatch(prof, /\.nickname \{ font-size: 21px;/, '昵称收一档')
  assert.doesNotMatch(prof, /\.note-card \{[^}]*padding: 18px 20px;/, '笔记卡收紧')
  assert.doesNotMatch(prof, /\.series-grid \{[^}]*gap: 22px 18px;/, '合集格间距收紧')
  assert.doesNotMatch(prof, /\.series-state \{ text-align: center; padding: 56px 20px; \}/, '合集空态收紧')
  assert.match(prof, /\.p-btn \{[^}]*min-height: 40px/, '主页按钮触控 ≥40')
  assert.match(prof, /\.tab \{[^}]*min-height: 40px/, '页签触控 ≥40')
  assert.match(prof, /\.tabs-search \{[^}]*min-height: 40px/, '页内搜索触控 ≥40')
  assert.match(prof, /\.view-toggle button \{[^}]*min-height: 40px/, '视图切换触控 ≥40')
  assert.match(prof, /\.hero-menu \{[^}]*width: 40px; height: 40px/, '头区菜单触控 ≥40')
  assert.match(prof, /\.note-pipeline-acts button \{[^}]*min-height: 40px/, '笔记小钮触控 ≥40')
  for (const label of ['阅读足迹']) assert.ok(prof.includes(label), '我的入口保留：' + label)
})
