// 官网层在根路径，应用层统一挂在 /zhiyu 前缀下。
// 见 docs/移动端与官网分层设计.md §1.2 与 router/index.js
export const APP_PREFIX = '/zhiyu'

/**
 * 把应用内路径补上 /zhiyu 前缀。
 * appPath('/learn') → '/zhiyu/learn'
 * 已带前缀的路径原样返回，避免叠前缀。
 */
export function appPath(p) {
  const s = p.startsWith('/') ? p : '/' + p
  if (s === APP_PREFIX || s.startsWith(APP_PREFIX + '/')) return s
  return APP_PREFIX + s
}

/** 官网层路径（保持根路径，不加前缀） */
export const sitePath = (p) => (p.startsWith('/') ? p : '/' + p)
