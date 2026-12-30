import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页出题范围选择器 + 专注/计划/成就/阅读统计复走（2026-12-29）：
// ①按主题出题补文件夹/合集范围（后端 scope=folder/series 单选契约）
// ②专注页显示后端已给的按分类统计、回前台/断网恢复自动刷新、静默重拉不闪
// ③计划页同上自动刷新+静默重拉
// ④学习统计加载/失败明说可重试，不装假 0/假空；图表色随主题（玄黑可读）

const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('出题范围：下拉含文件夹/合集两档', () => {
  const s = read('views/Questions.vue')
  assert.match(s, /<option value="folder">/)
  assert.match(s, /<option value="series">/)
})

test('出题范围：选文件夹/合集后可搜、单选挑一个', () => {
  const s = read('views/Questions.vue')
  assert.match(s, /scopeQuery/, '范围选择器要有搜索框')
  assert.match(s, /type="radio"[^>]*genFolderId|genFolderId[^>]*type="radio"|v-model\.number="genFolderId"/, '文件夹单选')
  assert.match(s, /v-model\.number="genSeriesId"/, '合集单选')
  assert.match(s, /api\.get\('\/folders'\)/, '文件夹列表走 /folders')
  assert.match(s, /api\.get\('\/series\/mine'/, '合集列表走 /series/mine')
})

test('出题范围：选空/加载失败明说可重试，没挑不许出题', () => {
  const s = read('views/Questions.vue')
  assert.match(s, /scopeError/, '范围加载失败要明说')
  assert.match(s, /还没有文件夹|没有合集/, '选空要明说去处')
  assert.match(s, /scopeReady/, '没挑文件夹/合集时出题按钮禁用')
})

test('出题范围：请求体带 folder_id/series_id（后端单选契约）', () => {
  const s = read('views/Questions.vue')
  assert.match(s, /body\.folder_id = genFolderId\.value/)
  assert.match(s, /body\.series_id = genSeriesId\.value/)
})

test('专注页：显示按分类统计（后端 by_category）', () => {
  const s = read('views/Focus.vue')
  assert.match(s, /by_category/, '要用 overview 的 by_category')
  assert.match(s, /本周各分类|各分类专注/)
})

test('专注页：回前台/断网恢复自动刷新，静默重拉不整页闪', () => {
  const s = read('views/Focus.vue')
  assert.match(s, /visibilitychange/)
  assert.match(s, /zhiyu:net-recovered/)
  assert.match(s, /if\(!ov\.value\)loading\.value=true/, '已有数据时重拉不切加载页')
})

test('专注页：无分类时明说，记录改分类下拉有名字', () => {
  const s = read('views/Focus.vue')
  assert.match(s, /还没有分类/)
  assert.match(s, /:aria-label="\$t\('改这条记录的分类'\)"/)
})

test('计划页：回前台/断网恢复自动刷新，静默重拉不整页闪', () => {
  const s = read('views/Plans.vue')
  assert.match(s, /visibilitychange/)
  assert.match(s, /zhiyu:net-recovered/)
  assert.match(s, /loadedOnce/, '已有数据时重拉不切加载页')
})

test('学习统计：加载中/失败明说可重试，不装假0假空', () => {
  const s = read('views/MeStats.vue')
  assert.match(s, /loadError/, '失败要明说')
  assert.match(s, /重新加载|重试/, '失败可重试')
  assert.match(s, /v-if="loading"/, '加载中有状态，不先摆一页0')
  assert.doesNotMatch(s, /v-(if|else-if)="(loading|loadError)" class="st-tip"/, '状态块不许撞热力图气泡的 st-tip 类')
  assert.match(s, /isEmpty = computed\(\(\) =>\s*\n?\s*loaded\.value/, '没加载完不判空')
})

test('学习统计：图表色随主题变量，玄黑下不写死深棕字', () => {
  const s = read('views/MeStats.vue')
  assert.doesNotMatch(s, /const INK = '#2e261c'/, '图表正文色不许写死暖纸深棕')
  assert.match(s, /getComputedStyle/, '图表色读主题 CSS 变量')
})

test('学习统计：回前台自动刷新', () => {
  const s = read('views/MeStats.vue')
  assert.match(s, /visibilitychange/)
  assert.match(s, /zhiyu:net-recovered/)
})

import { rewardStateLabel } from '../src/utils/webSync3.js'
test('成就档位状态不漏英文', () => {
  assert.equal(rewardStateLabel('locked'), '未达成')
  assert.doesNotMatch(rewardStateLabel('whatever'), /[a-z]/)
})
test('计划页限宽与专注/成就/统计一致（1060）', () => {
  const m = read('views/Plans.vue').match(/\.box-page \{[^}]*max-width: (\d+)px/)
  assert.equal(m && m[1], '1060')
})
