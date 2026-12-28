// 2026-12-27 网页管理员后台与官网二轮走查
// 核真：①审核接口不查状态，audit 权限可下架任意笔记、假成功；②仪表盘最新列表被旧筛选污染；
// ③统计含回收站与列表对不上、近7天首日残日；④403 英文直显；⑤辅助管理员预览私密必失败误报网络；
// ⑥直达不重置页码逐页回退、失败横幅串模块、翻页失败页码不回滚；⑦浅色主题主按钮白字对比不足；
// ⑧侧栏尾部折叠下；⑨改权限/空回复标已处理无确认；⑩兑换码有效期英文碎片。
// 官网：⑪首页安卓按钮兜底 /download 带 download 属性把网页当文件下；⑫首页数字失败装 0、
// 登录后私密笔记混入社区数据；⑬更新日志「最新」徽标 ref 没取 .value 永不显示+整页40版全展开；
// ⑭各页共用首页 title；⑮下载页兜底文案不实、校验和失败静默。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')
const home = read('src/views/Home.vue')
const dl = read('src/views/Download.vue')
const cl = read('src/views/Changelog.vue')
const router = read('src/router/index.js')

t('后台错误人话：errText 映射 forbidden/unauthorized/not_found，toast/failLoad 不直显英文码', () => {
  assert(ap.includes('function errText'), '无 errText')
  assert(ap.includes("'forbidden':") || ap.includes('forbidden:'), '未映射 forbidden')
  assert(!/toast\(e\.response\?\.data\?\.error/.test(ap), '仍有 toast 直显 error 码')
  assert(ap.includes('errText(e'), 'failLoad 未走 errText')
})

t('仪表盘最新列表不受旧筛选污染、不动模块页码', () => {
  assert(/loadUsers\(1, \{ clean: true \}\)/.test(ap) && /loadDocs\(1, \{ clean: true \}\)/.test(ap), '仪表盘未用 clean 加载')
})

t('仪表盘直达重置页码', () => {
  const seg = ap.slice(ap.indexOf('function jumpToUser'), ap.indexOf('function jumpToUser') + 700)
  assert(seg.includes('uPage.value = 1') && seg.includes('dPage.value = 1'), '直达未重置页码')
})

t('失败横幅按模块隔离，成功不清别人的失败', () => {
  assert(ap.includes('loadErrorMod'), '无模块隔离')
  assert(/v-if="loadError && loadErrorMod === mod"/.test(ap), '横幅未按当前模块显示')
})

t('翻页失败页码回滚到列表实际页', () => {
  assert(ap.includes('prevPage'), '无页码回滚')
})

t('主按钮文字走对比变量，浅色品牌主题不白字发飘', () => {
  assert(/\.ap-btn \{[^}]*color: var\(--btn-text-contrast/.test(ap), 'ap-btn 未用 --btn-text-contrast')
})

t('侧栏返回应用吸底、选中项滚入视野', () => {
  // 吸底改 flex 列：导航自己滚、返回应用固定在侧栏底，不再 sticky 盖住导航项
  assert(/\.ap-side \{[^}]*flex-direction: column/.test(ap) && /\.ap-nav \{[^}]*overflow-y: auto/.test(ap) && /\.ap-foot \{[^}]*flex: none/.test(ap), 'ap-foot 未吸底')
  assert(ap.includes('scrollIntoView'), '选中项未滚入视野')
})

t('改权限保存前确认、空回复标已处理前确认', () => {
  const sp = ap.slice(ap.indexOf('async function savePerm'), ap.indexOf('async function savePerm') + 1200)
  assert(sp.includes('askConfirm'), 'savePerm 无确认')
  const rf = ap.slice(ap.indexOf('async function replyFeedback'), ap.indexOf('async function replyFeedback') + 1200)
  assert(rf.includes('askConfirm'), '空回复无确认')
})

t('后台预览走管理员预览接口（辅助管理员能看私密待审）', () => {
  assert(ap.includes('/admin/docs/') && ap.includes('/preview'), '预览未走 admin 接口')
  assert(!ap.includes('可能是网络问题'), '预览失败仍误报网络')
})

t('首页安卓按钮：没拿到 APK 地址时不带 download 属性', () => {
  assert(/:download="androidUrl !== '\/download'/.test(home) || home.includes('androidIsApk'), 'download 属性未条件化')
})

t('首页社区数据只算公开笔记、失败不明说装 0', () => {
  assert(home.includes("filter((d) => d.visibility === 'public')") || home.includes('publicDocs'), '未只算公开')
  assert(home.includes('statsFailed'), '失败无状态')
  assert(home.includes('数据没加载出来'), '失败不明说')
})

t('更新日志最新徽标取 .value、默认折叠旧版本', () => {
  assert(cl.includes('canonicalVersion.value'), 'canonicalVersion 未取 .value')
  assert(cl.includes('showAllVersions'), '无折叠')
})

t('路由切换更新 document.title', () => {
  assert(router.includes('document.title'), '未更新 title')
})

t('下载页兜底文案属实、校验和失败明说', () => {
  assert(!dl.includes('上次确认的版本'), '兜底文案仍不实')
  assert(dl.includes('checksumsFailed'), '校验和失败未明说')
})

console.log(pass + ' passed')
