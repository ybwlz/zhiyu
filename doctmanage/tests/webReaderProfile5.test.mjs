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
