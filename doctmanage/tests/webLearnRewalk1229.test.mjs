// 2026-12-29 网页学习题库闪卡复走 + 管理员小瑕疵
// 核真：后端出题已支持 note_ids 多选/11 题型/description/scope、评分标准
// rubric 全套、主观题 ai_grade 两步打分，网页只接了主题+数量、题型只认
// 旧四种、主观题只能自评、评分标准零入口、就题问 AI 无入口。
// 管理员：知屿币表单选用户无标签与数量/备注错位；备案长占位在窄屏截断。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const q = read('src/views/Questions.vue')
const sync2 = read('src/utils/webSync2.js')
const ap = read('src/views/AdminPanel.vue')
const ai = read('src/components/AIAssistant.vue')

t('题型认全 11 种，判断题答案显示对/错', () => {
  for (const k of ['judge', 'discussion', 'calculation', 'proof', 'material', 'translation', 'outline'])
    assert(sync2.includes(k + ':'), '缺题型 ' + k)
  assert(/judge/.test(sync2) && sync2.includes("'对'"), 'judge 答案未显示对/错')
})

t('AI 出题可按笔记多选可搜（note_ids，最多 10 篇明说）', () => {
  assert(q.includes('note_ids'), '未传 note_ids')
  assert(q.includes("scope: 'mine'") || q.includes('scope=mine'), '未拉我的笔记')
  assert(q.includes('noteQuery'), '笔记不可搜')
  assert(q.includes('最多选 10 篇'), '未明说上限')
})

t('AI 出题可选题型/补充描述/搜索范围/难度', () => {
  assert(q.includes('genQtypes'), '无题型选择')
  assert(q.includes('description'), '无补充描述')
  assert(q.includes('my_notes'), '无搜索范围 my_notes')
  assert(q.includes('difficulty'), '无难度')
})

t('出题草稿一题一页翻看，依据来源明说', () => {
  assert(q.includes('draftIdx'), '草稿不是一题一页')
  assert(q.includes('genBasis'), '未显示依据来源')
})

t('主观题能写答案让 AI 按评分标准判分，标准可看可确认', () => {
  assert(q.includes('aiGrade') && sync2.includes('ai_grade: true'), '未接 ai_grade')
  assert(q.includes('/rubric'), '评分标准无入口')
  assert(q.includes('rubric_required'), '未处理先确认标准再打分')
  assert(q.includes('/ai-grade'), '确认后未补打分')
})

t('判断题有对/错作答', () => {
  assert(q.includes("'judge'") && q.includes('这句话对'), '判断题无作答形态')
})

t('就题问 AI 质疑入口，AI 页接预填问题', () => {
  assert(q.includes('问 AI 这道题'), '无问 AI 入口')
  assert(q.includes('/zhiyu/ai?ask='), '未带题跳 AI 页')
  assert(ai.includes('route.query.ask'), 'AI 页不接 ask 预填')
})

t('管理员知屿币表单选用户有标签与数量备注对齐', () => {
  assert(/ap-field[^>]*><span>选用户/.test(ap) || ap.includes('coin-user-field'), '选用户无标签')
})

t('备案占位短句不截断，长说明进提示行', () => {
  assert(!ap.includes('placeholder="一般留空即可：自动用备案号跳官方查询页"'), '公安链接长占位仍在')
  assert(!ap.includes('placeholder="如：https://beian.miit.gov.cn/（留空用默认）"'), 'ICP 链接长占位仍在')
  assert(/\.form-row \.ap-input \{[^}]*min-width: 0/.test(ap), '输入框 min-width 未放开')
})
t('闪卡库可搜问题/答案/分组', () => {
  const fc = read('src/views/Flashcards.vue')
  assert(fc.includes('cardQuery') && fc.includes('params.q'), '闪卡无搜索')
})
console.log(pass + ' passed')
