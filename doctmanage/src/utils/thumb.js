// 列表缩略图（2026-12-27 性能批）：本站 /uploads/ 图按显示尺寸封顶
// 拼 ?w=，后端生成并缓存缩略图，不再拉原图当头像/封面/配图。
// 外链、data:、已带 w 的原样返回；签名参数保留（w 追加在后面）。
export function thumbUrl(url, width) {
  if (!url || typeof url !== 'string') return url
  if (!url.startsWith('/uploads/')) return url
  if (/[?&]w=/.test(url)) return url
  return url + (url.includes('?') ? '&' : '?') + 'w=' + width
}
