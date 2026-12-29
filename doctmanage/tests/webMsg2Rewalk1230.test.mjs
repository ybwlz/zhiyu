// 网页消息/群聊二走（2026-12-30）：当用户走六条路径抓到的断点
// ① 多选图片/文件：选图时在群 A、上传中切到单聊 B，图被发进 B
//    （sendImage/sendFile 读的是发送瞬间的当前会话，不是选文件时
//    的会话）；文字发送中选图，sendImage 因 sending 静默丢图。
// ② @选人键盘：光标在中间打 @ 不弹面板（只认草稿末尾）；面板
//    开着没匹配时回车把没打完的 @ 直接发出去；Tab 跳走焦点。
// ③ 语音气泡：暂停后再点是从头播不是续播；点「完成发送」后
//    立刻切会话，cancelVoiceRecord 把待发送的语音取消掉；
//    时长缺失时读屏念「语音，秒」。
// ④ 搜索定位：中文输入法选词回车触发搜索；改了词旧结果还挂着
//    像新词的结果；定位失败搜索页已关、结果找不回；Esc 关不掉
//    搜索页；搜「图片/文件」搜不到（摘要却写 [图片]/[文件]）。
// ⑤ 撤回占位：撤回入口按浏览器本地时钟算 2 分钟，时区不同
//    入口不出现/假出现，应以服务端时间为准。
// ⑥ 全部已读：后端不清群 @ 通知（进群清、全部已读不清，铃铛
//    残留）；列表拉失败时按钮禁用没法清；轮询旧响应能把刚清掉
//    的徽标盖回来（列表请求无序号守卫）。
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const msg = readFileSync(new URL('../src/views/Messages.vue', import.meta.url), 'utf8')
const be = readFileSync(new URL('../../backend/routes/messages_routes.py', import.meta.url), 'utf8')
const { mentionQueryAtEnd, applyMentionPick, applyMentionPickAt } =
  await import('../src/utils/mentionPicker.js')

test('@ 光标在中间也能选人：查询与插入认光标位置', () => {
  assert.equal(mentionQueryAtEnd('你好 @小 明天见', 5), '小')
  assert.equal(mentionQueryAtEnd('你好 @小 明天见'), null) // 旧口径不变
  const r = applyMentionPickAt('你好 @小 明天见', 'xiaoming', 5)
  assert.equal(r.text, '你好 @xiaoming 明天见')
  assert.equal(r.cursor, 13)
  assert.equal(applyMentionPick('你好 @小', 'alice'), '你好 @alice ')
  assert.match(msg, /mentionCursor/)
  assert.match(msg, /mentionQueryAtEnd\(this\.draft, cursor\)/)
})

test('@ 面板没匹配时回车/Tab 不发送不跳焦点', () => {
  const seg = msg.slice(msg.indexOf('onEnterKey(e)'), msg.indexOf('onDraftInput(e)'))
  assert.match(seg, /mentionCandidates\[this\.mentionIndex\][\s\S]{0,300}e\.preventDefault\(\)/)
  assert.doesNotMatch(seg, /if \(e\.key === 'Tab'\) \{ this\.mentionOpen = false; return \}/)
})

test('多选图片/文件发回选文件时的会话，不串到切过去的会话', () => {
  assert.match(msg, /const target = \{ scope: this\.activeGroup \? 'group' : 'direct', to: this\.activeGroup \|\| this\.active \}/)
  assert.match(msg, /sendImage\(url, target\)/)
  assert.match(msg, /sendFile\(att, target\)/)
  assert.match(msg, /pushUploadFailed\(file, 'image', target\)/)
  assert.match(msg, /pushUploadFailed\(file, 'file', target\)/)
})

test('文字发送中选图/文件不静默丢：sendImage/sendFile 不被 sending 挡', () => {
  const img = msg.slice(msg.indexOf('async sendImage'), msg.indexOf('insertEmoji'))
  assert.doesNotMatch(img, /if \(this\.sending\) return/)
  const file = msg.slice(msg.indexOf('async sendFile'), msg.indexOf('// ── 群管理'))
  assert.doesNotMatch(file, /if \(this\.sending\) return/)
  const voice = msg.slice(msg.indexOf('async sendVoice'), msg.indexOf('stopVoiceIf'))
  assert.doesNotMatch(voice, /if \(!to \|\| this\.sending\) return/)
})

test('语音完成发送后切会话不被取消；暂停可续播', () => {
  assert.match(msg, /_voiceSession/)
  assert.match(msg, /action === 'send'\) return/)
  assert.match(msg, /voicePausedId/)
  assert.match(msg, /继续播放/)
  // 时长缺失不念「语音，秒」
  assert.doesNotMatch(msg, /\(m\.attachment\.duration \|\| ''\) \+ '秒'/)
})

test('搜索：输入法回车不搜、改词清旧结果、Esc 关页、定位失败回搜索页', () => {
  assert.match(msg, /onSearchKey/)
  assert.match(msg, /isComposing/)
  assert.match(msg, /onSearchInput/)
  assert.match(msg, /gSearchOpen\) \{ this\.closeGroupSearch\(\)/)
  assert.match(msg, /dmSearchOpen\) \{ this\.closeDmSearch\(\)/)
  assert.match(msg, /pickGroupSearchResult[\s\S]{0,300}gSearchOpen = true/)
  assert.match(msg, /pickDmSearchResult[\s\S]{0,300}dmSearchOpen = true/)
})

test('后端搜索认「图片/文件」摘要词', () => {
  assert.match(be, /'图片' in q/)
  assert.match(be, /'文件' in q/)
  assert.match(msg, /图片.*搜|搜.*图片/)
})

test('撤回入口以服务端时间为准', () => {
  assert.match(msg, /_serverOffsetMs/)
  assert.match(msg, /Date\.now\(\) \+ \(this\._serverOffsetMs \|\| 0\)/)
})

test('全部已读清群 @ 通知；列表失败也能点；列表请求有序号守卫', () => {
  const seg = be.slice(be.indexOf('def messages_read_all'), be.indexOf("@bp.route('/api/messages', methods=['GET'])"))
  assert.match(seg, /type='mention'/)
  assert.match(seg, /mentions/)
  assert.doesNotMatch(msg, /:disabled="readAllBusy \|\| !totalUnread"/)
  assert.match(msg, /_listSeq/)
})
