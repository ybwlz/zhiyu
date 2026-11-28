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

const app = createApp(App)

for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
    app.component(key, component)
}

const pinia = createPinia()

app.use(router)
app.use(ElementPlus)
app.use(pinia)
initTheme()

// Electron 桌面版：导航栏自身作为标题栏（容器可拖拽，交互元素可点），无需额外拖拽条
if (navigator.userAgent.includes('Electron')) {
  document.documentElement.classList.add('desktop-electron')
}

app.mount('#app')
