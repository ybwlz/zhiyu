import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { goodsAction } from '../src/utils/webSync4.js'

const docs = readFileSync(new URL('../src/views/Docs.vue', import.meta.url), 'utf8')
const admin = readFileSync(new URL('../src/views/Admin.vue', import.meta.url), 'utf8')
const square = readFileSync(new URL('../src/views/NotesSquare.vue', import.meta.url), 'utf8')

test('阅览室顶部有标题（与 App 口径一致），不是只有搜索框', () => {
  assert.match(docs, /<h1[^>]*class="room-title"[^>]*>\{\{ \$t\('阅览室'\) \}\}<\/h1>/)
})

test('阅览室等读/读完的书默认直接可见，不被折叠的文件夹头藏起来', () => {
  // 默认展开：记录的是「被收起的组」，没收起过的一律展开
  assert.match(docs, /closedFolders/)
  assert.doesNotMatch(docs, /默认全部收起/)
})

test('阅览室搜索时等读区有匹配，不再同时喊没有匹配', () => {
  assert.match(docs, /noMatchAtAll/)
})

test('书房搜索时继续写与底部收藏/待复习退场，结果不被无关区块埋住', () => {
  assert.match(admin, /v-if="resumeList\.length && !searchText\.trim\(\)"/)
  assert.match(admin, /<div v-if="!searchText\.trim\(\)" class="wb-bottom">/)
  assert.match(admin, /搜索结果/)
})

test('商城价格只出现一次：价格行标价，按钮就写兑换', () => {
  assert.deepEqual(
    goodsAction({ type: 'badge', sku: 'badge:scholar', cost: 300, owned: false }, 900, 'inkwhite'),
    { key: 'buy', label: '兑换', disabled: false })
})

test('广场合集横幅在推荐流、章节不散列（后端排除 + 横幅唯一入口）', () => {
  assert.match(square, /series-banner/)
  assert.match(square, /banner-scroll/)
})
