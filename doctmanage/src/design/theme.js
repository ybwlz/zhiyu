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

export function getTheme() {
  const saved = localStorage.getItem(THEME_KEY)
  if (saved && THEMES.some((t) => t.id === saved)) return saved
  // 兼容旧版 vp-theme 开关；无保存记录时默认暖纸
  const legacy = localStorage.getItem(LEGACY_KEY)
  return legacy === 'dark' ? 'starlight' : 'paper'
}

// 全局响应式主题状态（组件内直接引用 themeState.id 实现联动）
export const themeState = reactive({ id: getTheme() })

export function applyTheme(id) {
  const theme = THEMES.find((t) => t.id === id) || THEMES[0]
  document.documentElement.setAttribute('data-theme', theme.id)
  document.documentElement.classList.toggle('dark', theme.dark)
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