import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页广场/动态/好友五走（2027-01-02）：遗留两件锁住防回退——
// 关注/粉丝超 200 能翻页、动态服务端分页不全量拉。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('关注/粉丝列表带 offset/limit 翻页，加载更多续拉不重拉', () => {
  const s = read('views/Follows.vue')
  assert.match(s, /offset=/, '列表请求带 offset')
  assert.match(s, /loadMore/, '有加载更多续拉')
  assert.match(s, /hasMore/, '按真总数判还有没有下一页')
})

test('关注/粉丝搜索明说只在已加载范围找（还没翻完时）', () => {
  const s = read('views/Follows.vue')
  assert.match(s, /已加载/, '搜索范围提示说人话')
})

test('动态走服务端分页：docs 带 page/limit/sort=updated，不全量拉', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /sort=updated/, '纯按更新时间翻页，置顶不插队')
  assert.match(s, /page=/, 'docs 请求带 page')
  assert.doesNotMatch(s, /\/docs\?scope=mine&t=/, '我的动态不许再全量拉')
  assert.doesNotMatch(s, /scope=public&following=1&t=/, '关注动态不许再全量拉')
})

test('动态分类 chips 按当前维度向服务端要，不靠已加载条目凑', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /\/docs\/types\?scope=/, '分类按 scope 拉')
})

test('动态总数读服务端真总数，不拿已加载条数冒充', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /x-total-count/, '总数读 X-Total-Count')
  assert.doesNotMatch(s, /const total = computed\(\(\) => filteredRecords\.value\.length\)/,
    '总数不许等于已加载条数')
})

test('动态加载更多失败明说可重试，不装到底', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /moreError/, '续拉失败有状态')
})

test('好友列表有竞态序号：旧响应不盖刚删的好友/取关', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /listSeq/, '关注/粉丝列表序号')
  assert.match(s, /friendsSeq/, '好友列表序号')
  assert.match(s, /loadMoreFollow/, '好友页关注/粉丝也能续拉')
})

test('发现页刷新好友状态，申请中不卡死', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /t === 'friends' \|\| t === 'discover'\) loadFriends\(\)/)
})

test('备注页 rid 变了重载、保存认已加载的好友 id', () => {
  const s = read('views/FriendRemark.vue')
  assert.match(s, /watch\(\(\) => route\.params\.rid/)
  assert.match(s, /api\.put\('\/friends\/' \+ friend\.value\.id/)
})

test('合集加入/追更切本不串状态、busy 不卡死', () => {
  const s = read('views/Series.vue')
  assert.match(s, /collectId[\s\S]{0,400}busyAct\.value = ''/)
  assert.match(s, /wasFollowing[\s\S]{0,600}detail\.value\.is_following = !wasFollowing/)
})

test('广场关注集并集不覆盖逐行同步的已关注', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /_syncedFollowed/, '逐行同步集单独记')
  assert.doesNotMatch(s, /this\.followingIds = new Set\(\(res\.data \|\| \[\]\)\.map/)
})

test('广场关注流取关后整段重拉补位，不本地扣总数', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /取关后[\s\S]{0,400}this\.load\(true\)/)
  assert.doesNotMatch(s, /feedTotal = Math\.max\(0, this\.feedTotal -/)
})

test('广场合集栏静默失败记错误、刷新翻页互斥有序号', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /_seriesSeq/)
  assert.match(s, /seriesRefreshing/)
  assert.doesNotMatch(s, /if \(!silent\) this\.seriesError/)
})

test('发布框图片没传完不许发布', () => {
  const s = read('views/NotesSquare.vue')
  assert.match(s, /:disabled="publishing \|\| uploadingImg"/)
})

test('合集列表重载复位翻页按钮、我的合集认 has_more', () => {
  const s = read('views/Series.vue')
  assert.match(s, /loadList[\s\S]{0,600}loadingMore\.value = false/)
  assert.match(s, /hasMore\.value = !!d\.has_more/)
  assert.doesNotMatch(s, /curTab === 'mine' \? false/)
})
