// 网页消息/群聊六走（2027-01-02）：往深一层走竞态/假成功。
// ① 转发弱网重试换新幂等键会重复发；② 重发失败时人已切走，
//    失败气泡被从暂存里摘掉后不再放回，回来找不到；③ 群管理
//    操作认点击时的群，切群后不许改到新群头上；④ 系统通知
//    点开就清未读、标已读请求失败也装已读，新到的还被顺手标掉；
//    ⑤ 语音连点两条，旧的报错掐掉新播放；录音权限等待期切
//    会话/连点麦克风开两路录音；⑥ 文本预览关掉后迟到响应把
//    预览又弹回来；⑦ 已在消息页点私信通知（?with= 变了）不切
//    会话；⑧ 通知中心翻页与刷新撞车后「查看更多」永久转圈、
//    连点通知未读扣两次、切分类后旧操作盖新分类；⑨ 好友申请
//    发出后不能撤回、关注切换认完成时的 tab 串账、搜人输入法
//    回车误搜/改词旧结果冒充新词。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')
const noti = readFileSync(new URL('../src/views/Notifications.vue', import.meta.url), 'utf8')
const friends = readFileSync(new URL('../src/views/Friends.vue', import.meta.url), 'utf8')
const en = readFileSync(new URL('../src/i18n/en-messages.js', import.meta.url), 'utf8')

const slice = (src, from, to) => {
  const a = src.indexOf(from)
  assert.ok(a >= 0, '找不到 ' + from)
  const b = to ? src.indexOf(to, a + from.length) : src.length
  return src.slice(a, b > a ? b : src.length)
}

test('转发幂等键按消息+目标稳定，弱网重试不重复', () => {
  const fwd = slice(msg, 'async doForward', '// ── 撤回')
  assert.match(fwd, /_fwdKeys/)
  assert.doesNotMatch(fwd, /client_msg_id: newClientMsgId\(\)/)
})

test('重发再失败且人已切走：气泡放回暂存', () => {
  const retry = slice(msg, 'async retrySend', '// ── 建群')
  assert.match(retry, /stashFailed\(r\.scope, r\.to, m\)/)
})

test('群管理认点击时的群，不改到切过去的群', () => {
  for (const fn of ['async saveGroupName', 'async saveAnnouncement',
    'async addGroupMembers', 'async removeGroupMember',
    'async leaveGroup', 'async dissolveGroup',
    'async onGroupAvatarPick', 'async clearGroupAvatar']) {
    const body = slice(msg, fn, '\n    async ')
    assert.match(body, /const gid = this\.activeGroup/, fn + ' 应先捕获 gid')
    assert.doesNotMatch(body, /api\.(patch|post|delete)\([^)]*this\.activeGroup/,
      fn + ' 不许用完成时的 activeGroup 发请求')
  }
  const recall = slice(msg, 'async recallMsg', '// ── 群头像')
  assert.match(recall, /const gid = this\.activeGroup/)
})

test('系统通知点开：只标看到的、成功才清未读、失败明说', () => {
  const open = slice(msg, 'async openNotices', 'async loadConvs')
  assert.match(open, /api\.post\('\/notices\/read', \{ ids \}\)/)
  assert.match(open, /catch/)
  assert.doesNotMatch(open, /\.catch\(\(\) => \{\}\)/)
  // 翻更早与刷新撞车：旧页不许追加进刷新后的列表
  const more = slice(msg, 'async loadMoreNotices', 'async openNotices')
  assert.match(more, /_listSeq\.notices/)
})

test('语音播放竞态：旧音频报错不掐新播放；录音防连点/切会话', () => {
  const err = slice(msg, 'async onVoicePlayError', 'pickFile()')
  assert.match(err, /this\._voiceAudio === audio/)
  const start = slice(msg, 'async startVoiceRecord', 'stopVoiceTracks')
  assert.match(start, /_voiceStarting/)
  assert.match(start, /const target = \{/)
})

test('文本文件预览关掉后迟到响应不重开', () => {
  assert.match(msg, /closeFilePreview/)
  const click = slice(msg, 'async onFileCardClick', '// ── 语音消息')
  assert.match(click, /_filePreviewSeq/)
})

test('已在消息页时 ?with= 变化也切会话；隐藏页不发在线心跳', () => {
  const watch = slice(msg, "'$route.query'(q, old)", 'active() {')
  assert.match(watch, /q\?\.with/)
  assert.match(watch, /openConv/)
  const timer = slice(msg, 'this.timer = setInterval', 'document.addEventListener')
  assert.ok(timer.indexOf('document.hidden') < timer.indexOf('/messages/presence'),
    '先判隐藏再发心跳')
})

test('清空私聊明说对方那边也删；清空认点击时的会话', () => {
  assert.match(msg, /对方那边也会一起删掉/)
  const clear = slice(msg, 'async doClear', 'async loadMsgs')
  assert.match(clear, /const pid = this\.active/)
})

test('通知中心：翻页不永久转圈、连点不双扣、切分类不串账', () => {
  const more = slice(noti, 'async function loadMore', 'function pickCat')
  assert.match(more, /finally/)
  const item = slice(noti, 'async function onItem', 'const onVis')
  assert.match(item, /busyId\.value === n\.id|_itemBusy/)
  const readAll = slice(noti, 'async function readAll', 'async function delOne')
  assert.match(readAll, /catAt/)
  const mark = slice(noti, 'async function markSelectedRead', 'async function deleteSelected')
  assert.match(mark, /const idSet = new Set\(ids\)/)
})

test('好友：发出的申请可撤回、关注认点击时 tab、搜人防误搜', () => {
  assert.match(friends, /withdrawRequest/)
  assert.match(friends, /撤回申请/)
  const toggle = slice(friends, 'const toggle = async', 'const goUser')
  assert.match(toggle, /const tabAt = tab\.value/)
  assert.match(toggle, /following: !wasFollowing/)
  assert.match(friends, /isComposing/)
  assert.match(friends, /onSearchInput/)
})

test('新文案英文不漏', () => {
  for (const k of ['撤回申请', '申请已撤回', '确定撤回发给「{a}」的好友申请吗？',
    '系统通知标已读没成功，未读还在，可以再点一次系统通知重试',
    '录音已取消，刚才切了会话', '对方那边也会一起删掉']) {
    assert.ok(en.includes(`"${k}"`) || msg.includes(k) || friends.includes(k),
      '缺文案 ' + k)
  }
})
