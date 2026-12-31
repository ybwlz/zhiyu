// 网页消息/群聊四走（2026-12-31）：当用户走清单抓到的断点
// ① 清空私聊：前端传的是对方 public_id，后端 int() 直接 500，
//    清空永远失败；清空后会话列表预览还留着旧最后一条。
// ② 选人认备注：建群/加成员的好友列表只显昵称、搜索不认备注
//    （后端 /friends 明明带 remark）；群成员列表没备注也没搜索，
//    人多只能干滚；@候选同样不认备注。
// ③ 会话列表搜索：预览显 [图片]/[文件]/发送者，搜这些词却搜不到
//    （只搜正文原文，图片正文是 URL）；系统通知搜标题搜不到；
//    全角英文搜不到半角用户名。
// ④ 置顶/免打扰：乐观更新/回滚写在打开菜单时的旧行对象上，
//    轮询把列表换成新行后，改动落空、回滚也回不到眼前这条。
// ⑤ 长按菜单：窄屏（200% 缩放等效 195）钳位算出负坐标冲出屏外，
//    英文长说明时高度超估算冲出底边；滑动列表也触发长按菜单。
// ⑥ 系统通知只拉第一页 20 条，第 21 条起在消息页永远看不到。
// ⑦ 群头：成员详情没拉到时显「0 位成员」装空；详情失败竞态
//    串到别的群；群管理公告草稿被切群后的旧请求盖掉。
// ⑧ 通知中心：删除按钮上按回车，keyup 冒泡顺带打开这条通知；
//    批量标已读把本来已读的也算进成功数。
// ⑨ 发送超 2000 字：输入框被清空、留一个永远重发不出去的失败
//    气泡，应先明说并把草稿留在输入框里。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')
const noti = readFileSync(new URL('../src/views/Notifications.vue', import.meta.url), 'utf8')
const be = readFileSync(new URL('../../backend/routes/messages_routes.py', import.meta.url), 'utf8')
const { filterMentionCandidates } = await import('../src/utils/mentionPicker.js')

test('清空私聊认 public_id，不再 int() 崩；清空后刷新列表', () => {
  const seg = be.slice(be.indexOf('def message_clear'), be.indexOf('def _ai_reply'))
  assert.doesNotMatch(seg, /to_user_id = int\(data\.get/)
  assert.match(seg, /_resolve_dm_peer/)
  const fe = msg.slice(msg.indexOf('async doClear'), msg.indexOf('async loadMsgs'))
  assert.match(fe, /loadConvs\(\)/)
  assert.match(fe, /hasMore = false/)
})

test('选人认备注：建群/加成员显示与搜索都认 remark', () => {
  assert.match(msg, /filterFriends[\s\S]{0,300}f\.remark/)
  // 两处选人行都把备注放第一位显示
  assert.ok((msg.match(/f\.remark \|\| f\.nickname/g) || []).length >= 2)
})

test('群成员带备注、能搜成员；@候选认备注', () => {
  const detail = be.slice(be.indexOf('def group_detail'), be.indexOf("@bp.route('/api/groups/<int:gid>', methods=['PATCH'])"))
  assert.match(detail, /friend_remarks/)
  assert.match(msg, /visibleMembers/)
  assert.match(msg, /搜索成员/)
  const list = [
    { id: 1, nickname: '小明', username: 'xiaoming', remark: '同桌' },
    { id: 2, nickname: '小红', username: 'xiaohong', remark: '' },
  ]
  assert.deepEqual(filterMentionCandidates(list, '同桌', 9).map(p => p.id), [1])
  assert.deepEqual(filterMentionCandidates(list, 'XIAO', 9).map(p => p.id), [1, 2])
})

test('会话搜索认预览词与全角：图片/文件/发送者/通知标题', () => {
  assert.match(msg, /normSearch/)
  assert.match(msg, /normalize\('NFKC'\)/)
  const fc = msg.slice(msg.indexOf('filteredConvs()'), msg.indexOf('showAi()'))
  assert.match(fc, /previewOf\(c\.last, c\.last_kind\)/)
  assert.match(fc, /groupPreviewText\(g\)/)
  assert.match(fc, /last_sender_name/)
  const sn = msg.slice(msg.indexOf('showNotices()'), msg.indexOf('latestNotice()'))
  assert.match(sn, /latestNotice/)
})

test('置顶/免打扰落到当前列表行，失败只回滚该条', () => {
  assert.match(msg, /applyConvPref\(/)
  const seg = msg.slice(msg.indexOf('async toggleConvPref'), msg.indexOf('noteServerTime(serverTime)'))
  assert.match(seg, /applyConvPref\(menu\.scope, menu\.targetId, field, next\)/)
  assert.match(seg, /applyConvPref\(menu\.scope, menu\.targetId, field, before\)/)
})

test('长按菜单钳位不冲屏、滑动取消长按', () => {
  const seg = msg.slice(msg.indexOf('openConvMenu(e, scope, row)'), msg.indexOf('sortConvs()'))
  assert.match(seg, /Math\.max\(8, Math\.min\(/)
  assert.match(seg, /getBoundingClientRect\(\)/)
  assert.match(msg, /@pointermove="onConvPointerMove"/)
  assert.match(msg, /onConvPointerMove\(e\)/)
})

test('系统通知能翻更早，轮询不冲掉已翻页', () => {
  assert.match(msg, /loadMoreNotices/)
  assert.match(msg, /noticesTotal/)
  assert.match(msg, /查看更早的通知/)
})

test('群头成员数/群名有详情兜底，详情竞态不串群', () => {
  assert.match(msg, /gMembers\.length \|\| \(activeGroupRow/)
  assert.match(msg, /gDetailName/)
  const seg = msg.slice(msg.indexOf('async loadGroupDetail'), msg.indexOf('async sendGroup'))
  assert.match(seg, /if \(gid === this\.activeGroup\) this\.gDetailError = true/)
})

test('通知中心键盘不串、批量计数只数未读', () => {
  assert.match(noti, /@keyup\.enter\.self="onItem\(n\)"/)
  const seg = noti.slice(noti.indexOf('async function markSelectedRead'), noti.indexOf('async function deleteSelected'))
  assert.match(seg, /const unreadPicked/)
})

test('发送超 2000 字先明说留草稿', () => {
  assert.match(msg, /draft\.trim\(\)\.length > 2000|text\.length > 2000/)
  assert.match(msg, /一次最多发 2000 字/)
})


test('图片消息认签名 URL，不显原文串', () => {
  const seg = msg.slice(msg.indexOf('isImageMsg(c)'), msg.indexOf('previewOf(c, kind)'))
  assert.ok(seg.includes('(\\?[^\\s]*)?$'), seg)
})
