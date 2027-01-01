// 网页管理员第八刀（2027-01-02）守卫：
// ①辅助管理员不能封禁/删除其他管理员（前端藏按钮+批量不可勾，后端另有 403）；
// ②审核通过确认按可见性说人话（私密/链接可见不谎称公开可见）；
// ③商城商品搜索不分大小写、能搜 sku；
// ④批量拒绝面板列出对象名字，单篇拒绝面板点名标题。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('辅助管理员管不了其他管理员：封禁/删除按钮与批量勾选同口径', () => {
  assert(ap.includes('const canManageUser'), '无 canManageUser')
  assert(/selectableUsers[\s\S]{0,200}canManageUser/.test(ap), '批量可勾未排除其他管理员')
  assert(/v-if="!u\.banned && canManageUser\(u\)"/.test(ap), '封禁按钮未按 canManageUser 藏')
  assert(/moreMenu\.user\.id !== auth\.user\?\.id && canManageUser\(moreMenu\.user\)/.test(ap), '更多菜单删除未按 canManageUser 藏')
})

t('审核通过确认按可见性说人话', () => {
  const seg = ap.slice(ap.indexOf('async function approveAudit'), ap.indexOf('async function approveAudit') + 900)
  assert(seg.includes("a.visibility === 'public'"), 'approveAudit 未分可见性')
  assert(seg.includes('私密'), '私密待审通过未明说仍私密')
})

t('商品搜索不分大小写且能搜 sku', () => {
  const seg = ap.slice(ap.indexOf('const filteredGoods'), ap.indexOf('const filteredGoods') + 700)
  assert(seg.includes('toLowerCase'), '商品搜索仍分大小写')
  assert(seg.includes('sku'), '商品搜索不能搜 sku')
})

t('批量拒绝列对象、单篇拒绝点名', () => {
  assert(/批量拒绝所选[\s\S]{0,300}batchNames\(selAudits\.items\(\)\)/.test(ap), '批量拒绝面板未列对象名字')
  assert(ap.includes("拒绝「{title}」"), '单篇拒绝面板未点名标题')
})

t('批量对象名先标题、清勾选后面板不空提交', () => {
  assert(/batchItemLabel = \(it\) => it\.title \|\|/.test(ap), 'batchItemLabel 未先标题')
  assert(ap.includes("rejectState?.kind === 'batch' && selAudits.count.value"), '批量拒绝面板清勾选后仍留着')
})

console.log(pass + ' passed')
