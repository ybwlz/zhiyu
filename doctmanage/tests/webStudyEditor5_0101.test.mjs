// 网页书房/编辑器五走（2027-01-01）：
// ①书房删除/移动/删文件夹捕获目标，中途换目标不串篇；忙碌时遮罩取消禁用
// ②收藏句子选择器不串篇 + 连点锁
// ③书房列表 loader 有 seq，旧快照不盖新增删改；Docs 文件夹失败明说可重试
// ④搜索换词旧结果有「正在搜索」提示、计数不先变 0
// ⑤Admin/Docs 错误走 humanError 不露机器码；390 弹窗 box-sizing
// ⑥StudyBatch 文件夹失败可重试、回前台刷新、失败原因明说
// ⑦Docs 类型筛选死胡同自动清；批量加入失败留勾选、忙碌锁单篇
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const admin = read('src/views/Admin.vue')
const docs = read('src/views/Docs.vue')
const batch = read('src/views/StudyBatch.vue')

test('删除/移动捕获目标', () => {
  const del = admin.slice(admin.indexOf('async confirmDelete()'), admin.indexOf('async confirmDelete()') + 900)
  assert.match(del, /const target = this\.delTarget/, '删除先捕获目标')
  assert.ok(!del.includes("api.delete('/docs/' + this.delTarget.id)"), '删除请求不用活目标')
  const mv = admin.slice(admin.indexOf('async confirmMove()'), admin.indexOf('async confirmMove()') + 1400)
  assert.match(mv, /const target = this\.moveTarget/, '移动先捕获目标')
  assert.match(mv, /const fid = this\.moveFolderId/, '移动捕获目标文件夹')
  assert.ok(!mv.includes("'/docs/' + this.moveTarget.id"), '移动请求不用活目标')
})

test('收藏句子不串篇且有忙碌锁', () => {
  assert.match(admin, /_sentenceSeq/, '句子选择器有 seq')
  assert.match(admin, /sentenceBusy/, '收藏句子有忙碌锁')
})

test('书房 loader 有 seq', () => {
  for (const k of ['_notesSeq', '_foldersSeq', '_favSeq', '_reviewSeq', '_roomSeq']) {
    assert.ok(admin.includes(k), '缺 ' + k)
  }
})

test('搜索中旧结果有提示、计数不先变0', () => {
  const ds = admin.slice(admin.indexOf('async doSearch()'), admin.indexOf('async doSearch()') + 700)
  assert.ok(!ds.includes('this.searchTotal = 0'), 'doSearch 不先清总数')
  assert.match(admin, /searching && searchText\.trim\(\) && filteredNotes\.length/, '有旧结果时也显正在搜索')
})

test('错误走 humanError、弹窗 box-sizing', () => {
  assert.match(admin, /humanError/, 'Admin 用 humanError')
  assert.ok(!/e\.response\?\.data\?\.error/.test(admin), 'Admin 不直露后端 error')
  assert.ok(!/e\.response\?\.data\?\.error/.test(docs), 'Docs 不直露后端 error')
  assert.match(admin, /\.modal-card \{[^}]*box-sizing: border-box/, '弹窗 border-box 防390裁切')
})

test('StudyBatch 文件夹可重试、回前台刷新、失败明说', () => {
  assert.match(batch, /loadFoldersOnly|重试拉文件夹/, '文件夹失败有重试入口')
  assert.match(batch, /visibilitychange/, '回前台刷新')
  assert.match(batch, /humanError/, '失败原因走 humanError 明说')
})

test('Docs 类型筛选不进死胡同、批量失败留勾选', () => {
  assert.match(docs, /filterType\.value = ''/, '筛选类型消失时自动清')
  const ba = docs.slice(docs.indexOf('const batchAdd'), docs.indexOf('const batchAdd') + 1700)
  assert.match(ba, /selectedAdd\.value = \[...failedIds/, '批量失败只留没成的勾选')
  assert.match(docs, /foldersError/, 'Docs 文件夹失败明说')
})

const edit = read('src/views/EditNote.vue')
const app = read('src/App.vue')

test('编辑器切笔记不复用旧内容', () => {
  assert.match(app, /router-view[^>]*:key="\$route\.path\.startsWith\('\/zhiyu\/edit'\)/, '编辑路由按 fullPath 强制重挂')
})

test('卸载清定时器、保存串行、AI接受只存草稿', () => {
  assert.match(edit, /onBeforeUnmount\(\(\) => \{[^}]*clearTimeout\(autoTimer\)/, '卸载清 autoTimer')
  assert.match(edit, /saveQueued/, 'save 忙时排队不双发')
  assert.ok(!/^\s+save\(\)$/m.test(edit), 'AI 接受不许裸 save() 发布')
  assert.match(edit, /save\(\{ silent: true, noFlush: true \}\)/, 'AI 接受静默存草稿')
})

test('代码块回转围栏加长、表格图片链接不丢、批注粘贴放行', () => {
  assert.match(edit, /const fence = '`'\.repeat/, 'codeWrapper 按内容算围栏')
  assert.match(edit, /<img/, '表格回转认 img')
  assert.match(edit, /closest\('\.ann-block'\)/, '批注框粘贴放行')
})

test('丢弃草稿先停自动保存、封面进本地暂存、新建分类落定', () => {
  const dd = edit.slice(edit.indexOf('const discardEditDraft'), edit.indexOf('const discardEditDraft') + 500)
  assert.ok(dd.indexOf('clearTimeout(autoTimer)') < dd.indexOf('confirmDialog'), '确认弹窗前先停自动保存')
  assert.match(edit, /cover: cover\.value, ts: Date\.now\(\)/, '本地暂存带 cover')
  assert.match(edit, /type\.value = payload\.type/, '新建完成分类落定到界面')
})

const seriesEdit = read('src/views/SeriesEdit.vue')
const series = read('src/views/Series.vue')
const draftBox = read('src/views/DraftBox.vue')
const recycle = read('src/views/RecycleBin.vue')

test('合集：模式切换锁、补章按钮新建可用、目录操作认 uploading、选文搜索不分大小写', () => {
  assert.match(seriesEdit, /:disabled="uploading \|\| !!createdSeriesId"/, '已建合集后禁切模式')
  assert.match(seriesEdit, /v-if="\(createdSeriesId \|\| !isNew\) && entries\.length/, '新建部分失败后 pending 有补进按钮')
  assert.match(seriesEdit, /:disabled="saving \|\| uploading" @click="addPicked"/, '添加文章认 uploading')
  assert.match(seriesEdit, /toLowerCase\(\)\.includes\(q\)/, '选文搜索不分大小写')
  assert.match(seriesEdit, /pickQuery\.trim\(\)/, '搜索无结果与无公开文章分开说')
})

test('合集详情刷新清本地已加入标记', () => {
  assert.match(series, /collectedLocal\.value = false\n/, 'loadDetail 成功清 collectedLocal')
})

test('草稿箱/回收站：load seq、剪幽灵勾选、回前台看 busyId、流水线并入锁', () => {
  assert.match(draftBox, /loadSeq/, '草稿箱 load seq')
  assert.match(recycle, /loadSeq/, '回收站 load seq')
  assert.match(draftBox, /picked\.value = new Set\(\[\.\.\.picked\.value\]\.filter/, '草稿箱剪幽灵勾选')
  assert.match(draftBox, /!busyId\.value\) load\(\)/, '草稿箱回前台看 busyId')
  assert.match(recycle, /!busyId\.value\) load\(\)/, '回收站回前台看 busyId')
  assert.match(draftBox, /pipelineBusy\.value/, '流水线并入锁')
  assert.match(draftBox, /function onItem\(key, open\) \{ if \(locked\.value\) return/, '处理中点行不进编辑器')
})
