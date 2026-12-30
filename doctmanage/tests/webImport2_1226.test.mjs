// 2026-12-26 网页数据导入导出二轮与备份深走
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('导入选文件当场校验：空文件/不支持格式/超限不发请求就明说', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.match(u.importFileCheck({ name: 'a.md', size: 0 }), /空/)
  assert.match(u.importFileCheck({ name: 'a.zip', size: 10 }), /整包导入/) // 2026-12-27 起 zip 走整包导入
  assert.match(u.importFileCheck({ name: '旧.doc', size: 10 }), /不支持/)
  assert.match(u.importFileCheck({ name: 'a.pdf', size: 21 * 1024 * 1024 }), /20MB/)
  assert.equal(u.importFileCheck({ name: 'a.docx', size: 100 }), '')
})

test('上传原文件按真实限额校验：图片2MB/附件5MB/空文件/不支持类型', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.match(u.uploadFileCheck({ name: '图.png', size: 3 * 1024 * 1024 }), /2MB/)
  assert.match(u.uploadFileCheck({ name: '包.zip', size: 6 * 1024 * 1024 }), /5MB/)
  assert.match(u.uploadFileCheck({ name: 'x.exe', size: 10 }), /不支持/)
  assert.match(u.uploadFileCheck({ name: 'x.pdf', size: 0 }), /空/)
  assert.equal(u.uploadFileCheck({ name: 'x.pdf', size: 100 }), '')
  assert.equal(u.uploadFileCheck({ name: 'x.md', size: 100 }), '')
})

test('重复选同一文件不重复加，已选/失败列表不被新一轮选择冲掉', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  const a = { name: 'a.md', size: 10, lastModified: 1 }
  const b = { name: 'b.md', size: 20, lastModified: 2 }
  const r = u.mergePickedFiles([{ file: a, state: 'failed' }], [a, b])
  assert.equal(r.added.length, 1)
  assert.equal(r.dup, 1)
  assert.equal(r.items.length, 2)
  assert.equal(r.items[0].state, 'failed', '失败项要留着只重试没成的')
})

test('同名导出文件名自动加序号，不互相覆盖', async () => {
  const u = await import('../src/utils/webExportSeries.js')
  assert.equal(u.uniqueExportFilename('讲义.docx', []), '讲义.docx')
  assert.equal(u.uniqueExportFilename('讲义.docx', ['讲义.docx']), '讲义（2）.docx')
  assert.equal(u.uniqueExportFilename('讲义.docx', ['讲义.docx', '讲义（2）.docx']), '讲义（3）.docx')
})

test('导入页：不收已下线的收费/仅预览，开放下载与目标文件夹真发送，草稿存不下不假成功', () => {
  const s = read('src/views/StudyImport.vue')
  assert.ok(!s.includes('uploadPrice') && !s.includes('仅预览'), '付费文档已下线，不能再收收费/仅预览假设置')
  assert.ok(s.includes('50MB'), 'zip 整包限额 50MB 与后端一致要明说') // 2026-12-27 后端已有整包接口
  assert.ok(s.includes("fd.append('downloadable'"), '开放下载开关要真发给后端')
  assert.ok(s.includes('folder_id'), '导入/上传要能选目标文件夹并发送')
  assert.ok(s.includes('私密'), '导入落点私密口径要明说')
  assert.ok(s.includes('图片会跟随'), '文档内嵌图片已跟随导入（2026-12-30 后端 extract_embedded_images），文案要说真话')
  assert.ok(s.includes('草稿没存下'), '草稿组装失败要明说，不许吞掉假成功')
  assert.ok(s.includes('beforeunload'), '导入/上传进行中离开页面要拦一下')
})

test('任务中心：导入格式与后端一致可多选可重试，导出可多篇/整夹一次入队', () => {
  const t = read('src/views/TaskCenter.vue')
  assert.ok(!t.includes('.doc,.docx') && !t.includes('.csv'), 'accept 不能含后端不支持的 doc/csv 等')
  assert.ok(t.includes('multiple'), '任务中心导入要能一次多选')
  assert.ok(t.includes('retryImport'), '导入失败要能只重试没成的')
  assert.ok(t.includes('全选看到的'), '导出要能多篇一次入队')
  assert.ok(t.includes('folderFilter'), '导出要能按文件夹筛（整夹导出）')
  assert.ok(t.includes('uniqueExportFilename'), '同名导出不覆盖')
})

test('阅读页下载：游客唤起登录、文件名清洗、失败说清原因', () => {
  const r = read('src/views/NoteReader.vue')
  const seg = r.slice(r.indexOf('const download'), r.indexOf('const download') + 900)
  assert.ok(seg.includes('requireLogin'), '游客点下载要唤起登录带回跳，不静默报下载失败')
  assert.ok(seg.includes('exportFilename'), '下载文件名要清洗非法字符')
  assert.ok(seg.includes('error'), '失败要透后端人话（作者未开放下载等）')
})
