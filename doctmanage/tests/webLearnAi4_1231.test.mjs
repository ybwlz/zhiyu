// 2026-12-31 网页学习/AI 四走：
// ① 题库横滑翻题不分起点：在选项/输入框/按钮上横滑也翻题，选答案被误翻走。
// ② 评分标准浮窗无竞态守卫：连开两题的标准，旧请求后回来盖新题；关窗后回来又填。
// ③ 出题选笔记列表刷新后已选里留着已删/不可见的 id：计数与 chips 对不上，
//    还会把失效 id 发给后端。闪卡 AI 抽卡选的笔记同病。
// ④ 闪卡打完一批拉下一批失败，点重试把本轮已复习数清零，复习完空态误报没卡。
// ⑤ 复习统计加载失败完成态只说没加载出来，没有重试入口（只能刷新整页）。
// ⑥ 专注热力图每次回前台刷新都重置选中日+滚回最右，用户点的那天被冲掉。
// ⑦ 成就一键领取里已领过的档还算进到账币数、扣可领总数，报假到账。
// ⑧ AI 流式空回答（只有 done/思考）留空气泡；停止/中断文案带字面 \n。
// ⑨ AI 会话连点两个，慢的详情后回来把消息换成旧会话，与当前会话对不上。
// ⑩ AI 记忆输入框允许 300 字，后端只存 200 字，超长被静默截断。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const q = read('src/views/Questions.vue')
const cards = read('src/views/Flashcards.vue')
const review = read('src/views/Review.vue')
const focus = read('src/views/Focus.vue')
const ach = read('src/views/Achievements.vue')
const ai = read('src/components/AIAssistant.vue')
const mem = read('src/views/AiMemory.vue')

test('横滑翻题避开可交互元素', () => {
  const m = q.match(/function swipeStart[\s\S]{0,600}/)
  assert.ok(m)
  assert.match(m[0], /closest\?\.\('button,input,textarea,select,label,a/, '起点在控件上不记滑')
})

test('评分标准浮窗有竞态守卫', () => {
  assert.match(q, /let rubricSeq = 0/)
  const m = q.match(/async function openRubric[\s\S]{0,700}?\n}/)
  assert.ok(m)
  assert.match(m[0], /const seq = \+\+rubricSeq/)
  assert.match(m[0], /if \(seq !== rubricSeq\) return/)
})

test('出题已选笔记随列表刷新清理失效 id', () => {
  const m = q.match(/async function loadGenNotes[\s\S]{0,700}?\n}/)
  assert.ok(m)
  assert.match(m[0], /pickedNotes\.value = pickedNotes\.value\.filter/, '失效已选被剔除')
  const c = cards.match(/async function loadGenNotes[\s\S]{0,700}?\n}/)
  assert.ok(c)
  assert.match(c[0], /genNoteId\.value = null/, '闪卡选的笔记没了就清掉')
})

test('闪卡下一批失败重试不清本轮已复习数', () => {
  assert.match(cards, /function reload\(\) \{[^}]*loadDue\(doneCount\.value > 0\)/)
})

test('复习统计失败有重试入口', () => {
  assert.match(review, /!statsKnown[\s\S]{0,300}@click="loadStats"/, '统计没回来能单独重试')
})

test('专注热力图刷新不重置用户选中日', () => {
  const m = focus.match(/function heatInit\(\)\{[\s\S]{0,700}/)
  assert.ok(m)
  assert.match(m[0], /heatSel\.value && days\.some/, '已有选中且还在数据里就保留')
})

test('成就已领过的档不算到账币数', () => {
  const m = ach.match(/function applyClaim[\s\S]{0,400}/)
  assert.ok(m)
  assert.match(m[0], /already_claimed/, '已领不重复扣可领总数')
  const all = ach.match(/async function claimAll[\s\S]{0,800}/)
  assert.ok(all)
  assert.match(all[0], /if \(!r\?\.already_claimed\) \{ done\+\+; coins \+=/, '一键领取只数真到账的')
})

test('AI 空流式回答不明说留空气泡，停止文案无字面反斜杠 n', () => {
  assert.match(ai, /!assistantMsg\.content\.trim\(\) && !assistantMsg\.draft/, '空回答兜底文案')
  assert.doesNotMatch(ai, /\\\\n\\\\n（已停止）/, '停止文案不带字面 \\n')
  assert.doesNotMatch(ai, /\\\\n\\\\n（回答中断/, '中断文案不带字面 \\n')
})

test('AI 切会话慢详情不盖当前会话', () => {
  const m = ai.match(/const switchSession = async[\s\S]{0,700}?\n\}/)
  assert.ok(m)
  assert.match(m[0], /if \(currentSessionId\.value !== id\) return/, '回来时已切走就不换消息')
})

test('AI 记忆输入上限与后端 200 字一致', () => {
  assert.doesNotMatch(mem, /maxlength="300"/)
  assert.match(mem, /maxlength="200"/)
})

test('AI 破坏性工具确认事件网页端有接', () => {
  assert.match(ai, /obj\.confirm_required/, '流式分发认 confirm_required')
  assert.match(ai, /\/ai\/tool-confirm/, '确认/取消调 tool-confirm')
  assert.match(ai, /confirmTool\(m, true\)/, '有确认按钮')
  assert.match(ai, /confirmTool\(m, false\)/, '有取消按钮')
})

test('AI 出题草稿事件网页端有接且能收进题库', () => {
  assert.match(ai, /obj\.question_drafts/, '流式分发认 question_drafts')
  assert.match(ai, /saveQuestionDrafts\(m\)/, '有收进题库按钮')
  assert.match(ai, /api\.post\('\/questions'/, '逐条入库')
})

test('AI 长问题不被 500 字上限误杀，后端错误透传', () => {
  const be = fs.readFileSync(new URL('../../backend/routes/ai_routes.py', import.meta.url), 'utf8')
  assert.match(be, /len\(question\) > 4000/, '上限与就题问 AI 预填 4000 对齐')
  assert.match(ai, /err\.error/, '!ok 时透传后端人话错误')
})
