// 2027-01-01 网页学习遗留四（前端侧）
// ①我的题目有题干搜索与删除入口；②闪卡/复习打分带幂等键、
// 重试复用；③AI 额度文案不冒充今日额度（终身池说实话）；
// ④新文案有英文。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const q = read('src/views/Questions.vue')
const cards = read('src/views/Flashcards.vue')
const review = read('src/views/Review.vue')
const aiSettings = read('src/views/AiSettings.vue')
const enStudy = read('src/i18n/en-study.js')
const enAi = read('src/i18n/en-ai-utils.js')

t('我的题目：题干搜索框走后端 q 参数，清空可回全量', () => {
  assert(q.includes("v-model=\"mineQuery\""), '无搜索框')
  assert(q.includes('params.q = mineSearched.value'), '搜索未传后端 q')
  assert(q.includes('clearMineSearch'), '无清空搜索')
  assert(q.includes('没搜到题'), '搜不到时无明说空态')
})

t('我的题目：每行可删，走 DELETE 并确认', () => {
  assert(q.includes('@click="deleteMine(q)"'), '我的题目行无删除按钮')
  assert(q.includes('api.delete(`/questions/${q.id}`)'), '删除未走题目删除接口')
  assert(q.includes('删除这道题？题和作答记录一起删，找不回来。'), '删除无确认文案')
})

t('闪卡打分带幂等键且失败重试复用、成功清键', () => {
  assert(cards.includes('client_request_id: pendingGrade.key'), '闪卡打分未带幂等键')
  assert(cards.includes('pendingGrade = null'), '成功后未清键，下一张会串键')
})

t('复习打分带幂等键且失败重试复用、成功清键', () => {
  assert(review.includes('client_request_id: pendingGrade.key'), '复习打分未带幂等键')
  assert(review.includes('pendingGrade = null'), '成功后未清键，下一条会串键')
})

t('AI 额度文案说实话：平台额度不是今日额度', () => {
  assert(!aiSettings.includes('今日额度'), '仍写今日额度（实为终身池）')
  assert(aiSettings.includes('平台额度已用'), '未改平台额度口径')
  assert(enAi.includes('"平台额度已用 ": "Platform quota used: "'), '英文未同步')
})

t('新文案有英文，不漏中文', () => {
  for (const s of ['搜题干', '没搜到题', '没有题干含', '删除这道题？题和作答记录一起删，找不回来。'])
    assert(enStudy.includes(s), 'en-study 缺: ' + s)
})

console.log(pass + ' passed')
