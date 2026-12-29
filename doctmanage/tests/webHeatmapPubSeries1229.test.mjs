import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页专注全年热力图 + 出题公开合集范围（2026-12-29 重试批）：
// ①后端 /focus/overview 已给 year.days（1月1日到今天逐日分钟），网页专注页要画全年热力图
// ②出题合集范围此前只有自己的合集（/series/mine），补公开合集搜索选择（/series?q=，只公开）

const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('专注全年热力图：用 year.days 逐日数据画格子', () => {
  const s = read('views/Focus.vue')
  assert.match(s, /year\.days|year\?\.days/, '要用 overview 的 year.days')
  assert.match(s, /全年专注|今年专注/, '要有全年热力图标题')
  assert.match(s, /heat/i, '要有热力图结构')
})

test('专注全年热力图：390 横滑不撑爆、格子不拉伸', () => {
  const s = read('views/Focus.vue')
  assert.match(s, /overflow-x:\s*auto/, '热力图容器要横向滚动')
  assert.match(s, /max-width:\s*100%/, '容器不许撑爆页面')
})

test('专注全年热力图：颜色走主题变量，墨白玄黑都成立', () => {
  const s = read('views/Focus.vue')
  assert.match(s, /color-mix\(in srgb, var\(--brand-1\)/, '热力档位色走 --brand-1 主题色')
  assert.doesNotMatch(s, /\.heat[^{]*\{[^}]*background:\s*#[0-9a-f]{3,6}/i, '热力格不许写死颜色')
})

test('专注全年热力图：悬停/点击看日期分钟，空数据明说', () => {
  const s = read('views/Focus.vue')
  assert.match(s, /@mouseenter|@mouseover/, '悬停要能看某天')
  assert.match(s, /@click[^>]*heat|heat[^>]*@click/i, '点击也要能看某天（触屏）')
  assert.match(s, /分钟/, '要显示当天分钟')
  assert.match(s, /今年还没有专注记录|还没有专注记录/, '全年空数据要明说')
})

test('出题合集范围：可切到公开合集并走服务端搜索', () => {
  const s = read('views/Questions.vue')
  assert.match(s, /公开合集/, '要有公开合集入口')
  assert.match(s, /api\.get\('\/series',\s*\{\s*params:[^}]*q:/, '公开合集走 /series?q= 服务端搜索')
  assert.match(s, /api\.get\('\/series\/mine'/, '自己的合集保留')
})

test('出题合集范围：公开只回公开、搜不到明说、不泄露私密', () => {
  const s = read('views/Questions.vue')
  assert.match(s, /没有找到公开合集|搜不到公开合集|没有.*公开合集/, '搜不到要明说')
  assert.match(s, /私密合集不会出现|只.*公开.*章节|公开章节/, '要明说只公开、私密不出现')
})

test('出题合集范围：公开合集单选后仍走 series_id 出题', () => {
  const s = read('views/Questions.vue')
  assert.match(s, /v-model\.number="genSeriesId"/, '公开合集同样单选 genSeriesId')
  assert.match(s, /body\.series_id = genSeriesId\.value/)
})
