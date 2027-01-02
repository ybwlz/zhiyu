// 2026-12-31 网页学习/AI 三走（learn-ai3，mock 样本 390+1280 亲自看）：
// ① 题库提交判分途中翻到下一题，判分结果落到新题上（result 按当前 idx 写）；
//    确认评分标准补打分同病。
// ② 题库列表/抽题/考试记录无竞态守卫：快速切 tab，旧请求后回来盖新列表。
// ③ AI 出题草稿入库途中还能点「让 AI 出题」换掉 drafts，入库循环存到新草稿；
//    闪卡 AI 抽卡同病。入库途中勾选也还能改。
// ④ 闪卡编辑/删除/AI 收进牌组后今日队列不刷新：已删卡还留在队列里打分必失败，
//    新收的卡进不了今日复习（新建卡已修，这三处漏了）。
// ⑤ 闪卡「加载更多」按输入框现值过滤，不按已提交的搜索词/分组，
//    改字没搜就加载更多会把另一组卡拼进来。
// ⑥ 复习队列统计没加载出来时完成态谎报「今天没有到期的了」；
//    最后一张打完统计还没刷新就报旧的今日已复习数。
// ⑦ AI 思考中能点清空对话：流还在跑，清空后回答写进已丢弃的消息，
//    会话状态与服务端同步打架（新建/切换/删除都已拦，清空漏了）。
// ⑧ 390 英文下题库/闪卡页签换行成整行大按钮；AI 输入框英文占位两行被裁。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const q = read('src/views/Questions.vue')
const cards = read('src/views/Flashcards.vue')
const review = read('src/views/Review.vue')
const ai = read('src/components/AIAssistant.vue')
const enAi = read('src/i18n/en-ai-utils.js')

test('判分结果落回提交的那道题，翻题不串', () => {
  const m = q.match(/async function postAttempt[\s\S]{0,1600}?\n}/)
  assert.ok(m, 'postAttempt 在')
  assert.match(m[0], /const atIdx = idx\.value/, '提交时捕获题号')
  assert.match(m[0], /answers\.value\[atIdx\]/, '结果写回捕获的题，不按当前 idx')
  const c = q.match(/async function confirmRubricAndGrade[\s\S]{0,1200}?\n}/)
  assert.ok(c)
  assert.match(c[0], /const atIdx = idx\.value/, '补打分同样捕获题号')
})

test('题库加载有竞态守卫，旧请求不盖新 tab', () => {
  assert.match(q, /let loadSeq = 0/, '有序号守卫')
  for (const fn of ['loadPractice', 'loadList', 'loadHistory', 'openSession']) {
    const m = q.match(new RegExp('async function ' + fn + '[\\s\\S]{0,1400}?\\n}'))
    assert.ok(m, fn + ' 在')
    assert.match(m[0], /loadSeq/, fn + ' 参与竞态守卫')
  }
})

test('草稿入库与重新生成互斥（题库+闪卡）', () => {
  assert.match(q, /:disabled="generating \|\| savingDrafts/, '入库中不能重新出题换草稿')
  assert.match(q, /:disabled="savingDrafts \|\| generating/, '出题中不能入库')
  assert.match(cards, /:disabled="genBusy \|\| genSaving/, '收进牌组中不能重新抽卡')
  assert.match(cards, /:disabled="genSaving \|\| genBusy/, '抽卡中不能收进牌组')
})

test('闪卡编辑/删除/收进牌组后今日队列失效重拉', () => {
  for (const fn of ['saveEdit', 'del', 'saveGenDrafts']) {
    const m = cards.match(new RegExp('async function ' + fn + '[\\s\\S]{0,1400}?\\n}'))
    assert.ok(m, fn + ' 在')
    assert.match(m[0], /dueLoaded\.value = false/, fn + ' 后今日队列要重拉')
  }
})

test('闪卡加载更多按已提交的搜索词/分组，不按输入框现值', () => {
  const m = cards.match(/async function loadAll[\s\S]{0,1200}?\n}/)
  assert.ok(m)
  assert.match(m[0], /appliedQuery\.value/, '分页用已提交搜索词')
  assert.match(m[0], /appliedDeck\.value/, '分页用已提交分组')
})

test('复习统计没加载出来不谎报没有到期，打完等统计刷新', () => {
  assert.ok(!review.includes(`!statsKnown ? $t('今天没有到期的了')`),
    '统计未知时完成态不能说今天没有到期的了')
  assert.match(review, /await loadStats\(\)/, '加载/打分等统计回来再报数')
})

test('AI 思考中不能清空对话', () => {
  const m = ai.match(/const clearChat = \(\) => \{[\s\S]{0,700}?\n\}/)
  assert.ok(m, 'clearChat 在')
  assert.match(m[0], /thinking\.value/, '思考中直接拦')
  assert.match(ai, /:disabled="thinking" @click="clearChat"/, '按钮也禁用')
})

test('390 英文页签不换行成整行、AI 占位不裁', () => {
  assert.match(q, /\.seg \{[^}]*flex-wrap: nowrap/, '题库页签 390 不换行')
  assert.match(cards, /@media \(max-width: 600px\)[\s\S]{0,300}flex-wrap: nowrap/, '闪卡页签 390 不换行')
  assert.ok(!enAi.includes('Ask me anything about your knowledge base'),
    '英文占位太长，390 两行被裁，缩短')
})
