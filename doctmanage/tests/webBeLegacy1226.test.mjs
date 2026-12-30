// 2026-12-26 后端遗留接口组：收藏分页/失效、足迹删历史、我的反馈
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const fav = read('src/views/MeFavorites.vue')
const ach = read('src/views/Achievements.vue')
const hf = read('src/views/HelpFeedback.vue')
const router = read('src/router/index.js')
const menu = read('src/components/MyMenu.vue')
const admin = read('src/views/AdminPanel.vue')

t('收藏分页：带 page/limit 拉取+查看更多+总数', () => {
  assert(/params: \{ page: p, limit: 20 \}/.test(fav), '收藏未分页拉取')
  assert(fav.includes('查看更多收藏') && fav.includes('has_more'), '无查看更多')
  assert(fav.includes("$t('{a} 篇', { a: total })"), '计数未用总数')
})
t('失效收藏明说且不可点开、能清掉', () => {
  assert(fav.includes('已转为私密') && fav.includes('已被删除'), '失效原因未明说')
  assert(/if \(d\.unavailable\) return/.test(fav), '失效条目还能点开')
  assert(fav.includes('清掉这条已失效的收藏'), '失效收藏清不掉')
})
t('足迹删单条/清空：页内两步确认+失败明说', () => {
  assert(ach.includes("api.delete('/reading/history/'+it.doc_id"), '无删单条')
  assert(ach.includes("api.delete('/reading/history')"), '无清空')
  assert(ach.includes('确定清空全部浏览历史') && ach.includes('删这条？'), '无页内确认')
  assert(ach.includes('阅读足迹没加载出来'), '足迹失败仍装空')
  assert(!ach.includes('catch{}'), '足迹仍静默吞错')
})
t('帮助反馈页：提交+我的反馈状态回复+空态失败', () => {
  assert(hf.includes("api.post('/feedback'"), '不能提交反馈')
  assert(hf.includes("api.get('/feedback/mine'"), '未接我的反馈')
  assert(hf.includes('待处理') && hf.includes('已处理') && hf.includes('f.reply'), '状态/回复未展示')
  assert(hf.includes('还没有提交过反馈') && hf.includes('我的反馈没加载出来'), '空态/失败未明说')
  assert(router.includes('/zhiyu/help-feedback'), '无路由')
  assert(menu.includes('帮助与反馈'), '菜单无入口')
})
t('管理员能写回复', () => {
  assert(admin.includes('保存回复并标已处理') && admin.includes('fbReply'), '后台无回复框')
})
console.log(pass + ' passed')
