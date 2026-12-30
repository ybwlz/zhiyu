// 网页阅读页纯逻辑（供单测）：进度口径 / 系列上下篇 / 公开判定
// 定案（yao）：阅读进度只算正文，读到正文结尾即 100%，评论/打分区不算。
import { t as tr } from '../i18n/index.js'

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
  const title = it.series?.title || tr('合集')
  const label = it.total ? tr('{title} · 第 {pos}/{total} 章', { title, pos: it.position, total: it.total }) : title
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

/** 批注贴图地址：后端已返回签名 /uploads/…?exp&sig，原样用；老相对路径补 /uploads/ */
export function annImgSrc(p) {
  const s = String(p || '').trim()
  if (!s) return ''
  if (/^(https?:|data:|blob:)/i.test(s)) return s
  if (s.startsWith('/uploads/')) return s
  return '/uploads/' + s.replace(/^\/+/, '')
}

const MARGIN_LABELS = { bookmark: '书签', highlight: '高亮', underline: '下划线', 'margin-note': '页边注', ink: '墨迹', image: '贴图' }

/**
 * App 页边注行 → 网页只读列表。段落批注（kind=note 无 ann_type）已在正文
 * :::annotation 框里显示、涂鸦（kind=doodle）由墨迹层显示，都不重复列；
 * 其余书签/高亮/下划线/页边注/贴图此前网页整批不显示，这里列出来。
 */
export function marginNotesFromRows(rows) {
  if (!Array.isArray(rows)) return []
  const out = []
  for (const r of rows) {
    if (!r) continue
    const type = r.ann_type || (r.kind === 'bookmark' ? 'bookmark' : r.kind === 'image' ? 'image' : '')
    if (!MARGIN_LABELS[type]) continue
    let data = r.ann_data
    if (typeof data === 'string') { try { data = JSON.parse(data) } catch (e) { data = null } }
    const progress = data && typeof data.progress === 'number'
      ? Math.min(1, Math.max(0, data.progress)) : null
    // 印章横向位置（App 书签 ann_data.stamp_x）：网页印章锚定正文相对位置用
    const stampX = data && typeof data.stamp_x === 'number'
      ? Math.min(1, Math.max(0, data.stamp_x)) : null
    out.push({
      id: r.id, type, label: MARGIN_LABELS[type],
      text: String(r.note_text || ''), anchor: String(r.sel_text || (data && data.anchor_text) || ''),
      img: annImgSrc(r.img_path), progress, stampX,
      audit: String(r.audit_status || ''),
    })
  }
  return out
}

// 下载开关口径（与后端 _check_download_allowed / preview 一致）：
// 作者关了下载（downloadable=0）时只有作者与管理员能下载/看原文件附件，
// 其余人界面上就不摆点了才 403 的按钮。无字段的旧数据按开放。
export function canDownloadDoc(doc, user) {
  if (!doc) return false
  if (doc.downloadable !== 0) return true
  if (!user) return false
  return user.id === doc.user_id || user.role === 'admin'
}
