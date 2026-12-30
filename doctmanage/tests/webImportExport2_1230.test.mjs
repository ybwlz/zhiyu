// 2026-12-30 网页导入导出任务中心真路径二走
// 后端已有 classify/async/tasks/convert，网页此前一个没接：
// 手写 PDF 在网页被当文字导入、导入同步干等无阶段、切走回来任务中心
// 对不上账、导入后没有转手写/转文字入口、文案还说扫描不支持图片不跟随。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('导入任务工具：阶段/状态人话、终态判定、分类默认方式', async () => {
  const u = await import('../src/utils/webImportTasks.js')
  assert.equal(u.importTaskDone({ status: 'done' }), true)
  assert.equal(u.importTaskDone({ status: 'failed' }), true)
  assert.equal(u.importTaskDone({ status: 'running' }), false)
  assert.match(u.importTaskLabel({ status: 'running', stage_label: '正在提取手写笔画', progress: 40 }), /手写笔画/)
  assert.match(u.importTaskLabel({ status: 'done', kind: 'handwriting' }), /手写/)
  assert.match(u.importTaskLabel({ status: 'failed', error: '文件损坏' }), /文件损坏/)
  assert.equal(u.classifyDefaultMode({ kind: 'handwriting', default_mode: 'handwriting' }), 'handwriting')
  assert.equal(u.classifyDefaultMode({ kind: 'document' }), 'text')
  assert.equal(u.classifyDefaultMode(null), 'auto')
  assert.match(u.classifyKindLabel({ kind: 'handwriting', reason: '矢量笔画' }), /手写/)
  assert.match(u.classifyKindLabel({ kind: 'scan', reason: '整页图片' }), /扫描/)
  assert.equal(u.convertEndpoint(12, 'handwriting'), '/import/12/convert-to-handwriting')
  assert.equal(u.convertEndpoint(12, 'text'), '/import/12/convert-to-text')
  assert.equal(u.isImportImage('a.PNG'), true)
  assert.equal(u.isImportImage('a.pdf'), false)
})

test('书房导入页：PDF 先分类分流、异步导入轮询阶段、图片可导入、转换入口、文案说真话', () => {
  const s = read('src/views/StudyImport.vue')
  assert.ok(s.includes('/import/classify'), '选 PDF 后要先分类（手写/扫描/文档）')
  assert.ok(s.includes('/import/async'), '导入走异步任务，不同步干等')
  assert.ok(s.includes('/import/tasks/'), '轮询任务阶段进度')
  assert.ok(s.includes('convert-to-handwriting') || s.includes('convertEndpoint'), '导入后有转为手写入口')
  assert.ok(s.includes('convert-to-text') || s.includes('convertEndpoint'), '导入后有转为文字入口')
  assert.ok(s.includes('.png') && s.includes('ink-import'), '图片在导入页可直接导入（走手写/图片管线）')
  assert.ok(!s.includes('扫描版 PDF（无文字层）暂不支持'), '扫描件后端已自动 OCR，文案不许再说不支持')
  assert.ok(!s.includes('文档里的图片暂不跟随导入'), '内嵌图片后端已跟随，文案不许再说不跟随')
  assert.ok(s.includes('直接进书房') || s.includes('不用先选'), '导入直接进书房、不逼选要明说')
})

test('任务中心：服务端导入任务对账（切走回来/换设备看得到）、转换入口、图片导入', () => {
  const t = read('src/views/TaskCenter.vue')
  assert.ok(t.includes("'/import/tasks'") || t.includes('"/import/tasks"'), '任务中心要拉服务端导入任务对账')
  assert.ok(t.includes('/import/async'), '任务中心导入也走异步任务')
  assert.ok(t.includes('convertEndpoint') || t.includes('convert-to-'), '导入完成行有转换入口')
  assert.ok(t.includes('.png'), '任务中心导入 accept 含图片')
  assert.ok(t.includes('stage_label') || t.includes('importTaskLabel'), '显示服务端阶段人话')
})

test('导出选篇一页：搜索勾选格式队列下载条都在（不回退）', () => {
  const t = read('src/views/TaskCenter.vue')
  for (const k of ['docSearch', 'EXPORT_FORMATS', 'enqueueExport', '再次下载', 'export-bar', '全选看到的'])
    assert.ok(t.includes(k), '导出缺 ' + k)
})
