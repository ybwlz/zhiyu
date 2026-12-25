// 2026-12-26 网页主页/官网走查 + 附件预览覆盖
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { attachmentInfo, fmtFileSize } from '../src/utils/attachmentPreview.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('附件：私密签名链接不再被重复加 /uploads 前缀，预览按钮不消失', () => {
  const info = attachmentInfo('/uploads/imports/0123456789abcdef.pdf?exp=9999999999&sig=abc123')
  assert.equal(info.url, '/uploads/imports/0123456789abcdef.pdf?exp=9999999999&sig=abc123')
  assert.equal(info.ext, 'pdf')
  assert.equal(info.kind, 'document')
  assert.equal(info.previewable, true)
})

test('附件：各类型都有明确预览口径，不能预览的明说', () => {
  assert.equal(attachmentInfo('attachments/a.png').kind, 'image')
  assert.equal(attachmentInfo('attachments/a.docx').kind, 'document')
  assert.equal(attachmentInfo('attachments/a.txt').kind, 'text')
  assert.equal(attachmentInfo('attachments/a.csv').kind, 'text')
  assert.equal(attachmentInfo('attachments/a.mp4').kind, 'video')
  assert.equal(attachmentInfo('attachments/a.mp3').kind, 'audio')
  const zip = attachmentInfo('attachments/a.zip')
  assert.equal(zip.kind, 'archive')
  assert.equal(zip.previewable, false)
  assert.match(zip.label, /压缩包/)
  assert.equal(attachmentInfo('attachments/a.zip').url, '/uploads/attachments/a.zip')
  assert.equal(attachmentInfo(''), null)
  assert.equal(fmtFileSize(2457600), '2.3 MB')
  assert.equal(fmtFileSize(0), '')
})

test('阅读页：附件是带类型/大小/预览/下载的卡，不再裸链接', () => {
  const s = read('src/views/NoteReader.vue')
  assert.ok(!s.includes(`'/uploads/' + doc.attachment`), '不能再无条件拼 /uploads 前缀（私密签名链接会坏）')
  assert.ok(s.includes('attachmentInfo'), '阅读页要用统一附件解析')
  assert.ok(s.includes('att-card'), '要有附件卡')
  assert.match(s, /不支持在线预览/, '不能预览的类型要明说')
  assert.ok(s.includes('attachment_size'), '附件卡要显示大小')
})

test('后端：预览接口认 attachments/ 下的 PDF/Office，详情带附件大小', () => {
  const py = fs.readFileSync(new URL('../../backend/routes/preview_routes.py', import.meta.url), 'utf8')
  assert.match(py, /imports\|attachments/, 'preview 要同时认 imports 与 attachments')
  const docs = fs.readFileSync(new URL('../../backend/routes/docs_routes.py', import.meta.url), 'utf8')
  assert.ok(docs.includes('attachment_size'), '文档详情要带 attachment_size')
})

test('官网：游客「打开网页版」直达可用界面（广场），不撞登录墙', () => {
  const home = read('src/views/Home.vue')
  assert.ok(!home.includes('to="/login" class="lh-btn solid">打开网页版'), '游客打开网页版不能去登录页')
  assert.ok(home.includes('/zhiyu/notes'), '游客应直达笔记广场')
  const dl = read('src/views/Download.vue')
  assert.ok(!dl.includes('href="/zhiyu/learn">打开网页版'), '下载页游客打开网页版不能去需登录的 learn')
})

test('官网：桌面标题「知识屿」印章不被挤到下一行孤零零', () => {
  const home = read('src/views/Home.vue')
  assert.match(home, /\.lh-title[^{]*\{[^}]*white-space:\s*nowrap|lh-title-line/, '标题行要防断行孤字')
})
