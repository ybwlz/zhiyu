// 网页密度专项四（2026-12-30，yao 定：大按钮大列表大文字/页面套页面/滑动区太小收紧，
// 文案人话、页底不堆入口、触控 ≥40、玄黑可读）：
// 学习（题库/闪卡/错题/复习）、AI 助手（会话列表/气泡/输入）、专注/计划/成就收密度；
// 出题分步形态、AI 不弹草稿卡/依据一行/思考折叠不动。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const q = read('src/views/Questions.vue')
const fc = read('src/views/Flashcards.vue')
const rv = read('src/views/Review.vue')
const ai = read('src/components/AIAssistant.vue')
const fo = read('src/views/Focus.vue')
const pl = read('src/views/Plans.vue')
const ac = read('src/views/Achievements.vue')

test('题库：页框/标题/选项/列表收紧，触控 ≥40，分步出题不动', () => {
  assert.doesNotMatch(q, /\.box-page \{ padding: var\(--page-pad-top\) 32px 76px;/, '页底不再留 76px')
  assert.doesNotMatch(q, /\.box-title \{[^}]*font-size: var\(--title-sm\)/, '标题不再 20px 大字')
  assert.doesNotMatch(q, /\.box-tip \{ text-align: center; padding: 44px 0;/, '加载态收紧')
  assert.doesNotMatch(q, /\.opt \{[^}]*padding: 12px 16px;/, '选项行收紧')
  assert.doesNotMatch(q, /\.q-stem \{[^}]*line-height: 1\.8;/, '题干行高收紧')
  assert.doesNotMatch(q, /\.hist-row \{[^}]*padding: 13px/, '考试记录行收紧')
  assert.doesNotMatch(q, /\.done \{ text-align: center; padding: 36px 0;/, '完成态收紧')
  assert.match(q, /\.seg button \{[^}]*min-height: 40px/, '页签触控 ≥40')
  assert.match(q, /\.pill \{[^}]*min-height: 40px/, '按钮触控 ≥40')
  assert.match(q, /\.pill\.small \{[^}]*min-height: 40px/, '小按钮触控 ≥40')
  assert.match(q, /\.chip \{[^}]*min-height: 40px/, '筛选钮触控 ≥40')
  assert.match(q, /\.box-back \{[^}]*min-height: 40px/, '返回钮触控 ≥40')
  // 分步出题形态不动：先选范围、下一步定数量
  assert.ok(q.includes('gen-steps'), '分步条保留')
  assert.ok(q.includes('下一步'), '下一步保留')
})

test('闪卡/复习：卡面/行/空态收紧，选笔记滑动区放大，触控 ≥40', () => {
  assert.doesNotMatch(fc, /\.box-page \{ padding: var\(--page-pad-top\) 32px 76px;/, '闪卡页底收紧')
  assert.doesNotMatch(fc, /\.box-title \{[^}]*font-size: var\(--title-sm\)/, '闪卡标题不再 20px')
  assert.doesNotMatch(fc, /\.card \{[^}]*padding: 20px;/, '闪卡卡面收紧')
  assert.doesNotMatch(fc, /\.row \{[^}]*padding: 11px/, '卡片行收紧')
  assert.doesNotMatch(fc, /\.note-pick \{[^}]*max-height: 300px;/, '选笔记滑动区不再只有 300px')
  assert.match(fc, /\.chip \{[^}]*min-height: 40px/, '分组钮触控 ≥40')
  assert.match(fc, /\.pill\.small \{[^}]*min-height: 40px/, '小按钮触控 ≥40')
  assert.doesNotMatch(rv, /\.review-page \{\n  padding: var\(--page-pad-top\) 14px 76px;/, '复习页底收紧')
  assert.doesNotMatch(rv, /\.rv-title \{[^}]*font-size: var\(--title-sm\)/, '复习标题不再 20px')
  assert.doesNotMatch(rv, /\.rv-loading \{[^}]*padding: 50px 0;/, '复习加载态收紧')
  assert.match(rv, /\.rv-open \{[^}]*min-height: 40px/, '打开笔记触控 ≥40')
  assert.match(rv, /\.rv-skip \{[^}]*min-height: 40px/, '跳过触控 ≥40（不只触屏）')
})

test('AI 助手：顶栏/消息/推荐/会话/输入收紧，触控 ≥40', () => {
  assert.doesNotMatch(ai, /\.ai-header \{\n  position: relative;\n  display: flex;\n  align-items: center;\n  justify-content: space-between;\n  padding: var\(--sp-4\) 18px 14px;/, '顶栏收紧')
  assert.doesNotMatch(ai, /\.ai-messages \{\n  flex: 1;\n  overflow-y: auto;\n  padding: 20px 22px;\n  display: flex;\n  flex-direction: column;\n  gap: 22px;/, '消息区大边距大间距收紧')
  assert.doesNotMatch(ai, /\.ai-answer \{\n  font-size: 14\.5px;\n  line-height: 1\.85;/, '回答行高收紧')
  assert.doesNotMatch(ai, /\.ai-index-row \{\n  display: flex;\n  gap: 11px;\n  width: 100%;\n  padding: var\(--sp-3\) 0;/, '开场推荐行收紧')
  assert.doesNotMatch(ai, /\.ai-footer \{\n  display: flex;\n  align-items: flex-end;\n  gap: var\(--sp-2\);\n  padding: 14px var\(--sp-4\);/, '输入栏收紧')
  assert.doesNotMatch(ai, /\.ai-session-item \{\n  display: flex; align-items: center; gap: var\(--sp-2\); width: 100%;\n  box-sizing: border-box;\n  padding: 10px;/, '会话行收紧')
  assert.match(ai, /\.ai-send \{[^}]*min-height: 40px/, '发送钮触控 ≥40')
  assert.match(ai, /\.ai-img-btn \{[^}]*width: 40px; height: 40px/, '图片钮触控 ≥40')
  assert.match(ai, /\.ai-close \{[^}]*min-width: 40px; min-height: 40px/, '顶栏钮触控 ≥40')
  assert.match(ai, /\.ai-act \{[^}]*min-height: 40px/, '快捷钮触控 ≥40')
  assert.match(ai, /\.ai-op \{[^}]*min-height: 40px/, '回答操作钮触控 ≥40')
  assert.match(ai, /\.ai-sessions-new \{[^}]*min-height: 40px/, '新会话钮触控 ≥40')
  // 依据一行、思考折叠保留
  assert.ok(ai.includes('ai-cite-line'), '依据一行保留')
  assert.ok(ai.includes('ai-reasoning-toggle'), '思考折叠保留')
})

test('专注/计划/成就：统计卡/行/分区收紧，触控 ≥40，入口不少', () => {
  for (const [name, src] of [['专注', fo], ['计划', pl], ['成就', ac]]) {
    assert.doesNotMatch(src, /padding:var\(--page-pad-top\) 32px 76px|padding: var\(--page-pad-top\) 32px 76px;/, name + '页底收紧')
    assert.doesNotMatch(src, /\.box-title \{[^}]*font-size: var\(--title-sm\)|\.box-title\{[^}]*font-size:var\(--title-sm\)/, name + '标题不再 20px')
    assert.doesNotMatch(src, /\.stat\{[^}]*padding:16px/, name + '统计卡收紧')
    assert.doesNotMatch(src, /\.stat b\{display:block;font-size:22px/, name + '统计数字收一档')
  }
  assert.doesNotMatch(fo, /\.row\{[^}]*padding:12px 4px/, '专注行收紧')
  assert.match(fo, /\.box-back\{[^}]*min-height:40px/, '专注返回钮触控 ≥40')
  assert.doesNotMatch(pl, /\.plan \{[^}]*padding: 14px/, '计划行收紧')
  assert.match(pl, /\.chip \{[^}]*min-height: 40px/, '计划筛选钮触控 ≥40')
  assert.match(pl, /\.pill\.small \{[^}]*min-height: 40px/, '计划小按钮触控 ≥40')
  assert.doesNotMatch(ac, /\.row\{[^}]*padding:12px 4px/, '成就行收紧')
  assert.doesNotMatch(ac, /\.claim-all\{[^}]*padding:12px 16px/, '一键领取条收紧')
  for (const label of ['开始专注', '最近记录']) assert.ok(fo.includes(label), '专注入口保留：' + label)
  for (const label of ['新建计划', '标为完成']) assert.ok(pl.includes(label), '计划入口保留：' + label)
  for (const label of ['一键领取全部', '奖励流水', '阅读足迹']) assert.ok(ac.includes(label), '成就入口保留：' + label)
})
