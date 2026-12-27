// 2026-12-27 后端/网页遗留组六（前端核真）
// ①管理员批量选择翻页/搜索被 load 静默 clear，勾了半天翻页全没还没提示
// ②自定义宠物定档价 cpPrice 只在为空时赋值，作者改建议价/他人改定档后刷新仍旧档
// ⑤首页「个科目」是配置卡片数不是真实统计，失败还不显 —
// ⑥下载页首屏先显包内旧版本号+写死 v84 APK，version.json 没回来就能点到旧版；
//   重试竞态慢的旧响应还能盖新响应
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const home = read('src/views/Home.vue')
const dl = read('src/views/Download.vue')

t('批量选择跨页保留：load 不再静默 clear，批量取已选快照', () => {
  assert(!/sel(Users|Docs|Audits|Comments)\.clear\(\)/.test(ap.replace(/@click="sel\w+\.clear\(\)"/g, '')), 'load 里仍静默清选择')
  assert(ap.includes('items:') || ap.includes('items()') || ap.includes('const items'), '选择未存条目快照，跨页批量取不到')
  assert(/selUsers\.items\(\)/.test(ap) && /selDocs\.items\(\)/.test(ap), '批量未用跨页已选')
  assert(ap.includes('翻页保留') || ap.includes('跨页'), '未明说翻页保留选择')
})

t('全选本页只动本页、不清掉别页已选', () => {
  const seg = ap.slice(ap.indexOf('function useSelection'), ap.indexOf('function useSelection') + 1600)
  assert(!/sel\.value = all \? new Set\(\)/.test(seg), 'toggleAll 仍整表清空')
})

t('自定义宠物定档价随服务器刷新（未手动改过时）', () => {
  assert(!/if \(cpPrice\.value\[pet\.id\] == null\)/.test(ap), '仍只在为空时赋值，旧档缓存')
  assert(ap.includes('cpPriceDirty'), '无手动改动标记，刷新会冲掉管理员刚选的档')
  assert(/@change="cpPriceDirty/.test(ap) || ap.includes('markCpPriceDirty'), '下拉改动未标记')
})

t('首页科目数是公开笔记真实科目数，失败显 —', () => {
  assert(!home.includes('subjects.reduce((n, g) => n + g.cards.length'), '仍是配置卡片数')
  assert(/new Set\(docs\.map\(.*type/.test(home), '未按公开笔记 type 去重统计')
  assert(/statsFailed[^}]*'—' : stats\.subjects/.test(home), '科目数失败未显 —')
})

t('下载页首屏不闪旧版：版本未确认前不显旧号、下载不可点', () => {
  assert(!dl.includes('const version = ref(pkg.version)'), '首屏仍先显包内旧版本号')
  assert(!dl.includes("zhiyu-flutter-v84.apk"), '仍写死 v84 旧包')
  assert(dl.includes('infoReady') || dl.includes('infoState'), '无版本确认状态守卫')
  assert(/正在确认最新版本/.test(dl), '未明说正在确认')
})

t('下载页重试竞态：旧响应不盖新响应', () => {
  assert(/loadSeq|infoSeq/.test(dl), '无序号守卫')
})

console.log(pass + ' passed')
