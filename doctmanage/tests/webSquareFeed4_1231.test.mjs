import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

// 网页广场/动态/好友四走（2026-12-31）：390+1280 走查真问题锁住防回退。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('好友申请传数字 id 不传 username（纯数字用户名会被后端当 id 发错人）', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /api\.post\('\/friends\/request', \{ user_id: u\.id \}\)/)
  assert.doesNotMatch(s, /user_id: u\.username/)
})

test('广场关注状态认服务端 author_followed_by_me（关注超200不谎报+关注）', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /author_followed_by_me/, '列表行带已关注标记须并入 followingIds')
})

test('广场 tab 进 URL、刷新/回退落在同一 tab', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /query\.tab/, '挂载读 ?tab=')
  assert.match(s, /setTab[\s\S]{0,600}\$router\.replace/, '切 tab 同步 URL')
})

test('排行榜切榜同步 URL ?type=', () => {
  const s = read('views/Rankings.vue')
  assert.match(s, /setTab[\s\S]{0,400}\$router\.replace/, '切榜同步 URL')
})

test('动态合集走服务端 following 过滤，不拉全站100本前端筛', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /\/series\?following=1/, '合集服务端关注过滤')
  assert.doesNotMatch(s, /\/series\?limit=100/, '不许全站拉100再筛')
})

test('动态关注人数读真总数头，不拿200上限冒充', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /x-total-count/, '关注数读 X-Total-Count')
})

test('动态切回未加载的维度补拉，不显假空状态；关注拉成功清错误', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /setScope[\s\S]{0,700}loadMine\(\)/, '切到我的动态未加载要补拉')
  assert.match(s, /followingLoaded\.value = true[\s\S]{0,200}loadError\.value = ''/, '关注拉成功清掉旧错误')
})

test('动态分类进 URL + 登录回跳带当前维度', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /route\.query\.type/, '挂载读 ?type=')
  assert.match(s, /setType[\s\S]{0,400}router\.replace/, '切分类同步 URL')
  assert.match(s, /redirect: route\.fullPath/, '登录回跳不丢 scope/type')
})

test('动态点赞/收藏 409 已达成不回滚、错误说人话', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /already_liked|already_favorited/, '409 认已达成')
  assert.match(s, /humanError\(e/, '错误走 humanError 不露英文代码')
})

test('英文词典补中学公式分类', () => {
  const dir = join(SRC, 'i18n')
  const all = readdirSync(dir).filter((f) => f.endsWith('.js'))
    .map((f) => readFileSync(join(dir, f), 'utf8')).join('\n')
  assert.ok(all.includes("'中学公式':"), '词典须有中学公式')
})

test('广场加载更多切tab/换词后不卡死在正在加载', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /feedMoreLoading = false[\s\S]{0,300}searchMoreLoading = false|resetMoreLoading/, 'load/clear 须复位全部 MoreLoading')
})

test('广场点赞/收藏 409 已达成不回滚不弹英文码', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /already_liked/, '点赞认 409')
  assert.match(s, /already_favorited/, '收藏认 409')
})

test('取关/删好友确认框期间锁行，防双击叠两个确认', () => {
  for (const f of ['views/Friends.vue', 'views/Follows.vue']) {
    const s = read(f)
    assert.match(s, /confirming/, f + ' 确认期间须占位锁')
  }
})

test('关注状态跨 tab 同步，不点错方向', () => {
  for (const f of ['views/Friends.vue', 'views/Follows.vue']) {
    const s = read(f)
    assert.match(s, /syncFollowState|syncFollowing/, f + ' toggle 后同步各列表 is_following')
  }
})

test('好友搜人进行中不许点加载更多串旧词结果', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /loadMore[\s\S]{0,200}searching\.value/, 'loadMore 须挡 searching')
})

test('备注保存快照发送值，保存途中编辑不被静默吞', () => {
  const s = read('views/FriendRemark.vue')
  assert.match(s, /const sent = remark\.value\.trim\(\)/, '保存须快照')
})
