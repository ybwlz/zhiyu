// 2026-12-29 网页广场合集/系列复走：排行榜不散列章节、切榜竞态、
// 整本已加入状态回显、补章失败重试回原位、合集栏回前台刷新留旧
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('排行榜切榜竞态：响应写回请求时的榜，不串到新榜', () => {
  const s = read('src/views/Rankings.vue')
  const i = s.indexOf('async load()')
  const body = s.slice(i, i + 900)
  assert.ok(body.includes('const key = this.tab'), 'load 要先捕获当前榜 key')
  assert.ok(body.includes('this.cache[key]'), '响应要写回捕获的 key')
  assert.ok(!body.includes('this.cache[this.tab] ='), 'await 后不许再按 this.tab 写缓存')
})

test('合集详情整本已加入状态按章节 in_reading_list 回显，部分加入明说', () => {
  const s = read('src/views/Series.vue')
  assert.ok(s.includes('in_reading_list'), '详情要读后端每章 in_reading_list 算已加入')
  assert.ok(s.includes('collectedCount') || s.includes('已在阅览室'), '部分加入要明说已加入几章')
  assert.ok(!s.includes('collected.value = false\n  try'), '不许每次进详情把已加入状态清掉装没加入')
})

test('作者补章节失败重试带绝对位置回原位，不插到目录最前', () => {
  const s = read('src/views/SeriesEdit.vue')
  assert.ok(s.includes('absPos'), '补章要记绝对位置 absPos 供重试')
  const i = s.indexOf('async function retryFailed')
  assert.ok(s.slice(i, i + 900).includes('absPos') || s.slice(i, i + 900).includes('useAbs') || s.slice(i, i + 900).includes('!isNew.value'),
    'retryFailed 要用绝对位置')
  const m = s.indexOf('function moveEntry')
  assert.ok(!s.slice(m, m + 300).includes("e.status === 'pending'"),
    '移动失败篇也要重编位置，不能只编 pending')
})

test('广场合集栏回前台刷新且失败留旧明说，合集列表刷新不丢已翻页', () => {
  const sq = read('src/views/NotesSquare.vue')
  const i = sq.indexOf('onVisible()')
  assert.ok(sq.slice(i, i + 500).includes('refreshSeries'), '回前台要刷新合集栏/横幅')
  assert.ok(sq.includes('seriesStale'), '合集刷新失败留旧要明说')
  const se = read('src/views/Series.vue')
  assert.ok(se.includes('keepLimit') || se.includes('loadList(true)'),
    '合集列表回前台刷新要保留已翻到的本数')
})

test('合集目录长章节名两行省略不撑爆行', () => {
  const s = read('src/views/Series.vue')
  const i = s.indexOf('.toc-name')
  assert.ok(s.slice(i, i + 260).includes('line-clamp'), 'toc-name 要限行省略')
})
