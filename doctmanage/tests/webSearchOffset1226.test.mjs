// 2026-12-26 笔记搜索分页：后端 /api/search offset + 网页搜索加载更多
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('搜索分页合并去重，加载更多文案明说共几篇已显示几篇', async () => {
  const u = await import('../src/utils/searchPaging.js')
  assert.deepEqual(
    u.mergeNotePage([{ id: 1 }, { id: 2 }], [{ id: 2 }, { id: 3 }]).map(x => x.id),
    [1, 2, 3])
  assert.deepEqual(u.mergeNotePage([], null), [])
  assert.equal(u.searchMoreLabel(55, 20), '加载更多笔记（共 55 篇，已显示 20 篇）')
})

test('广场搜索走 /api/search offset 分页：总数明说、加载更多、失败留旧重试、防连点、换词重置', () => {
  const s = read('src/views/NotesSquare.vue')
  assert.ok(s.includes("api.get('/search'"), '广场笔记搜索应走后端搜索接口拿 total/has_more')
  assert.ok(s.includes('searchTotal') && s.includes("$t('共 {n} 篇笔记', { n: searchTotal })"),
    '搜索结果要明说共几篇')
  assert.ok(s.includes('loadMoreSearchNotes') && s.includes('searchHasMore'),
    '要有加载更多真拉下一页')
  assert.ok(s.includes('searchMoreError') && s.includes('已显示的还在'),
    '加载更多失败要留旧结果并可重试')
  assert.ok(s.includes('searchMoreLoading'), '加载更多要防连点')
  assert.ok(s.includes('mergeNotePage'), '追加下一页要去重')
  // 换关键词/清除时分页状态重置（load 与 clearSearch 都清）
  assert.ok((s.match(/searchNextOffset = 0/g) || []).length >= 2,
    '换词与清除搜索都要把分页重置回第一页')
})

test('书房搜索不再静默截 50：明说总数并可加载更多', () => {
  const s = read('src/views/Admin.vue')
  assert.ok(s.includes('searchTotal') && s.includes('loadMoreSearch'),
    '书房搜索要接 offset 分页')
  assert.ok(s.includes('searchHasMore') && s.includes('加载更多'),
    '超过一页要能加载更多，而不是看不到后面的')
})
