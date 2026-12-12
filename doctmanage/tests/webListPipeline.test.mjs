import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { showListPipeline, listPipelinePayload } from '../src/utils/webPipeline.js'

const me = { id: 7 }
// 书房/我的列表接口不一定带 user_id，靠 ownList 标明是自己的列表
const ownPrivateNoUid = { id: 12, visibility: 'private', title: '我的私密笔记' }
const ownPrivate = { id: 12, user_id: 7, visibility: 'private', title: '我的私密笔记' }
const publicOther = { id: 13, user_id: 9, visibility: 'public', title: '别人的公开笔记' }
const privateOther = { id: 14, user_id: 9, visibility: 'private', title: '别人的私密笔记' }

test('列表入口：自己私密给（含书房列表无 user_id），别人公开给，别人私密不给', () => {
  assert.equal(showListPipeline(ownPrivateNoUid, me, true), true)
  assert.equal(showListPipeline(ownPrivate, me, false), true)
  assert.equal(showListPipeline(publicOther, me, false), true)
  assert.equal(showListPipeline(privateOther, me, false), false)
  assert.equal(showListPipeline(null, me, true), false)
})

test('列表入口：游客只在公开笔记上看得到（点先登录），私密不给', () => {
  assert.equal(showListPipeline(publicOther, null, false), true)
  assert.equal(showListPipeline(privateOther, null, false), false)
  assert.equal(showListPipeline(ownPrivate, null, false), false)
})

test('列表建任务载荷：明确点才建，resource_id 是这篇，目标不对不建', () => {
  assert.deepEqual(listPipelinePayload(ownPrivate, 'questions'),
    { kind: 'pipeline', target: 'questions', resource_id: 12 })
  assert.deepEqual(listPipelinePayload(publicOther, 'flashcards'),
    { kind: 'pipeline', target: 'flashcards', resource_id: 13 })
  assert.equal(listPipelinePayload(ownPrivate, 'nope'), null)
  assert.equal(listPipelinePayload(null, 'questions'), null)
  assert.equal(listPipelinePayload({ title: '没编号' }, 'questions'), null)
})

test('书房操作单与我的列表都挂了出题/闪卡入口', () => {
  const admin = readFileSync(new URL('../src/views/Admin.vue', import.meta.url), 'utf8')
  assert.match(admin, /出题到任务中心/)
  assert.match(admin, /生成闪卡/)
  assert.match(admin, /ctxPipeline\('questions'\)/)
  assert.match(admin, /ctxPipeline\('flashcards'\)/)
  const profile = readFileSync(new URL('../src/views/Profile.vue', import.meta.url), 'utf8')
  assert.match(profile, /出题到任务中心/)
  assert.match(profile, /生成闪卡/)
  assert.match(profile, /startListPipeline\(n, 'questions'\)/)
  assert.match(profile, /startListPipeline\(n, 'flashcards'\)/)
  // 游客点先登录，不直接建任务
  assert.match(profile, /请先登录/)
})
