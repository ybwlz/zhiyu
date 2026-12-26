// 2026-12-26 网页合集作者侧/整套上传走查：
// 网页原先只读（空态明说「在手机 App 里编」），建/编辑/整套上传全缺，
// 后端接口齐全（POST/PUT/DELETE /series、PUT items、batch-upload）。
// 对照 App series_edit_page / series_batch_upload_page 形态补齐，
// 填东西用页面不用弹窗。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('纯逻辑：整套上传选文件去重（同名同大小只留一份并明说跳过几份）', async () => {
  const { dedupeUploadFiles } = await import('../src/utils/webSeriesAuthor.js')
  const f = (name, size) => ({ name, size })
  const r = dedupeUploadFiles([f('01.md', 10), f('02.md', 20), f('01.md', 10), f('01.md', 99)])
  assert.equal(r.kept.length, 3)
  assert.equal(r.skipped, 1)
})

test('纯逻辑：章节名默认去扩展名，排序移动不越界', async () => {
  const { chapterTitleFromFilename, moveChapter } = await import('../src/utils/webSeriesAuthor.js')
  assert.equal(chapterTitleFromFilename('第01章 绪论.md'), '第01章 绪论')
  assert.equal(chapterTitleFromFilename('a.b.docx'), 'a.b')
  assert.deepEqual(moveChapter([1, 2, 3], 0, -1), [1, 2, 3])
  assert.deepEqual(moveChapter([1, 2, 3], 2, 1), [1, 2, 3])
  assert.deepEqual(moveChapter([1, 2, 3], 0, 1), [2, 1, 3])
})

test('纯逻辑：选文只列自己公开且未编入的，私密明说不能编', async () => {
  const { pickableDocs } = await import('../src/utils/webSeriesAuthor.js')
  const docs = [
    { id: 1, title: '公开未编', visibility: 'public' },
    { id: 2, title: '私密', visibility: 'private' },
    { id: 3, title: '已编入', visibility: 'public' },
  ]
  const r = pickableDocs(docs, [3])
  assert.deepEqual(r.pickable.map(d => d.id), [1])
  assert.equal(r.privateCount, 1)
})

test('纯逻辑：我的合集计数分公开/未公开，不摆假 0', async () => {
  const { mineSeriesMeta } = await import('../src/utils/webSeriesAuthor.js')
  assert.equal(mineSeriesMeta({ chapter_count: 29, public_count: 27 }), '共 29 篇 · 2 篇未公开')
  assert.equal(mineSeriesMeta({ chapter_count: 3, public_count: 3 }), '共 3 篇')
  assert.equal(mineSeriesMeta({ chapter_count: 0, public_count: 0 }), '还没有章节')
  assert.equal(mineSeriesMeta({}), '还没有章节')
})

test('纯逻辑：批量结果逐篇合并，失败篇带原位重试', async () => {
  const { mergeBatchResults, failedEntries } = await import('../src/utils/webSeriesAuthor.js')
  const entries = [
    { uploadKey: 'k1', filename: 'a.md', title: '甲', position: 0, status: 'pending' },
    { uploadKey: 'k2', filename: 'b.md', title: '乙', position: 1, status: 'pending' },
  ]
  const merged = mergeBatchResults(entries, [
    { upload_key: 'k1', status: 'created', doc_id: 11 },
    { upload_key: 'k2', status: 'failed', error: '文件损坏' },
  ])
  assert.equal(merged[0].status, 'created')
  assert.equal(merged[1].status, 'failed')
  assert.equal(merged[1].error, '文件损坏')
  assert.deepEqual(failedEntries(merged).map(e => e.uploadKey), ['k2'])
})

test('作者侧页面存在：新建两种方式/编辑/补章/删合集明说文章不删', () => {
  const p = read('src/views/SeriesEdit.vue')
  assert.ok(p.includes('/series/batch-upload'), '整套上传接后端 batch-upload')
  assert.ok(p.includes('insert_at_positions'), '失败篇重试回原位')
  assert.ok(p.includes('重试没传好的'), '单篇失败只重试该篇')
  assert.ok(p.includes('/items'), '编目接 PUT items')
  assert.ok(p.includes('文章本身不会被删'), '删合集明说文章不动')
  assert.ok(p.includes('beforeunload'), '上传中途离开要拦一下明说')
  assert.ok(p.includes('onUploadProgress'), '上传要有进度')
  const r = read('src/router/index.js')
  assert.ok(r.indexOf('/zhiyu/series/new') > -1 && r.indexOf('/zhiyu/series/new') < r.indexOf('/zhiyu/series/:id'),
    'new 路由必须在 :id 前，不然被当合集 id')
  assert.ok(r.includes('/zhiyu/series/:id/edit'), '编辑合集路由')
})

test('合集页不再推去 App：我的合集有新建入口、详情有编辑入口、刷新失败留旧明说', () => {
  const p = read('src/views/Series.vue')
  assert.ok(!p.includes('在手机 App 里'), '不许再把作者推去 App')
  assert.ok(p.includes('/zhiyu/series/new'), '我的合集要有新建入口')
  assert.ok(p.includes("/edit'"), '自己的合集详情要有编辑入口')
  assert.ok(p.includes('已显示的还在'), '刷新失败留旧要明说')
  assert.ok(p.includes('mineSeriesMeta'), '我的合集计数分公开/未公开')
})

test('章节页能回目录：上下章带合集 id，标签可点回合集', async () => {
  const { pickSeriesNeighbors } = await import('../src/utils/webReader.js')
  const sn = pickSeriesNeighbors([{ series: { id: 7, title: '智能小车' }, position: 2, total: 29, previous: { doc_id: 1 }, next: { doc_id: 3 } }])
  assert.equal(sn.seriesId, 7)
  const p = read('src/views/NoteReader.vue')
  assert.ok(p.includes('/zhiyu/series/'), '阅读页要有回合集目录入口')
})
