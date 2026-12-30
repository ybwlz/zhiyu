// 网页群消息搜索接入 + 书房文件夹/回收站复走（2026-12-29）
// ① 群聊此前没有搜聊天记录入口，后端 /groups/<id>/messages/search
//    已有（不在群 403、撤回不回）；接整页搜索、结果定位高亮、
//    语音/文件摘要不空白、找不到/失败明说可重试。
// ② 书房文件夹：重命名/移入文件夹还是弹窗（填东西用页面）；
//    新建回车可重复提交、失败只有 toast；当前文件夹被别处删了
//    还停在空列表装空文件夹；孤儿 folder_id 的笔记在书架上消失。
// ③ 回收站：回前台刷新失败整页换成错误态、已加载列表被吞；
//    搜索大小写敏感且搜不到没去处；批量处理中能切批量/清空。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, existsSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')
const admin = readFileSync(new URL('../src/views/Admin.vue', import.meta.url), 'utf8')
const bin = readFileSync(new URL('../src/views/RecycleBin.vue', import.meta.url), 'utf8')
const utilUrl = new URL('../src/utils/webGroupSearch.js', import.meta.url)

test('群聊有搜聊天记录入口，走后端搜索接口', () => {
  assert.match(msg, /:aria-label="\$t\('搜索群聊天记录'\)"/)
  assert.match(msg, /\/messages\/search\?q=/)
  assert.match(msg, /encodeURIComponent/)
})

test('搜索整页：找不到明说、失败可重试、总数超限明说', () => {
  assert.match(msg, /gSearchOpen/)
  assert.match(msg, /没找到「/)
  assert.match(msg, /gSearchError/)
  assert.match(msg, /只显示最新/)
})

test('点结果定位高亮（复用 around 定位）', () => {
  assert.match(msg, /locateGroupMsg\(m\.id, 'search'\)/)
})

test('摘要工具：语音/文件/图片不空白，关键词分段高亮', async () => {
  assert.ok(existsSync(utilUrl), 'webGroupSearch.js 应存在')
  const u = await import(utilUrl.href)
  assert.equal(u.groupMsgSummary({ kind: 'voice', attachment: { duration: 7 }, content: '[语音] 7秒' }), '[语音] 7秒')
  assert.match(u.groupMsgSummary({ kind: 'voice', attachment: {}, content: '' }), /语音/)
  assert.match(u.groupMsgSummary({ kind: 'file', attachment: { name: '讲义.pdf', size: 2048 }, content: '讲义.pdf' }), /讲义\.pdf/)
  assert.match(u.groupMsgSummary({ kind: 'file', attachment: null, content: '' }), /文件/)
  assert.equal(u.groupMsgSummary({ kind: 'text', content: '/uploads/a.png' }), '[图片]')
  assert.equal(u.groupMsgSummary({ kind: 'text', content: '' }), '（空消息）')
  const seg = u.highlightSegments('明天交明天作业', '明天')
  assert.deepEqual(seg.map(s => s.text), ['明天', '交', '明天', '作业'])
  assert.deepEqual(seg.map(s => !!s.hit), [true, false, true, false])
  assert.equal(u.searchKeywordError('   '), '先输入要找的词')
  assert.match(u.searchKeywordError('x'.repeat(101)), /100/)
  assert.equal(u.searchKeywordError('作业'), '')
})

test('文件夹重命名/移入不用弹窗，页内面板+失败留页', () => {
  assert.doesNotMatch(admin, /aria-label="重命名文件夹"[^>]*modal|modal-card[^>]*aria-label="重命名文件夹"/)
  assert.doesNotMatch(admin, /modal-card[^>]*aria-label="移入文件夹"/)
  assert.match(admin, /renameError/)
  assert.match(admin, /moveError/)
  assert.match(admin, /newFolderError/)
})

test('文件夹防重复提交与名称上限', () => {
  assert.match(admin, /if \(!name \|\| this\.creatingFolder\) return/)
  assert.match(admin, /if \(!this\.moveTarget \|\| this\.moving\) return/)
  assert.match(admin, /maxlength="100"/)
})

test('当前文件夹已不存在时回全部，孤儿笔记不从书架消失', () => {
  assert.match(admin, /activeFolder = 'all'/)
  assert.match(admin, /knownIds|orphan/)
})

test('回收站刷新失败不吞已加载列表', () => {
  assert.match(bin, /loadError\.value = !items\.value\.length/)
  assert.match(bin, /refreshError/)
})

test('回收站搜索不分大小写、搜不到给去处、批量处理中锁定', () => {
  assert.match(bin, /toLowerCase\(\)\.includes\(q\.value\.toLowerCase\(\)\)/)
  assert.match(bin, /清空搜索/)
  assert.match(bin, /batchProgress/)
})
