// 2026-12-29 网页管理员深色/复走：390+1280 墨白/玄黑截图实测
// ①操作列 sticky 用 var(--bg) 实底，页面是点阵底，两主题都显一条纯色竖带；
//   表格应成卡面、操作列底色与卡面一致。②筛选分段栏在 390 换行成大药丸
//   （宠物审核 6 项/操作日志 8 项），应单行横滑。③反馈卡三颗金按钮无层级、
//   崩溃删除/审核拒绝整排实心红，与操作列描边危险风不一致。
// ④操作人缺昵称时露 #undefined；合集章节数/通知人数缺字段露空白。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const style = ap.split('<style')[1]

t('表格成卡面且操作列底色与卡面一致（无纯色竖带）', () => {
  assert(/\.ap-table-wrap \{[^}]*background: var\(--card-bg\)/.test(style))
  assert(/\.ap-table td\.ops, \.ap-table th\.ops-col \{[^}]*background: var\(--card-bg\)/.test(style))
  assert(!/ops-col \{[^}]*background: var\(--bg\)/.test(style))
})
t('手机端表格卡面不与行卡叠加', () => {
  const mobile = style.split('@media (max-width: 900px)')[1]
  assert(/\.ap-table-wrap \{[^}]*background: transparent/.test(mobile))
})
t('筛选分段栏单行横滑不换行成药丸', () => {
  assert(/\.filter-seg \{[^}]*overflow-x: auto/.test(style))
  assert(/\.filter-seg button \{[^}]*white-space: nowrap/.test(style))
  assert(/\.filter-seg \{[^}]*max-width: 100%/.test(style))
})
t('反馈次要操作降为描边，不与保存回复同为金按钮', () => {
  assert(ap.includes('class="ap-btn sm ghost" :disabled="opsBusy.has(\'fb\' + f.id)" @click="setFeedbackStatus(f, \'read\')"'))
  assert(ap.includes('class="ap-btn sm ghost" :disabled="opsBusy.has(\'fb\' + f.id)" @click="setFeedbackStatus(f, \'done\')"'))
})
t('崩溃删除/审核拒绝描边危险风，不整排实心红', () => {
  assert(/\.ap-btn\.ghost\.danger \{/.test(style))
  assert(ap.includes('class="ap-btn sm ghost danger" :disabled="opsBusy.has(\'cr\' + c.id)"'))
  assert(ap.includes('class="ap-btn sm ghost danger" :disabled="opsBusy.has(\'a\' + a.id)"'))
})
t('缺字段不露 undefined/空白计数', () => {
  assert(!ap.includes("('#' + l.admin_id)"))
  assert(ap.includes('sr.public_count ?? 0'))
  assert(ap.includes('h.sent_count ?? 0'))
})
t('宠物/日志筛选旧 wrap 覆盖已去掉', () => {
  assert(!/\.(cp|log)-seg \{[^}]*flex-wrap: wrap/.test(style))
})
console.log(`\n${pass} passed`)
