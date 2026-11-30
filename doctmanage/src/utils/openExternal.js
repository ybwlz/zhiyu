// 在系统默认浏览器里打开外部链接（官网、下载地址、图片原图等）。
// 桌面端（Tauri/WebView2）不能直接 window.open：_blank 在 WebView2 里没有处理，
// 点了会静默失败（官网弹窗“打开官网”点不动就是这个原因），必须走 Rust 的
// open_external 命令（cmd /C start，见 src-tauri/src/lib.rs，已注册 + 已授权）。
// 网页版没有 Tauri 运行时，直接 window.open 新标签页。
import { isDesktopApp } from './env.js'

export function openExternal(url) {
  if (!url) return
  try {
    if (isDesktopApp() && window.__TAURI__?.core?.invoke) {
      window.__TAURI__.core.invoke('open_external', { url }).catch(() => {
        window.open(url, '_blank', 'noopener')
      })
      return
    }
  } catch (e) { /* 掉到下面的浏览器分支 */ }
  window.open(url, '_blank', 'noopener')
}
