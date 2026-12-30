// 群内搜聊天记录（网页，2026-12-29）：结果摘要与关键词高亮分段。
// 后端 /api/groups/<id>/messages/search 只回本群未撤回消息；
// 摘要口径与气泡一致：语音说秒数、文件说文件名、图片不露路径。

import { t } from '../i18n/index.js'
export function searchKeywordError(raw) {
  const q = String(raw || '').trim()
  if (!q) return t('先输入要找的词')
  if (q.length > 100) return t('关键词太长了，最多 100 字')
  return ''
}

const IMG_RE = /^(\/uploads\/|https?:\/\/).+\.(png|jpe?g|gif|webp)(\?.*)?$/i

export function groupMsgSummary(m) {
  if (!m) return t('（空消息）')
  const att = m.attachment || {}
  if (m.kind === 'voice') {
    const d = Number(att.duration)
    if (Number.isFinite(d) && d > 0) return t('[语音] {p1}秒', { p1: Math.round(d) })
    return String(m.content || '').trim() || t('[语音]')
  }
  if (m.kind === 'file') {
    const name = String(att.name || m.content || '').trim()
    return name ? t('[文件] {p1}', { p1: name }) : t('[文件]')
  }
  const text = String(m.content || '').trim()
  if (!text) return t('（空消息）')
  if (IMG_RE.test(text)) return t('[图片]')
  return text
}

// 把摘要按关键词切段，命中段 hit=true；大小写不敏感（后端 LIKE 同口径）
export function highlightSegments(text, keyword) {
  const s = String(text || '')
  const q = String(keyword || '').trim()
  if (!s) return []
  if (!q) return [{ text: s, hit: false }]
  const lower = s.toLowerCase()
  const needle = q.toLowerCase()
  const out = []
  let i = 0
  for (;;) {
    const at = lower.indexOf(needle, i)
    if (at < 0) break
    if (at > i) out.push({ text: s.slice(i, at), hit: false })
    out.push({ text: s.slice(at, at + needle.length), hit: true })
    i = at + needle.length
  }
  if (i < s.length) out.push({ text: s.slice(i), hit: false })
  return out.length ? out : [{ text: s, hit: false }]
}
