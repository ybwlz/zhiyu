import { createApp } from 'vue'
// ElementPlus 按需引入（2026-12-27 性能批）：全站只用到下面 12 个组件 +
// ElMessage/ElMessageBox，此前全量 import 把 687KB JS + 335KB CSS + 全部图标
// 173KB 全压进首屏。只注册用到的，样式也只引对应组件的。
import {
  ElAutocomplete, ElButton, ElEmpty, ElForm, ElFormItem, ElIcon,
  ElInput, ElTabPane, ElTable, ElTableColumn, ElTabs, ElUpload,
} from 'element-plus'
import 'element-plus/es/components/button/style/css'
import 'element-plus/es/components/input/style/css'
import 'element-plus/es/components/table/style/css'
import 'element-plus/es/components/form/style/css'
import 'element-plus/es/components/tabs/style/css'
import 'element-plus/es/components/upload/style/css'
import 'element-plus/es/components/icon/style/css'
import 'element-plus/es/components/empty/style/css'
import 'element-plus/es/components/autocomplete/style/css'
import 'element-plus/es/components/message/style/css'
import 'element-plus/es/components/message-box/style/css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import './design/fonts.css'
import './design/theme.css'
import './styles/docs-theme.css'
import './styles/custom-blocks.css'
import './styles/code-group.css'
import './styles/annotation.css'
// highlight 样式不在入口引（2026-12-27）：阅读/编辑页各自引 github.css，
// 入口引会把 969KB highlight JS 拖进首屏 modulepreload
import App from './App.vue'
import router from "@/router/index.js";
import { initTheme, isMallTheme, enforceOwnedTheme, themeState } from '@/design/theme.js'
import { initNavStyle, isPaidNavStyle, enforceOwnedNavStyle, navStyleState } from '@/design/navStyle.js'
import { createPinia } from 'pinia';
import { installSignedImgResign } from '@/utils/signedImg.js'
import { focusTrap } from '@/utils/focusTrap.js'
import { initI18n, t , serverText, localized } from '@/i18n/index.js'

const app = createApp(App)

// 全局图标注册已删（2026-12-27）：模板里没有任何地方靠全局名用 EP 图标，
// 用到的两处都是具名 import；此前全量注册白拉 173KB。
for (const c of [ElAutocomplete, ElButton, ElEmpty, ElForm, ElFormItem, ElIcon,
                 ElInput, ElTabPane, ElTable, ElTableColumn, ElTabs, ElUpload]) {
    app.use(c)
}

const pinia = createPinia()
// 自绘浮层键盘基线：Esc 关、Tab 陷阱、关闭回焦点（见 utils/focusTrap.js）
app.directive('trap', focusTrap)

app.use(router)
// 提示单例在 utils/toast.js（弹新前 closeAll + 同内容 3 秒去重），
// 全站提示统一走那里、确认框走 utils/confirm.js，不许直接调 ElMessage/ElMessageBox（守卫测试防回潮）。
// 原 app.use(ElementPlus,{message:{max:1,grouping:true}}) 随按需引入退役，
// toast 的 closeAll 已保证同一时间最多 1 条。
app.use(pinia)
app.config.globalProperties.$t = t
// 服务端双语字段选择：$st(goods, 'name') 英文优先 name_en
app.config.globalProperties.$st = serverText
app.config.globalProperties.$loc = localized
initI18n()
initTheme()
initNavStyle()
// 商城主题守卫：本地存着付费主题先核拥有再留（换账号/退出残留、手工改存储都不白嫖）。
// 没登录不可能拥有，直接回落墨白；登录了查拥有清单，查不到（断网）先不动，
// 设置页加载拥有清单时还会再核一遍。
if (isMallTheme(themeState.id) || isPaidNavStyle(navStyleState.id)) {
  const enforceOwned = (skus) => { enforceOwnedTheme(skus); enforceOwnedNavStyle(skus) }
  if (!localStorage.getItem('kb_token')) enforceOwned([])
  else import('@/utils/api.js').then(({ default: api }) => api.get('/mall/my-items'))
    .then((res) => enforceOwned((res.data.items || []).map((i) => i.sku)))
    .catch(() => { /* 查不到先留着，不误伤真买了的人 */ })
}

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
