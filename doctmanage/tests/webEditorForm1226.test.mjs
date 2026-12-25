// 2026-12-26 网页版编辑器形态组：默认单栏不露源码 / 表格插入 / 公式·封面·AI修改整页 / AI总结跟滚
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { shouldShowSource, buildTableHtml, alignSeparator, isNearBottom } from '../src/utils/webEditorForm.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('默认单栏渲染：没选过绝不露源码，只有用户主动选过分栏才记住', () => {
  assert.equal(shouldShowSource(null), false, '没选过 → 单栏（宽屏也不许默认分栏露源码）')
  assert.equal(shouldShowSource('0'), false)
  assert.equal(shouldShowSource('1'), true, '用户主动开过分栏 → 记住')
  const s = read('src/views/EditNote.vue')
  assert.ok(!s.includes('pref === \'0\' ? false : wide'), '不许再有宽屏默认分栏')
  assert.ok(s.includes('shouldShowSource(splitPref())'), 'initSplit 走统一口径')
})

test('表格插入：行列/对齐/首列加粗生成可编辑表格，对齐能落回 markdown', () => {
  const html = buildTableHtml({ rows: 3, cols: 2, align: 'center', boldFirstCol: true })
  assert.ok(html.includes('<table'), '生成 table')
  assert.equal((html.match(/<tr>/g) || []).length, 3, '3 行（含表头）')
  assert.equal((html.match(/<th[ >]/g) || []).length, 2, '2 列表头')
  assert.ok(html.includes('text-align:center'), '对齐写进单元格')
  assert.ok(html.includes('<strong>'), '首列加粗')
  assert.equal(alignSeparator('left'), '---')
  assert.equal(alignSeparator('center'), ':---:')
  assert.equal(alignSeparator('right'), '---:')
  const s = read('src/views/EditNote.vue')
  assert.ok(s.includes('插入表格'), '工具栏要有表格入口')
  assert.ok(s.includes('alignSeparator'), '表格转 markdown 要保留对齐')
})

test('工具栏：桌面「更多」收进下拉不再全摊开，单栏正文限宽居中', () => {
  const s = read('src/views/EditNote.vue')
  assert.ok(!s.includes('.tb-more { display: contents; }'), '桌面不许把更多按钮全摊开占多行')
  assert.ok(s.includes('.editor-cols.single .preview-area'), '单栏限宽居中，按钮不悬空、正文行长可读')
})

test('公式/封面/AI修改/表格：整页子页填东西，不再大弹窗塞表单', () => {
  const s = read('src/views/EditNote.vue')
  assert.ok(!s.includes('modal-mask'), '编辑页不许再有弹窗填表单')
  for (const t of ['编辑公式', '设置封面', 'AI 修改', '插入表格']) {
    assert.ok(s.includes(t), '要有整页：' + t)
  }
  assert.ok(s.includes('subpage'), '走整页子页形态')
  assert.ok(s.includes('eqPreviewHtml'), '公式页要有实时渲染预览')
})

test('AI总结：生成中光标 + 面板自动跟滚，用户上滑看旧内容不强拽', () => {
  assert.equal(isNearBottom({ scrollTop: 900, scrollHeight: 1000, clientHeight: 100 }), true, '贴底 → 跟滚')
  assert.equal(isNearBottom({ scrollTop: 100, scrollHeight: 1000, clientHeight: 100 }), false, '上滑看旧内容 → 不强拽')
  assert.equal(isNearBottom({ scrollTop: 0, scrollHeight: 80, clientHeight: 100 }), true, '内容没满一屏 → 跟滚')
  const s = read('src/views/NoteReader.vue')
  assert.ok(s.includes('summary-caret'), '生成中要有光标')
  assert.ok(s.includes('isNearBottom'), '跟滚要判断用户是否上滑')
  assert.ok(s.includes('summaryBodyRef'), '面板要能自动滚到底')
})
