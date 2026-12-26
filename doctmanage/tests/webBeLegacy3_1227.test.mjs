// 2026-12-27 后端遗留组三网页侧：广场信息流服务端排序分页+加载更多、
// 书房文件夹拖拽排序（同层、失败整组滚回明说）
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const sq = () => read('src/views/NotesSquare.vue')
const st = () => read('src/views/Admin.vue')

test('广场信息流走服务端分页排序，不再全量拉回本地排', () => {
  const s = sq()
  const load = s.slice(s.indexOf('async load('), s.indexOf('async loadMoreSearchNotes'))
  assert.ok(load.includes("sort:"), 'load 要把 tab 排序交给服务端')
  assert.ok(load.includes('feedParams(1') && load.includes('limit:'), 'load 只拉第一页')
  assert.ok(load.includes('x-total-count') || load.includes('X-Total-Count'), '总数读响应头明说')
  assert.ok(!s.includes('visibleCount'), '本地 visibleCount 切片应退役')
  assert.ok(s.includes('loadMoreFeed'), '要有信息流加载更多')
  const more = s.slice(s.indexOf('async loadMoreFeed'))
  assert.ok(more.slice(0, 1600).includes('mergeNotePage'), '加载更多去重追加')
  assert.ok(more.slice(0, 1600).includes('feedMoreError'), '加载更多失败明说留旧')
  assert.ok(s.includes('feedTotal'), '要明说共几篇')
  assert.ok(load.includes('silent') && load.includes('feedPage * this.FEED_PAGE'), '回前台静默刷新不许把已翻的页重置回第一页')
})

test('广场切 tab 重新向服务端要该排序第一页，关注走 following 参数', () => {
  const s = sq()
  const setTab = s.slice(s.indexOf('setTab(key) {'), s.indexOf('setTopic(t) {'))
  assert.ok(setTab.includes('this.load()'), '切 tab 要重拉服务端排序')
  assert.ok(s.includes("following: 1") || s.includes("following=1"), '关注流服务端过滤')
  // 本地不再按点赞/热度重排已加载页（会把分页顺序打乱）
  assert.ok(!s.includes('heat(b) - heat(a)'), '热门排序应在服务端')
})

test('书房文件夹可拖拽排序：同层拖、落点指示、保存走 sort_order', () => {
  const s = st()
  assert.ok(s.includes('draggable'), '文件夹行要可拖')
  assert.ok(s.includes('onFolderDragStart') && s.includes('onFolderDrop'), '要有拖拽处理')
  assert.ok(s.includes('sort_order'), '保存走后端 sort_order')
  assert.ok(s.includes('dragOverKey') || s.includes('dropTarget'), '落点要有指示')
})

test('文件夹排序失败整组滚回并明说，不假成功', () => {
  const s = st()
  const i = s.indexOf('async saveFolderOrder')
  assert.ok(i >= 0, '要有整组保存')
  const body = s.slice(i, i + 1800)
  assert.ok(body.includes('snapshot') || body.includes('before'), '保存前留快照')
  assert.ok(body.includes('toast.error'), '失败明说')
  assert.ok(/this\.folders\s*=/.test(body), '失败要把整组顺序滚回')
})
