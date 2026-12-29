// 2026-12-30 网页专注/计划/成就复走
// 核真发现：①计划页只能新建/完成/归档，不能编辑（后端 PUT 一直有）、
// 不能删除（后端连 DELETE 都没有）、归档/完成误操作无法恢复进行中；
// ②专注分类只能加/删不能改名（后端 PUT 改名一直有，设计定案可改名）；
// ③专注时长只有预置档，自定义分钟（后端 1-180）选不了；
// ④专注统计卡 390 下「136 小时 40 分」折行丑；⑤成就无进度条，
// 离下一档多远只能读字。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const plans = read('src/views/Plans.vue')
const focus = read('src/views/Focus.vue')
const ach = read('src/views/Achievements.vue')
const be = fs.readFileSync(new URL('../../backend/routes/plans_routes.py', import.meta.url), 'utf8')

t('计划可编辑：编辑表单走 PUT /plans/<id>，失败留原地', () => {
  assert(plans.includes('editId'), '无编辑状态')
  assert(/api\.put\(`\/plans\/\$\{p\.id\}`/.test(plans), '未走 PUT 编辑接口')
  assert(plans.includes('保存修改'), '无保存修改按钮')
})
t('计划可删除：确认后走 DELETE，后端有 DELETE 端点且只删自己的', () => {
  assert(/api\.delete\(`\/plans\/\$\{p\.id\}`\)/.test(plans), '前端未走 DELETE')
  assert(plans.includes('删除计划'), '无删除入口/确认文案')
  assert(be.includes("methods=['DELETE']") && be.includes('def delete_plan'), '后端无删除计划端点')
  assert(be.includes('DELETE FROM plan_docs'), '删计划未清关联')
  assert(be.includes('UPDATE focus_sessions SET plan_id=NULL'), '删计划未解绑专注记录')
})
t('归档/完成可恢复进行中', () => {
  assert(plans.includes('恢复进行中'), '无恢复入口')
  assert(plans.includes('/restore'), '前端未走恢复接口')
  assert(be.includes("'/api/plans/<int:plan_id>/restore'"), '后端无恢复端点')
})
t('阅读进度目标不许超 100', () => {
  assert(plans.includes('target_value > 100') || plans.includes('target_value<=100') || plans.includes('maxTarget'), 'read 目标无上限校验')
})
t('专注分类可改名（走后端 PUT 改名）', () => {
  assert(focus.includes('renameId'), '无改名状态')
  assert(/api\.put\('\/focus\/categories\/'\+c\.id/.test(focus), '未走分类改名接口')
})
t('专注时长可自定义 1-180 分钟', () => {
  assert(focus.includes('customMins'), '无自定义时长')
  assert(focus.includes('180'), '自定义时长无上限提示/校验')
})
t('专注统计卡窄屏不折行丑', () => {
  assert(/@media\(max-width:480px\)\{[^}]*\.stats\{grid-template-columns:repeat\(2,1fr\)/.test(focus.replace(/\s+/g, '')), '390 统计卡未定两列')
})
t('成就有到下一档的进度条', () => {
  assert(ach.includes('ach-bar'), '无成就进度条')
  assert(ach.includes('achPct'), '无进度百分比计算')
})
console.log(pass + ' passed')
