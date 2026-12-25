// 2026-12-26 网页导出/任务/合集详情走查
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('导出文件名：非法字符清洗、模式后缀、空标题兜底（与 App/后端同口径）', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.equal(u.exportFilename('a/b:c？d', 'docx', 'article'), 'abcd.docx')
  assert.equal(u.exportFilename('讲义', 'pdf', 'split'), '讲义（文章+手写）.pdf')
  assert.equal(u.exportFilename('讲义', 'docx', 'ink'), '讲义（仅手写）.docx')
  assert.equal(u.exportFilename('  ', 'md', 'article'), '未命名笔记.md')
  assert.equal(u.exportModeAllowed('pptx', 'split'), false)
  assert.equal(u.exportModeAllowed('md', 'ink'), false)
  assert.equal(u.exportModeAllowed('pdf', 'split'), true)
})

test('本地任务记录：坏 JSON 不白屏，上次没跑完的标失败可重试', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.deepEqual(u.parseLocalTasks('{坏了'), [])
  assert.deepEqual(u.parseLocalTasks('{"a":1}'), [])
  const rows = u.parseLocalTasks(JSON.stringify([
    { id: '1', kind: 'export', status: 'running', docId: 9, fmt: 'pdf', mode: 'article', title: '导出《x》' },
    { id: '2', kind: 'export', status: 'done', docId: 8, fmt: 'docx', title: '导出《y》' },
  ]))
  assert.equal(rows[0].status, 'failed')
  assert.match(rows[0].note, /没导完/)
  assert.equal(rows[1].status, 'done')
})

test('导出失败：blob 里的后端人话要读出来，不只报「导出失败」', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.equal(u.parseExportErrorText('{"error":"笔记正文为空，无法导出"}'), '笔记正文为空，无法导出')
  assert.equal(u.parseExportErrorText('{"error":{"message":"作者未开放下载"}}'), '作者未开放下载')
  assert.equal(u.parseExportErrorText('not json'), '')
})

test('合集分页合并去重；整本加入提示说清新增几篇', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.deepEqual(u.mergeSeriesPage([{ id: 1 }, { id: 2 }], [{ id: 2 }, { id: 3 }]).map(x => x.id), [1, 2, 3])
  assert.match(u.collectToast(0, 29), /已经在阅览室/)
  assert.match(u.collectToast(5, 29), /新增 5 篇/)
})

test('任务中心：导出进队列下载条、可重试/再下载，笔记加载失败不装空', () => {
  const t = read('src/views/TaskCenter.vue')
  assert.ok(t.includes('加入导出队列'), '导出应先进队列而不是点一次堵一次')
  assert.ok(t.includes('重试'), '失败的导出要能重试')
  assert.ok(t.includes('再次下载'), '导好的文件要能在任务中心再下载（文件管理）')
  assert.ok(t.includes('docsError'), '我的笔记加载失败要明说，不能下拉空着装没笔记')
  assert.ok(t.includes('EXPORT_FORMATS') && read('src/utils/webExportSeries.js').includes('Markdown'), '格式应含 Markdown（App 同口径）')
  assert.ok(t.includes('EXPORT_MODES') && read('src/utils/webExportSeries.js').includes('文章+手写'), '应有手写分栏/仅手写模式（后端已支持）')
  assert.ok(t.includes('visibilitychange'), '回前台要自动刷新')
})

test('合集页：列表查看更多、失败不装空、整本加入防连点且有去处', () => {
  const s = read('src/views/Series.vue')
  assert.ok(s.includes('查看更多'), '广场合集超过一页要能查看更多')
  assert.ok(s.includes('listError'), '列表加载失败要明说可重试，不装「还没有合集」')
  assert.ok(s.includes('busyAct'), '整本加入/追更要防连点')
  assert.ok(s.includes('去阅览室'), '整本加入后要有去阅览室的去处')
  assert.ok(s.includes('从第一章开始'), '详情应能直接从第一章开始读')
})

test('广场合集 tab：查看更多 + 失败不装空', () => {
  const s = read('src/views/NotesSquare.vue')
  assert.ok(s.includes('loadMoreSeries'), '广场合集 tab 应接后端分页')
  assert.ok(s.includes('seriesError'), '合集加载失败要明说可重试，不装「还没有合集」')
})
