// 2026-12-27 网页学习工具走查契约：题库/错题/复习/专注失败不装空、
// 操作防连点不假成功；闪卡/学习计划/掌握度网页补最小可用页并接真接口。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const exists = p => fs.existsSync(new URL('../' + p, import.meta.url))

test('题库：抽题/列表加载失败明说可重试，不装没有题', () => {
  const q = read('src/views/Questions.vue')
  assert.ok(q.includes('loadError'), '应有失败态')
  assert.ok(q.includes('没加载出来'), '失败应明说')
  assert.ok(/loadError[\s\S]{0,400}重试/.test(q), '失败态应给重试')
})

test('题库：提交防连点，加载更多失败不跳页可重试', () => {
  const q = read('src/views/Questions.vue')
  assert.ok(q.includes('submitting'), '提交应防连点')
  assert.ok(q.includes('moreError') || q.includes('loadingMore'), '加载更多应有守卫/失败态')
  assert.ok(!q.includes('page.value += 1; loadList(true)'), '失败不许先跳页')
})

test('错题本：可筛选、可重做、可标掌握/移出，删题先确认，空态给去处', () => {
  const q = read('src/views/Questions.vue')
  assert.ok(q.includes('wrongStatus') && q.includes('wrongQtype'), '应有状态/题型筛选')
  assert.ok(q.includes('redoWrong'), '应能重做错题')
  assert.ok(q.includes("'mastered'") && q.includes("'remove'"), '应能标掌握/移出错题本')
  assert.ok(q.includes('confirm') || q.includes('确认删除'), '删题应先确认')
  assert.ok(q.includes('去抽题练习') || q.includes('cta-text'), '空态应给去处')
})

test('题库：按主题 AI 出题，草稿确认才入库，失败留草稿', () => {
  const q = read('src/views/Questions.vue')
  assert.ok(q.includes('/questions/generate'), '应接按主题出题接口')
  assert.ok(q.includes('drafts'), '草稿应先预览')
  assert.ok(q.includes('确认入库') || q.includes('存入题库'), '确认才入库')
})

test('专注：加载失败不装空可重试，结束失败保留会话，操作防连点删前确认', () => {
  const f = read('src/views/Focus.vue')
  assert.ok(f.includes('loadError'), '应有失败态而非还没有记录')
  assert.ok(f.includes('busy'), '操作应防连点')
  assert.ok(!f.includes('session.value=null;\ntry{await api.post'), '结束失败不许先清会话假消失')
  assert.ok(f.includes('confirm') || f.includes('确认删除'), '删除应先确认')
})

test('复习：加载失败不假装今日完成，统计失败不摆假0', () => {
  const r = read('src/views/Review.vue')
  assert.ok(r.includes('loadError'), '应有失败态')
  assert.ok(r.includes('statsKnown') || r.includes('statsError'), '统计没拿到不许摆假数')
})

test('闪卡页：接 due/grade/decks/建卡真接口，失败重试空态给去处', () => {
  assert.ok(exists('src/views/Flashcards.vue'), '网页应有闪卡页')
  const f = read('src/views/Flashcards.vue')
  for (const s of ['/flashcards/due', '/grade', '/flashcards/decks', 'loadError', '重试']) {
    assert.ok(f.includes(s), `闪卡页应含 ${s}`)
  }
})

test('学习计划页：接 plans 真接口可新建/完成/归档，失败重试', () => {
  assert.ok(exists('src/views/Plans.vue'), '网页应有学习计划页')
  const p = read('src/views/Plans.vue')
  for (const s of ['/plans', "'done'", "'archive'", '/${kind}', 'loadError', '重试']) {
    assert.ok(p.includes(s), `计划页应含 ${s}`)
  }
})

test('掌握度页：接 mastery-summary，弱项明说，失败重试空态给去处', () => {
  assert.ok(exists('src/views/Mastery.vue'), '网页应有掌握度页')
  const m = read('src/views/Mastery.vue')
  for (const s of ['mastery-summary', 'loadError', '重试', '待加强']) {
    assert.ok(m.includes(s), `掌握度页应含 ${s}`)
  }
})

test('路由与 Learn 入口：三新页需登录带回跳，Learn 有入口', () => {
  const r = read('src/router/index.js')
  for (const s of ['/zhiyu/flashcards', '/zhiyu/plans', '/zhiyu/mastery']) {
    assert.ok(r.includes(s), `路由应含 ${s}`)
    assert.ok(r.split('need = [')[1]?.includes(s), `${s} 应在需登录名单（游客唤起登录带回跳）`)
  }
  const l = read('src/views/Learn.vue')
  for (const s of ['闪卡', '学习计划', '掌握度', '/zhiyu/flashcards', '/zhiyu/plans', '/zhiyu/mastery']) {
    assert.ok(l.includes(s), `Learn 应含入口 ${s}`)
  }
})
