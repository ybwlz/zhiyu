// 个人知识库 · 主题管理
// 四套全局主题：starlight（深空星际）/ sky（蓝天大气）/ minimal（纯色简约）/ paper（暖纸）
// 默认暖纸：官网与应用的第一印象统一成暖纸风，用户仍可在设置/导航栏里自由切换
// 切换时同时维护 <html data-theme> 与 html.dark，保证 Docs 等页面全局配色一致
// themeState 为全局响应式状态：任何组件 applyTheme 后全站（背景、下拉框）联动

import { reactive } from 'vue'

const THEME_KEY = 'kb-theme'
const LEGACY_KEY = 'vp-theme'

export const THEMES = [
  { id: 'starlight', label: '深空星际', short: '星空', icon: 'star', dark: true, desc: '星云漫游 · 沉浸深空' },
  { id: 'sky', label: '蓝天大气', short: '蓝天', icon: 'sun', dark: false, desc: '晴空万里 · 明亮通透' },
  { id: 'minimal', label: '纯色简约', short: '简约', icon: 'square', dark: false, desc: '素净专注 · 极简高效' },
  { id: 'paper', label: '暖纸', short: '暖纸', icon: 'doc', dark: false, desc: '纸墨暖阳 · 阅读专注' },
]
// 商城主题（买了才解锁，设置页按拥有情况显示；口径与 App 商城 theme:* 一致）
export const MALL_THEMES = [
  { id: 'forest', label: '墨绿', short: '墨绿', icon: 'leaf', dark: true, desc: '深绿底、米白字', sku: 'theme:forest' },
  { id: 'sunset', label: '晚霞', short: '晚霞', icon: 'sun', dark: false, desc: '暖橙底、深棕字', sku: 'theme:sunset' },
  { id: 'deepsea', label: '深海', short: '深海', icon: 'wave', dark: true, desc: '深蓝底、浅蓝字', sku: 'theme:deepsea' },
]
export const ALL_THEMES = [...THEMES, ...MALL_THEMES]

// ── 官网首页专用变量（theme.css 里没有的，组件里不再写死 hex）──
// 印章红（屿印）、下载区深色版块、实心按钮三色；随主题一起切，
// applyTheme 时写到 <html> 行内样式上，Home.vue 只引用变量名。
const HOME_VARS = {
  starlight: {
    '--seal': '#c65a40',
    '--on-seal': '#fffdf6',
    '--home-panel': '#0d1424',
    '--home-panel-text': '#e9edf7',
    '--solid-btn-bg': '#e9edf7',
    '--solid-btn-text': '#070b16',
    '--solid-btn-hover': '#c3cee6',
  },
  sky: {
    '--seal': '#b4442c',
    '--on-seal': '#fffdf6',
    '--home-panel': '#1c2b3a',
    '--home-panel-text': '#f4f9fe',
    '--solid-btn-bg': '#1c2b3a',
    '--solid-btn-text': '#f4f9fe',
    '--solid-btn-hover': '#2e4356',
  },
  minimal: {
    '--seal': '#b4442c',
    '--on-seal': '#fffdf6',
    '--home-panel': '#17181a',
    '--home-panel-text': '#fafafa',
    '--solid-btn-bg': '#17181a',
    '--solid-btn-text': '#fafafa',
    '--solid-btn-hover': '#35383d',
  },
  forest: {
    '--seal': '#c65a40', '--on-seal': '#fffdf6', '--home-panel': '#12241a',
    '--home-panel-text': '#eef3e6', '--solid-btn-bg': '#eef3e6', '--solid-btn-text': '#12241a', '--solid-btn-hover': '#cfdcc4',
  },
  sunset: {
    '--seal': '#b4442c', '--on-seal': '#fffdf6', '--home-panel': '#3a2415',
    '--home-panel-text': '#fbeedd', '--solid-btn-bg': '#3a2415', '--solid-btn-text': '#fbeedd', '--solid-btn-hover': '#55371f',
  },
  deepsea: {
    '--seal': '#c65a40', '--on-seal': '#fffdf6', '--home-panel': '#0c1c30',
    '--home-panel-text': '#e2eefb', '--solid-btn-bg': '#e2eefb', '--solid-btn-text': '#0c1c30', '--solid-btn-hover': '#bcd4ee',
  },
  paper: {
    '--seal': '#b4442c',
    '--on-seal': '#fffdf6',
    '--home-panel': '#2b2318',
    '--home-panel-text': '#f6f0e1',
    '--solid-btn-bg': '#2c241a',
    '--solid-btn-text': '#f6f0e1',
    '--solid-btn-hover': '#4a3a28',
  },
}

export function getTheme() {
  const saved = localStorage.getItem(THEME_KEY)
  if (saved && ALL_THEMES.some((t) => t.id === saved)) return saved
  // 兼容旧版 vp-theme 开关；无保存记录时默认暖纸
  const legacy = localStorage.getItem(LEGACY_KEY)
  return legacy === 'dark' ? 'starlight' : 'paper'
}

// 全局响应式主题状态（组件内直接引用 themeState.id 实现联动）
export const themeState = reactive({ id: getTheme() })

export function applyTheme(id) {
  const theme = ALL_THEMES.find((t) => t.id === id) || THEMES[0]
  document.documentElement.setAttribute('data-theme', theme.id)
  document.documentElement.classList.toggle('dark', theme.dark)
  // 官网首页专用变量随主题一起更新（见上方 HOME_VARS）
  const homeVars = HOME_VARS[theme.id] || HOME_VARS.paper
  for (const [k, v] of Object.entries(homeVars)) document.documentElement.style.setProperty(k, v)
  localStorage.setItem(THEME_KEY, theme.id)
  localStorage.setItem(LEGACY_KEY, theme.dark ? 'dark' : 'light')
  themeState.id = theme.id
  // Electron 桌面版：窗口标题栏（- □ ×）颜色跟随主题
  if (window.desktop?.setTitleBarColor) {
    const cs = getComputedStyle(document.documentElement)
    const bg = (cs.getPropertyValue('--bg').trim() || '#070b16')
    const sym = (cs.getPropertyValue('--text1').trim() || '#e8ecf8')
    window.desktop.setTitleBarColor(bg, sym)
  }
  return theme
}

export function initTheme() {
  return applyTheme(getTheme())
}