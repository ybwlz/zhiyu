import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  normalizeSessions, sessionSummary, sessionWhen, durationLabel,
  normalizeDetailItems, verdictLabel, givenLabel, inkNote,
  examHistoryErrorMsg,
} from '../src/utils/webExamHistory.js'

const s = { session_id: 3, created_at: 1765540800, total_count: 10, answered_count: 8, correct_count: 6, graded_count: 7, duration_sec: 754 }

test('列表只认合法场次并明说题数答对用时', () => {
  assert.equal(normalizeSessions({ items: [s, { session_id: 0 }, null] }).length, 1)
  assert.deepEqual(normalizeSessions(null), [])
  assert.match(sessionSummary(s), /共 10 题/)
  assert.match(sessionSummary(s), /答了 8 题/)
  assert.match(sessionSummary(s), /答对 6 题/)
  assert.match(sessionWhen(s), /2025-12-12/)
  assert.equal(durationLabel(754), '用时 12 分 34 秒')
  assert.equal(durationLabel(45), '用时 45 秒')
  assert.equal(durationLabel(0), '用时不到 1 秒')
})

test('逐题回看：判分/作答/手写明说在 App 看', () => {
  const items = normalizeDetailItems({ items: [
    { attempt_id: 1, stem: '1+1', qtype: 'single', given_answer: 'B', answer: 'A', correct: false },
    { attempt_id: 2, stem: null, qtype: null, given_answer: { self_rated: true }, correct: true, has_ink: true, ai_score: 8, ai_comment: '思路对' },
    { attempt_id: 3, stem: '简答', qtype: 'essay', given_answer: null, correct: null, has_ink: true },
    null,
  ] })
  assert.equal(items.length, 3)
  assert.equal(verdictLabel(items[0]), '答错了')
  assert.equal(verdictLabel(items[1]), '答对了')
  assert.equal(verdictLabel(items[2]), '还没判分')
  assert.equal(givenLabel(items[0]), 'B')
  assert.match(givenLabel(items[1]), /自评答对/)
  assert.match(givenLabel(items[2]), /没写文字作答/)
  assert.match(inkNote(items[1]), /手写.*App/)
  assert.equal(inkNote(items[0]), '')
})

test('加载失败人话可重试，404 明说不存在', () => {
  assert.match(examHistoryErrorMsg(404, ''), /不存在/)
  assert.match(examHistoryErrorMsg(500, 'boom'), /没加载出来.*重试/)
  assert.match(examHistoryErrorMsg(0, ''), /没加载出来.*重试/)
})
