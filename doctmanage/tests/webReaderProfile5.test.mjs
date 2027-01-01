// 2027-01-01 网页阅读页/个人主页五走：
// 阅读：切篇后旧评论/互动/作者/评分响应不盖新篇；点赞收藏评论发表在途切篇不串改新篇计数与草稿。
// 主页：快速切用户旧主页响应不盖新用户；关注/加好友在途切人结果不落到新主页。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
const reader = () => read('src/views/NoteReader.vue')
const profile = () => read('src/views/Profile.vue')
const slice = (v, a, b) => v.slice(v.indexOf(a), v.indexOf(b, v.indexOf(a)))

test('阅读评论分页：请求绑定发起时的篇，切篇后旧页不盖新篇', () => {
  const v = reader()
  for (const fn of ['const loadComments', 'const loadMoreComments', 'const loadLatestComments']) {
    const body = slice(v, fn, '\nconst ')
    assert.ok(body.includes('const forDoc = docId.value'), fn + ' 先记发起篇')
    assert.ok(body.includes('docId.value !== forDoc'), fn + ' 回来先核对仍是同一篇')
  }
})

test('阅读互动/作者/评分：旧篇响应不盖新篇', () => {
  const v = reader()
  const load = slice(v, 'const load = async', '\n// 阅读时长上报')
  assert.ok(load.includes('seq !== loadSeq'), '互动状态回来核对序号')
  const author = slice(v, 'const loadAuthor', '\nconst followBusy')
  assert.ok(author.includes('const forDoc = docId.value') && author.includes('docId.value !== forDoc'), '作者卡绑定篇')
  const rating = slice(v, 'const loadRating', '\nconst openRate')
  assert.ok(rating.includes('const forDoc = docId.value') && rating.includes('docId.value !== forDoc'), '评分绑定篇')
})

test('阅读点赞/收藏/发表评论在途切篇：不串改新篇计数、不清新篇草稿', () => {
  const v = reader()
  for (const fn of ['const toggleLike', 'const toggleFav']) {
    const body = slice(v, fn, '\nconst ')
    assert.ok(body.includes('const forDoc = docId.value'), fn + ' 记发起篇')
    assert.ok(body.includes('docId.value === forDoc'), fn + ' 只有仍在原篇才改本地状态')
  }
  const send = slice(v, 'const sendComment', '\nconst commentLikeBusy')
  assert.ok(send.includes('const forDoc = docId.value'), '发表记发起篇')
  assert.ok(send.includes('docId.value !== forDoc'), '切篇后不碰新篇评论框/草稿/计数')
})

test('主页快速切用户：旧主页响应不盖新用户', () => {
  const v = profile()
  const load = slice(v, 'const loadProfile', '\nconst loadTab')
  assert.ok(load.includes('const forKey = route.params.key'), '记发起时的主页 key')
  assert.ok(load.includes('route.params.key !== forKey'), '回来核对 key 没变才落数据')
})

test('主页关注/加好友在途切人：结果不落到新主页', () => {
  const v = profile()
  const follow = slice(v, 'const toggleFollow', '\nconst friendBusy')
  assert.ok(follow.includes('const forUid = uid.value') && follow.includes('uid.value === forUid'), '关注绑定目标用户')
  const friend = slice(v, 'const requestFriend', '\nconst openChat')
  assert.ok(friend.includes('const forUid = uid.value') && friend.includes('uid.value === forUid'), '加好友绑定目标用户')
})

test('切篇结算旧篇并清批注/选区/确认框残余，上下篇与批注 loader 绑定篇', () => {
  const v = reader()
  const watch = slice(v, 'watch(() => route.params.key', '\n// ── 全屏阅读器')
  for (const k of ['reportRead()', 'saveProgress()', 'annMap.value = {}', 'marginNotes.value = []', 'selTip.value.show = false', 'delCmtOpen.value = false', 'annDelOpen.value = false']) {
    assert.ok(watch.includes(k), '切篇清理含 ' + k)
  }
  for (const fn of ['const loadNeighbors', 'const loadAnnData', 'const loadInkDrafts', 'const loadCmtMentionPeople']) {
    const body = slice(v, fn, '\nconst ')
    assert.ok(body.includes('const forDoc = docId.value') && body.includes('docId.value !== forDoc'), fn + ' 绑定篇')
  }
})

test('点赞收藏 409 对齐本地状态；AI 总结防连点；评论字数上限前端先拦', () => {
  const v = reader()
  assert.ok(v.includes("already_liked' && docId.value === forDoc"), '点赞 409 对齐')
  assert.ok(v.includes("already_favorited' && docId.value === forDoc"), '收藏 409 对齐')
  const ai = slice(v, 'const aiSummary', '\nconst ')
  assert.ok(ai.includes('if (summaryLoading.value) return'), '总结生成中连点直接返回')
  assert.ok(v.includes('commentText.trim().length > 1000'), '超 1000 字禁用发表并计数')
  assert.ok(v.includes('回复已删除的评论'), '父评论已删不明说空白回复')
  assert.ok(v.includes('replyTarget.value?.id === c.id'), '删掉正回复的评论清回复框')
})

test('主页切人清头像裁剪，关注目标在确认框前绑定', () => {
  const v = profile()
  const watch = slice(v, 'watch(() => route.params.key', '\n// 返回/前进键')
  assert.ok(watch.includes('cropVisible.value = false'), '切人清裁剪框')
  const follow = slice(v, 'const toggleFollow', '\nconst friendBusy')
  assert.ok(follow.indexOf('const forUid = uid.value') < follow.indexOf('confirmDialog'), '确认前先绑目标')
})
