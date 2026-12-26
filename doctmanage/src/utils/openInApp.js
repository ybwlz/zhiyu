// 分享页唤起 App（2026-12-26）：形态与 App 深链解析口一致——
// 笔记 zhiyu://notes/<public_id>、合集 zhiyu://series/<id>；
// 复制出去的 https 链接同形态，装了 App 点开进 App、没装看网页。
const KEY_RE = /^[A-Za-z0-9_-]{1,64}$/

export function appDeepLink(kind, key) {
  const k = String(key ?? '')
  if (!KEY_RE.test(k)) return ''
  if (kind === 'note') return `zhiyu://notes/${k}`
  if (kind === 'series') return `zhiyu://series/${k}`
  return ''
}

export function shareUrl(kind, key) {
  const k = String(key ?? '')
  if (!KEY_RE.test(k)) return ''
  if (kind === 'note') return `https://www.zhiyur.cn/zhiyu/notes/${k}`
  if (kind === 'series') return `https://www.zhiyur.cn/zhiyu/series/${k}`
  return ''
}

export function isMobileBrowser(ua) {
  const s = ua ?? (typeof navigator !== 'undefined' ? navigator.userAgent : '')
  return /Android|iPhone|iPad|iPod/i.test(s)
}

export const DOWNLOAD_PATH = '/download'

// 试着唤起 App：跳 zhiyu:// 后若页面切到后台说明 App 打开了，
// 不再提示；超时页面还在前台 = 大概率没装，回调 onFail 给下载
// 去处（不自动跳走，不把正在看的内容弄丢）。
export function tryOpenApp(kind, key, { onFail, timeoutMs = 1600 } = {}) {
  const link = appDeepLink(kind, key)
  if (!link || typeof window === 'undefined') {
    onFail?.()
    return false
  }
  let settled = false
  const onVisibility = () => {
    if (document.hidden) settled = true
  }
  document.addEventListener('visibilitychange', onVisibility)
  window.setTimeout(() => {
    document.removeEventListener('visibilitychange', onVisibility)
    if (!settled && !document.hidden) onFail?.()
  }, timeoutMs)
  window.location.href = link
  return true
}
