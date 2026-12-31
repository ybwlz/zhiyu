// 网页书房/编辑器四走（2026-12-31）：
// ①新建公开点完成不离开继续写：线上状态落定，后续走修改稿不直覆盖
// ②修改稿/草稿箱存分类+可见性，载入恢复（后端列见 backend 测试）
// ③正文 DOM 改动 300ms 窗口：脏标记拦截离开、保存先 flush 再校验
// ④代码块二次编辑保留标题/高亮/行号/装饰原文/active；表格回转转义 | 且保留加粗
// ⑤合集补章失败可重试（编辑模式）；重试成功不吞 pending
// ⑥整包导入重试补进原合集；超 20MB 图片不真上传；错误文案走 humanError
// ⑦合集列表切 tab 复位 loadingMore
// ⑧草稿箱/回收站忙碌锁并集 + 批量底栏留白；书房菜单互斥/滚动关、
//   搜索态回前台重搜、架头计数不报截断子集
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const edit = read('src/views/EditNote.vue')
const admin = read('src/views/Admin.vue')
const draftBox = read('src/views/DraftBox.vue')
const recycle = read('src/views/RecycleBin.vue')
const seriesEdit = read('src/views/SeriesEdit.vue')
const series = read('src/views/Series.vue')
const studyImport = read('src/views/StudyImport.vue')

test('新建完成：线上可见性/分类落定，不绕修改稿', () => {
  assert.match(edit, /liveVisibility\.value = /, '发布后要落 liveVisibility')
  assert.match(edit, /liveVisibility\.value = visibility\.value === 'public' && !publicFailed/, '落定在完成分支内')
})

test('草稿存分类可见性：payload 带、载入恢复', () => {
  assert.match(edit, /\/draft`, \{[^}]*type: type\.value[^}]*visibility: visibility\.value/, '修改稿 payload 带 type/visibility')
  assert.match(edit, /const payload = \{[^}]*visibility: visibility\.value/, '草稿箱 payload 带 visibility')
  assert.match(edit, /dr\.data\.visibility/, '载入修改稿恢复可见性')
})

test('DOM 脏窗口：onEdit 置脏、isDirty 认、save 先 flush 再校验', () => {
  assert.ok(edit.includes('domDirty'), '要有 DOM 脏标记')
  assert.match(edit, /isDirty = \(\) => loadedOnce\.value && \(domDirty\.value \|\|/, 'isDirty 认 DOM 脏')
  const saveHead = edit.slice(edit.indexOf('const save = async'), edit.indexOf('const save = async') + 700)
  assert.ok(saveHead.indexOf('flushEdit()') > -1 && saveHead.indexOf('flushEdit()') < saveHead.indexOf('内容不能为空'), '保存先 flush 再必填校验')
})

test('代码块元信息与表格转义', () => {
  assert.ok(edit.includes('data-raw-code') && edit.match(/openCodeEdit[\s\S]*?data-raw-code/), '二次编辑读装饰原文')
  assert.ok(edit.includes(String.raw`txt.replace(/\|/g, '\\|')`), '表格单元格转义竖线')
  assert.ok(edit.includes('**') || edit.includes("'<strong>'") || edit.includes('strong'), '加粗还原')
})

test('合集补章重试：编辑模式有按钮、pending 不被吞', () => {
  assert.doesNotMatch(seriesEdit, /v-if="failedCount && createdSeriesId"/, '重试按钮不许只认新建')
  assert.match(seriesEdit, /pendingCount/, '重试成功要看 pending')
  assert.doesNotMatch(seriesEdit, /else entries\.value = \[\]/, '编辑重试成功不许整表清 entries')
})

test('整包导入：重试带原合集 id、图片超限不上传、错误走 humanError', () => {
  assert.ok(studyImport.includes("fd.append('series_id'"), 'sendPack 带已有 series_id')
  assert.match(studyImport, /localCheck|importItemCheck/, '统一本地校验')
  assert.ok(studyImport.includes('humanError'), '错误文案走 humanError 词典')
  assert.doesNotMatch(studyImport, /const errText = e => e\?\./, '不许自写 errText 原样露后端')
})

test('合集列表 loadingMore 切 tab 复位', () => {
  assert.match(series, /switchTab[\s\S]{0,300}?loadingMore\.value = false/, '切 tab 清 loadingMore')
})

test('草稿箱/回收站锁并集 + 底栏留白', () => {
  for (const [name, src] of [['草稿箱', draftBox], ['回收站', recycle]]) {
    assert.ok(src.includes('locked'), name + '要有 locked 并集')
    assert.match(src, /padding-bottom: calc\(1[89]\dpx/, name + '批量模式页底留白')
  }
})

test('书房：菜单互斥滚动关、搜索回前台重搜、架头真计数', () => {
  assert.match(admin, /onFolderCtx\(e, f\) \{[\s\S]{0,200}?ctxMenu\.show = false/, '开文件夹菜单关笔记菜单')
  assert.match(admin, /openCtxMenu\(e, doc\) \{[\s\S]{0,300}?folderMenu\.show = false/, '开笔记菜单关文件夹菜单')
  assert.ok(admin.includes("addEventListener('scroll'"), '滚动关菜单')
  assert.match(admin, /onVisible\(\) \{[\s\S]*?doSearch\(\)/, '搜索态回前台重搜')
  assert.ok(admin.includes('shelfTotal') || admin.includes('已显示'), '架头不报截断子集为总数')
})
