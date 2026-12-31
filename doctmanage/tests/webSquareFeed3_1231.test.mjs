import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页广场/动态/好友三走（2026-12-31）：390+1280 mock 走查的真问题锁住防回退。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('取关先确认：好友页/关注列表页/广场点「已关注」不许一碰就取关删行', () => {
  for (const f of ['views/Friends.vue', 'views/Follows.vue', 'views/NotesSquare.vue']) {
    const s = read(f)
    assert.match(s, /confirmDialog\(tr?\(?'确定取消关注/, f + ' 取关须弹确认并点名')
  }
})

test('广场点赞/收藏即时反馈、失败回滚（不等服务器回来才变色）', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /toggleLike[\s\S]{0,900}this\.liked\[n\.id\] = !wasLiked/, '点赞先乐观翻转')
  assert.match(s, /toggleFav[\s\S]{0,900}this\.faved\[n\.id\] = !wasFaved/, '收藏先乐观翻转')
  assert.match(s, /回滚/, '失败须回滚')
})

test('广场关注流里取关后该作者笔记立即离开列表（不留着装还在关注）', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /tab === 'following'[\s\S]{0,200}notes = this\.notes\.filter/, '取关后过滤掉该作者')
})

test('搜索密度：合集一页 6 本、用户一页 5 人，笔记不被埋到几十行下面', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /const params = \{ q, limit: 6, page: 1 \}/, '合集搜索首屏 6 本')
  assert.match(s, /'\/users\/search', \{ params: \{ q, offset: 0, limit: 5 \} \}/, '用户搜索首屏 5 人')
})

test('动态关注流走服务端 following 过滤，不全量拉公开笔记再前端筛', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /scope=public&following=1/, '关注流服务端过滤')
  assert.doesNotMatch(s, /api\.get\('\/docs\?scope=public&t='/, '不许全量公开列表')
})

test('动态：加载中/失败时页头不报假的 0 条', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /v-if="auth\.isLogin && !loading && !loadError" class="act-count"/, '没数清之前不显示条数')
})

test('排行榜切回已缓存的榜也静默刷新（不永远停在第一次的旧榜）', () => {
  const s = read('views/Rankings.vue')
  assert.match(s, /setTab\(key\) \{[\s\S]{0,200}this\.load\(\)/, '切榜一律 load（有缓存时静默）')
  assert.doesNotMatch(s, /if \(this\.cache\[key\] == null\) this\.load\(\)/, '不许只在无缓存时拉')
})

test('好友：我发出的申请只算待处理，已是好友不重复出现在申请区', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /outgoing = computed\(\(\) => friendList\.value\.filter\(f => f\.status === 'pending' && f\.direction === 'outgoing'\)\)/)
})

test('好友搜人加载更多有竞态守卫：换词后旧页不许串进新结果', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /loadMore = async \(\) => \{[\s\S]{0,400}seq !== searchSeq/, 'loadMore 认搜索序号')
})

test('好友申请发出后按钮立刻变申请中（不等列表刷新回来才防重复点）', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /requestFriend[\s\S]{0,900}friendList\.value = \[\.\.\.friendList\.value/, '本地先记一笔申请状态')
})

test('关注/粉丝总数不拿 200 上限冒充：后端给总数头，前端显示真数', () => {
  const be = readFileSync(join(SRC, '../../backend/routes/social_routes.py'), 'utf8')
  assert.match(be, /X-Total-Count/, '后端须回总数头')
  const s = read('views/Friends.vue')
  assert.match(s, /followingTotal/, '好友页 tab 显示真总数')
})

test('备注页浏览器返回/切页也拦未保存（不只页内返回按钮）', () => {
  const s = read('views/FriendRemark.vue')
  assert.match(s, /onBeforeRouteLeave/, '路由离开守卫')
})

test('关注列表页看别人时：空态不说「你还没有」、取关不删对方列表里的行、tab 进 URL', () => {
  const s = read('views/Follows.vue')
  assert.match(s, /isOwner/, '须区分看自己还是看别人')
  assert.match(s, /router\.replace/, '切 tab 同步 URL')
})

test('英文单数不漏：1 hours ago / 1 minutes ago 不许出现', () => {
  for (const f of ['views/NotesSquare.vue', 'views/Rankings.vue']) {
    const s = read(f)
    assert.match(s, /1 小时前/, f + ' 1 小时单数文案')
  }
  const en = read('i18n/en-social.js') + read('i18n/en-square-docs.js')
  assert.match(en, /"1 小时前": "1 hour ago"|'1 小时前': '1 hour ago'/)
})
