// 2026-12-28 管理员崩溃报告可见性核真（前端）
// 核真：/api/crash-report 旧实现落盘 backend/crash/*.txt，后台无任何入口
// 看得到（假功能）。补「崩溃报告」模块：仅站长可见（perm __admin__，
// 与后端 require_role('admin') 同口径）、列表/看全文/删除确认、
// 加载失败明说留旧、删除失败明说不假消失。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('侧栏有崩溃报告模块且仅站长可见', () => {
  assert(ap.includes("{ id: 'crash', icon: 'alert-triangle', label: '崩溃报告', perm: '__admin__' }"), '菜单缺崩溃报告或权限不对')
  assert(ap.includes("crash: '"), '缺模块说明')
  assert(ap.includes("'崩溃报告': 'crash'"), 'LABEL_MOD 缺崩溃报告')
})

t('模块接进加载分发与搜索清除', () => {
  assert(ap.includes('crash: () => loadCrashReports(crPage.value)'), 'loadModule 未接 crash')
  assert(ap.includes("else if (which === 'crash')"), 'clearSearch 未接 crash')
})

t('列表/详情/删除走后端接口，失败明说', () => {
  assert(ap.includes("api.get('/admin/crash-reports'"), '列表未接接口')
  assert(ap.includes('api.get(`/admin/crash-reports/${c.id}`)'), '详情未接接口')
  assert(ap.includes('api.delete(`/admin/crash-reports/${c.id}`)'), '删除未接接口')
  assert(ap.includes("failLoad('崩溃报告', e)"), '加载失败未明说')
  assert(/崩溃报告没删掉/.test(ap), '删除失败未明说')
  assert(/崩溃日志没加载出来/.test(ap), '详情失败未明说')
})

t('删除先确认写清后果，空态说清去处', () => {
  assert(ap.includes("askConfirm({ title: t('删除崩溃报告')"), '删除无确认')
  assert(ap.includes('暂无崩溃报告'), '无空态文案')
  assert(ap.includes("mod === 'crash'"), '无 crash 区块')
})

console.log(pass + ' passed')
