import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页主页/广场复走（2026-12-29）：mock 真路径走查发现的真问题逐条锁住。
// ① AI 助手 setup 里 watch 先于 route 声明执行，TDZ 崩溃，/zhiyu/ai 整页空白、
//    每个应用页都抛错。
// ② 广场分页失败后哨兵被重新观察，IntersectionObserver 立刻再触发，
//    4 秒打了 235 次 page=2 请求，错误提示永远闪没。
// ③ 排行榜刷新失败的「旧榜」提示是全局的，切到别的榜还挂着。
// ④ 分类 chips 下发布异类笔记，新笔记串进当前分类列表、总数也多算。
// ⑤ 游客手机进广场：主 tab 不挂顶栏、底栏只给登录用户，页面上没有任何
//    登录/导航入口，被困在广场。
// ⑥ 主页学习工具在 390 手机上变 2 列巨卡，快捷入口露不全。

const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('AI 助手：route 在 watch 之前声明，不再 TDZ 崩溃', () => {
  const s = read('components/AIAssistant.vue')
  const routeAt = s.indexOf('const route = useRoute()')
  const watchAt = s.indexOf('watch(() => route.query.ask')
  assert.ok(routeAt > -1 && watchAt > -1)
  assert.ok(routeAt < watchAt, 'const route 必须在 watch(() => route...) 之前')
})

test('广场分页失败：不重新观察哨兵自动重试，手动重试才再发', () => {
  const s = read('views/NotesSquare.vue')
  // setupObserver 须在 feedMoreError 时直接返回，不把哨兵再挂回去
  assert.match(s, /setupObserver\(\) \{[^}]*if \(this\.feedMoreError\) return/s)
  // 失败分支保留已显示并明说（原有口径不回退）
  assert.match(s, /feedMoreError = t\('更多笔记没加载出来，已显示的还在，可以重试'\)/)
})

test('排行榜旧榜提示按榜隔离，切榜不串', () => {
  const s = read('views/Rankings.vue')
  assert.match(s, /staleTab/, '旧榜提示须记属于哪个榜')
  assert.match(s, /v-if="staleNote && staleTab === tab"/, '只在所属榜显示')
})

test('分类下发布异类笔记不串进当前分类列表', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /const inCurrentFilter = !this\.typeFilter \|\| type === this\.typeFilter/)
  assert.match(s, /if \(isPublic && res\.data && inCurrentFilter\)/)
})

test('游客手机在应用层也有底栏（登录/导航入口不被困）', () => {
  const s = read('App.vue')
  assert.match(s, /<MobileTabBar v-if="isPhone && !isAiPage/, '底栏不再只给登录用户')
  assert.doesNotMatch(s, /<MobileTabBar v-if="isPhone && auth\.isLogin/)
  assert.match(s, /'has-tabbar': isMobile && isAppLayer/, '游客也留底栏高度')
})

test('主页学习工具 390 手机四列全露，不变两列巨卡', () => {
  const s = read('views/Learn.vue')
  // 560 断点里不再把工具改 2 列；2 列只留给极窄（≤340）
  const block560 = s.match(/@media \(max-width: 560px\) \{([\s\S]*?)\n\}/)?.[1] || ''
  assert.doesNotMatch(block560, /\.dg-tools \{ grid-template-columns: repeat\(2/)
  assert.match(s, /@media \(max-width: 340px\) \{[^}]*\.dg-tools \{ grid-template-columns: repeat\(2/s)
})

test('守卫：游客点赞唤登录带回跳、关注空态分清没关注与没笔记', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /requireLogin\('点赞'\)/)
  assert.match(s, /redirect: '\/zhiyu\/notes'/)
  assert.match(s, /你还没有关注任何人，去推荐里看看，或者搜个名字找人/)
  assert.match(s, /你关注的人还没有公开笔记/)
})

test('守卫：排行榜切榜竞态响应写回请求时的榜', () => {
  const s = read('views/Rankings.vue')
  assert.match(s, /const key = this\.tab/)
  assert.match(s, /this\.cache\[key\] = data\.rankings/)
})
