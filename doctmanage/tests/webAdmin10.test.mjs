// 2026-12-27 管理后台第十刀：逐模块二轮深走
// 核真问题：①搜索/筛选/翻页直调 loadX 不走 runLoad，失败静默无明说（只剩旧列表像没点中），
// 且慢的旧响应会盖新结果、翻页连点跳页；②批量部分失败把勾选全清，失败项没法只重试；
// ③只有用户权限的辅助管理员也能点出发币/设管理员（后端 403 才知道）；
// ④仪表盘可点卡/行是 div，键盘到不了；审核/评论行复选框名字不带对象；
// ⑤长标题/邮箱/评论截断看不全；时间带秒不人话；⑥生成兑换码/保存备案无确认。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const ap = read('src/views/AdminPanel.vue')

t('各模块加载失败明说留旧：loadX 自带失败处理+序号防竞态，不只靠 runLoad', () => {
  assert(ap.includes('bumpLoadSeq') && ap.includes('failLoad'), '无加载序号/失败明说 helper')
  for (const [fn, label] of [['loadUsers', '用户管理'], ['loadDocs', '笔记管理'], ['loadAudits', '审核队列'],
    ['loadComments', '评论管理'], ['loadCoins', '知屿币'], ['loadCodes', '兑换码'],
    ['loadNoticeHistory', '通知'], ['loadFeedback', '意见反馈'], ['loadManagers', '管理员'],
    ['loadDigests', 'AI 摘要'], ['loadAiLogs', 'AI 日志'], ['loadSeries', '合集管理'],
    ['loadCustomPets', '自定义宠物审核'], ['loadAdminLogs', '操作日志']]) {
    const body = ap.slice(ap.indexOf('async function ' + fn), ap.indexOf('async function ' + fn) + 1400)
    assert(body.includes('bumpLoadSeq'), fn + ' 无竞态序号')
    assert(body.includes('failLoad'), fn + ' 失败不明说')
  }
  assert(ap.includes('数据可能不是最新的') || ap.includes('下面是上次'), '失败文案没说清留旧')
})

t('加载中翻页按钮锁定，连点不跳页', () => {
  assert(/:disabled="loading \|\| uPage <= 1"/.test(ap), '用户翻页未锁定')
  assert(/:disabled="loading \|\| logPage >=/.test(ap), '日志翻页未锁定')
})

t('批量部分失败只留失败项勾选，可直接重试', () => {
  assert(ap.includes('keepOnly'), '选择器无 keepOnly')
  assert(/failed/.test(ap.slice(ap.indexOf('async function runBatch'), ap.indexOf('async function runBatch') + 900)), 'runBatch 不回传失败项')
  assert(!/runBatch\(list, '批量封禁'[^)]*selUsers\.clear\(\)/.test(ap), '批量封禁仍全清勾选')
})

t('权限门控：无 coins 权限不摆发币、无 admins 权限不摆设管理员，自己行不摆封禁/取消', () => {
  assert(/v-if="u\.role !== 'admin' && canSee\('coins'\)"[^>]*@click="openCoinFor/.test(ap), '发币未按 coins 权限门控')
  assert(/moreMenu\.user\.role === 'user'[^>]*canSee\('admins'\)/.test(ap), '设管理员未按 admins 权限门控')
  assert(ap.includes('auth.user?.id'), '未识别自己行')
})

t('键盘可达：仪表盘可点卡/行是 button，筛选有 aria-pressed，行复选框带对象名', () => {
  assert(/<button[^>]*class="stat-card warn"/.test(ap), '待审卡不是 button')
  assert(/<button[^>]*class="dash-row clickable"/.test(ap), '最新行不是 button')
  assert(ap.includes('aria-pressed'), '筛选按钮无 aria-pressed')
  assert(ap.includes("$t('选择待审笔记 {title}', { title: a.title"), '审核复选框名字不带标题')
  assert(/\$t\('选择评论 \{text\}'/.test(ap), '评论复选框名字不带内容')
})

t('长文本截断可看全（title）+ 时间不带秒', () => {
  assert(/class="ellipsis" :title="d\.title"/.test(ap), '笔记标题截断看不全')
  assert(/class="ellipsis" :title="u\.email/.test(ap), '邮箱截断看不全')
  assert(ap.includes('fmtTime'), '时间未格式化')
  assert(!/\{\{ [a-z]+\.created_at \}\}/.test(ap), '仍有原始时间戳直显')
})

t('生成兑换码/保存备案先确认写清后果；确认框防连点叠开', () => {
  const gen = ap.slice(ap.indexOf('async function genCodes'), ap.indexOf('async function genCodes') + 900)
  assert(gen.includes('askConfirm'), '生成兑换码无确认')
  const beian = ap.slice(ap.indexOf('async function saveBeian'), ap.indexOf('async function saveBeian') + 900)
  assert(beian.includes('askConfirm'), '保存备案无确认')
  assert(/if \(confirmState\.value\) return/.test(ap), '确认框可叠开')
})
console.log(pass + ' passed')
