import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import './design/fonts.css'
import './design/theme.css'
import './styles/docs-theme.css'
import './styles/custom-blocks.css'
import './styles/code-group.css'
import './styles/annotation.css'
import 'highlight.js/styles/github-dark.css' // Switched to github-dark for cleaner look
import App from './App.vue'
import router from "@/router/index.js";
import { initTheme } from '@/design/theme.js'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import { createPinia } from 'pinia';
import { installSignedImgResign } from '@/utils/signedImg.js'

const app = createApp(App)

for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
    app.component(key, component)
}

const pinia = createPinia()

app.use(router)
// 提示全局兜底（与 utils/toast.js 的单例配合）：同一时间最多只显示 1 条提示，
// 相同内容自动合并成一条（带计数）。全站提示统一走 utils/toast.js，不许直接调 ElMessage
//（守卫测试 tests/webElMessageAdmin2.test.mjs 防回潮），这里是最后一道兜底。
// 2026-11-30 用户截图：设置-关于-检查更新点了之后满屏都是“已是最新版本”。
app.use(ElementPlus, { message: { max: 1, grouping: true } })
app.use(pinia)
initTheme()

// 滚动条平时隐藏、滚动时才显形（桌面软件式的悬浮滚动条）：任何地方一滚动就给
// <html> 加 is-scrolling，停 900ms 后摘掉；样式在 styles/docs-theme.css。
let scrollHideTimer = 0
window.addEventListener('scroll', () => {
  document.documentElement.classList.add('is-scrolling')
  clearTimeout(scrollHideTimer)
  scrollHideTimer = setTimeout(() => document.documentElement.classList.remove('is-scrolling'), 900)
}, { capture: true, passive: true })

// Electron 桌面版：导航栏自身作为标题栏（容器可拖拽，交互元素可点），无需额外拖拽条
if (navigator.userAgent.includes('Electron')) {
  document.documentElement.classList.add('desktop-electron')
}

installSignedImgResign() // 私有图签名过期自动换新签
app.mount('#app')

// 开屏海报：路由就绪（首屏已渲染）后淡出移除；最迟 3.5s 兜底，保证不会一直挡着
let splashGone = false
const hideSplash = () => {
  if (splashGone) return
  splashGone = true
  const el = document.getElementById('splash')
  if (!el) return
  el.classList.add('hide')
  setTimeout(() => el.remove(), 650)
}
router.isReady().then(() => setTimeout(hideSplash, 350))
setTimeout(hideSplash, 3500)
