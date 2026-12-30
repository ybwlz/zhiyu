// 2026-12-26 后端/网页遗留组二：合集搜索查看更多收口 + 标签改名接原子接口
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8')

test('合集搜索查看更多：明说共几本已显示几本、重试防连点、去重换词重置', () => {
  const s = read('../src/views/NotesSquare.vue')
  assert.ok(s.includes("$t('查看更多合集（共 {total} 本，已显示 {shown} 本）', { total: searchSeriesTotal, shown: searchSeries.length })"),
    '查看更多按钮应明说共几本、已显示几本')
  assert.ok(/searchSeriesMoreError[\s\S]{0,300}:disabled="searchSeriesMoreLoading"/.test(s),
    '加载更多失败的重试按钮加载中应禁用防连点')
  assert.ok(s.includes('seen.has(x.id)'), '追加下一页应按 id 去重')
  assert.ok(/searchSeriesPage\s*=\s*1/.test(s), '换词应重置到第一页')
})

test('网页标签管理整页接原子改名接口：合并明说、失败留旧、防连点', () => {
  assert.ok(existsSync(new URL('../src/views/TagManage.vue', import.meta.url)), '应有标签管理页')
  const s = read('../src/views/TagManage.vue')
  assert.ok(s.includes('/rename'), '改名应走后端原子接口，不逐篇搬')
  assert.ok(!s.includes('/notes/'), '不应再逐篇调笔记标签接口搬')
  assert.ok(s.includes('合并'), '改成已有名字要明说合并')
  assert.ok(s.includes('busy'), '保存中应锁定防连点')
  assert.ok(/catch/.test(s) && s.includes('没改成'), '失败要明说且旧名保留')
  const router = read('../src/router/index.js')
  assert.ok(router.includes('/zhiyu/tags'), '应有标签管理路由')
  const admin = read('../src/views/Admin.vue')
  assert.ok(admin.includes('/zhiyu/tags') && admin.includes('标签管理'), '书房应有标签管理入口')
})
