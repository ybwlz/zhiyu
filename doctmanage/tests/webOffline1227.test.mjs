import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { classifyNetError, isUncertainResult, netErrorText } from '../src/utils/netState.js'
import { humanError } from '../src/utils/humanError.js'

const read = (p) => readFileSync(new URL(p, import.meta.url), 'utf8')
const app = read('../src/App.vue')
const docs = read('../src/views/Docs.vue')
const mall = read('../src/views/Mall.vue')
const pet = read('../src/views/Pet.vue')
const learn = read('../src/views/Learn.vue')
const edit = read('../src/views/EditNote.vue')
const reader = read('../src/views/NoteReader.vue')
const square = read('../src/views/NotesSquare.vue')
const messages = read('../src/views/Messages.vue')
const settings = read('../src/views/Settings.vue')

const timeoutErr = { code: 'ECONNABORTED', message: 'timeout of 30000ms exceeded' }
const offlineErr = { code: 'ERR_NETWORK', message: 'Network Error' }
const serverErr = { response: { status: 500, data: {} } }

test('错误分型：超时/断网/服务器错不混为一谈', () => {
  assert.equal(classifyNetError(timeoutErr), 'timeout')
  assert.equal(classifyNetError(offlineErr), 'offline')
  assert.equal(classifyNetError(serverErr), 'server')
  assert.equal(classifyNetError({ response: { status: 400, data: { error: '参数不对' } } }), 'client')
})

test('超时与断网后结果不明，不能断言没生效', () => {
  assert.equal(isUncertainResult(timeoutErr), true)
  assert.equal(isUncertainResult(offlineErr), true)
  assert.equal(isUncertainResult(serverErr), false)
  assert.match(netErrorText(timeoutErr, '购买失败'), /没确认|可能已经/)
  assert.match(netErrorText(offlineErr, '购买失败'), /连不上|网络/)
  assert.match(netErrorText(serverErr, '购买失败'), /服务器/)
  assert.match(humanError(timeoutErr, '保存失败'), /没确认|可能已经|等太久/)
  assert.doesNotMatch(humanError(timeoutErr, '保存失败'), /网络好像断了/)
})

test('全局断网条+恢复广播：断网明说、恢复通知当前页刷新', () => {
  assert.match(app, /zhiyu:net-recovered/)
  assert.match(app, /addEventListener\('offline'/)
  assert.match(app, /addEventListener\('online'/)
  assert.match(app, /网络断了/)
})

test('阅览室：加载失败不装空、刷新失败留旧、移出失败不假成功', () => {
  assert.match(docs, /roomError/)
  assert.doesNotMatch(docs, /catch \(e\) \{ roomList\.value = \[\] \}/)
  assert.doesNotMatch(docs, /catch \(e\) \{ \/\* 忽略 \*\/ \}\s*\n\s*roomList\.value = roomList\.value\.filter/)
  assert.match(docs, /addError|myNotesError/)
  assert.match(docs, /onNetRecovered/)
})

test('商城：刷新不塌成加载中、购买超时不明说明去明细核对', () => {
  assert.doesNotMatch(mall, /<div v-if="loading" class="center">加载中…<\/div>\s*\n\s*<EmptyState v-else-if="homeError/)
  assert.match(mall, /isUncertainResult/)
  assert.match(mall, /明细.*核对|核对.*明细/)
  assert.match(mall, /onNetRecovered/)
})

test('宠物：喂食/解锁超时不明先重拉对账，不只报操作失败', () => {
  assert.match(pet, /isUncertainResult/)
  assert.match(pet, /onNetRecovered/)
})

test('学习主页：刷新留旧不闪骨架、恢复/回前台自动刷新、竞态守卫', () => {
  assert.match(learn, /onNetRecovered/)
  assert.match(learn, /loadSeq|seq/)
  assert.doesNotMatch(learn, /loading\.value = true\n  loadError\.value = false/)
})

test('编辑页：断网打开不装空编辑器、恢复后自动重试保存', () => {
  assert.match(edit, /loadError/)
  assert.match(edit, /onNetRecovered/)
})

test('阅读页点赞收藏关注：失败走人话分型，不露原始错误码', () => {
  assert.doesNotMatch(reader, /toast\.error\(e\.response\?\.data\?\.error \|\| '操作失败'\)/)
})

test('广场/消息/设置：恢复网络也刷新（不只回前台）', () => {
  assert.match(square, /zhiyu:net-recovered|onNetRecovered/)
  assert.match(messages, /zhiyu:net-recovered|onNetRecovered/)
  assert.match(settings, /zhiyu:net-recovered|onNetRecovered/)
})
