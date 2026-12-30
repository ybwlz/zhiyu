import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// 网页动态/好友二走（2026-12-30）：390+1280+玄黑截图逐页走查的真问题锁住防回退。
const SRC = new URL('../src/', import.meta.url).pathname
const read = (p) => readFileSync(join(SRC, p), 'utf8')

test('动态：好友备注在关注动态里也显示（备注只在好友列表认人等于白设）', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /remarkMap/, '须拉好友备注映射')
  assert.match(s, /api\.get\('\/friends'\)/, '备注走好友接口（单向私有）')
  assert.match(s, /remark \|\| nick/, '作者名优先备注')
})

test('动态：维度进 URL（刷新/回退/深链落在关注的人，不每次回我的动态）', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /route\.query\.scope/, '初始维度认 URL')
  assert.match(s, /router\.replace/, '切维度同步 URL')
})

test('动态：按天计数是当天总数，不是已分页渲染的那几条', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /dayTotals/, '须按全部筛选结果数当天条数')
  assert.doesNotMatch(s, /\{\{ day\.items\.length \}\} 条/, '不许拿已渲染条数冒充当天总数')
})

test('动态：空态「去发现用户」直达发现 tab，不落到关注列表让人再点一次', () => {
  const s = read('views/Activity.vue')
  assert.match(s, /\/zhiyu\/friends\?tab=discover/, '去发现用户须带 tab=discover')
})

test('好友：390 下 tab 单行横滑、行内按钮换到第二行（名字不被三按钮挤成省略号）', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /\.f-tabs \{ flex-wrap: nowrap; overflow-x: auto/, 'tab 不许折成两排')
  assert.match(s, /\.f-acts \{ order: 3; width: 100%/, '窄屏按钮整行右对齐')
})

test('好友：搜人失败把后端原话说出来（关键词太长不许报成网络问题）', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /searchErrorMsg/, '须保存后端错误文案')
  assert.match(s, /e\.response\?\.data\?\.error/, '须读后端 error')
})

test('好友：删好友确认框认备注名（列表里叫什么，确认框就叫什么）', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /u\.remark \|\| u\.nickname \|\| u\.username/, '确认框优先备注')
})

test('备注页：字数可见、改了没存点返回先确认、说明与实际显示范围一致', () => {
  const s = read('views/FriendRemark.vue')
  assert.match(s, /remark\.length/, '须显示已输入字数')
  assert.match(s, /confirmDialog/, '未保存返回须确认')
  assert.match(s, /关注动态/, '说明须写清备注也在关注动态显示')
})

test('他人主页：阅读足迹空态不许对着别人说「读一篇笔记就开始」（那是说给自己听的）', () => {
  const s = read('views/Profile.vue')
  assert.match(s, /isMe \? \$t\('还没有阅读记录/, '空态文案须分自己/他人')
})

test('好友：窄屏 tab 横滑时当前 tab 自动滚进视野（发现页不许看不见自己在哪）', () => {
  const s = read('views/Friends.vue')
  assert.match(s, /scrollIntoView/, '须把当前 tab 滚进视野')
  assert.match(s, /f-tab\.on/, '认当前 tab')
})
