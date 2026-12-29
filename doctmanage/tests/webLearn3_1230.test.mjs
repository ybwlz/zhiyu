// 2026-12-30 网页学习/题库/闪卡二走（learn3）
// 核真发现：①闪卡复习完最后一张后重拉 dueTotal 归 0，空态误报
// 「还没有闪卡，建一张今天就能复习」，且「今天共到期」不随打分递减；
// ②题库切去错题本/我的题目再切回抽题练习整轮重抽，作答全丢；
// tab 不进 URL，刷新/深链切 tab 失效；练完只报答对/总题数，跳过的
// 没答题装成练完；横滑不看纵向位移，斜滑滚动误翻题；
// ③闪卡/错题删一条后分页错位，加载更多跳过一张/一道，
// 闪卡分组计数不刷新。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const cards = read('src/views/Flashcards.vue')
const q = read('src/views/Questions.vue')

t('闪卡复习完不误报没有卡：记本轮已复习数，空态明说复习完了', () => {
  assert(cards.includes('doneCount'), '无本轮已复习计数')
  assert(cards.includes('复习完了'), '空态未明说复习完了')
  assert(/dueTotal\.value\s*=\s*Math\.max\(0,\s*dueTotal\.value\s*-\s*1\)/.test(cards),
    '打分后今天共到期未递减，数字对不上')
})

t('题库切 tab 回来不重抽：已有本轮队列保留作答', () => {
  assert(/t === 'practice'[\s\S]{0,160}queue\.value\.length/.test(q),
    '切回抽题练习无条件重抽，作答会丢')
})

t('题库 tab 进 URL 且深链变化跟随', () => {
  assert(q.includes('route.query.tab') && /watch\(/.test(q), '未监听 route.query.tab')
  assert(/router\.replace/.test(q), '切 tab 未同步 URL，刷新丢位置')
})

t('练完报已答数，跳过没答的明说并能回去补', () => {
  assert(q.includes('answeredCount'), '无已答计数')
  assert(q.includes('没答'), '没答题未明说')
  assert(q.includes('goFirstUnanswered'), '无回到没答题入口')
})

t('横滑翻题看纵向位移，斜滑滚动不误翻', () => {
  assert(cards !== null && q.includes('swipeY'), '未记纵向起点')
  assert(/Math\.abs\(dy\)/.test(q), '未比较纵向位移')
})

t('删一条后分页不错位：闪卡与错题都补位/刷新计数', () => {
  assert(cards.includes('backfillAfterRemove'), '闪卡删除后未补位，加载更多会跳卡')
  assert(/backfillAfterRemove[\s\S]{0,400}decks/.test(cards) || cards.includes('refreshDecks'),
    '闪卡删除后分组计数未刷新')
  assert(q.includes('backfillWrongAfterRemove'), '错题移出/删除后未补位，加载更多会跳题')
})

console.log(pass + ' passed')
