// 2026-12-27 网页合集整本导出 + zip/文件夹导入 + 整库备份走查
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('zip 导入当场校验：真实限额明说，不支持格式明说', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.equal(typeof u.archiveFileCheck, 'function')
  assert.match(u.archiveFileCheck({ name: 'a.zip', size: 60 * 1024 * 1024 }), /50MB/)
  assert.equal(u.archiveFileCheck({ name: 'a.zip', size: 1024 }), '')
  assert.match(u.archiveFileCheck({ name: 'a.rar', size: 1024 }), /zip/)
  assert.match(u.importFileCheck({ name: 'a.zip', size: 1024 }), /zip|压缩包/)
})

test('合集整本导出入队：防连点重复入队，标题说清整本', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.equal(typeof u.enqueueSeriesExport, 'function')
  const first = u.enqueueSeriesExport([], { id: 7, title: '智能小车' })
  assert.equal(first.added, true)
  assert.match(first.task.title, /整本导出《智能小车》/)
  assert.equal(first.task.seriesId, 7)
  const again = u.enqueueSeriesExport([first.task], { id: 7, title: '智能小车' })
  assert.equal(again.added, false, '排队/导出中的同一本不重复入队')
  const done = { ...first.task, status: 'done' }
  assert.equal(u.enqueueSeriesExport([done], { id: 7, title: '智能小车' }).added, true)
})

test('合集页有整本导出入口，游客唤起登录带回跳', () => {
  const s = read('src/views/Series.vue')
  assert.ok(s.includes('整本导出'), '合集详情应有整本导出')
  assert.ok(s.includes('enqueueSeriesExport'))
  assert.ok(s.includes('/zhiyu/tasks'), '导出进任务中心队列')
})

test('导入页支持 zip 与选文件夹，去处明说，逐篇结果可只重试失败', () => {
  const s = read('src/views/StudyImport.vue')
  assert.ok(s.includes('.zip'), '导入 accept 应含 zip')
  assert.ok(s.includes('webkitdirectory'), '应能选整个文件夹')
  assert.ok(s.includes('/import/archive'))
  assert.ok(s.includes('导入成合集') && s.includes('书房'), '去处要明说')
  assert.ok(s.includes('只重试'), '单篇失败只重试该篇')
})

test('任务中心：合集整本导出、zip 导入、整库备份都在队列里', () => {
  const t = read('src/views/TaskCenter.vue')
  assert.ok(t.includes('/export/backup'), '整库只读备份入口')
  assert.ok(t.includes('seriesId'), '队列要能跑合集整本导出')
  assert.ok(t.includes('.zip'), '任务中心导入也要能选 zip')
  assert.ok(t.includes('恢复'), '恢复做不了要明说，不编假按钮')
})
