// 网页书房/编辑器三走（2026-12-30）：
// ①书房搜索竞态：改词/清空后在途旧请求不许把旧结果盖回来（搜索留旧结果）
// ②孤儿笔记（folder_id 指向已删文件夹）移入面板：当前位按未分类算，不假禁用
// ③回收站/草稿箱「全选看到的」只增不减：搜一批勾一批，换词再勾不丢前一批；
//   看到的全勾上时按钮变「取消全选看到的」只取消看到的
// ④编辑器粘贴多张图全插入；读图失败人话不挂起；上传期间光标位置不丢
// ⑤封面选非图片/上传失败说人话（走 humanError，不露后端英文）
// ⑥表格加行/加列/删行/删列后光标落回单元格；代码块保存/删除后焦点回正文
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const admin = read('src/views/Admin.vue')
const recycle = read('src/views/RecycleBin.vue')
const draftBox = read('src/views/DraftBox.vue')
const edit = read('src/views/EditNote.vue')

test('书房搜索：输入变化先作废在途请求，旧结果盖不回来', () => {
  assert.match(admin, /onSearchInput\(\) \{[\s\S]{0,200}?this\._searchSeq\+\+/, '改词/清空先递增 seq 作废在途请求')
})

test('孤儿笔记移入面板：当前文件夹归一到未分类', () => {
  assert.match(admin, /openMoveModal\(doc\) \{[\s\S]*?flatFolders\.some/, '打开面板时校验 folder_id 还在不在')
  assert.match(admin, /moveCurrentId/, '当前位用归一后的 id 比对禁用')
})

test('回收站/草稿箱全选看到的：并集不覆盖，可只取消看到的', () => {
  for (const [name, src] of [['回收站', recycle], ['草稿箱', draftBox]]) {
    assert.doesNotMatch(src, /picked\.value = new Set\(shown/, name + '不许整表替换勾选')
    assert.ok(src.includes('seenAllPicked'), name + '要有看到的全勾状态')
    assert.ok(src.includes('取消全选看到的'), name + '全勾后按钮变取消')
  }
})

test('编辑器图片：多图粘贴全插、读图失败不挂、光标不丢', () => {
  assert.match(edit, /r\.onerror = \(\) => reject/, 'FileReader 失败要 reject 不能挂起')
  assert.match(edit, /for \(const file of files\) await insertImage\(file\)/, '粘贴几张插几张')
  assert.match(edit, /insertImage = async \(file\) => \{\s*saveCaret\(\)/, '上传前先记光标')
  assert.match(edit, /restoreCaret\(\)\s*\n\s*\/\/ 走 execCommand/, '插入前恢复光标')
})

test('封面上传：非图片先拦、失败说人话', () => {
  assert.match(edit, /onCoverPick[\s\S]*?startsWith\('image\/'\)/, '封面也要先验是不是图片')
  assert.doesNotMatch(edit, /err\.response && err\.response\.data && err\.response\.data\.error/, '不许直露后端错误')
})

test('表格/代码操作后焦点回正文单元格', () => {
  assert.ok(edit.includes('focusCell'), '表格操作后光标落单元格')
  assert.doesNotMatch(edit, /nr\.children\[Math\.min\(colIdx, colCount - 1\)\]\?\.focus/, 'td 不是 focusable，旧写法焦点必丢')
  assert.match(edit, /saveCode = \(\) => \{[\s\S]*?focusAfterBlock/, '代码块保存后焦点回正文')
})
