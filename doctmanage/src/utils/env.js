// 运行环境判定（官网层 / 应用层分流的依据）
//
// 桌面客户端：Tauri 侧 lib.rs 伪造 UA 含 Electron/33.0.0（沿用旧 Electron 壳的标记，
//   前端 main.js 已在用，见 html.desktop-electron）
// 手机 App：Tauri Android 构建，同 dist-electron 产物，UA 含 zhiyu/x.x.x
// 网页版：两者都没有 → 需要承载官网层（根路径 /）
//
// 路径约定：官网层在 /，应用层在 /zhiyu/ 下（见 utils/paths.js 与 router/index.js）
export const isDesktopApp = () => typeof navigator !== 'undefined'
  && navigator.userAgent.includes('Electron')

export const isAndroidApp = () => {
  if (typeof navigator === 'undefined') return false
  const ua = navigator.userAgent
  // 注意：桌面客户端的 UA 里也有 zhiyu/1.12.2（lib.rs 伪造的 UA 含 zhiyu 版本号 + Electron），
  // 不能只凭 zhiyu/\d 判定安卓——否则桌面会被误判为安卓：灰度开关永远进不了侧栏
  // （App.vue 的 desktopSidebar 分支），设置页“检查更新”也会错走安卓 APK 流程。
  // 安卓 UA 有 zhiyu/x.x.x 且没有 Electron，桌面 UA 两者都有，以 Electron 为准排除。
  return /zhiyu\/\d/i.test(ua) && !ua.includes('Electron')
}

/** 是否是客户端（桌面版或手机 App）——客户端不承载官网层 */
export const isAppShell = () => isDesktopApp() || isAndroidApp()

/** 是否是移动端布局（≤900px，与 NavBar/Home 的断点一致） */
export const isMobileViewport = () => typeof window !== 'undefined'
  && window.matchMedia('(max-width: 900px)').matches

/**
 * 冷启动落点（官网层与应用层的分界）
 * - 客户端（桌面/手机 App）：永远不进官网，未登录去登录页，已登录进学习
 * - 网页版：未登录落官网首页（/），已登录直进应用工作台，不再经过官网
 */
export function entryRoute(isLogin) {
  if (isAppShell()) return isLogin ? '/zhiyu/learn' : '/login'
  return isLogin ? '/zhiyu/learn' : '/'
}

/** 当前是否在官网层（根路径的营销/合规页，不是 /zhiyu/* 应用） */
export function isSitePath(path) {
  if (typeof path !== 'string') return false
  const p = (path.split('?')[0].replace(/\/+$/, '') || '/')
  if (p === '/' || p === '/login') return true
  return ['/features', '/download', '/changelog', '/guide', '/contact', '/terms', '/privacy'].includes(p)
}
