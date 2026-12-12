import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { flattenFolders, scopeSummary, toggleFolderId, normalizeSelected, scopePayload, isScopeDirty } from '../src/utils/webMcpScope.js'

const tree = [
  { id: 1, name: '学习', children: [{ id: 2, name: '数学', children: [{ id: 3, name: '几何' }] }, { id: 4, name: '英语' }] },
  { id: 5, name: '生活' },
]

test('文件夹树拍平带缩进层级，子文件夹紧跟父级', () => {
  assert.deepEqual(flattenFolders(tree), [
    { id: 1, name: '学习', depth: 0 },
    { id: 2, name: '数学', depth: 1 },
    { id: 3, name: '几何', depth: 2 },
    { id: 4, name: '英语', depth: 1 },
    { id: 5, name: '生活', depth: 0 },
  ])
  assert.deepEqual(flattenFolders(null), [])
  assert.deepEqual(flattenFolders([{ name: '无编号' }, { id: 'x', name: '坏编号' }]), [])
})

test('一个不勾就是全部文件夹，勾了明说只看哪几个', () => {
  const flat = flattenFolders(tree)
  assert.equal(scopeSummary([], flat), '能看全部文件夹')
  assert.equal(scopeSummary(null, flat), '能看全部文件夹')
  assert.equal(scopeSummary([2, 5], flat), '只看 2 个文件夹：数学、生活')
  // 文件夹已删、编号对不上时也如实说个数，不装作全部
  assert.equal(scopeSummary([99], flat), '只看 1 个文件夹')
})

test('勾选切换不改原数组，保存载荷走既有 folder_ids', () => {
  const sel = [2]
  assert.deepEqual(toggleFolderId(sel, 5), [2, 5])
  assert.deepEqual(toggleFolderId(sel, 2), [])
  assert.deepEqual(sel, [2])
  assert.deepEqual(scopePayload([5, 2, 2]), { folder_ids: [5, 2] })
  assert.deepEqual(scopePayload([]), { folder_ids: [] })
})

test('已选编号按文件夹顺序归一，删掉的夹不带进保存', () => {
  const flat = flattenFolders(tree)
  assert.deepEqual(normalizeSelected([5, 99, 2, 2], flat), [2, 5])
  assert.deepEqual(normalizeSelected(null, flat), [])
  assert.equal(isScopeDirty([2, 5], [5, 2]), false)
  assert.equal(isScopeDirty([], []), false)
  assert.equal(isScopeDirty([2], []), true)
})

test('MCP 页有整区勾选入口：不弹窗、保存真调 PATCH、失败明说', () => {
  const vue = readFileSync(new URL('../src/views/McpManage.vue', import.meta.url), 'utf8')
  assert.match(vue, /能看哪些文件夹/)
  assert.match(vue, /一个不勾，就是能看全部文件夹/)
  assert.match(vue, /子文件夹要单独勾/)
  assert.match(vue, /api\.patch\('\/mcp\/clients\/'\+c\.id,scopePayload\(/)
  assert.match(vue, /保存失败/)
  assert.match(vue, /api\.get\('\/folders'\)/)
  // 范围勾选不许塞进弹窗
  assert.doesNotMatch(vue, /el-dialog|ElMessageBox\.prompt/)
})

test('新建接入当场选范围：载荷带 folder_ids，一个不勾=全部', async () => {
  const { createPayload } = await import('../src/utils/webMcpScope.js')
  assert.deepEqual(createPayload(' 我的电脑 ', 90, [2, 5, 2]),
    { name: '我的电脑', expires_days: 90, folder_ids: [2, 5] })
  assert.deepEqual(createPayload('', null, []),
    { name: '默认', expires_days: null, folder_ids: [] })
  const vue = readFileSync(new URL('../src/views/McpManage.vue', import.meta.url), 'utf8')
  assert.match(vue, /新建时就能限定|建之前先勾/)
  assert.match(vue, /createPayload\(name\.value,days\.value,createSel\.value\)/)
  assert.match(vue, /createSel=toggleFolderId\(createSel,f\.id\)/)
})
