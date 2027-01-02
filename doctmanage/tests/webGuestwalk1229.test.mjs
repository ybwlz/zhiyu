import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 官网游客路径复走（2026-12-29）：游客直达可用界面、写动作唤登录、
// 失败明说不装 0。走查发现的真问题逐条锁住，防回退。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('通知中心游客：给登录引导，不假装加载失败', () => {
  const s = read('views/Notifications.vue')
  assert.match(s, /useAuthStore/, '通知页须判登录态')
  assert.match(s, /登录后查看通知/, '游客须看到登录引导文案')
  assert.match(s, /v-if="!auth\.isLogin"/, '游客分支须独立渲染')
})

test('动态页游客：不显示假的 0 条', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /v-if="auth\.isLogin && !loading && !loadError" class="act-count"/, '条数只在登录后且数清时显示（2026-12-31 三走：加载中/失败也不报假 0）')
})

test('他人主页游客：阅读足迹不加载不展示（后端要登录，别报你的记录还在）', () => {
  const s = read('views/Profile.vue')
  assert.match(s, /<section v-if="auth\.isLogin[^"]*" class="heat-card"/, '热力图区游客不渲染')
  assert.match(s, /if \(!auth\.isLogin\) return \/\/ 热力图接口要登录/, '游客不发注定 401 的热力图请求')
})

test('排行榜：顶部留白用 page-pad-top，标题不被固定顶栏盖住', () => {
  const s = read('views/Rankings.vue')
  assert.match(s, /\.rankings-page \{[^}]*padding: var\(--page-pad-top\)/s)
  assert.doesNotMatch(s, /\.rankings-page \{ padding: var\(--sp-4\)/)
})

test('阅读器游客唤登录：没写评论时不说写的内容已存好', () => {
  const s = read('views/NoteReader.vue')
  assert.match(s, /commentText\.value\.trim\(\) \? tr\('请先登录，写的内容已存好/)
})

test('广场/阅读器点赞收藏按钮有可读标签（不只是数字）', () => {
  const sq = read('views/NotesSquare.vue')
  assert.match(sq, /:aria-label="\$t\('点赞'\)"/)
  assert.match(sq, /:aria-label="\$t\('收藏'\)"/)
  const rd = read('views/NoteReader.vue')
  assert.match(rd, /:aria-label="\$t\('点赞'\)"/)
  assert.match(rd, /:aria-label="\$t\('收藏'\)"/)
})
