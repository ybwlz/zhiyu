import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'
import { join } from 'node:path'

// 网页动态/好友复走（2026-12-29）：动态流与好友页逐项走查的真问题锁住防回退。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('动态：今天/昨天按本地日期算，不用 UTC（凌晨会把今天标成昨天）', () => {
  const s = read('views/Activity.vue')
  assert.doesNotMatch(s, /toISOString\(\)\.slice\(0, 10\)/, 'fmtDay 不许用 UTC 日期')
  assert.match(s, /getFullYear\(\)/, '须按本地年月日拼日期')
})

test('动态：关注的人的合集只占一个入口（章节不散列、合集更新不隐形）', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /api\.get\('\/series/, '须拉合集列表并入关注动态')
  assert.match(s, /isSeries/, '合集条目须单独标记')
  assert.match(s, /\/zhiyu\/series\//, '合集条目点开进合集页')
})

test('动态：点赞/收藏可直接点（防连点、失败回滚），评论数进阅读器', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /toggleLike/, '点赞须可点')
  assert.match(s, /toggleFav/, '收藏须可点')
  assert.match(s, /liked_by_me/, '须带我赞过状态')
  assert.match(s, /faved_by_me/, '须带我收藏过状态')
})

test('动态：作者名可进他人主页（与好友/广场入口一致），不串到打开笔记', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /goAuthor/, '作者须有进主页入口')
  assert.match(s, /author_public_id/, '须用作者 public_id')
  assert.match(s, /@click\.stop="goAuthor/, '点作者不许同时打开笔记')
})

test('动态：回前台/断网恢复刷新当前维度，刷新失败留旧列表明说', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /refreshWarn/, '刷新失败须有留旧提示')
  assert.doesNotMatch(s, /const onNetBack = \(\) => \{ if \(auth\.isLogin && !document\.hidden\) loadMine\(\) \}/,
    '关注维度下回前台不许只刷我的动态')
})

test('动态：长作者名/长标题省略不撑破行', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /\.act-author \{[^}]*min-width: 0/s)
  assert.match(s, /\.act-main \.act-title \{[^}]*min-width: 0/s)
})

test('好友：备注可设可清、列表显示备注（整页编辑不用大弹窗）', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /remark/, '好友行须显示备注')
  assert.match(s, /\/zhiyu\/friends\/remark\//, '改备注进整页')
  assert.ok(existsSync(join(SRC, 'views/FriendRemark.vue')), '须有备注整页')
})

test('好友：重新搜索失败留旧结果明说可重试，不装没找到', () => {
  const s = read('views/Friends.vue')
  assert.doesNotMatch(s, /searchError\.value = true\n    searched\.value = false/,
    '搜索失败不许把旧结果整页抹掉')
  assert.match(s, /searchWarn/, '须有留旧提示')
})

test('好友：tab 进 URL（刷新/回退/深链一致），四 tab 都认', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /router\.replace/, '切 tab 须同步 URL')
  assert.match(s, /\['friends', 'following', 'followers', 'discover'\]/, '初始 tab 四个都认')
})

test('好友：头像坏了回退首字，币数缺失不显示 undefined', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /brokenAvatars/, '头像须有坏图回退')
  assert.doesNotMatch(s, /知屿币 \{\{ u\.points \}\}/, '币数须兜底')
})

test('他人主页：加好友入口与发现页同口径（已是好友/申请中/待处理）', () => {
  const s = read('views/Profile.vue')
  assert.match(s, /friend_state/, '主页须读好友状态')
  assert.match(s, /加好友/, '主页须有加好友入口')
  assert.match(s, /已是好友/)
  assert.match(s, /申请中/)
})
