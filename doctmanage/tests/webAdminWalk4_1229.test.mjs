// 2026-12-29 管理员复走第四轮回归：
// ①仪表盘「最新注册/最新笔记」子加载失败以前把横幅挂到 users/docs 模块，
//   仪表盘上看不见、还谎报「暂无注册用户」；clean 模式失败必须挂回 dash。
// ②统计加载成功清横幅清的是 'stats'，横幅归属是 'dash'，永远清不掉。
// ③扣币确认没标 danger，确定按钮不红，与封禁/删除不一致。
// ④未知枚举值原样露英文（宠物状态/反馈状态/角色/操作动作）。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('仪表盘子加载失败横幅挂回 dash', () => {
  assert(ap.includes("failLoad('用户管理', e, opts.clean ? 'dash' : undefined)"))
  assert(ap.includes("failLoad('笔记管理', e, opts.clean ? 'dash' : undefined)"))
  assert(/function failLoad\(label, e, modOverride\)/.test(ap))
})
t('统计成功清 dash 横幅不清 stats', () => {
  assert(ap.includes("clearLoadError('dash')"))
  assert(!ap.includes("clearLoadError('stats')"))
})
t('扣币确认标 danger', () => {
  const seg = ap.split('async function grantCoins()')[1].split('async function loadCoins')[0]
  assert(seg.includes('danger: true'))
})
t('未知枚举不露英文原值', () => {
  assert(!ap.includes('}[pet.status] || pet.status)'))
  assert(!ap.includes("done: '已处理' }[st] || st)"))
  assert(!ap.includes("user: '用户' }[r] || r)"))
  assert(!ap.includes('LOG_ACTION_LABELS[a] || a'))
  assert(!ap.includes("}[c] || c)"))
})
t('批量/分页/危险确认存量不回退', () => {
  assert((ap.match(/batch-bar" v-if="sel\w+\.count/g) || []).length >= 4)
  assert((ap.match(/class="page-bar" v-if="\w+Total > 20"/g) || []).length >= 14)
  assert((ap.match(/danger: true/g) || []).length >= 10)
  assert(ap.includes('clampPage'))
})
console.log(`\n${pass} passed`)
