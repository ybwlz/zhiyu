// 2026-12-26 网页版广场遗留：右栏去重 / 发布框位置 / 关注空态 / 搜索合集优先
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { matchSeries } from '../src/utils/webSync2.js'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const sq = () => read('src/views/NotesSquare.vue')

test('右栏不再重复信息流：无热门榜/最新收录/社区数据面板，无平板横条，不再多拉一份全站笔记', () => {
  const s = sq()
  assert.ok(!s.includes('sq-right'), '右栏应删除')
  assert.ok(!s.includes('sq-rail-strip'), '平板热门横条应删除')
  assert.ok(!s.includes('社区数据'), '社区数据口径不真（只算非合集公开笔记）应删除')
  assert.ok(!s.includes('loadRail'), '不应再为右栏多拉一份全站公开笔记')
  assert.ok(!s.includes('hotNotes') && !s.includes('recentNotes') && !s.includes('comm.') && !s.includes('comm)'), '重复榜单计算应删除')
})

test('发布框：游客不摆登录发布框挡信息流；登录用户只在推荐流（非搜索）出现', () => {
  const s = sq()
  assert.ok(!s.includes('composer-guest'), '游客发布框应删除，游客直达信息流')
  assert.ok(!s.includes('登录后发布你的笔记'), '游客不应被发布框占首屏')
  assert.ok(/v-if="me && tab === 'recommend' && !search" class="composer"/.test(s),
    '登录发布框只在推荐流且非搜索结果时出现')
})

test('关注 tab 空态分三种且都有去处', () => {
  const s = sq()
  assert.ok(s.includes('followingLoaded'), '关注列表没拉完不能断言没关注任何人')
  assert.ok(s.includes('你还没有关注任何人'), '没关注任何人要明说')
  assert.ok(s.includes('你关注的人还没有公开笔记'), '关注了但暂无笔记要明说')
  assert.ok(s.includes('去推荐看看'), '空态给去推荐的去处')
  assert.ok(s.includes('搜人'), '没关注时给搜人的去处')
})

test('搜索合集优先：合集按标题/简介/作者/科目匹配，整本入口排在单篇前面', () => {
  const series = [
    { id: 1, title: '智能小车全套', description: '从零搭车', author_nickname: '甲', chapter_types: ['嵌入式'], chapter_count: 29 },
    { id: 2, title: '三角函数', description: '', author_nickname: '乙', chapter_types: ['数学'], chapter_count: 5 },
  ]
  assert.deepEqual(matchSeries(series, '智能小车').map(x => x.id), [1])
  assert.deepEqual(matchSeries(series, '数学').map(x => x.id), [2])
  assert.deepEqual(matchSeries(series, '甲').map(x => x.id), [1])
  assert.deepEqual(matchSeries(series, '不存在的词'), [])
  assert.deepEqual(matchSeries(series, '  '), [])
  const s = sq()
  const seriesIdx = s.indexOf('search-series')
  const feedIdx = s.indexOf('class="feed"')
  assert.ok(seriesIdx > -1 && feedIdx > -1 && seriesIdx < feedIdx, '搜索结果合集区应在单篇信息流前面')
  assert.ok(s.includes("'/zhiyu/series/' + s.id"), '合集结果整本入口进目录页')
})
