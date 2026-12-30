// 个人知识库 · 主题管理
// 四套全局主题与 App 定案一致（yao 2026-12-12，顺序即设置页顺序）：
// inkwhite（墨白，白底，默认）/ black（玄黑，黑底）/ sky（蓝天）/ paper（暖纸）
// 旧偏好迁移（与 App ZyThemeId.fromId 同口径）：
//   minimal（简约）/ white（素白）→ 墨白：本来就是白底一档，只是改名并档，观感最接近；
//   starlight（深空星际）→ 玄黑：深色一档并档，星空背景不再是独立主题（App 里挪进主题包）；
//   sky / paper / 商城三款原样保留：用户明确选过的主题不替他改；
//   没存过/未知值 → 墨白默认（不再默认暖纸）。
// 切换时同时维护 <html data-theme> 与 html.dark，保证 Docs 等页面全局配色一致；
// applyTheme 只改属性与变量、不刷新不跳页，全站立刻生效。
// themeState 为全局响应式状态：任何组件 applyTheme 后全站（背景、下拉框）联动

import { reactive } from 'vue'

const THEME_KEY = 'kb-theme'
const LEGACY_KEY = 'vp-theme'

export const THEMES = [
  { id: 'inkwhite', label: '墨白', short: '墨白', icon: 'square', dark: false, desc: '白底墨字 · 素净专注' },
  { id: 'black', label: '玄黑', short: '玄黑', icon: 'moon', dark: true, desc: '黑底近白字 · 夜读沉浸' },
  { id: 'sky', label: '蓝天', short: '蓝天', icon: 'sun', dark: false, desc: '晴空万里 · 明亮通透' },
  { id: 'paper', label: '暖纸', short: '暖纸', icon: 'doc', dark: false, desc: '纸墨暖阳 · 阅读专注' },
]
// 旧主题 id → 现行 id（见文件头迁移口径）
export const LEGACY_THEME_MAP = { minimal: 'inkwhite', white: 'inkwhite', starlight: 'black' }
export function migrateThemeId(id) {
  if (LEGACY_THEME_MAP[id]) return LEGACY_THEME_MAP[id]
  return ALL_THEMES.some((t) => t.id === id) ? id : 'inkwhite'
}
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
  inkwhite: {
    '--seal': '#b4442c',
    '--on-seal': '#fffdf6',
    '--home-panel': '#17181a',
    '--home-panel-text': '#fafafa',
    '--solid-btn-bg': '#26292e',
    '--solid-btn-text': '#ffffff',
    '--solid-btn-hover': '#3d4249',
  },
  black: {
    '--seal': '#d4694f',
    '--on-seal': '#fffdf6',
    '--home-panel': '#141416',
    '--home-panel-text': '#f5f5f7',
    '--solid-btn-bg': '#f5f5f7',
    '--solid-btn-text': '#0a0a0b',
    '--solid-btn-hover': '#d8d8dc',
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
  if (saved) return migrateThemeId(saved)
  // 兼容旧版 vp-theme 开关；无保存记录时默认墨白
  const legacy = localStorage.getItem(LEGACY_KEY)
  return legacy === 'dark' ? 'black' : 'inkwhite'
}

// 全局响应式主题状态（组件内直接引用 themeState.id 实现联动）
export const themeState = reactive({ id: getTheme() })

export function applyTheme(id) {
  const theme = ALL_THEMES.find((t) => t.id === migrateThemeId(id)) || THEMES[0]
  document.documentElement.setAttribute('data-theme', theme.id)
  document.documentElement.classList.toggle('dark', theme.dark)
  // 手机浏览器顶栏颜色跟主题底色走（写死白色时玄黑下顶栏一圈白边）
  const themeColorMeta = document.querySelector?.('meta[name="theme-color"]')
  if (themeColorMeta) {
    const bg = getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()
    if (bg) themeColorMeta.setAttribute('content', bg)
  }
  // 官网首页专用变量随主题一起更新（见上方 HOME_VARS）
  const homeVars = HOME_VARS[theme.id] || HOME_VARS.inkwhite
  for (const [k, v] of Object.entries(homeVars)) document.documentElement.style.setProperty(k, v)
  localStorage.setItem(THEME_KEY, theme.id)
  localStorage.setItem(LEGACY_KEY, theme.dark ? 'dark' : 'light')
  themeState.id = theme.id
  // Electron 桌面版：窗口标题栏（- □ ×）颜色跟随主题
  if (window.desktop?.setTitleBarColor) {
    const cs = getComputedStyle(document.documentElement)
    const bg = (cs.getPropertyValue('--bg').trim() || '#ffffff')
    const sym = (cs.getPropertyValue('--text1').trim() || '#1a1a1c')
    window.desktop.setTitleBarColor(bg, sym)
  }
  return theme
}

// ── 商城主题拥有守卫（与 App 同口径：买了才解锁）──
// 本地存着商城主题不等于拥有：换账号、退出登录、手工改本地存储都会残留。
// 拿到拥有清单后核一遍，没买的回落墨白；免费四主题不受影响。
export function isMallTheme(id) {
  return MALL_THEMES.some((t) => t.id === id)
}
export function resolveOwnedTheme(id, ownedSkus) {
  const mall = MALL_THEMES.find((t) => t.id === id)
  if (!mall) return migrateThemeId(id)
  return (ownedSkus || []).includes(mall.sku) ? id : 'inkwhite'
}
// 核当前主题：没拥有就换回墨白，返回是否发生了回落（调用方决定要不要提示）
export function enforceOwnedTheme(ownedSkus) {
  const next = resolveOwnedTheme(themeState.id, ownedSkus)
  if (next === themeState.id) return false
  applyTheme(next)
  return true
}

// ── 壁纸：跟随主题（默认，主题自带氛围背景）/ 纯净（只留主题底色）──
// 全站生效、保存在这台设备；纯净档的隐藏规则在 theme.css 按 data-wallpaper 走。
const WALLPAPER_KEY = 'kb-wallpaper'
export const WALLPAPER_OPTIONS = [
  { id: 'theme', label: '跟随主题' },
  { id: 'plain', label: '纯净' },
]
export function normalizeWallpaper(v) {
  return WALLPAPER_OPTIONS.some((o) => o.id === v) ? v : 'theme'
}
export function getWallpaper() {
  try { return normalizeWallpaper(localStorage.getItem(WALLPAPER_KEY)) } catch (e) { return 'theme' }
}
export function applyWallpaper(v) {
  const id = normalizeWallpaper(v)
  document.documentElement.setAttribute('data-wallpaper', id)
  try { localStorage.setItem(WALLPAPER_KEY, id) } catch (e) { /* 忽略 */ }
  return id
}

export function initTheme() {
  applyWallpaper(getWallpaper())
  return applyTheme(getTheme())
}