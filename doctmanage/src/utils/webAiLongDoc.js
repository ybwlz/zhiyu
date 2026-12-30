// 网页 AI 笔记草稿文件卡（2026-12-29 改真 agent）：卡只由模型调用
// propose_note_draft 工具产生（后端 note_draft 事件），前端不按
// 问题/长度/关键词猜。纯函数可单测。
import { t as tr } from '../i18n/index.js'

// Markdown → 纯文本（字数/摘录用）：去标记、压空白
export function aiPlainText(content) {
  return String(content || '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, '')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/【知屿(?:应用|操作|标题)[:：][^】]*】/g, '')
    .replace(/[#>*`_~|]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}

// 文件卡元信息：标题（首个 Markdown 标题 → 首句截断）、字数、开头摘录
export function longDocMeta(content) {
  const raw = String(content || '')
  const plain = aiPlainText(raw)
  let title = ''
  for (const line of raw.split('\n')) {
    const m = line.trim().match(/^#{1,6}\s+(.+)$/)
    if (m) { title = m[1].replace(/[*_`]+/g, '').trim(); break }
  }
  if (!title) {
    const first = plain.split(/[。！？\n]/).find(s => s.trim()) || ''
    title = first.trim().slice(0, 30) || tr('AI 长文')
  }
  if (title.length > 50) title = title.slice(0, 50)
  // 摘录跳过标题本身，从正文开头取
  let excerpt = plain
  if (excerpt.startsWith(title)) excerpt = excerpt.slice(title.length).trim()
  if (excerpt.length > 120) excerpt = excerpt.slice(0, 120).trimEnd() + '…'
  return { title, chars: plain.length, excerpt }
}

// 卡片状态行：生成中（字数实时涨）/已完成/没生成完/已停止
export function longDocStatus(m) {
  const chars = aiPlainText(m?.content).length
  if (m?.stream) return tr('生成中 · 已生成 {n} 字', { n: chars })
  if (m?.stopped) return tr('已停止 · 共 {n} 字', { n: chars })
  if (m?.failed) return tr('没生成完 · 已出 {n} 字，可重试', { n: chars })
  return tr('已完成 · 共 {n} 字', { n: chars })
}
