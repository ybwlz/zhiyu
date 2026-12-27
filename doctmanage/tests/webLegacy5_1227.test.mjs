import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { notiText, notiIcon } from '../src/utils/notiText.js'

const read = p => readFileSync(new URL(p, import.meta.url), 'utf8')

test('好友通过通知有文案和图标', () => {
  assert.equal(notiText({ type: 'friend_accepted', nickname: '小明' }), '小明 通过了你的好友申请')
  assert.equal(notiIcon('friend_accepted'), 'smile')
  const noti = read('../src/views/Notifications.vue')
  assert.ok(noti.includes('friend_request,friend_accepted,follow'), '关注好友分类含通过通知')
})

test('闪卡整页编辑接 PATCH，失败留页', () => {
  const vue = read('../src/views/Flashcards.vue')
  assert.ok(vue.includes("tab === 'edit'"), '编辑是整页表单不是弹窗')
  assert.ok(vue.includes('api.patch(`/flashcards/${editing.value.id}`'), '保存走 PATCH')
  assert.ok(vue.includes('复习进度不会丢'), '明说改卡不丢进度')
  assert.ok(/catch[\s\S]{0,160}改动还在/.test(vue), '失败留页明说')
})

test('计划关联笔记入口与不可见明说', () => {
  const vue = read('../src/views/Plans.vue')
  assert.ok(vue.includes('关联笔记'), '有关联入口')
  assert.ok(vue.includes('api.put(`/plans/${p.id}/docs`'), '保存走计划 docs 接口')
  assert.ok(vue.includes('笔记已不可见'), '删了/转私密明说不显标题')
  assert.ok(vue.includes("scope: 'mine'"), '只选自己的笔记')
})

test('专注刷新恢复走服务端 current', () => {
  const vue = read('../src/views/Focus.vue')
  assert.ok(vue.includes("api.get('/focus/current')"), '进页面先问服务端有没有进行中的')
  assert.ok(vue.includes('remaining_sec'), '剩余时长以服务端为准')
  assert.ok(vue.includes('expired'), '过期未结自动收尾')
  assert.ok(vue.includes('autoFinishTried'), '自动收尾失败不每秒重试刷接口')
})
