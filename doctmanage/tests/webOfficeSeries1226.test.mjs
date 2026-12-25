// 2026-12-26 网页遗留两件：消息 Office 在线预览 + 合集搜索查看更多
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('消息：Office 文件卡点开走后端转码预览，不再明说只能下载', () => {
  const m = read('src/views/Messages.vue')
  assert.ok(m.includes('PdfPreview'), '应复用现有 PdfPreview 预览层')
  assert.ok(m.includes('/preview/chat/'), '应接后端消息预览接口 /preview/chat/<scope>/<id>')
  assert.ok(!m.includes('Office/压缩包等消息文件没有转码预览'),
    '旧口径「Office 没有转码预览」应去掉')
  // 临时消息（_tmp，id 是本地时间戳）不能拿去调预览接口
  assert.ok(/_tmp/.test(m), '临时消息应有守卫，不调预览接口')
})

test('PdfPreview：可指定预览接口路径，失败时给下载回退', () => {
  const p = read('src/components/PdfPreview.vue')
  assert.ok(p.includes('previewPath'), 'PdfPreview 应支持 previewPath（消息文件复用）')
  assert.ok(p.includes('downloadUrl'), '失败态应能给下载回退链接')
})

test('合集搜索：有查看更多分页，失败明说可重试，搜词变化重置', () => {
  const s = read('src/views/NotesSquare.vue')
  assert.ok(s.includes('has_more') || s.includes('searchSeriesHasMore'),
    '应消费后端 has_more')
  assert.ok(s.includes('查看更多'), '合集搜索结果应有「查看更多」')
  assert.ok(/loadMoreSearchSeries|moreSearchSeries/.test(s), '应有加载下一页的方法')
  assert.ok(s.includes('searchSeriesMoreError'), '加载更多失败要明说并可重试')
  // 重置：新搜索从第一页开始（page 回 1、hasMore 清掉）
  assert.ok(/searchSeriesPage\s*=\s*1/.test(s), '搜词变化应重置到第一页')
})
