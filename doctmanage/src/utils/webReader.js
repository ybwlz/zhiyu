// 网页阅读页纯逻辑（供单测）：进度口径 / 系列上下篇 / 公开判定
// 定案（yao）：阅读进度只算正文，读到正文结尾即 100%，评论/打分区不算。

/**
 * 正文进度百分比。
 * start = 正文顶（滚到这里开始计），end = 正文底到视口底的滚动位置。
 * 短文一屏能看完正文底 → 100。
 */
export function bodyProgressPct(scrollY, viewportH, bodyTop, bodyHeight) {
  if (!bodyHeight || bodyHeight <= 0) return 0
  const start = bodyTop
  const end = bodyTop + bodyHeight - viewportH
  if (end <= start) {
    return scrollY + viewportH >= bodyTop + bodyHeight ? 100 : 0
  }
  const pct = Math.round(((scrollY - start) / (end - start)) * 100)
  return Math.min(100, Math.max(0, pct))
}

/** 拖进度条/书签跳转：比例 → 滚动位置（1 = 正文结尾，不是页底评论区） */
export function scrollYForBodyRatio(ratio, viewportH, bodyTop, bodyHeight) {
  const r = Math.min(1, Math.max(0, Number(ratio) || 0))
  const start = bodyTop
  const end = Math.max(start, bodyTop + bodyHeight - viewportH)
  return Math.max(0, Math.round(start + r * (end - start)))
}

/**
 * /api/series/by-doc/<id> 的 items → 上下章。
 * 文章可同时编入多本，取第一本（后端按最近更新排）。
 * 章节对象带 public_id/title，openNote 直接可用。
 */
export function pickSeriesNeighbors(items) {
  if (!Array.isArray(items) || !items.length) return null
  const it = items[0]
  if (!it || (!it.previous && !it.next && !it.series?.id)) return null
  const title = it.series?.title || '合集'
  const label = it.total ? `${title} · 第 ${it.position}/${it.total} 章` : title
  return { prev: it.previous || null, next: it.next || null, label, seriesId: it.series?.id ?? null, seriesTitle: title }
}

/** 私密笔记不显打分与评论（yao 定案） */
export function isPublicDoc(doc) {
  return !!doc && doc.visibility === 'public'
}

/** 评论草稿：游客打了字点发表去登录，回来不能丢字。按笔记 key 存本机。 */
export function commentDraftKey(docKey) {
  return 'zhiyu_cmt_draft_' + String(docKey || '')
}
export function serializeCommentDraft({ text, anchor } = {}) {
  const t = String(text || '')
  if (!t.trim()) return null
  return JSON.stringify({ text: t, anchor: String(anchor || ''), ts: Date.now() })
}
export function parseCommentDraft(raw) {
  if (!raw) return null
  try {
    const d = JSON.parse(raw)
    if (!d || !String(d.text || '').trim()) return null
    return { text: String(d.text), anchor: String(d.anchor || '') }
  } catch (e) { return null }
}
