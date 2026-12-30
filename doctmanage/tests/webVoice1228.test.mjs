// 语音消息网页端（2026-12-28）：此前网页无录音/发送/播放入口。
// 真路径断言：工具纯函数行为 + Messages.vue 真接 MediaRecorder、
// 语音气泡播放/进度/失败重试、权限被拒明说给去处、通知文案。
import fs from 'fs'
import assert from 'assert'
const read = p => fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8')
let pass = 0
const t = (name, fn) => { try { fn(); pass++; console.log('ok -', name) } catch (e) { console.log('FAIL -', name, ':', e.message); process.exitCode = 1 } }

const {
  VOICE_MAX_SECONDS, voicePreview, fmtVoiceDuration, voiceBubbleWidth,
  pickRecorderMime, voiceFileName, recorderErrorText,
} = await import('../src/utils/webVoice.js')

t('时长上限 60 秒与后端一致', () => assert.equal(VOICE_MAX_SECONDS, 60))
t('预览文案 [语音] X秒', () => {
  assert.equal(voicePreview(8), '[语音] 8秒')
  assert.equal(voicePreview(0), '[语音]')
  assert.equal(voicePreview(null), '[语音]')
})
t('气泡时长显示', () => {
  assert.equal(fmtVoiceDuration(8), '8″')
  assert.equal(fmtVoiceDuration(60), '60″')
})
t('气泡宽度随长短、封顶不拉满', () => {
  assert(voiceBubbleWidth(2) < voiceBubbleWidth(30))
  assert(voiceBubbleWidth(60) <= 240)
  assert(voiceBubbleWidth(1) >= 90)
})
t('录音格式按浏览器支持挑（webm 优先，Safari mp4）', () => {
  assert.equal(pickRecorderMime(m => m.includes('webm')), 'audio/webm;codecs=opus')
  assert.equal(pickRecorderMime(m => m === 'audio/mp4'), 'audio/mp4')
  assert.equal(pickRecorderMime(() => false), '')
})
t('上传文件名后缀跟 mime 走', () => {
  assert.equal(voiceFileName('audio/webm;codecs=opus'), 'voice.webm')
  assert.equal(voiceFileName('audio/mp4'), 'voice.m4a')
  assert.equal(voiceFileName('audio/ogg;codecs=opus'), 'voice.ogg')
})
t('权限被拒明说给去处，不只报英文错', () => {
  const s = recorderErrorText({ name: 'NotAllowedError' })
  assert(s.includes('麦克风') && s.includes('站点设置'))
  assert(recorderErrorText({ name: 'NotFoundError' }).includes('没找到麦克风'))
  assert(recorderErrorText(null).includes('录音'))
})

const msg = read('src/views/Messages.vue')
t('消息页有录音入口（单聊+群聊，AI 会话不给）', () => {
  assert(msg.includes('startVoiceRecord'))
  assert((msg.match(/:aria-label="\$t\('发送语音'\)/g) || []).length >= 2)
  assert(msg.includes('!isAiPeer'))
})
t('真用 MediaRecorder + getUserMedia，60 秒自动停', () => {
  assert(msg.includes('navigator.mediaDevices.getUserMedia'))
  assert(msg.includes('new MediaRecorder'))
  assert(msg.includes('VOICE_MAX_SECONDS'))
})
t('录音态有取消/完成发送与计时', () => {
  assert(msg.includes('voice-rec-bar'))
  assert(msg.includes('cancelVoiceRecord'))
  assert(msg.includes('finishVoiceRecord'))
})
t('上传带 kind=voice+duration，发送 kind=voice', () => {
  assert(msg.includes("fd.append('kind', 'voice')"))
  assert(msg.includes("kind: 'voice'"))
})
t('语音气泡可播放：时长/进度/失败重试', () => {
  assert(msg.includes('voice-bubble'))
  assert(msg.includes('toggleVoicePlay'))
  assert(msg.includes('voiceProgress'))
  assert(msg.includes('播放失败'))
})
t('发送失败重发带语音附件', () => {
  assert(/r\.kind === 'voice'/.test(msg))
})
t('撤回正在播的语音停播', () => {
  assert(msg.includes('stopVoiceIf'))
})

const noti = read('src/utils/notiText.js')
t('通知文案显 [语音] X秒不漏内容', () => {
  assert(noti.includes("[语音]"))
  assert(noti.includes("e.kind === 'voice'"))
})

console.log(`\n${pass} passed`)
