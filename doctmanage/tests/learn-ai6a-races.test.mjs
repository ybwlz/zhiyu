// 网页学习六走 A（2027-01-02）：慢响应串题/串筛选、假成功与卡死守卫。
// ①题库判分/补打分途中再抽一轮或重做错题，旧结果不许落到新队列同序号题。
// ②评分标准生成/上传/确认途中切题，旧标准不许盖新题面板、确认不串 aid。
// ③公开合集加载更多被新搜索作废后，loading 必须复位不卡死。
// ④错题/闪卡删后补位：筛选已变不许把旧筛选条目拼进新列表。
// ⑤闪卡全部列表切分组/搜索竞态守卫；AI 抽卡失败不毁未收草稿。
// ⑥复习队列错误文案认 error.message，不漏 [object Object]。
// ⑦专注到点自动结束被 busy 挡下后要能重试；旧 restore 不许清掉新开始的专注。
// ⑧计划切筛选竞态守卫；保存关联/编辑不关掉另一计划的面板。
// ⑨成就一键领取 already_claimed 也算已处理，不静默/不虚报剩余。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const q = read('src/views/Questions.vue')
const fc = read('src/views/Flashcards.vue')
const rv = read('src/views/Review.vue')
const fo = read('src/views/Focus.vue')
const pl = read('src/views/Plans.vue')
const ac = read('src/views/Achievements.vue')

t('题库判分：队列已换则旧结果不落新题', () => {
  assert(q.includes('const atQueue = queue.value'), 'postAttempt 应捕获提交时的队列')
  assert(/queue\.value === atQueue && queue\.value\[atIdx\]\?\.id === qid/.test(q), '回填前应核对队列与题 id')
})
t('题库补打分：队列已换不回填', () => {
  assert(/gradePendingAttempt\(aid, atIdx, atQueue/.test(q) || q.includes('atQueue'), '补打分应带队列守卫')
})
t('评分标准：生成/上传/确认认题与面板序号', () => {
  assert((q.match(/seq !== rubricSeq/g) || []).length >= 4, '生成/上传/确认回填都应核对 rubricSeq')
})
t('公开合集加载更多：作废后 loading 复位', () => {
  const seg = q.slice(q.indexOf('async function loadMorePublicSeries'), q.indexOf('const genDifficulty'))
  assert(/finally\s*\{[^}]*pubMoreLoading\.value = false/.test(seg), '应 finally 复位 pubMoreLoading')
})
t('错题补位：筛选签名变了不拼旧条目', () => {
  const seg = q.slice(q.indexOf('async function backfillWrongAfterRemove'), q.indexOf('async function wrongAction'))
  assert(seg.includes('sig') && /sig !==/.test(seg), '补位应捕获并核对筛选签名')
})
t('闪卡列表：切分组/搜索/加载更多竞态守卫', () => {
  assert(fc.includes('let listSeq'), 'loadAll 应有序号守卫')
  assert(/seq !== listSeq/.test(fc), '旧响应不许盖新列表')
})
t('闪卡补位：筛选签名变了不拼旧卡', () => {
  const seg = fc.slice(fc.indexOf('async function backfillAfterRemove'), fc.indexOf('async function del'))
  assert(seg.includes('sig') && /sig !==/.test(seg), '补位应核对已提交筛选签名')
})
t('闪卡 AI 抽卡：失败不毁未收草稿', () => {
  const seg = fc.slice(fc.indexOf('async function startGenerate'), fc.indexOf('async function saveGenDrafts'))
  assert(!/genBusy\.value = true; genError\.value = ''; genDrafts\.value = \[\]/.test(seg), '请求前不许先清草稿')
})
t('复习队列：错误文案认 message', () => {
  assert(rv.includes('error?.message'), 'error 为对象时应取 message')
  assert(!rv.includes("data?.error ||"), '不许把 error 对象直接当文案')
})
t('专注：自动结束被 busy 挡下可重试', () => {
  assert(!/if\(s<=0&&!autoFinishTried\)\{autoFinishTried=true;finish/.test(fo), 'busy 时不许先置 autoFinishTried')
  assert(/!busy\.value/.test(fo.slice(fo.indexOf('function tick'), fo.indexOf('async function start'))), 'tick 应等 busy 空闲再自动结束')
})
t('专注：旧 restore 不清新会话、旧 load 不盖新数据', () => {
  assert(fo.includes('loadSeq'), 'load/restore 应有序号守卫')
})
t('计划：切筛选竞态守卫', () => {
  assert(pl.includes('let loadSeq') && /seq !== loadSeq/.test(pl), '旧筛选响应不许盖新列表')
})
t('计划：保存不关另一计划面板', () => {
  const sd = pl.slice(pl.indexOf('async function saveDocs'))
  assert(sd.includes('if (docsOpenId.value === p.id) docsOpenId.value = null'), 'saveDocs 只关自己的关联面板')
  const se = pl.slice(pl.indexOf('async function saveEdit'), pl.indexOf('async function del'))
  assert(se.includes('if (editId.value === p.id) editId.value = null'), 'saveEdit 只关自己的编辑面板')
})
t('成就一键领取：already_claimed 算已处理', () => {
  assert(/settled\+\+/.test(ac), '已领过也应计入已处理')
  assert(!/list\.length-done/.test(ac), '剩余数不许把已领过的算进去')
})

console.log(pass + ' passed')
