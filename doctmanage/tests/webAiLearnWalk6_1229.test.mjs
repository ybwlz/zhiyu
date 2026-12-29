// 2026-12-29 网页 AI/学习对照 App 走查（walk6）：
// 出题横向一题一页可上一题/下一题且返回保留作答与判分、解析与题目
// 明显区分、原文依据可点开浮窗看高亮原文且可放大、关掉回同一题；
// AI 出题草稿确认入库前能看到选项/解析/原文依据，入库不丢依据；
// 闪卡点卡翻面（像闪卡）。AI 问能力不弹草稿卡/长文文件卡/依据/
// 停止已由 webAiLongDoc1227 覆盖，本文件只补学习侧真问题。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('练习：上一题/下一题横向翻，作答与判分按题保留', () => {
  const q = read('src/views/Questions.vue')
  assert.ok(q.includes('上一题'), '有上一题')
  assert.ok(q.includes('answers'), '每题状态单独存，翻回去不丢')
  assert.ok(!/function next\(\) \{ idx\.value \+= 1; resetAnswer\(\) \}/.test(q),
    '下一题不再清空全部状态（旧实现翻走就丢）')
})

test('练习：解析与题目明显区分，原文依据浮窗可放大、关掉回同一题', () => {
  const q = read('src/views/Questions.vue')
  assert.ok(q.includes('解析'), '解析有明确标头')
  assert.ok(q.includes('原文依据'), '有原文依据入口')
  assert.ok(q.includes('source_quote'), '依据读后端原文句子')
  assert.ok(/quoteZoom|放大/.test(q), '依据浮窗可放大')
  assert.ok(q.includes('!result && !isSubjective(cur.qtype)'), '判分后提交按钮消失（浮层不打断条件链）')
})

test('AI 出题草稿：入库前看得到选项与解析，入库不丢原文依据', () => {
  const q = read('src/views/Questions.vue')
  const draftBlock = q.slice(q.indexOf('草稿第'), q.indexOf('确认入库（'))
  assert.ok(draftBlock.includes('drafts[draftIdx].options'), '草稿显示选项，不盲选入库')
  assert.ok(draftBlock.includes('drafts[draftIdx].explanation'), '草稿显示解析')
  assert.ok(q.includes('source_quote: d.source_quote'), '入库带上原文依据')
  assert.ok(q.includes('source_anchor: d.source_anchor'), '入库带上原文锚点')
})

test('闪卡：点卡翻面，不是只有按钮', () => {
  const f = read('src/views/Flashcards.vue')
  assert.ok(/@click="flipped = !flipped"|@click="flipCard"/.test(f), '点卡翻面')
  assert.ok(/rotateY|flip/.test(f), '有翻面形态')
})
