// 2026-12-26 管理后台第九刀：接口全对照查缺
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('操作日志模块：菜单 admins 权限+搜索+动作筛选+分页回页+动作说人话', () => {
  assert(/id: 'adminlogs'[^}]*perm: 'admins'/.test(ap), '无操作日志菜单/权限不对')
  assert(/admin\/logs'[^)]*q: logQuery/.test(ap), '日志搜索未传后端')
  assert(ap.includes('logAction'), '无动作筛选')
  assert(/clampPage\(logPage/.test(ap), '日志分页删空不回页')
  assert(ap.includes('封禁用户') && ap.includes('发放知屿币'), '动作未说人话（英文泄漏）')
  assert(ap.includes('还没有操作记录'), '日志空态未明说')
})
t('用户管理：角色/封禁筛选传后端', () => {
  assert(/admin\/users'[^)]*role: uRole/.test(ap), '角色筛选未传后端')
  assert(/admin\/users'[^)]*banned: uBanned/.test(ap), '封禁筛选未传后端')
})
t('审核队列/发放记录/兑换码/历史通知/合集：搜索筛选传后端', () => {
  assert(/admin\/audits'[^)]*q: aQuery/.test(ap), '审核队列无搜索')
  assert(/admin\/coins\/logs'[^)]*q: coinQuery/.test(ap), '发放记录无搜索')
  assert(/admin\/codes'[^)]*q: codeQuery/.test(ap), '兑换码无搜索')
  assert(/admin\/codes'[^)]*status: codeStatusFilter/.test(ap), '兑换码无状态筛选')
  assert(/admin\/notices\/history'[^)]*q: noticeQuery/.test(ap), '历史通知无搜索')
  assert(/admin\/series'[^)]*hidden: srHidden/.test(ap), '合集无隐藏筛选')
})
t('AI 日志：能展开看问题/回答/耗时/出错', () => {
  assert(ap.includes('aiExpand'), 'AI 日志不可展开')
  assert(ap.includes('l.question') && ap.includes('l.answer'), '问答未展示')
  assert(ap.includes('elapsed_ms'), '耗时未展示')
})
t('仪表盘：私密笔记/已封禁不藏着，封禁卡直达筛选', () => {
  assert(ap.includes('stats.docs_private'), '私密笔记数未展示')
  assert(ap.includes('stats.banned_users'), '已封禁数未展示')
  assert(ap.includes("uBanned = '1'"), '封禁卡不直达筛选')
})
t('自定义宠物精灵图：多动作多帧播放，不只 idle 首帧', () => {
  assert(ap.includes('cpFrame'), '无帧播放状态')
  assert(ap.includes('cpActions'), '无动作切换')
  assert(ap.includes('setInterval'), '帧不轮播')
  assert(!/sprites\?\.idle\?\.\[0\]/.test(ap), '仍只取 idle 首帧')
})
t('商城商品可搜、管理员权限名用后端回的', () => {
  assert(ap.includes('goodsQuery'), '商品无搜索')
  assert(ap.includes('perm_labels'), '权限名未用后端 perm_labels')
})
console.log(pass + ' passed')
