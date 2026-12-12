import { test } from 'node:test'
import assert from 'node:assert/strict'
import { qtypeLabel, formatAnswer, buildGiven, petStageLabel, seriesMeta } from '../src/utils/webSync2.js'

test('题型中文名', () => {
  assert.equal(qtypeLabel('single'), '单选')
  assert.equal(qtypeLabel('multiple'), '多选')
  assert.equal(qtypeLabel('blank'), '填空')
  assert.equal(qtypeLabel('essay'), '简答')
})
test('答案展示不露英文键', () => {
  assert.equal(formatAnswer('single', 'A'), 'A')
  assert.equal(formatAnswer('multiple', ['A', 'C']), 'A、C')
  assert.equal(formatAnswer('blank', ['北京', '北京市']), '北京 / 北京市')
  assert.equal(formatAnswer('essay', '要点一'), '要点一')
  assert.equal(formatAnswer('single', null), '—')
})
test('作答提交形状对齐后端判分', () => {
  assert.deepEqual(buildGiven('single', { picked: 'B' }), { given_answer: 'B' })
  assert.deepEqual(buildGiven('multiple', { picked: ['C', 'A'] }), { given_answer: ['A', 'C'] })
  assert.deepEqual(buildGiven('blank', { text: ' 北京 ' }), { given_answer: '北京' })
  assert.deepEqual(buildGiven('essay', { selfRated: true }), { self_rated: true })
})
test('宠物阶段与合集小字', () => {
  assert.equal(petStageLabel(1), '幼年')
  assert.equal(petStageLabel(3), '成熟')
  assert.equal(seriesMeta({ chapter_count: 29, author_nickname: 'yao' }), '共 29 篇 · yao')
  assert.equal(seriesMeta({ chapter_count: 0 }), '共 0 篇')
})
