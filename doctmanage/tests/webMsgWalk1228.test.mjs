// 网页消息页深走（2026-12-28）：语音/@/撤回/置顶静音一致性走查查出的真问题。
// - 群聊 @ 只有占位提示、无选人入口，用户得自己记昵称/用户名打字，
//   打错一个字提醒就静默不发。补选人面板，插入 @用户名（后端精确命中口径）。
// - 多选图片只发第一张、其余静默丢弃。
// - 切会话/回列表时正在播的语音不停，气泡没了声音还在。
// - 文件/图片上传步失败只有 toast、无重发气泡（文字/语音都有）。
// - 群已解散/被移出后回前台仍反复请求进不去的群。
// - 列表预览：文件只显文件名看不出是文件、群聊不显谁发的。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }
const msg = read('src/views/Messages.vue')

t('群聊 @ 有选人面板，插入 @用户名（后端精确口径）', () => {
  assert(msg.includes('mentionOpen'), '无 mention 面板状态')
  assert(msg.includes('pickMention'), '无 pickMention')
  // 插入走共享 applyMentionPick（遗留组九抽 util，群聊/评论同口径）
  assert(msg.includes('applyMentionPickAt(this.draft, m.username, this.mentionCursor)'), '插入不走 @用户名口径')
  assert(msg.includes('mentionCandidates'), '候选不按输入过滤')
})
t('@ 面板不含自己、成员没拉到时明说', () => {
  assert(/mentionCandidates[\s\S]{0,400}meId/.test(msg), '候选未排除自己')
  assert(msg.includes('群成员没加载出来'), '成员为空时不装没人可@')
})
t('多选图片逐张发，不静默丢弃', () => {
  assert(!msg.includes('const file = files[0]'), '仍只取第一张')
  assert(/for \(const file of files\)/.test(msg), '未逐张处理')
})
t('切会话/回列表停语音播放', () => {
  for (const fn of ['openGroup', 'openConv', 'backToList']) {
    const i = msg.indexOf('async ' + fn) >= 0 ? msg.indexOf('async ' + fn) : msg.indexOf(fn + '()')
    assert(i >= 0, fn + ' 不存在')
    assert(msg.slice(i, i + 400).includes('stopVoicePlayback'), fn + ' 不停语音')
  }
})
t('文件/图片上传失败留重发气泡', () => {
  assert(msg.includes("pushUploadFailed(file, 'file', target)"), '文件失败无原文件重发')
  assert(msg.includes("pushUploadFailed(file, 'image', target)"), '图片失败无原文件重发')
  assert(/_retry: \{ scope:[^}]*kind, file, clientMsgId: newClientMsgId\(\) \}/.test(msg), '失败气泡不带原文件')
  assert(/r\.kind === 'file' && !r\.attachment/.test(msg), '重发不补上传文件')
  assert(/r\.kind === 'image'/.test(msg), '重发不处理图片')
})
t('群进不去后回前台不再反复请求', () => {
  const i = msg.indexOf('onVisible()')
  assert(msg.slice(i, i + 400).includes('!this.gGone'), 'onVisible 未守 gGone')
})
t('列表预览文件带[文件]、群聊带发送者', () => {
  assert(msg.includes('last_kind'), '预览不用 last_kind')
  assert(msg.includes('[文件]'), '文件预览无 [文件]')
  assert(msg.includes('last_sender_name'), '群预览无发送者')
})
t('语音气泡下不露 [语音] 正文（v-else 链）', () => {
  assert.equal((msg.match(/v-else-if="!\(m\.kind === 'voice' && m\.attachment\)"/g) || []).length, 2)
})
console.log(pass + ' passed')
