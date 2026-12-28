// 2026-12-26 官网/网页版/管理员后台第一批回归测试（无前端测试框架，用源码断言+构建+截图兜底）
// 每条对应一个真实走查问题：下载 404、后台守卫缺失、官网挂 AI 球、后台静默失败等。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const dl = read('src/views/Download.vue')
// a471d44 起版本/校验和逻辑抽到 utils/downloads.js（三页共用唯一来源），
// 断言跟着真实实现走：工具读 version.json/apk_url/顶层文件名键，下载页真接上。
const dlUtil = read('src/utils/downloads.js')
t('下载页安卓链接不写死已 404 的 zhiyu-android.apk', () => assert(!dl.includes('zhiyu-android.apk')))
t('下载页读 version.json 拿真实版本与 apk_url', () => {
  // f4d261d 起工具先校验字段完整性再读 j.apk_url（缺字段抛错走失败明说），
  // 不再是 j?.apk_url 静默取空；断言跟着真实实现走。
  assert(dlUtil.includes("fetchJson('version.json')")); assert(dlUtil.includes('j.apk_url'))
  assert(dlUtil.includes('版本信息不完整'))
  assert(dl.includes('fetchVersionInfo')); assert(dl.includes('j.apkUrl'))
})
t('下载页校验和兼容服务器实际格式（顶层文件名键）', () => {
  assert(dlUtil.includes('j.files || j')); assert(dl.includes('fetchChecksums'))
})

const router = read('src/router/index.js')
t('管理后台路由有登录守卫', () => assert(router.includes("'/zhiyu/admin-panel'") && router.split('need = [')[1].split(']')[0].includes('admin-panel')))

const app = read('src/App.vue')
t('AI 悬浮球/助手只挂应用层且不在管理后台', () => {
  assert(/ToolBall v-if="[^"]*isAppLayer[^"]*isAdminFull/.test(app))
  assert(/AIAssistant v-if="[^"]*isAppLayer[^"]*isAdminFull/.test(app))
})

const ap = read('src/views/AdminPanel.vue')
t('后台模块同步到 URL query（刷新/后退不丢）', () => assert(ap.includes('router.replace') && ap.includes('mod:')))
t('后台批量栏只在有勾选时出现', () => assert((ap.match(/batch-bar" v-if="sel\w+\.count/g) || []).length >= 4))
t('后台加载失败明说并可重试（不静默吞）', () => { assert(ap.includes('loadError')); assert(ap.includes('重新加载')) })
t('后台返回按钮有文字且回应用层', () => { assert(ap.includes('返回应用')); assert(ap.includes("'/zhiyu/learn'")) })
t('笔记管理默认看全部（不只公开）', () => assert(ap.includes("const dVis = ref('')")))
t('后台有模块标题头', () => assert(ap.includes('ap-head')))
t('发通知后刷新历史并清标题', () => { assert(/loadNoticeHistory\(1\)/.test(ap)); assert(ap.includes("noticeTitle.value = ''")) })
t('后台不再进门全量预加载所有模块', () => assert(!/loadStats\(\)\s*\n\s*loadUsers\(1\)\s*\n\s*loadDocs\(1\)/.test(ap)))

console.log(`\n${pass} passed`)
