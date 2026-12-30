// 语音消息网页端工具（2026-12-28）：此前网页无录音/播放，
// 后端 kind=voice（1-60 秒、≤5MB、webm/ogg/mp3/wav/m4a/mp4/aac）。
// 这里只放纯函数，录音/播放状态机在 Messages.vue。

import { t } from '../i18n/index.js'
export const VOICE_MAX_SECONDS = 60
export const VOICE_MAX_BYTES = 5 * 1024 * 1024

/** 会话列表/通知预览：[语音] X秒，不漏内容与地址。 */
export function voicePreview(duration) {
  const d = Math.round(Number(duration) || 0)
  return d > 0 ? t('[语音] {p1}秒', { p1: d }) : t('[语音]')
}

/** 气泡里的时长：8″ */
export function fmtVoiceDuration(duration) {
  const d = Math.max(1, Math.round(Number(duration) || 1))
  return `${d}″`
}

/** 气泡宽度随长短（短的不占满、长的不拉满屏）。 */
export function voiceBubbleWidth(duration) {
  const d = Math.min(VOICE_MAX_SECONDS,
    Math.max(1, Number(duration) || 1))
  return Math.round(96 + (d / VOICE_MAX_SECONDS) * 140)
}

/** 按浏览器支持挑录音格式：Chrome/Edge webm、Safari mp4、Firefox ogg。 */
export function pickRecorderMime(isTypeSupported) {
  const candidates = [
    'audio/webm;codecs=opus', 'audio/webm',
    'audio/mp4', 'audio/ogg;codecs=opus', 'audio/ogg',
  ]
  if (typeof isTypeSupported !== 'function') return ''
  return candidates.find(m => {
    try { return !!isTypeSupported(m) } catch (e) { return false }
  }) || ''
}

/** 上传文件名：后缀跟实际 mime 走，后端按魔数再核一遍。 */
export function voiceFileName(mime) {
  const m = String(mime || '')
  if (m.includes('mp4') || m.includes('m4a')) return 'voice.m4a'
  if (m.includes('ogg')) return 'voice.ogg'
  if (m.includes('mpeg') || m.includes('mp3')) return 'voice.mp3'
  if (m.includes('wav')) return 'voice.wav'
  if (m.includes('aac')) return 'voice.aac'
  return 'voice.webm'
}

/** 录音失败说人话并给去处，不把英文 DOMException 甩给用户。 */
export function recorderErrorText(err) {
  const name = (err && err.name) || ''
  if (name === 'NotAllowedError' || name === 'SecurityError') {
    return t('麦克风权限被拒了：在浏览器地址栏左侧的站点设置里允许麦克风，再点重试')
  }
  if (name === 'NotFoundError' || name === 'OverconstrainedError') {
    return t('没找到麦克风：接上耳机或检查系统录音设备后再试')
  }
  if (name === 'NotReadableError' || name === 'AbortError') {
    return t('麦克风被别的软件占着：关掉正在用麦克风的应用后再试')
  }
  return t('录音没能开始，请检查麦克风后重试')
}
