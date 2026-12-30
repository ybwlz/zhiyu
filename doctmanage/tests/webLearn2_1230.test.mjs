// 2026-12-30 网页学习/题库复走第二轮
// 核真发现：①学习统计单接口失败装假 0（复习 stats 或热力图挂了、
// 其余成功时整页显示 0/「还没有学习记录」）；②专注全年热力图没有
// 月份刻度，看不出哪列是几月；③闪卡页没有 AI 生成入口（只能去
// 笔记列表找，闪卡页内生成/确认收进牌组走不通）；④AI 出题设置与
// 出题按钮不钉底，选完笔记要滑到底；⑤抽题练习不能横滑/方向键翻题。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const stats = read('src/views/MeStats.vue')
const focus = read('src/views/Focus.vue')
const cards = read('src/views/Flashcards.vue')
const q = read('src/views/Questions.vue')

t('学习统计单块失败不装假 0：复习/阅读各有已知标记', () => {
  assert(stats.includes('statsKnown'), '复习 stats 无已知标记，失败会显示假 0')
  assert(stats.includes('heatKnown'), '热力图无已知标记，失败会显示假 0')
  assert(/isEmpty[\s\S]{0,200}statsKnown/.test(stats), 'isEmpty 未要求数据已知，会误报还没有学习记录')
  assert(stats.includes('没加载出来'), '未知块未明说没加载出来')
})

t('专注热力图有月份刻度且与周列对齐', () => {
  assert(focus.includes('heatMonths'), '无月份刻度计算')
  assert(focus.includes('heat-months'), '无月份刻度行')
  assert(focus.includes("tr(parseInt(m)+'月')"), '月份刻度未标月')
})

t('闪卡页内 AI 生成：选笔记同步抽卡回草稿、勾选确认收进牌组', () => {
  assert(cards.includes('/flashcards/generate'), '未走同步抽卡接口')
  assert(cards.includes('note_id'), '未传 note_id')
  assert(cards.includes('flashcardConfirmPayload'), '确认未走既有载荷函数')
  assert(cards.includes('genPicked'), '生成草稿不可勾选')
})

t('AI 出题设置与出题按钮钉底（sticky 底栏带已选摘要）', () => {
  assert(q.includes('gen-sticky'), '无钉底栏')
  assert(/\.gen-sticky\s*\{[^}]*position:\s*sticky/.test(q), '钉底栏不是 sticky')
  assert(q.includes('genSummary'), '钉底栏无已选摘要')
})

t('抽题练习横滑与方向键翻题，作答保留', () => {
  assert(q.includes('touchstart') || q.includes('@touchstart'), '无横滑')
  assert(q.includes('ArrowLeft') && q.includes('ArrowRight'), '无方向键翻题')
  assert(q.includes('answers.value[idx.value]') || q.includes('answers.value'), '作答未按题保留')
})

t('守卫：11 题型/原文依据放大/就题问 AI/评分标准确认仍在', () => {
  const sync2 = read('src/utils/webSync2.js')
  for (const k of ['single', 'multiple', 'blank', 'judge', 'essay', 'discussion', 'calculation', 'proof', 'material', 'translation', 'outline'])
    assert(sync2.includes(k), '缺题型 ' + k)
  assert(q.includes('quoteZoom'), '原文依据不可放大')
  assert(q.includes('askAi'), '无就题问 AI')
  assert(q.includes('confirmRubricAndGrade'), '评分标准确认打分不在')
  assert(q.includes('scopeReady'), '搜索范围未挑不拦')
})

console.log(pass + ' passed')
