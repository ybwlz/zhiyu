// 2026-12-27 后端遗留组四网页接入：评论服务端分页 / 热门词服务端 / 合集进度批量
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('阅读页评论走服务端分页：带 limit/offset、加载更多续拉、失败留旧可重试', () => {
  const s = read('src/views/NoteReader.vue')
  assert.ok(s.includes("params: { limit: COMMENT_PAGE, offset: 0 }"), '首屏只拉一页评论')
  assert.ok(s.includes('loadMoreComments'), '要有加载更多')
  assert.ok(s.includes('commentHasMore'), '用服务端 has_more 决定还有没有')
  assert.ok(s.includes('commentMoreError'), '加载更多失败要明说可重试')
  assert.ok(!s.includes('commentShow'), '本地切片 commentShow 已退役')
  assert.ok(s.includes('loadLatestComments'), '发表后跳到最新一页，不逐页找')
  assert.ok(s.includes('从头看评论'), '跳到最新后能回第一页')
})

test('广场热门搜索词走服务端全量统计，不再拿当前页拼', () => {
  const s = read('src/views/NotesSquare.vue')
  assert.ok(s.includes("api.get('/search/hot'"), '热门词拉服务端接口')
  assert.ok(!s.includes('slice(0, 12)'), '不许再拿当前页标题前 12 字拼热门词')
  assert.ok(s.includes('hotSearches.length'), '没数据整块不显示，不编假词')
})

test('合集目录进度批量一次拿，不逐章发请求', () => {
  const s = read('src/views/Series.vue')
  assert.ok(s.includes("api.post('/reading-progress/batch'"), '走批量进度接口')
  assert.ok(s.includes('chapterProgress'), '目录行显示章节进度')
  assert.ok(s.includes('已读完'), '读完章节有标记')
  assert.ok(!s.includes("api.get('/reading-progress'"), '不许逐章拉进度')
})
