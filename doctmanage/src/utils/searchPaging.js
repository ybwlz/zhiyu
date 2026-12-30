// 笔记搜索分页（2026-12-26）：后端 /api/search offset 分页的前端小工具。
// 追加下一页按 id 去重（翻页期间有新笔记插入时 offset 会重叠一条），
// 加载更多文案明说共几篇、已显示几篇，不让人猜后面还有没有。
import { t } from '../i18n/index.js'
export function mergeNotePage(existing, next) {
  const seen = new Set((existing || []).map((x) => x.id))
  return (existing || []).concat((next || []).filter((x) => !seen.has(x.id)))
}

export function searchMoreLabel(total, shown) {
  return t('加载更多笔记（共 {total} 篇，已显示 {shown} 篇）', { total, shown })
}
