// 2026-12-26 网页广场/书房二轮深走：游客动作、失败不装空/不假成功、防连点、合集栏翻页、书房入口与排序
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const sq = () => read('src/views/NotesSquare.vue')
const st = () => read('src/views/Admin.vue')

test('广场游客点赞/收藏/分享唤起登录并带回跳，不再点了没反应', () => {
  const s = sq()
  assert.ok(s.includes('requireLogin'), '游客动作要有统一唤起登录')
  assert.ok(s.includes("redirect: '/zhiyu/notes'"), '登录后要回广场')
  for (const fn of ['toggleLike', 'toggleFav', 'shareNote']) {
    const i = s.indexOf('async ' + fn)
    assert.ok(i >= 0 && s.slice(i, i + 400).includes('requireLogin'), fn + ' 游客要先唤起登录')
  }
})

test('广场点赞收藏失败不假成功、防连点；关注防连点', () => {
  const s = sq()
  assert.ok(s.includes('busyActions'), '点赞/收藏/分享要防连点')
  assert.ok(!s.includes("catch (e) { /* 未登录或失败 */ }"), '失败不许静默吞掉装没事')
  assert.ok(!s.includes("catch (e) { /* 忽略 */ }\n        this.liked[n.id] = false"), '取消点赞失败不许照样减数')
  assert.ok(s.includes('followBusy'), '关注按钮要防连点')
})

test('广场发布登录过期后按钮不永久卡在发布中', () => {
  const s = sq()
  const i = s.indexOf('async publishDraft')
  const body = s.slice(i, i + 2200)
  assert.ok(body.includes('finally'), 'publishing 必须在 finally 复位，401 早退也不能卡死')
})

test('广场合集栏能查看更多并明说到底，横幅不再摆点了没变化的查看更多', () => {
  const s = sq()
  const seriesTab = s.slice(s.indexOf("tab === 'series'"), s.indexOf('sq-topics'))
  assert.ok(seriesTab.includes('loadMoreSeries'), '合集栏里要能翻下一页（此前只有横幅下有按钮且点了看不见变化）')
  assert.ok(seriesTab.includes('已经到底啦') || seriesTab.includes('共 '), '合集栏要明说共几本/到底')
  const banner = s.slice(s.indexOf('series-banner'), s.indexOf("tab === 'series'"))
  assert.ok(!banner.includes('loadMoreSeries'), '横幅只露前 8 本，下面的查看更多点了没变化，应去掉只留查看全部')
})

test('广场搜索无结果给去处，关注列表拉不到不下没关注的结论', () => {
  const s = sq()
  assert.ok(s.includes('followingError'), '关注列表失败要有独立状态')
  const empty = s.slice(s.indexOf("feedItems.length === 0"), s.indexOf('v-else-if="tab !== \'series\'" class="feed"'))
  assert.ok(empty.includes('clearSearch'), '搜索无结果要给清除搜索的去处')
  assert.ok(empty.includes('followingError'), '关注空态要区分拉取失败')
})

test('广场刷新失败留旧信息流并明说，回前台静默刷新不闪骨架', () => {
  const s = sq()
  assert.ok(s.includes('loading && !notes.length'), '有旧内容时刷新不许整页换骨架')
  assert.ok(s.includes('feedError && feedItems.length'), '刷新失败留旧时要明说显示的是之前的')
  assert.ok(s.includes('visibilitychange'), '回前台要刷新当前页（定案）')
})

test('书房笔记/文件夹加载失败不装空、不摆假 0，回前台刷新不闪加载中', () => {
  const s = st()
  assert.ok(s.includes('notesError'), '笔记加载失败要有独立状态')
  assert.ok(s.includes('foldersError'), '文件夹加载失败要有独立状态')
  assert.ok(s.includes('resp.ok'), 'fetch 必须查状态码，401 的错误对象不许当笔记列表')
  assert.ok(s.includes('Array.isArray(data)'), '非数组响应不许塞进 myNotes')
  assert.ok(!s.includes("catch (e) { /* 忽略 */ }\n      this.loading = false"), '加载失败不许静默装空')
})

test('书房文件夹篇数含子文件夹', () => {
  const s = st()
  assert.ok(s.includes('descendantIds') || s.includes('含子'), '父文件夹篇数要含子文件夹里的笔记')
})

test('书房删除/移动/删文件夹失败留弹窗可重试，不假成功', () => {
  const s = st()
  const del = s.slice(s.indexOf('async confirmDelete()'), s.indexOf('async confirmDelete()') + 900)
  assert.ok(!/finally \{[^}]*delOpen = false/.test(del), '删除失败不许关弹窗装没事，要留着可重试')
  const mv = s.slice(s.indexOf('async confirmMove()'), s.indexOf('async confirmMove()') + 1400)
  assert.ok(!/finally \{[^}]*moveTarget = null/.test(mv), '移动失败不许清目标，确认按钮点了要还能重试')
  const fd = s.slice(s.indexOf('async confirmDeleteFolder()'), s.indexOf('async confirmDeleteFolder()') + 900)
  assert.ok(!/finally \{[^}]*folderDelTarget = null/.test(fd), '删文件夹失败不许清目标')
})

test('书房加入阅览室失败回滚明说，收藏句子/待复习失败不装空', () => {
  const s = st()
  assert.ok(s.includes('roomBusy'), '阅览室切换要防连点')
  assert.ok(s.includes('favError') && s.includes('reviewError'), '收藏句子/待复习失败要明说不装空')
  assert.ok(s.includes('sentenceError'), '收藏句子取全文失败不许说没有可收藏的句子')
})

test('书房有草稿箱/回收站入口，笔记列表可排序', () => {
  const s = st()
  assert.ok(s.includes("/zhiyu/drafts") && s.includes('草稿箱'), '书房要能直达草稿箱')
  assert.ok(s.includes("/zhiyu/recycle-bin") && s.includes('回收站'), '书房要能直达回收站')
  assert.ok(s.includes('sortMode'), '笔记列表要有排序（最近更新/最早/标题）')
})
