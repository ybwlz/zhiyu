// 2026-12-26 网页编辑页+阅读页其余面走查：游客评论丢字 / 编辑自动保存竞态丢字 / 离开无提示
import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'fs'
import { commentDraftKey, serializeCommentDraft, parseCommentDraft } from '../src/utils/webReader.js'
import { saveRaceDecision } from '../src/utils/webSync.js'

const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')

test('游客评论草稿：按笔记存本机，登录回来能恢复，空草稿不留', () => {
  assert.equal(commentDraftKey('abc123'), 'zhiyu_cmt_draft_abc123')
  const raw = serializeCommentDraft({ text: '写了一大段评论', anchor: '某段' })
  assert.deepEqual(parseCommentDraft(raw), { text: '写了一大段评论', anchor: '某段' })
  assert.equal(serializeCommentDraft({ text: '  ', anchor: '' }), null, '空评论不存草稿')
  assert.equal(parseCommentDraft('坏数据'), null)
  assert.equal(parseCommentDraft(null), null)
})

test('阅读页：评论输入即存草稿、打开恢复、发表成功清掉；游客点发表带回跳去登录', () => {
  const s = read('src/views/NoteReader.vue')
  assert.ok(s.includes('commentDraftKey'), '评论草稿要按笔记存本机')
  assert.ok(s.includes('restoreCommentDraft'), '打开阅读页要恢复未发表的评论')
  assert.ok(s.includes('clearCommentDraft'), '发表成功要清草稿')
  assert.ok(s.includes("redirect"), '去登录要带 redirect 回本篇，不能把人扔到官网首页')
  assert.ok(!s.includes("router.push('/login')"), '不许裸跳 /login（丢字+不回跳）')
})

test('自动保存竞态：保存期间又打字，旧保存完成不能清暂存/报已保存，必须再存一轮', () => {
  // 保存开始快照 A，期间改成 B，保存完成时当前是 B
  assert.deepEqual(saveRaceDecision('A', 'B'), { clearLocalDraft: false, dirty: true, reschedule: true })
  assert.deepEqual(saveRaceDecision('A', 'A'), { clearLocalDraft: true, dirty: false, reschedule: false })
})

test('编辑页：竞态决策接进保存流程，忙时自动保存改期不丢弃，离开前落暂存+关页提示', () => {
  const s = read('src/views/EditNote.vue')
  assert.ok(s.includes('saveRaceDecision'), '保存完成要按竞态决策处理，不能无条件 clearDraft')
  assert.ok(s.includes('beforeunload'), '有未保存内容时关页/刷新要提示')
  assert.ok(s.includes('onBeforeRouteLeave'), '站内离开编辑页要先落暂存/触发保存')
})

test('编辑页：点开没改不建本机暂存；手机端高度扣 tab 栏不盖状态栏', () => {
  const s = read('src/views/EditNote.vue')
  assert.ok(s.includes('snapshot() === savedSnapshot) return'), '没改字不许落暂存/挂已暂存徽标')
  assert.ok(s.includes('100dvh - 56px'), '手机编辑页要扣掉底部 tab 栏高度')
})
