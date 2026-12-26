// 2026-12-26 网页版书房批量整理 + 导入/上传/AI构建改整页
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const exists = p => fs.existsSync(new URL('../' + p, import.meta.url))

test('批量整理是整页路由，不是弹窗；书房有入口', () => {
  const r = read('src/router/index.js')
  assert.ok(r.includes('/zhiyu/admin/batch'), '缺批量整理路由')
  assert.ok(exists('src/views/StudyBatch.vue'), '缺批量整理页')
  const a = read('src/views/Admin.vue')
  assert.ok(a.includes('批量整理') && a.includes('/zhiyu/admin/batch'), '书房应有批量整理入口')
})

test('导入/上传/AI构建改整页，书房不再有这三个弹窗', () => {
  const r = read('src/router/index.js')
  assert.ok(r.includes('/zhiyu/admin/import'), '缺导入页路由')
  assert.ok(exists('src/views/StudyImport.vue'), '缺导入/上传页')
  const a = read('src/views/Admin.vue')
  assert.ok(!a.includes('uploadOpen') && !a.includes('importOpen') && !a.includes('aiOpen'), '书房不应再有导入/上传/AI弹窗状态')
  assert.ok(a.includes('/zhiyu/admin/import'), '书房入口应跳整页')
})

test('科目不写死「数学」：默认不填或记住上次', () => {
  const a = read('src/views/Admin.vue')
  assert.ok(!/uploadType: '数学'|importType: '数学'|aiType: '数学'/.test(a), '书房科目不应写死数学')
  const p = read('src/views/StudyImport.vue')
  assert.ok(!/type: '数学'|Type = ref\('数学'\)|ref\('数学'\)/.test(p), '导入页科目不应写死数学')
  assert.ok(p.includes('zhiyu_last_subject'), '应记住上次填的科目')
})

test('批量逻辑：本就在目标文件夹的跳过、失败只剩没成的、全选只选看到的', async () => {
  const m = await import('../src/utils/studyBatch.js')
  const docs = [
    { id: 1, title: '甲', folder_id: 5 },
    { id: 2, title: '乙', folder_id: null },
    { id: 3, title: '丙', folder_id: 5 },
  ]
  const plan = m.planMove(docs, [1, 2, 3], 5)
  assert.deepEqual(plan.skip.map(d => d.id), [1, 3], '已在目标文件夹应跳过')
  assert.deepEqual(plan.move.map(d => d.id), [2])
  // 部分失败：勾选只剩没成的
  assert.deepEqual(m.remainingSelection([1, 2, 3], [2]), [2])
  // 全选看到的：只加当前可见，不动不可见的已选
  assert.deepEqual([...m.selectVisible(new Set([9]), docs)].sort(), [1, 2, 3, 9])
  assert.deepEqual([...m.clearSelection()], [])
})

test('批量页：搜索/全选看到的/清空/没勾禁用明说/进度第几篇/回收站30天/失败留页重试', () => {
  const p = read('src/views/StudyBatch.vue')
  for (const s of ['全选看到的', '清空', '先勾选', '第', '30 天', '只重试没成的', '本就在', '加载失败', '没有找到', '还没有笔记'])
    assert.ok(p.includes(s), '批量页缺：' + s)
  assert.ok(p.includes('/move') && p.includes("api.delete('/docs/'"), '应逐篇调现有真接口')
})

test('导入页：格式与大小上限明说、失败留页只重试没成的、成功去处明说', () => {
  const p = read('src/views/StudyImport.vue')
  for (const s of ['20MB', '2MB', '5MB', '只重试没成的', '去书房', '继续编辑'])
    assert.ok(p.includes(s), '导入页缺：' + s)
})
